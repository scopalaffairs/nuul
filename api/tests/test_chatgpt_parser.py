import asyncio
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


@pytest.mark.asyncio
async def test_large_strategy_never_materializes_the_full_conversation_list(tmp_path):
    """The LARGE (1000+) strategy is the RAM peak this plan exists to remove.

    `_stream_conversations` builds a `list` of every parsed conversation —
    for a 300MB export that is the several-hundred-MB Python object that
    OOM-kills the Pi. The LARGE path must therefore never call it, and must
    instead drive `_iter_conversations`, which holds one conversation at a
    time (spec §4.3/§6).

    The count is mocked rather than backed by a real 1000-conversation file:
    what is under test is the branch, not ijson's arithmetic.
    """
    export_file = tmp_path / "conversations.json"
    export_file.write_text(
        json.dumps({"conversations": [{"id": "c1"}, {"id": "c2"}]})
    )

    parser = ProductionChatGPTParser.__new__(ProductionChatGPTParser)
    parser.db_pool = AsyncMock()
    parser.enable_classification = False
    parser._estimate_processing_time = MagicMock(return_value=0)
    parser._count_conversations = MagicMock(return_value=1500)
    parser._stream_conversations = MagicMock(
        side_effect=AssertionError(
            "_stream_conversations must not be called for the LARGE strategy"
        )
    )

    seen = []

    async def fake_store(conv_data, session_id, index, conn):
        seen.append(conv_data)
        return {"success": True, "message_count": 1, "conversation_id": f"c{index}"}

    parser._process_single_conversation_optimized = fake_store

    events = [
        e
        async for e in parser.parse_conversations_production(str(export_file), "sess")
    ]

    parser._stream_conversations.assert_not_called()

    strategy_event = next(e for e in events if e.get("phase") == "strategy")
    assert strategy_event["strategy"] == ProcessingStrategy.LARGE.value

    completed = next(e for e in events if e.get("phase") == "completed")
    assert completed["metrics"]["conversations_total"] == 1500

    # The generator really was consumed: both conversations in the file were
    # streamed through and stored.
    assert seen == [{"id": "c1"}, {"id": "c2"}]


@pytest.mark.asyncio
async def test_large_strategy_pulls_batches_via_asyncio_to_thread(tmp_path):
    """`_process_large_streaming`'s micro-batch pull off `_iter_conversations`
    (an `itertools.islice` call, previously run bare on the event loop) must
    now run via `asyncio.to_thread`, like every other ijson call in this
    file — otherwise ijson's synchronous iteration blocks the event loop,
    stalling every other concurrent request on this single-process API
    (spec §4.3).

    `asyncio.to_thread` is patched with a spy that still calls through to
    the real implementation (so results/behavior are unaffected), and the
    assertion looks specifically for the batch-pull call site rather than
    just "was to_thread called at all" — this file already calls
    `asyncio.to_thread` for `_count_conversations`, so the batch-pull call
    site is distinguished by function identity: any recorded call whose
    `func` is not `parser._count_conversations` itself. Without the fix, the
    only recorded call *is* the `_count_conversations` one, because the
    batch pull is never routed through `asyncio.to_thread` in the first
    place.
    """
    export_file = tmp_path / "conversations.json"
    export_file.write_text(
        json.dumps({"conversations": [{"id": "c1"}, {"id": "c2"}, {"id": "c3"}]})
    )

    parser = ProductionChatGPTParser.__new__(ProductionChatGPTParser)
    parser.db_pool = AsyncMock()
    parser.enable_classification = False
    parser._estimate_processing_time = MagicMock(return_value=0)
    parser._count_conversations = MagicMock(return_value=1500)

    seen = []

    async def fake_store(conv_data, session_id, index, conn):
        seen.append(conv_data)
        return {"success": True, "message_count": 1, "conversation_id": f"c{index}"}

    parser._process_single_conversation_optimized = fake_store

    real_to_thread = asyncio.to_thread
    to_thread_calls = []

    async def spy_to_thread(func, *args, **kwargs):
        to_thread_calls.append((func, args, kwargs))
        return await real_to_thread(func, *args, **kwargs)

    with patch("apps.chatgpt_parser.asyncio.to_thread", side_effect=spy_to_thread):
        events = [
            e
            async for e in parser.parse_conversations_production(str(export_file), "sess")
        ]

    assert any(e.get("phase") == "completed" for e in events)
    # The generator really was consumed via the (now-threaded) batch pulls.
    assert seen == [{"id": "c1"}, {"id": "c2"}, {"id": "c3"}]

    batch_pull_calls = [
        call for call in to_thread_calls if call[0] is not parser._count_conversations
    ]
    assert batch_pull_calls, (
        "expected at least one asyncio.to_thread call for the LARGE-path "
        f"batch pull specifically, distinct from the pre-existing "
        f"_count_conversations call site (saw {len(to_thread_calls)} "
        "to_thread call(s) total, all of them the _count_conversations "
        "call) — the batch pull must go through asyncio.to_thread, not run "
        "bare on the event loop"
    )


