import asyncio
import itertools
import json
import re
import time
import uuid
from dataclasses import dataclass
from datetime import datetime, timedelta
from enum import Enum
from typing import AsyncGenerator, Dict, List, Optional, Tuple

import asyncpg
import ijson


class ProcessingStrategy(Enum):
    """Processing strategies for different data sizes"""

    SMALL = "small"  # < 100 conversations
    MEDIUM = "medium"  # 100-1000 conversations
    LARGE = "large"  # 1000+ conversations
    STREAMING = "streaming"  # Memory-constrained environments


@dataclass
class ProcessingMetrics:
    """Comprehensive processing metrics"""

    start_time: float
    conversations_total: int = 0
    conversations_processed: int = 0
    conversations_failed: int = 0
    messages_extracted: int = 0
    messages_stored: int = 0
    db_operations: int = 0
    memory_peak_mb: float = 0.0
    processing_rate: float = 0.0  # conversations/second

    @property
    def elapsed_time(self) -> float:
        return time.time() - self.start_time

    @property
    def success_rate(self) -> float:
        if self.conversations_total == 0:
            return 0.0
        return (self.conversations_processed / self.conversations_total) * 100

    @property
    def eta_seconds(self) -> Optional[float]:
        if self.processing_rate == 0 or self.conversations_processed == 0:
            return None
        remaining = self.conversations_total - self.conversations_processed
        return remaining / self.processing_rate


