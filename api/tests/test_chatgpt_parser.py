import json
import pytest
from unittest.mock import AsyncMock, MagicMock, patch
from contextlib import asynccontextmanager

from apps.chatgpt_parser import (
    ProductionChatGPTParser,
    ProcessingMetrics,
    ProcessingStrategy,
)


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


@pytest.mark.asyncio
async def test_parse_conversations_production_reads_from_path_not_full_read(tmp_path):
    """The old implementation called `await json_file.read()` then
    `json.loads()` on the whole thing. This test fails against that
    implementation because it patches ijson.items and asserts it was used —
    the old code path never calls it at all."""
    export_file = tmp_path / "conversations.json"
    export_file.write_text(json.dumps({"conversations": [{"id": "c1", "mapping": {}}]}))

    parser = ProductionChatGPTParser.__new__(ProductionChatGPTParser)
    parser.db_pool = MagicMock()
    parser.enable_classification = False
    # NOTE: brief's sample used `return_value=None`, which doesn't match
    # ProcessingStrategy.SMALL/MEDIUM and falls through to the unmocked
    # _process_large_streaming — which then awaits a plain MagicMock and
    # raises TypeError before reaching "completed". Since the mocked method
    # below is _process_small_batch, the strategy must actually be SMALL.
    parser._determine_processing_strategy = MagicMock(
        return_value=ProcessingStrategy.SMALL
    )
    parser._process_small_batch = MagicMock(return_value=_empty_async_gen())
    parser._estimate_processing_time = MagicMock(return_value=0)

    with patch("apps.chatgpt_parser.ijson.items") as mock_ijson_items:
        mock_ijson_items.return_value = iter([{"id": "c1", "mapping": {}}])
        events = [e async for e in parser.parse_conversations_production(
            str(export_file), "sess"
        )]

    mock_ijson_items.assert_called_once()
    assert any(e.get("phase") == "completed" for e in events)


async def _empty_async_gen():
    return
    yield