def test_iter_conversations_yields_one_item_at_a_time(tmp_path):
    """`_iter_conversations` must be a generator, not a list builder — the
    whole point is that the caller can process and drop each conversation
    before the next is parsed."""
    export_file = tmp_path / "conversations.json"
    export_file.write_text(json.dumps({"conversations": [{"id": "a"}, {"id": "b"}]}))

    parser = ProductionChatGPTParser.__new__(ProductionChatGPTParser)

    it = parser._iter_conversations(str(export_file))

    assert next(it) == {"id": "a"}
    assert next(it) == {"id": "b"}
    with pytest.raises(StopIteration):
        next(it)


def test_count_conversations_does_not_materialize_items(tmp_path):
    """The strategy pre-pass counts events, never parsed objects — so
    `ijson.items` (the object-building API) must not be involved at all."""
    export_file = tmp_path / "conversations.json"
    export_file.write_text(
        json.dumps({"conversations": [{"id": "a"}, {"id": "b"}, {"id": "c"}]})
    )

    parser = ProductionChatGPTParser.__new__(ProductionChatGPTParser)

    with patch("apps.chatgpt_parser.ijson.items") as mock_items:
        assert parser._count_conversations(str(export_file)) == 3

    mock_items.assert_not_called()

    # Bare top-level list shape.
    list_file = tmp_path / "list.json"
    list_file.write_text(json.dumps([{"id": "a"}, {"id": "b"}]))
    assert parser._count_conversations(str(list_file)) == 2

    # A single-conversation `{"mapping": {...}}` dict counts as exactly one.
    single = tmp_path / "single.json"
    single.write_text(json.dumps({"mapping": {"node1": {}}}))
    assert parser._count_conversations(str(single)) == 1


def test_stream_conversations_bare_top_level_list(tmp_path):
    """Real (unmocked) ijson iteration over the bare-top-level-array shape —
    the shape `parse_conversations_production`'s mocked-ijson.items test
    above never exercises for real."""
    export_file = tmp_path / "list.json"
    export_file.write_text(json.dumps([{"id": "c1", "mapping": {}}]))

    parser = ProductionChatGPTParser.__new__(ProductionChatGPTParser)

    result = parser._stream_conversations(str(export_file))

    assert result == [{"id": "c1", "mapping": {}}]


def test_stream_conversations_single_mapping_dict_falls_back_to_json_load(tmp_path):
    """The {"mapping": {...}} shape IS a single conversation, not wrapped in
    a list. _stream_conversations must detect it via _peek_top_level_shape
    and fall back to a real (unmocked) json.load(), wrapping the result in a
    one-element list — the third shape _extract_conversations_fast handled."""
    export_file = tmp_path / "single.json"
    export_file.write_text(json.dumps({"mapping": {"node1": {}}}))

    parser = ProductionChatGPTParser.__new__(ProductionChatGPTParser)

    result = parser._stream_conversations(str(export_file))

    assert result == [{"mapping": {"node1": {}}}]


def test_peek_top_level_shape_prefers_conversations_over_mapping_regardless_of_key_order(
    tmp_path,
):
    """_extract_conversations_fast always prefers "conversations" over
    "mapping" when a dict happens to carry both top-level keys (`if
    "conversations" in data: ... elif "mapping" in data: ...`), independent
    of which key appears first in the file text. Build a file with
    "mapping" listed BEFORE "conversations" and confirm the peek still
    resolves to "conversations" — it must not short-circuit on the first
    top-level key it happens to see while streaming."""
    export_file = tmp_path / "both_keys.json"
    export_file.write_text(
        '{"mapping": {"node1": {}}, "conversations": [{"id": "c1"}]}'
    )

    parser = ProductionChatGPTParser.__new__(ProductionChatGPTParser)

    assert parser._peek_top_level_shape(str(export_file)) == "conversations"

    result = parser._stream_conversations(str(export_file))
    assert result == [{"id": "c1"}]


async def _empty_async_gen():
    return
    yield