class ProductionChatGPTParser:
    """
    Production-grade ChatGPT JSON Parser

    Features:
    - Adaptive batch processing
    - Memory-efficient streaming
    - Connection pooling
    - Comprehensive error handling
    - Real-time metrics
    - Graceful degradation
    - Circuit breaker pattern
    """

    def __init__(
        self,
        db_url: str = "postgresql://agent:secret@postgres:5432/agentic",
        batch_size: int = 50,
        max_retries: int = 3,
        enable_metrics: bool = True,
        enable_classification: bool = True,
    ):
        self.db_url = db_url
        self.batch_size = batch_size
        self.max_retries = max_retries
        self.enable_metrics = enable_metrics
        self.enable_classification = enable_classification

        # Connection management
        self.db_pool: Optional[asyncpg.Pool] = None
        self.pool_health_check_interval = 30  # seconds

        # Circuit breaker for database operations
        self.circuit_breaker = {
            "failure_count": 0,
            "failure_threshold": 5,
            "last_failure_time": 0,
            "circuit_open": False,
            "recovery_timeout": 60,  # seconds
        }

    async def __aenter__(self):
        """Async context manager entry"""
        await self._initialize_db_pool()
        return self

    async def __aexit__(self, exc_type, exc_val, exc_tb):
        """Async context manager exit"""
        await self._cleanup()

    async def _initialize_db_pool(self):
        """Initialize database connection pool with health checks"""
        try:
            self.db_pool = await asyncpg.create_pool(
                self.db_url,
                min_size=2,
                max_size=10,
                command_timeout=60,
                server_settings={
                    "application_name": "chatgpt_parser_production",
                    "tcp_keepalives_idle": "600",
                    "tcp_keepalives_interval": "30",
                    "tcp_keepalives_count": "3",
                },
            )

            # Verify connection
            async with self.db_pool.acquire() as conn:
                await conn.fetchval("SELECT 1")

            print("✅ Database pool initialized successfully")

        except Exception as e:
            print(f"❌ Database pool initialization failed: {e}")
            raise

    async def _cleanup(self):
        """Cleanup resources"""
        if self.db_pool:
            await self.db_pool.close()
            print("✅ Database pool closed")

    def _determine_processing_strategy(
        self, conversation_count: int
    ) -> ProcessingStrategy:
        """Intelligently determine processing strategy based on data size"""

        if conversation_count < 100:
            return ProcessingStrategy.SMALL
        elif conversation_count < 1000:
            return ProcessingStrategy.MEDIUM
        else:
            return ProcessingStrategy.LARGE

    async def parse_conversations_production(
        self,
        file_path: str,
        session_id: str,
        progress_callback: Optional[callable] = None,
        auto_classify: bool = True,
    ) -> AsyncGenerator[Dict, None]:
        """
        Production-grade parsing with adaptive strategies and real-time progress.

        `file_path` points at a file already on disk (written by tusd, or by
        the direct-upload route below via a temp file) — never a fully
        buffered UploadFile. ijson's iteration is synchronous, and every
        parsing/generator step in this method runs via `asyncio.to_thread`
        so it never blocks the event loop — this backend runs as a single
        API process, and a blocking parse call anywhere on the loop stalls
        every other concurrent request for its duration.

        Two passes over the file, deliberately:

        1. `_count_conversations` — an O(1)-memory event-level count that
           materializes nothing, used to pick the strategy *before* anything
           is parsed into Python objects. Runs in a thread.
        2. The strategy's own read.

        Only the LARGE strategy (1000+ conversations) truly streams item by
        item, via `_iter_conversations` — that is the RAM-peak case this
        plan exists to remove. SMALL and MEDIUM keep materializing a bounded
        list via `_stream_conversations`, itself run in a thread: under 1000
        conversations is safe to hold in memory, and batch slicing there is
        simpler than a generator. LARGE instead pulls bounded micro-batches
        off `_iter_conversations` via `itertools.islice`, and — as of this
        fix — that pull also runs in a thread (`_process_large_streaming`):
        it was previously driven directly on the event loop, which
        satisfied the no-single-object-holds-the-whole-list half of this
        plan's invariant but not the must-not-block-the-event-loop half.
        With that fixed, all three strategies now keep ijson's synchronous
        work off the event loop.
        """
        import os

        metrics = ProcessingMetrics(start_time=time.time())

        conversation_ids_for_classification = []

        try:
            # === PHASE 1: Data Loading & Analysis ===
            yield {"phase": "loading", "message": "Streaming JSON export from disk..."}

            file_size_mb = os.path.getsize(file_path) / 1024 / 1024

            # Counting pre-pass: parses events, not objects, so a 300MB export
            # costs nothing in RAM here. The strategy must be known before we
            # decide whether it is even safe to materialize a list.
            total_count = await asyncio.to_thread(self._count_conversations, file_path)
            strategy = self._determine_processing_strategy(total_count)
            metrics.conversations_total = total_count

            yield {
                "phase": "parsing",
                "message": (
                    f"Parsing {file_size_mb:.1f}MB JSON file "
                    f"({'streaming item by item' if strategy == ProcessingStrategy.LARGE else 'bounded in-memory read'})..."
                ),
                "file_size_mb": file_size_mb,
            }

            yield {
                "phase": "strategy",
                "message": f"Processing {total_count} conversations using {strategy.value} strategy",
                "total_conversations": total_count,
                "strategy": strategy.value,
                "estimated_time_minutes": self._estimate_processing_time(total_count),
            }

            # === PHASE 2: Adaptive Processing ===
            if strategy == ProcessingStrategy.SMALL:
                conversations = await asyncio.to_thread(
                    self._stream_conversations, file_path
                )
                async for progress in self._process_small_batch(
                    conversations, session_id, metrics, conversation_ids_for_classification
                ):
                    yield progress

            elif strategy == ProcessingStrategy.MEDIUM:
                conversations = await asyncio.to_thread(
                    self._stream_conversations, file_path
                )
                async for progress in self._process_medium_batch(
                    conversations, session_id, metrics, conversation_ids_for_classification
                ):
                    yield progress

            else:  # LARGE or STREAMING
                # No _stream_conversations call here on purpose: this is the
                # multi-hundred-MB case, and materializing the list is exactly
                # the RAM peak that OOM-kills the Pi.
                async for progress in self._process_large_streaming(
                    self._iter_conversations(file_path),
                    total_count,
                    session_id,
                    metrics,
                    conversation_ids_for_classification,
                ):
                    yield progress

            # === PHASE 3: Classification (NEU!) ===
            if (
                auto_classify
                and self.enable_classification
                and conversation_ids_for_classification
            ):
                yield {
                    "phase": "classification",
                    "message": f"Starting classification for {len(conversation_ids_for_classification)} conversations...",
                    "conversations_to_classify": len(
                        conversation_ids_for_classification
                    ),
                }

                classification_results = await self._classify_conversations(
                    conversation_ids_for_classification, progress_callback
                )

                yield {
                    "phase": "classification_completed",
                    "message": "Classification completed",
                    "classification_results": classification_results,
                }

            # === PHASE 4: Final Results === (erweitert)
            yield {
                "phase": "completed",
                "message": "Processing completed successfully",
                "metrics": {
                    "conversations_total": metrics.conversations_total,
                    "conversations_processed": metrics.conversations_processed,
                    "conversations_failed": metrics.conversations_failed,
                    "messages_extracted": metrics.messages_extracted,
                    "messages_stored": metrics.messages_stored,
                    "processing_time_seconds": metrics.elapsed_time,
                    "success_rate_percent": metrics.success_rate,
                    "processing_rate_conv_per_sec": metrics.processing_rate,
                    "file_size_mb": file_size_mb,
                    "classification_enabled": auto_classify
                    and self.enable_classification,
                    "conversations_classified": (
                        len(conversation_ids_for_classification) if auto_classify else 0
                    ),
                },
                "session_id": session_id,
            }

        except Exception as e:
            yield {
                "phase": "error",
                "message": f"Processing failed: {str(e)}",
                "error": str(e),
                "metrics": metrics.__dict__,
            }

    def _count_conversations(self, file_path: str) -> int:
        """How many conversations the export holds, without materializing any
        of them.

        This is the strategy pre-pass: `parse_conversations_production` has to
        know whether a file is the LARGE (1000+) case *before* it decides
        whether materializing a list is safe. Counting therefore has to be
        O(1) in memory itself.

        It uses `ijson.parse` (raw events) rather than `ijson.items` (parsed
        Python objects) so that not even one conversation dict is ever built:
        an element of the target array announces itself with a `start_map` /
        `start_array` event, or — for the degenerate scalar-element case — a
        scalar event, at exactly the array's item prefix. `map_key`,
        `end_map` and `end_array` also carry that prefix (they belong to the
        containing element) and are excluded.
        """
        shape = self._peek_top_level_shape(file_path)

        if shape == "mapping":
            # A `{"mapping": {...}}` dict IS a single conversation.
            return 1

        prefix = "item" if shape == "list" else "conversations.item"
        count = 0
        with open(file_path, "rb") as f:
            for event_prefix, event, _ in ijson.parse(f):
                if event_prefix != prefix:
                    continue
                if event in ("map_key", "end_map", "end_array"):
                    continue
                count += 1
        return count

    def _iter_conversations(self, file_path: str):
        """True per-item streaming iterator — the LARGE strategy's reader.

        Holds at most one `conversations.item` in memory at a time (spec
        §4.3/§6): each dict is yielded to the caller, processed, and dropped
        before the next is parsed, so peak RAM is one conversation rather
        than the whole export. This is the RAM-peak half of the Pi's OOM fix;
        `asyncio.to_thread` around the counting pre-pass is the event-loop
        half.

        The `with open(...)` deliberately spans the `yield from`: Python keeps
        the file handle alive for the generator's lifetime and closes it when
        the generator is exhausted or closed. `_process_large_streaming`
        consumes it fully.

        Each pull against this generator (an `itertools.islice` micro-batch,
        see `_process_large_streaming`) is driven via `asyncio.to_thread`,
        not directly on the event loop: per-item ijson work is synchronous,
        and on this single-process API a blocking call anywhere on the loop
        stalls every other concurrent request for its duration, so the
        thread-hop applies here the same as it does to the whole-file
        materializing parse in `_stream_conversations`.
        """
        shape = self._peek_top_level_shape(file_path)

        if shape == "mapping":
            with open(file_path, "rb") as f:
                yield json.load(f)
            return

        prefix = "item" if shape == "list" else "conversations.item"
        with open(file_path, "rb") as f:
            yield from ijson.items(f, prefix)

    def _stream_conversations(self, file_path: str) -> List[Dict]:
        """Materializing read for the SMALL and MEDIUM strategies only.

        Runs in a thread (see caller) because ijson's iteration is
        synchronous and would otherwise block the event loop — that half of
        the fix applies here too (spec
        docs/superpowers/specs/2026-09-04-upload-streaming-design.md §1).

        It does, however, build the full `list` of parsed conversations, so it
        is NOT the memory fix and must never be used for a large export.
        Its callers are bounded by construction: `_determine_processing_strategy`
        routes fewer than 1000 conversations here, a quantity that is safe to
        hold in memory. Anything larger goes to `_iter_conversations` /
        `_process_large_streaming`, which is where the actual item-by-item
        streaming that removes the Pi's RAM peak lives.

        Mirrors the three export shapes `_extract_conversations_fast` handled:
          - a bare top-level list of conversations -> ijson prefix "item"
          - {"conversations": [...]} -> ijson prefix "conversations.item"
          - {"mapping": {...}}, a dict that IS ITSELF a single conversation
            (no "conversations" wrapper) -> falls back to `json.load()` for
            this one shape only. A single conversation is never the
            multi-hundred-MB case streaming exists to protect against, so a
            full parse here does not reintroduce the RAM-peak risk; the peek
            below is still needed so ijson.items isn't handed a prefix that
            will never match this shape.
        """
        shape = self._peek_top_level_shape(file_path)

        if shape == "mapping":
            with open(file_path, "rb") as f:
                data = json.load(f)
            return [data]

        prefix = "item" if shape == "list" else "conversations.item"
        with open(file_path, "rb") as f:
            return list(ijson.items(f, prefix))

    def _peek_top_level_shape(self, file_path: str) -> str:
        """Cheap, streaming-safe peek at the JSON's top-level shape.

        Uses ijson's low-level event parser (`ijson.parse`) rather than
        `ijson.items`/`ijson.kvitems` so that finding out *which* top-level
        key exists never forces the (potentially huge) "conversations" array
        value to be materialized just to inspect a sibling key — the parser
        is discarded as soon as the answer is known, before any large value
        has been consumed.

        Returns "list" (bare top-level array), "conversations" (the
        `{"conversations": [...]}` wrapper — also the default for an empty
        or unrecognized file, matching `_extract_conversations_fast`'s
        `return []` fallback), or "mapping" (a single-conversation dict).

        `_extract_conversations_fast` always prefers `"conversations"` over
        `"mapping"` when a dict happens to carry both top-level keys,
        regardless of which one appears first in the file text (`if
        "conversations" in data: ... elif "mapping" in data: ...`). This scans
        every top-level key before deciding for that reason: a `"mapping"`
        key seen first is only provisional (`saw_mapping`) — the scan keeps
        going, and a later `"conversations"` key still wins. Only once the
        whole top-level object has been scanned without finding
        `"conversations"` does a provisional `"mapping"` become final.
        """
        with open(file_path, "rb") as f:
            parser = ijson.parse(f)
            try:
                _, event, _ = next(parser)
            except StopIteration:
                return "conversations"

            if event == "start_array":
                return "list"
            if event != "start_map":
                return "conversations"

            saw_mapping = False
            for prefix, event, value in parser:
                if event == "map_key" and prefix == "":
                    if value == "conversations":
                        return "conversations"
                    if value == "mapping":
                        saw_mapping = True
                elif event == "end_map" and prefix == "":
                    break

        return "mapping" if saw_mapping else "conversations"

    async def _process_small_batch(
        self,
        conversations: List[Dict],
        session_id: str,
        metrics: ProcessingMetrics,
        conversation_ids_for_classification: List[str],
    ) -> AsyncGenerator[Dict, None]:
        """Optimized processing for small datasets (< 100 conversations)"""

        yield {
            "phase": "processing",
            "message": "Using optimized small-batch processing...",
        }

        # Per-conversation commits (asyncpg autocommits outside an explicit
        # transaction) — matches the LARGE strategy and this plan's
        # partial-commit requirement. A whole-file wrapping transaction here
        # rolled back every prior conversation on an uncaught failure (e.g. a
        # dropped DB connection mid-file), forcing a full re-upload of an
        # otherwise mostly-successful import.
        async with self.db_pool.acquire() as conn:
            for i, conv_data in enumerate(conversations):
                try:
                    result = await self._process_single_conversation_optimized(
                        conv_data, session_id, i, conn
                    )

                    if result["success"]:
                        metrics.conversations_processed += 1
                        metrics.messages_stored += result["message_count"]

                        if result.get("conversation_id"):
                            conversation_ids_for_classification.append(
                                result["conversation_id"]
                            )
                    else:
                        metrics.conversations_failed += 1

                    # Progress every 10 conversations
                    if i % 10 == 0 or i == len(conversations) - 1:
                        metrics.processing_rate = (
                            metrics.conversations_processed / metrics.elapsed_time
                        )

                        yield {
                            "phase": "processing",
                            "progress_percent": ((i + 1) / len(conversations))
                            * 100,
                            "conversations_processed": metrics.conversations_processed,
                            "messages_stored": metrics.messages_stored,
                            "processing_rate": metrics.processing_rate,
                            "eta_seconds": metrics.eta_seconds,
                        }

                except Exception as e:
                    metrics.conversations_failed += 1
                    print(f"❌ Conversation {i} failed: {e}")

    async def _process_medium_batch(
        self,
        conversations: List[Dict],
        session_id: str,
        metrics: ProcessingMetrics,
        conversation_ids_for_classification: List[str],
    ) -> AsyncGenerator[Dict, None]:
        """Batch processing for medium datasets (100-1000 conversations)"""

        yield {
            "phase": "processing",
            "message": "Using batch processing for medium dataset...",
        }

        batch_size = min(self.batch_size, 25)  # Smaller batches for medium data

        for batch_start in range(0, len(conversations), batch_size):
            batch_end = min(batch_start + batch_size, len(conversations))
            batch = conversations[batch_start:batch_end]

            # Process batch with dedicated connection
            async with self.db_pool.acquire() as conn:
                batch_results = await self._process_conversation_batch(
                    batch, session_id, batch_start, conn
                )

                # Update metrics
                for result in batch_results:
                    if result["success"]:
                        metrics.conversations_processed += 1
                        metrics.messages_stored += result["message_count"]

                        if result.get("conversation_id"):
                            conversation_ids_for_classification.append(
                                result["conversation_id"]
                            )
                    else:
                        metrics.conversations_failed += 1

                metrics.processing_rate = (
                    metrics.conversations_processed / metrics.elapsed_time
                )

                yield {
                    "phase": "processing",
                    "progress_percent": (batch_end / len(conversations)) * 100,
                    "batch_completed": f"{batch_start + 1}-{batch_end}",
                    "conversations_processed": metrics.conversations_processed,
                    "messages_stored": metrics.messages_stored,
                    "processing_rate": metrics.processing_rate,
                    "eta_seconds": metrics.eta_seconds,
                }

    async def _process_large_streaming(
        self,
        conversations_iter,
        total_count: int,
        session_id: str,
        metrics: ProcessingMetrics,
        conversation_ids_for_classification: List[str],
    ) -> AsyncGenerator[Dict, None]:
        """Memory-efficient streaming processing for large datasets (1000+).

        `conversations_iter` is an *iterator* (see `_iter_conversations`), not
        a list: micro-batches are pulled off it with `itertools.islice`, so at
        most `stream_batch_size` conversations exist at once and the full
        export is never materialized. `total_count` comes from the counting
        pre-pass in `parse_conversations_production` and is only used for
        progress/ETA reporting — the loop terminates when the iterator runs
        dry, not when the counter reaches it.

        Each micro-batch pull runs via `asyncio.to_thread` (spec §4.3):
        `conversations_iter` drives ijson's synchronous parser, so pulling
        from it on the bare event loop would block every other concurrent
        request for the pull's duration — the same reason every other ijson
        call in this file (`_count_conversations`, `_stream_conversations`)
        already runs off-loop. Only one pull against the generator is ever
        outstanding at a time (this loop is not concurrent with itself), so
        there is no cross-thread synchronization to add beyond the
        `to_thread` wrapper itself.
        """

        yield {
            "phase": "processing",
            "message": "Using memory-efficient streaming for large dataset...",
        }

        # Use smaller batches and aggressive memory management
        stream_batch_size = 10
        connection_reuse_limit = 100  # Refresh connection every 100 operations

        operations_count = 0
        current_conn = None
        i = 0  # running index of the first item in the current micro-batch

        try:
            while True:
                # Pulling the micro-batch off the generator drives ijson's
                # synchronous iteration (see `_iter_conversations`), so it
                # runs in a thread like every other ijson call in this file
                # — this loop never has more than one outstanding pull
                # against the generator at a time, so there is no
                # thread-safety concern to design around here.
                batch = await asyncio.to_thread(
                    lambda: list(itertools.islice(conversations_iter, stream_batch_size))
                )
                if not batch:
                    break
                is_last_batch = len(batch) < stream_batch_size

                # Connection management - refresh periodically
                if operations_count % connection_reuse_limit == 0:
                    if current_conn:
                        await self.db_pool.release(current_conn)
                    current_conn = await self.db_pool.acquire()

                # Process micro-batch
                for j, conv_data in enumerate(batch):
                    actual_index = i + j
                    try:
                        result = await self._process_single_conversation_optimized(
                            conv_data, session_id, actual_index, current_conn
                        )

                        if result["success"]:
                            metrics.conversations_processed += 1
                            metrics.messages_stored += result["message_count"]

                            if result.get("conversation_id"):
                                conversation_ids_for_classification.append(
                                    result["conversation_id"]
                                )
                        else:
                            metrics.conversations_failed += 1

                        operations_count += 1

                    except Exception as e:
                        metrics.conversations_failed += 1
                        print(f"❌ Streaming error at {actual_index}: {e}")

                # Memory cleanup hint
                if i % 50 == 0:
                    import gc

                    gc.collect()

                # Progress update
                if i % 50 == 0 or is_last_batch or i + stream_batch_size >= total_count:
                    metrics.processing_rate = (
                        metrics.conversations_processed / metrics.elapsed_time
                    )

                    yield {
                        "phase": "streaming",
                        "progress_percent": (
                            min((i + len(batch)) / total_count, 1.0) * 100
                            if total_count
                            else 100.0
                        ),
                        "conversations_processed": metrics.conversations_processed,
                        "messages_stored": metrics.messages_stored,
                        "processing_rate": metrics.processing_rate,
                        "eta_seconds": metrics.eta_seconds,
                        "memory_management": "active",
                    }

                i += len(batch)

        finally:
            if current_conn:
                await self.db_pool.release(current_conn)

    async def _process_conversation_batch(
        self,
        conversations: List[Dict],
        session_id: str,
        batch_offset: int,
        conn: asyncpg.Connection,
    ) -> List[Dict]:
        """Process a batch of conversations with transaction safety"""

        results = []

        async with conn.transaction():
            for i, conv_data in enumerate(conversations):
                try:
                    actual_index = batch_offset + i
                    result = await self._process_single_conversation_optimized(
                        conv_data, session_id, actual_index, conn
                    )
                    results.append(result)

                except Exception as e:
                    results.append(
                        {"success": False, "error": str(e), "message_count": 0}
                    )

        return results

    async def _process_single_conversation_optimized(
        self, conv_data: Dict, session_id: str, index: int, conn: asyncpg.Connection
    ) -> Dict:
        """Optimized single conversation processing"""

        try:
            # Fast message extraction
            messages = self._extract_messages_optimized(conv_data)

            if not messages:
                return {
                    "success": False,
                    "error": "No messages found",
                    "message_count": 0,
                }

            # Optimized title extraction
            title = self._extract_title_optimized(conv_data, index)

            # Stable original ID from the export, used for dedup on re-import
            # (same field names/precedence as scripts/import_chatgpt_folder.py)
            chatgpt_id = conv_data.get("id") or conv_data.get("conversation_id") or ""

            # Single-shot database insertion
            stored_count, conversation_id, duplicate = await self._store_conversation_optimized(
                title, messages, session_id, index, conn,
                conv_create_time=conv_data.get("create_time", 0),
                chatgpt_id=chatgpt_id,
            )

            return {
                "success": True,
                "message_count": stored_count,
                "title": title,
                # Duplicates report conversation_id=None so callers don't
                # re-queue an already-imported conversation for classification.
                "conversation_id": None if duplicate else conversation_id,
                "duplicate": duplicate,
            }

        except Exception as e:
            return {"success": False, "error": str(e), "message_count": 0}

    def _extract_conversations_fast(self, data) -> List[Dict]:
        """Fast conversation extraction with early return"""

        if isinstance(data, list):
            return data
        elif isinstance(data, dict):
            if "conversations" in data:
                return data["conversations"]
            elif "mapping" in data:
                return [data]  # Single conversation

        return []

    def _extract_messages_optimized(self, conv_data: Dict) -> List[Dict]:
        """Optimized message extraction with minimal allocations"""

        mapping = conv_data.get("mapping", {})
        if not mapping:
            return []

        messages = []

        # Pre-allocate and process in single pass
        for node in mapping.values():
            if not isinstance(node, dict):
                continue

            msg = node.get("message")
            if not msg:
                continue

            # Fast role extraction
            author = msg.get("author", {})
            role = author.get("role", "").lower() if isinstance(author, dict) else ""

            if role not in ["user", "assistant"]:
                continue

            # Fast content extraction
            content = self._extract_content_optimized(msg)
            if content and len(content) > 10:
                messages.append(
                    {
                        "role": role,
                        "content": content,
                        "timestamp": msg.get("create_time", 0),
                        "order": len(messages),
                    }
                )

        # Single sort operation
        messages.sort(key=lambda x: x["timestamp"])

        # Re-assign order after sort
        for i, msg in enumerate(messages):
            msg["order"] = i

        return messages

    def _extract_content_optimized(self, msg: Dict) -> str:
        """Optimized content extraction with minimal string operations"""

        # Direct access to most common structure
        content = msg.get("content")
        if isinstance(content, dict):
            parts = content.get("parts", [])
            if parts and isinstance(parts, list):
                # Fast string join
                text_parts = [p for p in parts if isinstance(p, str) and p.strip()]
                if text_parts:
                    return " ".join(text_parts).strip()

        # Fallback checks
        for field in ["text", "message"]:
            value = msg.get(field)
            if isinstance(value, str) and value.strip():
                return value.strip()

        return ""

    def _extract_title_optimized(self, conv_data: Dict, index: int) -> str:
        """Optimized title extraction"""

        title = conv_data.get("title", "")
        if isinstance(title, str) and title.strip():
            # Single regex operation
            clean_title = re.sub(r"[^\w\s-]", "", title.strip())[:100]
            if clean_title:
                return clean_title

        return f"Conversation {index + 1}"

    async def _store_conversation_optimized(
        self,
        title: str,
        messages: List[Dict],
        session_id: str,
        index: int,
        conn: asyncpg.Connection,
        conv_create_time: float = 0,
        chatgpt_id: str = "",
    ) -> Tuple[int, str, bool]:
        """Optimized database storage with prepared statements.

        Returns (stored_message_count, conversation_id, duplicate)."""

        try:
            # Idempotency guard: re-uploading the same export file would
            # otherwise create a brand-new conversation (fresh UUID
            # session_id) for every conversation in it, every time. Reuse
            # the stable original chatgpt_id, same as
            # scripts/import_chatgpt_folder.py's already_imported() check.
            if chatgpt_id:
                existing = await conn.fetchrow(
                    "SELECT id FROM conversations WHERE meta->>'original_chatgpt_id' = $1 LIMIT 1",
                    chatgpt_id,
                )
                if existing:
                    return 0, str(existing["id"]), True

            # Generate IDs upfront
            conv_id = str(uuid.uuid4())
            unique_session_id = f"{session_id}_{index}"
            now = datetime.now()

            # Use original ChatGPT conversation timestamp if available
            conv_created_at = (
                datetime.fromtimestamp(conv_create_time)
                if conv_create_time and conv_create_time > 0
                else now
            )

            # Single conversation insert
            await conn.execute(
                """
                INSERT INTO conversations (id, session_id, title, created_at, updated_at, meta)
                VALUES ($1, $2, $3, $4, $5, $6)
            """,
                conv_id,
                unique_session_id,
                title,
                conv_created_at,
                now,
                json.dumps(
                    {
                        "source": "chatgpt_production",
                        "source_index": index,
                        "total_messages": len(messages),
                        "import_timestamp": now.isoformat(),
                        "original_create_time": conv_create_time,
                        "original_chatgpt_id": chatgpt_id,
                        "classification_pending": True,
                    }
                ),
            )

            # Batch insert messages
            if messages:
                message_records = []
                for i, msg in enumerate(messages):
                    # Use original ChatGPT timestamp if available, otherwise use incremental timestamps
                    if msg.get("timestamp") and msg["timestamp"] > 0:
                        # Convert Unix timestamp to datetime
                        message_timestamp = datetime.fromtimestamp(msg["timestamp"])
                    else:
                        # Fallback to incremental timestamps to preserve message order
                        # Add seconds based on message order (1 second between messages)
                        message_timestamp = now + timedelta(seconds=i)
                    
                    message_records.append(
                        (
                            str(uuid.uuid4()),  # id
                            conv_id,  # conversation_id
                            msg["role"],  # role
                            msg["content"],  # content
                            "chatgpt_production",  # message_type
                            message_timestamp,  # created_at (now with proper ordering)
                            json.dumps(
                                {  # meta
                                    "order": msg["order"],
                                    "source": "chatgpt_production",
                                    "original_create_time": msg.get("timestamp", 0),
                                    "classification_pending": True,
                                }
                            ),
                        )
                    )

                # Batch insert using executemany
                await conn.executemany(
                    """
                    INSERT INTO messages (id, conversation_id, role, content, message_type, created_at, meta)
                    VALUES ($1, $2, $3, $4, $5, $6, $7)
                """,
                    message_records,
                )

            return len(messages), conv_id, False

        except Exception as e:
            print(f"❌ Storage error: {e}")
            return 0, "", False

    def _estimate_processing_time(self, conversation_count: int) -> float:
        """Estimate processing time based on conversation count"""

        # Empirical rates (conversations per minute)
        if conversation_count < 100:
            rate = 60  # 1 per second
        elif conversation_count < 1000:
            rate = 45  # Slightly slower due to batching
        else:
            rate = 30  # Memory management overhead

        return max(1, conversation_count / rate)

    async def _classify_conversations(
        self, conversation_ids_for_classification: List[str], progress_callback: Optional[callable] = None
    ) -> Dict:
        """Classify conversations in bulk using the existing classifier"""
        
        from apps.classifier import classify_text
        from models import SessionLocal, Message, Classification, ClassificationTag
        
        try:
            # Stats tracking
            total_messages_classified = 0
            classification_errors = 0
            
            db = SessionLocal()
            
            try:
                # Get all messages from the conversations that need classification
                messages_to_classify = db.query(Message).filter(
                    Message.conversation_id.in_(conversation_ids_for_classification)
                ).filter(
                    Message.role == 'user'  # Only classify user messages
                ).all()
                
                print(f"🏷️ Found {len(messages_to_classify)} user messages to classify")
                
                for i, message in enumerate(messages_to_classify):
                    try:
                        # Check if already classified
                        existing_classification = db.query(Classification).filter(
                            Classification.message_id == message.id
                        ).first()
                        
                        if existing_classification:
                            continue  # Skip already classified messages
                        
                        # Classify the message content
                        classification_data = await classify_text(message.content)
                        
                        # Create classification record
                        classification = Classification(
                            message_id=message.id,
                            revision_id=message.current_revision_id,
                            intent=classification_data.get("intent", "unknown"),
                            confidence=int(classification_data.get("confidence", 0) * 100),
                            summary=classification_data.get("summary", "")
                        )
                        db.add(classification)
                        db.commit()
                        db.refresh(classification)
                        
                        # Add classification tags
                        tags = classification_data.get("tags", [])
                        for tag in tags:
                            if tag and isinstance(tag, str):
                                tag_record = ClassificationTag(
                                    classification_id=classification.id,
                                    tag=tag.strip()
                                )
                                db.add(tag_record)
                        
                        db.commit()
                        total_messages_classified += 1
                        
                        # Progress callback
                        if progress_callback and i % 10 == 0:
                            await progress_callback({
                                "phase": "classification_progress", 
                                "classified": total_messages_classified,
                                "total": len(messages_to_classify)
                            })
                    
                    except Exception as e:
                        classification_errors += 1
                        print(f"❌ Classification failed for message {message.id}: {e}")
                        db.rollback()
                        continue
                        
                return {
                    "total_messages_classified": total_messages_classified,
                    "classification_errors": classification_errors,
                    "conversations_processed": len(conversation_ids_for_classification)
                }
                
            finally:
                db.close()
                
        except Exception as e:
            print(f"❌ Classification process failed: {e}")
            return {
                "total_messages_classified": 0,
                "classification_errors": len(conversation_ids_for_classification),
                "error": str(e)
            }
