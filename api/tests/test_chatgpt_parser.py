import pytest
from unittest.mock import AsyncMock, MagicMock, patch
from contextlib import asynccontextmanager

from apps.chatgpt_parser import ProductionChatGPTParser, ProcessingMetrics


@pytest.mark.asyncio
async def test_small_batch_keeps_earlier_conversations_after_later_failure():
    """A crash on conversation N must not roll back conversations 1..N-1.

    This is the behavior the spec's partial-commit decision requires
    (docs/superpowers/specs/2026-09-04-upload-streaming-design.md §6):
    the SMALL strategy's single wrapping transaction currently rolls back
    the whole file on any uncaught error.
    """
    parser = ProductionChatGPTParser.__new__(ProductionChatGPTParser)
    parser.db_pool = MagicMock()

    stored_conversation_ids = []

    async def fake_store(conv_data, session_id, index, conn):
        if index == 2:
            raise RuntimeError("simulated mid-file DB error")
        stored_conversation_ids.append(index)
        return {"success": True, "message_count": 1, "conversation_id": f"conv-{index}"}

    parser._process_single_conversation_optimized = fake_store

    # Mock the connection with a proper async context manager for transaction
    @asynccontextmanager
    async def mock_transaction_cm():
        yield

    mock_conn = AsyncMock()
    mock_conn.transaction = mock_transaction_cm
    parser.db_pool.acquire.return_value.__aenter__.return_value = mock_conn

    conversations = [{"id": i} for i in range(5)]
    metrics = ProcessingMetrics(start_time=0)
    conv_ids = []

    async for _ in parser._process_small_batch(conversations, "sess", metrics, conv_ids):
        pass

    # Conversations 0, 1 (before the failure at index 2) must have been
    # committed independently — not rolled back because index 2 raised.
    assert 0 in stored_conversation_ids
    assert 1 in stored_conversation_ids
