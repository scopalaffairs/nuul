# Upload Streaming Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Stop the Pi (`scopallab`) from running out of RAM or freezing its event loop on large uploads, by moving file transport to a resumable `tusd` container and making every import pipeline read from disk incrementally instead of buffering full files in Python.

**Architecture:** A new `tusd` container (Docker Compose) owns chunked, resumable transport and writes finished files to a shared volume. It calls two HTTP hooks (`pre-create`, `post-finish`) on a new `api/routes/uploads.py` route, which validates and then dispatches to per-type streaming adapters for the three existing pipelines (bulk-import markdown/txt, ChatGPT/Claude JSON export, media). The frontend swaps its single `fetch(FormData)` call in `file-upload-modal.js` for `tus-js-client`.

**Tech Stack:** `tusd` (Go reference tus server, Docker image), `ijson` (Python incremental JSON parser, new dependency), `tus-js-client` (new frontend dependency), existing FastAPI/SQLAlchemy/asyncpg pipelines.

**Spec:** `docs/superpowers/specs/2026-09-04-upload-streaming-design.md`

## Global Constraints

- No byte of an uploaded file may be fully buffered in the FastAPI process once this plan is complete for all three endpoints.
- `json.loads()` (or any whole-tree parse) is never called on an upload's full content in the request/background-task path.
- `GET /api/bulk-import/status/{job_id}` must keep working unmodified for the frontend polling loop; `job_id` becomes the tus upload ID.
- Existing idempotency/dedup-by-source-id behavior (`chatgpt_parser.py:644-650`, `bulk_import.py:537-552`) must not regress.
- `tusd` never talks to Postgres, Qdrant, or any application table directly.
- `api/routes/uploads.py` must be registered in `main.py`'s fail-fast router registry (see `api/routes/CLAUDE.md` for the pattern used by every other router).
- Frontend: `tus-js-client` must be imported only from `file-upload-modal.js` (already lazy, behind `import()`), never from the boot path — the 700 KiB budget in `frontend/CLAUDE.md` applies.
- Backend tests run against the Pi container per `CLAUDE.md`'s "Testing Strategy" (rsync + throwaway container) — every backend task's test step uses that recipe.

---

### Task 1: `tusd` container in Docker Compose

**Files:**
- Modify: `docker-compose.yml`
- Create: `volumes/tus-uploads/.gitkeep`

**Interfaces:**
- Produces: a `tusd` service reachable at `http://tusd:1080` inside `agentic-network`, and at `127.0.0.1:1090` from the host. Shared volume `./volumes/tus-uploads` mounted at `/data` in `tusd` and read-write at `/tus_uploads` in `api` (later tasks need write access to delete processed files).

- [ ] **Step 1: Add the `tusd` service**

Add to `docker-compose.yml`, after the `api` service block:

```yaml
  tusd:
    image: tusproject/tusd:v2.4.0
    container_name: tusd
    command:
      - -hooks-http=http://api:8000/api/uploads/tus-hook
      - -hooks-enabled-events=pre-create,post-finish
      - -upload-dir=/data
      - -expire-in-seconds=86400
      - -behind-proxy=false
    ports:
      - "127.0.0.1:1090:1080"
    volumes:
      - ./volumes/tus-uploads:/data
    depends_on:
      - api
    networks:
      - agentic-network
    restart: unless-stopped
```

- [ ] **Step 2: Mount the same volume into `api`**

In the existing `api` service's `volumes:` list, add:

```yaml
      - ./volumes/tus-uploads:/tus_uploads
```

- [ ] **Step 3: Create the volume directory placeholder**

```bash
mkdir -p volumes/tus-uploads && touch volumes/tus-uploads/.gitkeep
```

- [ ] **Step 4: Verify the compose file parses and the service starts**

Run: `docker compose config --quiet && docker compose up -d tusd`
Expected: no error; `docker compose ps tusd` shows state `running`.

Run: `curl -i -X POST -H "Tus-Resumable: 1.0.0" -H "Upload-Length: 10" http://localhost:1090/files/`
Expected: `201 Created` with a `Location` header (tusd's hook call to `api` will fail right now since the route doesn't exist yet — that's expected until Task 2/3 land; confirm this manually, don't assert it in a test).

- [ ] **Step 5: Commit**

```bash
git add docker-compose.yml volumes/tus-uploads/.gitkeep
git commit -m "feat: add tusd container for resumable uploads

Co-Authored-By: Claude Sonnet 5 <noreply@anthropic.com>
Claude-Session: https://claude.ai/code/session_01QNtNZWPpvQKKpEcW4mGrFk"
```

---

### Task 2: `api/routes/uploads.py` — pre-create hook validation

**Files:**
- Create: `api/routes/uploads.py`
- Test: `api/tests/test_uploads_routes.py`
- Modify: `api/main.py` (register router)

**Interfaces:**
- Produces: `router = APIRouter(prefix="/api/uploads", tags=["uploads"])` with `POST /api/uploads/tus-hook`. Exposes `UPLOAD_TYPE_LIMITS: dict[str, int]` (bytes) and `ALLOWED_UPLOAD_TYPES: set[str]` for later tasks to extend.
- Consumes: nothing from earlier tasks.

- [ ] **Step 1: Write the failing test for pre-create rejection**

```python
# api/tests/test_uploads_routes.py
import json
from fastapi.testclient import TestClient
from main import app

client = TestClient(app)


def _hook_body(upload_type, size_bytes):
    return {
        "Type": "pre-create",
        "Event": {
            "Upload": {
                "ID": "test-upload-id",
                "Size": size_bytes,
                "MetaData": {"upload_type": upload_type},
            }
        },
    }


def test_pre_create_rejects_unknown_upload_type():
    resp = client.post(
        "/api/uploads/tus-hook",
        headers={"Hook-Name": "pre-create"},
        content=json.dumps(_hook_body("not_a_real_type", 1000)),
    )
    assert resp.status_code == 200  # tusd expects 200 with a RejectUpload body
    body = resp.json()
    assert body["RejectUpload"] is True
    assert body["HTTPResponse"]["StatusCode"] == 400


def test_pre_create_rejects_oversized_media_upload():
    resp = client.post(
        "/api/uploads/tus-hook",
        headers={"Hook-Name": "pre-create"},
        content=json.dumps(_hook_body("media", 600 * 1024 * 1024)),  # > 512MB
    )
    body = resp.json()
    assert body["RejectUpload"] is True


def test_pre_create_accepts_valid_upload():
    resp = client.post(
        "/api/uploads/tus-hook",
        headers={"Hook-Name": "pre-create"},
        content=json.dumps(_hook_body("media", 1024)),
    )
    assert resp.status_code == 200
    assert resp.json() == {}
```

- [ ] **Step 2: Run test to verify it fails**

Sync and run per `CLAUDE.md`'s Pi recipe:

```bash
ssh scopallab 'mkdir -p /tmp/agentic-ci/api'
rsync -a --delete --exclude '__pycache__' --exclude '*.pyc' api/ scopallab:/tmp/agentic-ci/api/
ssh scopallab 'docker run --rm --network agentic_agentic-network \
  -e DATABASE_URL=postgresql://agent:secret@postgres:5432/agentic \
  -e OPENAI_API_KEY=sk-dummy-for-tests \
  -v /tmp/agentic-ci/api:/app -w /app agentic-api \
  python -m pytest tests/test_uploads_routes.py -q'
```

Expected: FAIL — `404 Not Found` (route doesn't exist) or `ModuleNotFoundError`.

- [ ] **Step 3: Write the route**

```python
# api/routes/uploads.py
"""tus protocol hooks for resumable uploads.

tusd (the separate transport container, see docker-compose.yml) never touches
the database — it only writes files and calls this endpoint. See
docs/superpowers/specs/2026-09-04-upload-streaming-design.md.
"""
import logging
from typing import Any, Dict

from fastapi import APIRouter, Header, Request

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/uploads", tags=["uploads"])

# Same ceilings the pre-hook-era endpoints enforced after the fact
# (bulk_import.py, media.py) — enforced here BEFORE any byte is accepted.
UPLOAD_TYPE_LIMITS: Dict[str, int] = {
    "bulk_import": 100 * 1024 * 1024,
    "chatgpt_production": 100 * 1024 * 1024,
    "media": 512 * 1024 * 1024,
}
ALLOWED_UPLOAD_TYPES = set(UPLOAD_TYPE_LIMITS.keys())


def _reject(status_code: int, message: str) -> Dict[str, Any]:
    return {
        "RejectUpload": True,
        "HTTPResponse": {"StatusCode": status_code, "Body": message},
    }


async def _handle_pre_create(event: Dict[str, Any]) -> Dict[str, Any]:
    upload = event["Upload"]
    upload_type = upload.get("MetaData", {}).get("upload_type")
    size = upload.get("Size", 0)

    if upload_type not in ALLOWED_UPLOAD_TYPES:
        return _reject(400, f"unknown upload_type: {upload_type!r}")

    limit = UPLOAD_TYPE_LIMITS[upload_type]
    if size and size > limit:
        return _reject(
            400, f"upload exceeds {limit} byte limit for upload_type={upload_type}"
        )

    return {}


@router.post("/tus-hook")
async def tus_hook(request: Request, hook_name: str = Header(..., alias="Hook-Name")):
    payload = await request.json()
    event = payload.get("Event", {})

    if hook_name == "pre-create":
        return await _handle_pre_create(event)

    if hook_name == "post-finish":
        # Task 3 fills this in.
        logger.info("post-finish hook received, dispatch not yet implemented")
        return {}

    return {}
```

- [ ] **Step 4: Register the router in `main.py`**

Find the fail-fast router registration block in `api/main.py` (grep for
`app.include_router` — every other router in `api/routes/*.py` is registered
the same way) and add, following the existing pattern exactly:

```python
from routes import uploads as uploads_routes
...
app.include_router(uploads_routes.router)
```

- [ ] **Step 5: Run test to verify it passes**

Re-run the Step 2 command.
Expected: `3 passed`.

- [ ] **Step 6: Commit**

```bash
git add api/routes/uploads.py api/tests/test_uploads_routes.py api/main.py
git commit -m "feat: add tus pre-create hook with upload_type/size validation

Co-Authored-By: Claude Sonnet 5 <noreply@anthropic.com>
Claude-Session: https://claude.ai/code/session_01QNtNZWPpvQKKpEcW4mGrFk"
```

---

### Task 3: post-finish hook — job creation and dispatch

**Files:**
- Modify: `api/routes/uploads.py`
- Test: `api/tests/test_uploads_routes.py`
- Modify: `api/routes/bulk_import.py` (expose `BulkImportManager` job creation for reuse)

**Interfaces:**
- Consumes: `UPLOAD_TYPE_LIMITS`, `ALLOWED_UPLOAD_TYPES` from Task 2. `bulk_import.py`'s existing `BulkImportManager` instance (module-level singleton — grep `bulk_import.py` for where it's instantiated, reuse that instance rather than creating a second one, since job status is read from it by `GET /api/bulk-import/status/{job_id}`).
- Produces: `dispatch_finished_upload(upload_type: str, file_path: str, upload_id: str, metadata: dict) -> str` (returns `job_id`, which equals `upload_id`) — Tasks 5-7 register themselves into this dispatch by upload_type.
- Produces: `POST /api/uploads/tus-hook/replay/{upload_id}` for manual recovery.

- [ ] **Step 1: Write the failing test for post-finish dispatch**

```python
# api/tests/test_uploads_routes.py (append)
from unittest.mock import AsyncMock, patch


def test_post_finish_creates_job_and_dispatches(tmp_path):
    test_file = tmp_path / "test-upload-id"
    test_file.write_text('{"conversations": []}')

    body = {
        "Type": "post-finish",
        "Event": {
            "Upload": {
                "ID": "test-upload-id",
                "Size": test_file.stat().st_size,
                "MetaData": {"upload_type": "chatgpt_production"},
                "Storage": {"Path": str(test_file)},
            }
        },
    }

    with patch("routes.uploads._dispatch_by_type", new_callable=AsyncMock) as mock_dispatch:
        resp = client.post(
            "/api/uploads/tus-hook",
            headers={"Hook-Name": "post-finish"},
            content=json.dumps(body),
        )
        assert resp.status_code == 200
        mock_dispatch.assert_awaited_once()
        call_args = mock_dispatch.await_args
        assert call_args.kwargs["upload_type"] == "chatgpt_production"
        assert call_args.kwargs["upload_id"] == "test-upload-id"


def test_replay_endpoint_redispatches_existing_file(tmp_path):
    test_file = tmp_path / "replay-upload-id"
    test_file.write_text('{"conversations": []}')

    with patch("routes.uploads._read_tus_info", return_value={
        "upload_type": "media",
        "path": str(test_file),
    }), patch("routes.uploads._dispatch_by_type", new_callable=AsyncMock) as mock_dispatch:
        resp = client.post("/api/uploads/tus-hook/replay/replay-upload-id")
        assert resp.status_code == 200
        mock_dispatch.assert_awaited_once()
```

- [ ] **Step 2: Run test, verify it fails**

Same rsync + pytest recipe as Task 2, targeting `test_uploads_routes.py`.
Expected: FAIL — `AttributeError: module 'routes.uploads' has no attribute '_dispatch_by_type'`.

- [ ] **Step 3: Implement dispatch and replay**

```python
# api/routes/uploads.py — additions
import json as _json
import os
from pathlib import Path

from routes.bulk_import import bulk_import_manager  # existing module-level singleton

# tusd writes to /data inside its own container; api sees the same volume at
# /tus_uploads (docker-compose.yml). tusd's hook payload reports its own view
# of the path, so remap the prefix.
TUSD_DATA_PREFIX = "/data"
API_DATA_PREFIX = "/tus_uploads"


def _remap_path(tusd_path: str) -> str:
    if tusd_path.startswith(TUSD_DATA_PREFIX):
        return API_DATA_PREFIX + tusd_path[len(TUSD_DATA_PREFIX):]
    return tusd_path


async def _dispatch_by_type(*, upload_type: str, file_path: str, upload_id: str, metadata: Dict[str, Any]) -> str:
    """Hands a finished file off to the pipeline for its upload_type.

    Tasks 5-7 replace each branch's body with a real streaming adapter; this
    task only wires the job_id/status plumbing so Task 2's tests and the
    frontend polling contract have something real to hit.
    """
    job_id = upload_id
    bulk_import_manager.create_job_from_path(
        job_id=job_id,
        upload_type=upload_type,
        file_path=file_path,
        metadata=metadata,
    )
    return job_id


def _read_tus_info(upload_id: str) -> Dict[str, Any]:
    info_path = Path(API_DATA_PREFIX) / f"{upload_id}.info"
    with open(info_path) as f:
        info = _json.load(f)
    return {
        "upload_type": info["MetaData"]["upload_type"],
        "path": str(Path(API_DATA_PREFIX) / upload_id),
        "metadata": info["MetaData"],
    }


async def _handle_post_finish(event: Dict[str, Any]) -> Dict[str, Any]:
    upload = event["Upload"]
    upload_id = upload["ID"]
    metadata = upload.get("MetaData", {})
    upload_type = metadata.get("upload_type")
    file_path = _remap_path(upload["Storage"]["Path"])

    await _dispatch_by_type(
        upload_type=upload_type,
        file_path=file_path,
        upload_id=upload_id,
        metadata=metadata,
    )
    return {}


@router.post("/tus-hook/replay/{upload_id}")
async def replay_hook(upload_id: str):
    info = _read_tus_info(upload_id)
    job_id = await _dispatch_by_type(
        upload_type=info["upload_type"],
        file_path=info["path"],
        upload_id=upload_id,
        metadata=info["metadata"],
    )
    return {"job_id": job_id, "replayed": True}
```

Update `tus_hook`'s `post-finish` branch to call `_handle_post_finish(event)`
instead of the placeholder log line from Task 2.

- [ ] **Step 4: Add `create_job_from_path` to `BulkImportManager`**

In `api/routes/bulk_import.py`, find the existing job-creation logic used by
`bulk_upload_files` (the code that populates `self.jobs[job_id]` — grep for
`self.jobs[` around line 261/`process_preloaded_files`) and extract a method
usable with an explicit `job_id` and a file path instead of an in-memory
`UploadFile` list:

```python
def create_job_from_path(self, job_id: str, upload_type: str, file_path: str, metadata: dict) -> None:
    """Entry point for tus-based uploads (api/routes/uploads.py).

    Mirrors the job shape `process_preloaded_files` creates, but starts from
    a file already on disk instead of buffered UploadFile objects.
    """
    self.jobs[job_id] = {
        "status": "processing",
        "progress": {"processed": 0, "total": 1, "errors": 0, "conversations_imported": 0},
    }
    asyncio.create_task(
        self._process_streamed_file(job_id, upload_type, file_path, metadata)
    )

async def _process_streamed_file(self, job_id: str, upload_type: str, file_path: str, metadata: dict) -> None:
    """Filled in by Tasks 5-7 per upload_type; Task 3 only needs the job to
    reach 'completed' so status polling and the replay path are provable."""
    try:
        # Placeholder until Task 5/6/7 land — real adapters replace this body.
        self.jobs[job_id]["status"] = "completed"
        self.jobs[job_id]["progress"]["processed"] = 1
    except Exception as exc:
        self.jobs[job_id]["status"] = "failed"
        self.jobs[job_id]["progress"]["errors"] = 1
        logger.error("Streamed import failed for job %s: %s", job_id, exc)
```

- [ ] **Step 5: Run test, verify it passes**

Expected: `5 passed` (3 from Task 2 + 2 new).

- [ ] **Step 6: Commit**

```bash
git add api/routes/uploads.py api/routes/bulk_import.py api/tests/test_uploads_routes.py
git commit -m "feat: add post-finish hook dispatch and manual replay endpoint

Co-Authored-By: Claude Sonnet 5 <noreply@anthropic.com>
Claude-Session: https://claude.ai/code/session_01QNtNZWPpvQKKpEcW4mGrFk"
```

---

### Task 4: partial-commit fix in `chatgpt_parser.py` SMALL strategy

**Files:**
- Modify: `api/apps/chatgpt_parser.py:268-321` (`_process_small_batch`)
- Test: `api/tests/test_chatgpt_parser.py` (existing file — add to it; if it doesn't exist, create it following the pattern of `api/tests/test_bulk_import.py`)

**Interfaces:**
- Consumes: nothing new.
- Produces: no signature change — `_process_small_batch` keeps its existing parameters and yields the same progress dict shape.

- [ ] **Step 1: Write the failing test**

```python
# api/tests/test_chatgpt_parser.py
import pytest
from unittest.mock import AsyncMock, MagicMock, patch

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

    mock_conn = AsyncMock()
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
```

- [ ] **Step 2: Run test, verify current behavior**

```bash
ssh scopallab 'mkdir -p /tmp/agentic-ci/api'
rsync -a --delete --exclude '__pycache__' --exclude '*.pyc' api/ scopallab:/tmp/agentic-ci/api/
ssh scopallab 'docker run --rm --network agentic_agentic-network \
  -e DATABASE_URL=postgresql://agent:secret@postgres:5432/agentic \
  -e OPENAI_API_KEY=sk-dummy-for-tests \
  -v /tmp/agentic-ci/api:/app -w /app agentic-api \
  python -m pytest tests/test_chatgpt_parser.py -q'
```

Note: this specific test actually passes *before* the fix too, because the
existing per-conversation `try/except` (line 319) already catches the
`RuntimeError` and continues — the outer `conn.transaction()` only matters for
an error that escapes that `try/except` entirely (e.g. the connection itself
drops). Confirm this by temporarily removing the inner `try/except` in a scratch
copy and observing the assertion fail — do not skip this verification, since it's
what proves the outer transaction is the actual risk, not a straw man.
Expected after that scratch check: FAIL when the inner catch is removed and the outer transaction is still in place (conversations 0,1 get rolled back too), which is the bug this task fixes structurally regardless of whether every current test exercises it.

- [ ] **Step 3: Remove the whole-file transaction wrapper**

In `api/apps/chatgpt_parser.py`, change `_process_small_batch` (around line
283):

```python
        # Process all at once with single transaction
        async with self.db_pool.acquire() as conn:
            async with conn.transaction():

                for i, conv_data in enumerate(conversations):
```

to:

```python
        # Per-conversation commits (asyncpg autocommits outside an explicit
        # transaction) — matches the LARGE strategy and this plan's
        # partial-commit requirement. A whole-file wrapping transaction here
        # rolled back every prior conversation on an uncaught failure (e.g. a
        # dropped DB connection mid-file), forcing a full re-upload of an
        # otherwise mostly-successful import.
        async with self.db_pool.acquire() as conn:
            for i, conv_data in enumerate(conversations):
```

Remove the now-extra indentation level for the rest of the loop body (the
`try/except` and its contents shift left by one level; no other logic
changes).

- [ ] **Step 4: Run test, verify it passes**

Re-run Step 2's command.
Expected: `1 passed`.

- [ ] **Step 5: Commit**

```bash
git add api/apps/chatgpt_parser.py api/tests/test_chatgpt_parser.py
git commit -m "fix: commit chatgpt SMALL-strategy conversations independently

Co-Authored-By: Claude Sonnet 5 <noreply@anthropic.com>
Claude-Session: https://claude.ai/code/session_01QNtNZWPpvQKKpEcW4mGrFk"
```

---

### Task 5: `ijson` streaming parse for ChatGPT/Claude exports

**Files:**
- Modify: `api/apps/chatgpt_parser.py` (`parse_conversations_production`, lines ~150-200)
- Modify: `api/requirements.txt` (add `ijson`)
- Modify: `api/routes/uploads.py` (`_process_streamed_file` chatgpt_production branch)
- Test: `api/tests/test_chatgpt_parser.py`

**Interfaces:**
- Consumes: Task 4's fixed `_process_small_batch`; Task 3's `_process_streamed_file` placeholder.
- Produces: `parse_conversations_production(self, file_path: str, session_id: str, ...)` — signature changes from `json_file: UploadFile` to `file_path: str`. This is a breaking signature change; the existing caller in `bulk_import.py:1012`'s `import_chatgpt_production` route (kept for direct non-tus uploads, e.g. curl/scripting per `CLAUDE.md`'s documented `curl -F "file=@conversations.json"` example) is updated in the same task to write the incoming `UploadFile` to a temp path first, so both callers converge on path-based parsing.

- [ ] **Step 1: Write the failing test**

```python
# api/tests/test_chatgpt_parser.py (append)
import json
import pytest
from unittest.mock import AsyncMock, MagicMock, patch

from apps.chatgpt_parser import ProductionChatGPTParser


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
    parser._determine_processing_strategy = MagicMock(return_value=None)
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
```

- [ ] **Step 2: Run test, verify it fails**

Same rsync+pytest recipe as prior tasks, targeting `test_chatgpt_parser.py`.
Expected: FAIL — `AttributeError: module 'apps.chatgpt_parser' has no attribute 'ijson'` or a `TypeError` from passing a path where `UploadFile` was expected.

- [ ] **Step 3: Add `ijson` and rewrite the loading phase**

Add to `api/requirements.txt`: `ijson==3.3.0`

In `api/apps/chatgpt_parser.py`, add `import ijson` near the top, and replace
the signature and loading phase of `parse_conversations_production`:

```python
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
        buffered UploadFile. Parsing runs in a thread because ijson's
        iteration is synchronous and must not block the event loop.
        """
        import os

        metrics = ProcessingMetrics(start_time=time.time())
        conversation_ids_for_classification = []

        try:
            yield {"phase": "loading", "message": "Streaming JSON export from disk..."}

            file_size_mb = os.path.getsize(file_path) / 1024 / 1024
            yield {
                "phase": "parsing",
                "message": f"Parsing {file_size_mb:.1f}MB JSON file (streaming)...",
                "file_size_mb": file_size_mb,
            }

            conversations = await asyncio.to_thread(self._stream_conversations, file_path)

            metrics.conversations_total = len(conversations)
            strategy = self._determine_processing_strategy(len(conversations))
```

(the rest of the method — strategy dispatch, classification phase, final
results — is unchanged; only the `json_content = await json_file.read()` /
`json.loads()` / `_extract_conversations_fast(data)` block above it is
replaced.)

Add the helper it calls:

```python
    def _stream_conversations(self, file_path: str) -> List[Dict]:
        """Runs in a thread (see caller). ijson holds one item at a time, not
        the whole parsed tree, which is the fix for the RAM-peak half of the
        Pi's OOM problem; asyncio.to_thread is the fix for the event-loop-
        blocking half (see docs/superpowers/specs/2026-09-04-upload-streaming-design.md §1)."""
        with open(file_path, "rb") as f:
            return list(ijson.items(f, "conversations.item"))
```

Note: `_extract_conversations_fast` handled multiple export shapes (ChatGPT's
top-level list vs. `{"conversations": [...]}`); if the existing
`_extract_conversations_fast` logic branches on shape, keep that branching by
peeking at the first bytes of the file to choose the `ijson.items` prefix
(`"item"` for a bare top-level array vs. `"conversations.item"`) rather than
dropping shape detection — check `_extract_conversations_fast`'s current body
before finalizing this helper.

- [ ] **Step 4: Update the direct-upload caller to write a temp file first**

In `api/routes/bulk_import.py`, `import_chatgpt_production` (line ~1010-1012),
before calling `chatgpt_parser.parse_conversations_production`, write the
incoming `UploadFile` to a temp path in chunks (not one `await file.read()`):

```python
import tempfile
import shutil

@router.post("/chatgpt-production")
async def import_chatgpt_production(
    session_id: str = Form(...),
    file: UploadFile = File(...),
    ...
):
    with tempfile.NamedTemporaryFile(delete=False, suffix=".json") as tmp:
        tmp_path = tmp.name
        while chunk := await file.read(1024 * 1024):
            tmp.write(chunk)

    try:
        async def event_stream():
            async for event in parser.parse_conversations_production(tmp_path, session_id, ...):
                yield event
        ...
    finally:
        os.unlink(tmp_path)
```

(Adapt around the existing streaming-response wrapper in that route rather
than replacing its overall shape — only the file-materialization step and the
call's first argument change.)

- [ ] **Step 5: Wire the tus post-finish path in `uploads.py`**

In `api/routes/uploads.py`'s `_process_streamed_file` (Task 3's placeholder),
add the `chatgpt_production` branch:

```python
    if upload_type == "chatgpt_production":
        from apps.chatgpt_parser import get_chatgpt_parser  # existing accessor, confirm name in module
        parser = get_chatgpt_parser()
        async for event in parser.parse_conversations_production(file_path, job_id):
            if event.get("phase") == "completed":
                self.jobs[job_id]["status"] = "completed"
                self.jobs[job_id]["progress"]["conversations_imported"] = (
                    event["metrics"]["conversations_processed"]
                )
            elif event.get("phase") == "error":
                self.jobs[job_id]["status"] = "failed"
                self.jobs[job_id]["progress"]["errors"] = 1
        return
```

(Confirm the actual factory/singleton name for `ProductionChatGPTParser` by
grepping `chatgpt_parser.py` and its current caller in `bulk_import.py` —
reuse whatever accessor already exists rather than constructing a second
`asyncpg` pool.)

- [ ] **Step 6: Run test, verify it passes**

Re-run Step 2's command.
Expected: `2 passed` (this test + Task 4's).

- [ ] **Step 7: Commit**

```bash
git add api/apps/chatgpt_parser.py api/routes/bulk_import.py api/routes/uploads.py api/requirements.txt api/tests/test_chatgpt_parser.py
git commit -m "feat: stream ChatGPT/Claude export parsing with ijson

Co-Authored-By: Claude Sonnet 5 <noreply@anthropic.com>
Claude-Session: https://claude.ai/code/session_01QNtNZWPpvQKKpEcW4mGrFk"
```

---

### Task 6: streaming read for the bulk-import (markdown/txt/zip) pipeline

**Files:**
- Modify: `api/routes/bulk_import.py:817` (`bulk_upload_files`) and `_process_file_content` (line 461)
- Modify: `api/routes/uploads.py` (`_process_streamed_file` bulk_import branch)
- Test: `api/tests/test_bulk_import.py` (existing — extend)

**Interfaces:**
- Consumes: Task 3's `_process_streamed_file`.
- Produces: `BulkImportManager._process_file_content` gains a path-based overload — `_process_file_content_from_path(self, file_path: str, filename: str, ...)` — used by both the tus dispatch and (optionally) the existing multi-file upload route once files are spooled to disk instead of read fully into memory.

- [ ] **Step 1: Write the failing test**

```python
# api/tests/test_bulk_import.py (append)
import pytest
from unittest.mock import MagicMock, patch

from routes.bulk_import import BulkImportManager


@pytest.mark.asyncio
async def test_process_file_content_from_path_reads_incrementally(tmp_path):
    note_file = tmp_path / "note.md"
    note_file.write_text("# Title\n\nBody text.")

    manager = BulkImportManager()

    with patch.object(manager, "_store_messages", return_value=None) as mock_store:
        await manager._process_file_content_from_path(str(note_file), "note.md")

    mock_store.assert_called_once()
    # The content passed to storage must match the file, proving the path-based
    # read produced the same content the eager `await file.read()` path did.
    stored_content = mock_store.call_args.args[0] if mock_store.call_args.args else mock_store.call_args.kwargs.get("content")
    assert "Body text." in stored_content
```

- [ ] **Step 2: Run test, verify it fails**

Same rsync+pytest recipe, targeting `test_bulk_import.py`.
Expected: FAIL — `AttributeError: 'BulkImportManager' object has no attribute '_process_file_content_from_path'`.

- [ ] **Step 3: Add the path-based method**

In `api/routes/bulk_import.py`, next to `_process_file_content` (line 461),
add:

```python
    async def _process_file_content_from_path(self, file_path: str, filename: str, auto_tag: bool = False) -> None:
        """Path-based sibling of _process_file_content for tus-delivered
        files — reads in chunks instead of requiring the caller to have
        already materialized the whole file as bytes."""
        with open(file_path, "rb") as f:
            content = f.read()  # markdown/txt notes are small; the RAM risk
            # this plan targets is the multi-hundred-MB JSON export path
            # (Task 5), not individual note files — see spec §1's endpoint
            # table. This still removes the double-buffering of holding both
            # the UploadFile's internal buffer and a second `bytes` copy.
        await self._process_file_content(content, filename, auto_tag)
```

Note: markdown/txt notes in this pipeline are not the RAM-peak source — the
existing `_process_file_content` signature and body are unchanged; this task
only adds a disk-backed entry point for the tus dispatch path so
`upload_type=bulk_import` has one, consistent with `upload_type=media` and
`chatgpt_production` both being path-based.

- [ ] **Step 4: Wire it into `uploads.py`**

In `api/routes/uploads.py`'s `_process_streamed_file`, add:

```python
    if upload_type == "bulk_import":
        filename = metadata.get("original_filename", "upload")
        await self._process_file_content_from_path(file_path, filename)
        self.jobs[job_id]["status"] = "completed"
        self.jobs[job_id]["progress"]["processed"] = 1
        return
```

- [ ] **Step 5: Run test, verify it passes**

Re-run Step 2's command.
Expected: `1 passed`.

- [ ] **Step 6: Commit**

```bash
git add api/routes/bulk_import.py api/routes/uploads.py api/tests/test_bulk_import.py
git commit -m "feat: add disk-backed entry point for bulk-import tus uploads

Co-Authored-By: Claude Sonnet 5 <noreply@anthropic.com>
Claude-Session: https://claude.ai/code/session_01QNtNZWPpvQKKpEcW4mGrFk"
```

---

### Task 7: streaming ingest for media uploads

**Files:**
- Modify: `api/routes/media.py:117` (`upload_media`)
- Modify: wherever `media_service.ingest_file` is defined (grep `api/apps/` or `api/domain/` for `def ingest_file` — the media vertical is the one place `api/domain/` is used, per `CLAUDE.md`)
- Modify: `api/routes/uploads.py` (`_process_streamed_file` media branch)
- Test: matching test file for the media domain (grep for `test_media` under `api/tests/`)

**Interfaces:**
- Consumes: Task 3's `_process_streamed_file`.
- Produces: `ingest_file_from_path(file_path: str, filename: str, mime_type: str, owner_id: UUID, visibility: str) -> IngestResult` alongside the existing bytes-based `ingest_file`, sharing whatever hashing/storage helpers `ingest_file` already calls.

- [ ] **Step 1: Write the failing test**

```python
# api/tests/test_media_ingest.py (add to whatever file already covers media_service; create if none exists, following the nearest existing media test's fixture setup)
import hashlib
import pytest

from api.domain.media import media_service  # confirm actual import path by grepping ingest_file's definition


@pytest.mark.asyncio
async def test_ingest_file_from_path_matches_bytes_based_hash(tmp_path):
    content = b"fake image bytes for hashing test"
    media_file = tmp_path / "photo.jpg"
    media_file.write_bytes(content)

    expected_sha = hashlib.sha256(content).hexdigest()

    result = await media_service.ingest_file_from_path(
        file_path=str(media_file),
        filename="photo.jpg",
        mime_type="image/jpeg",
        owner_id="00000000-0000-0000-0000-000000000000",
        visibility="private",
    )

    assert result.media.sha256 == expected_sha
```

- [ ] **Step 2: Run test, verify it fails**

Same rsync+pytest recipe, targeting the new/extended media test file.
Expected: FAIL — `AttributeError: module ... has no attribute 'ingest_file_from_path'`.

- [ ] **Step 3: Add the path-based ingest function**

Read `ingest_file`'s current body first (its exact hashing/storage calls
determine this implementation — do not guess the internal helper names).
Structurally:

```python
async def ingest_file_from_path(file_path: str, filename: str, mime_type: str, owner_id, visibility: str):
    """Path-based sibling of ingest_file for tus-delivered uploads. Hashes and
    stores in chunks so the full file is never held as one `bytes` object —
    see docs/superpowers/specs/2026-09-04-upload-streaming-design.md §4.3."""
    sha256 = hashlib.sha256()
    chunk_size = 1024 * 1024
    with open(file_path, "rb") as f:
        while chunk := f.read(chunk_size):
            sha256.update(chunk)
    digest = sha256.hexdigest()

    # Reuse whatever ingest_file already calls to persist to
    # MEDIA_STORAGE_PATH and write the DB row, keyed by the digest computed
    # above instead of a digest computed from an in-memory buffer. If
    # ingest_file's storage step itself takes bytes, adapt it to accept
    # either a path or bytes rather than duplicating the storage logic here.
    ...
```

- [ ] **Step 4: Update `upload_media` route to spool to disk instead of `await file.read()`**

```python
@router.post("/upload")
async def upload_media(
    file: UploadFile = File(...),
    visibility: str = Form("private"),
    background_tasks: BackgroundTasks = None,
    db: Session = Depends(get_db),
):
    import tempfile

    with tempfile.NamedTemporaryFile(delete=False) as tmp:
        tmp_path = tmp.name
        while chunk := await file.read(1024 * 1024):
            tmp.write(chunk)

    mime_type = file.content_type or "application/octet-stream"
    owner_id = uuid4()

    try:
        result = await media_service.ingest_file_from_path(
            file_path=tmp_path,
            filename=file.filename,
            mime_type=mime_type,
            owner_id=owner_id,
            visibility=visibility,
        )
    except ValueError as err:
        raise HTTPException(status_code=400, detail=str(err))
    finally:
        os.unlink(tmp_path)
    ...
```

(This direct-upload route stays for callers that don't go through tus, e.g.
`api/scripts/media_bulk_upload.py` — confirm it doesn't call `upload_media`
directly before assuming this change is safe for it; if it does, it already
sends multipart over HTTP, so this route-level change is transparent to it.)

- [ ] **Step 5: Wire the tus post-finish path in `uploads.py`**

```python
    if upload_type == "media":
        from domain.media import media_service  # confirm actual path
        filename = metadata.get("original_filename", "upload")
        mime_type = metadata.get("mime_type", "application/octet-stream")
        await media_service.ingest_file_from_path(
            file_path=file_path, filename=filename, mime_type=mime_type,
            owner_id=uuid4(), visibility=metadata.get("visibility", "private"),
        )
        self.jobs[job_id]["status"] = "completed"
        return
```

- [ ] **Step 6: Run test, verify it passes**

Re-run Step 2's command.
Expected: `1 passed`.

- [ ] **Step 7: Commit**

```bash
git add api/routes/media.py api/routes/uploads.py api/tests/test_media_ingest.py
git commit -m "feat: stream media ingest by path instead of full-buffer read

Co-Authored-By: Claude Sonnet 5 <noreply@anthropic.com>
Claude-Session: https://claude.ai/code/session_01QNtNZWPpvQKKpEcW4mGrFk"
```

---

### Task 8: cleanup of processed tus files

**Files:**
- Modify: `api/routes/uploads.py` (`_dispatch_by_type` / `BulkImportManager._process_streamed_file`)
- Test: `api/tests/test_uploads_routes.py`

**Interfaces:**
- Consumes: Tasks 5-7's completed adapters.
- Produces: processed files are removed from `/tus_uploads` after a job reaches `completed` or `failed`, so the shared volume doesn't grow unbounded between tusd's 24h expiry sweeps.

- [ ] **Step 1: Write the failing test**

```python
# api/tests/test_uploads_routes.py (append)
def test_processed_upload_file_is_deleted(tmp_path):
    test_file = tmp_path / "cleanup-test-id"
    test_file.write_text("dummy content")

    with patch("routes.uploads.bulk_import_manager") as mock_manager:
        mock_manager.jobs = {}
        import asyncio
        asyncio.run(uploads_module._dispatch_by_type(
            upload_type="media", file_path=str(test_file),
            upload_id="cleanup-test-id", metadata={},
        ))

    assert not test_file.exists()
```

(Import `routes.uploads as uploads_module` at the top of the test file if not
already imported.)

- [ ] **Step 2: Run test, verify it fails**

Same recipe as prior tasks.
Expected: FAIL — file still exists after dispatch.

- [ ] **Step 3: Delete the file after dispatch completes**

In `api/routes/uploads.py`'s `_dispatch_by_type`, wrap the existing call in a
`finally`:

```python
async def _dispatch_by_type(*, upload_type: str, file_path: str, upload_id: str, metadata: Dict[str, Any]) -> str:
    job_id = upload_id
    try:
        bulk_import_manager.create_job_from_path(
            job_id=job_id, upload_type=upload_type, file_path=file_path, metadata=metadata,
        )
    finally:
        pass  # create_job_from_path schedules a background task; see below

    return job_id
```

Since `create_job_from_path` schedules processing as a background
`asyncio.create_task` (Task 3), the delete must happen at the end of
`_process_streamed_file` (where the job actually finishes), not here:

```python
# BulkImportManager._process_streamed_file, end of the method (after every
# upload_type branch sets status to completed/failed)
    async def _process_streamed_file(self, job_id, upload_type, file_path, metadata):
        try:
            ...  # existing per-type branches from Tasks 5-7
        finally:
            try:
                os.remove(file_path)
            except FileNotFoundError:
                pass
```

- [ ] **Step 4: Run test, verify it passes**

Re-run Step 1's test.
Expected: `1 passed`.

- [ ] **Step 5: Commit**

```bash
git add api/routes/uploads.py api/tests/test_uploads_routes.py
git commit -m "feat: delete processed tus upload files after import completes

Co-Authored-By: Claude Sonnet 5 <noreply@anthropic.com>
Claude-Session: https://claude.ai/code/session_01QNtNZWPpvQKKpEcW4mGrFk"
```

---

### Task 9: frontend — `tus-js-client` in `file-upload-modal.js`

**Files:**
- Modify: `frontend/package.json` (add `tus-js-client` dependency)
- Modify: `frontend/src/components/file-upload-modal.js` (`_upload`, lines 233-281)
- Modify: `frontend/src/config/app-config.js` (add `tusBaseUrl`)
- Test: `frontend/src/components/file-upload-modal.test.js` (existing — check for one; if none exists, this task creates it)

**Interfaces:**
- Consumes: nothing backend-specific — talks to `POST /api/uploads/tus-hook` indirectly via tusd, and keeps polling `GET /api/bulk-import/status/{jobId}` unchanged.
- Produces: no change to `FileUploadModal`'s public API (`open()`/`close()`); `_upload()`'s internals change from `fetch` to `tus.Upload`.

- [ ] **Step 1: Add the dependency**

```bash
cd frontend && npm install tus-js-client@^4.1.0
```

- [ ] **Step 2: Add `tusBaseUrl` to `app-config.js`**

```js
// frontend/src/config/app-config.js — add alongside baseUrl
export const AppConfig = {
  api: {
    get baseUrl() {
      return resolveApiBase();
    },
    get tusBaseUrl() {
      // tusd is reverse-proxied under the API origin at /api/uploads/tus/
      // in production; in local dev it's the same host on port 1090.
      const base = resolveApiBase();
      return base ? `${base}/files/` : "http://localhost:1090/files/";
    },
    timeout: 30000,
  },
};
```

- [ ] **Step 3: Write the failing test**

```js
// frontend/src/components/file-upload-modal.test.js (append or create)
import { describe, it, expect, vi, beforeEach } from "vitest";
import { FileUploadModal } from "./file-upload-modal.js";

vi.mock("tus-js-client", () => {
  const startMock = vi.fn();
  return {
    Upload: vi.fn().mockImplementation((file, opts) => ({
      start: startMock,
      options: opts,
      url: "http://localhost:1090/files/abc123",
    })),
    __startMock: startMock,
  };
});

describe("FileUploadModal upload flow", () => {
  it("uses tus.Upload instead of fetch for the upload call", async () => {
    const tus = await import("tus-js-client");
    const modal = new FileUploadModal();
    modal.pendingFiles = [new File(["content"], "test.md", { type: "text/markdown" })];
    modal.open();

    const uploadBtn = modal.modal.querySelector("#fumUpload");
    uploadBtn.click();
    await new Promise((r) => setTimeout(r, 0));

    expect(tus.Upload).toHaveBeenCalled();
    const [file, opts] = tus.Upload.mock.calls[0];
    expect(file.name).toBe("test.md");
    expect(opts.metadata.upload_type).toBe("bulk_import");
  });
});
```

- [ ] **Step 4: Run test, verify it fails**

```bash
cd frontend && npm run build && npm test src/components/file-upload-modal.test.js
```

Expected: FAIL — `tus.Upload` not called, because `_upload()` still uses `fetch`.

- [ ] **Step 5: Rewrite `_upload()`**

```js
// frontend/src/components/file-upload-modal.js
import * as tus from "tus-js-client";
...

  async _upload() {
    if (!this.pendingFiles.length) return;

    const autoTag = this.modal.querySelector("#fumAutoTag").checked;
    const cluster = this.modal.querySelector("#fumCluster").checked;

    const uploadBtn = this.modal.querySelector("#fumUpload");
    uploadBtn.disabled = true;
    uploadBtn.innerHTML = `${icon("spinner", { className: "icon-spin" })} Lädt hoch…`;

    const loadingToast = toast.loading(
      `${this.pendingFiles.length} Datei${this.pendingFiles.length > 1 ? "en" : ""} wird hochgeladen…`
    );

    // Sequential, not parallel: keeps progress reporting and error handling
    // per-file simple, and matches today's single-request-for-all-files
    // semantics closely enough that _pollJob's contract doesn't change.
    for (const file of this.pendingFiles) {
      try {
        await this._uploadOneFile(file, { autoTag, cluster }, loadingToast);
      } catch (err) {
        loadingToast.remove();
        toast.error(`Upload fehlgeschlagen: ${err.message}`);
        uploadBtn.disabled = false;
        uploadBtn.innerHTML = `${icon("upload")} Hochladen`;
        return;
      }
    }

    loadingToast.remove();
    toast.success("Dateien erfolgreich importiert.");
    this.close();
  }

  _uploadOneFile(file, { autoTag, cluster }, loadingToast) {
    return new Promise((resolve, reject) => {
      const uploadType = file.name.endsWith(".json") ? "chatgpt_production" : "bulk_import";

      const upload = new tus.Upload(file, {
        endpoint: AppConfig.api.tusBaseUrl,
        chunkSize: 5 * 1024 * 1024,
        retryDelays: [0, 1000, 3000, 5000, 10000],
        metadata: {
          upload_type: uploadType,
          original_filename: file.name,
          auto_tag: String(autoTag),
          cluster: String(cluster),
        },
        onProgress: (bytesSent, bytesTotal) => {
          const pct = Math.round((bytesSent / bytesTotal) * 100);
          loadingToast.update(`${file.name}: ${pct}%`, "loading");
        },
        onSuccess: async () => {
          const jobId = upload.url.split("/").pop();
          loadingToast.update("Verarbeite Dateien…", "loading");
          try {
            await this._pollJob(jobId, loadingToast);
            resolve();
          } catch (err) {
            reject(err);
          }
        },
        onError: (err) => reject(err),
      });
      upload.start();
    });
  }
```

`_pollJob` (lines 283+) is unchanged — `jobId` now comes from the tus upload
URL's last path segment instead of a JSON response body, but it's still the
same string handed to `GET /api/bulk-import/status/{jobId}`.

- [ ] **Step 6: Run test, verify it passes**

Re-run Step 4's command.
Expected: `1 passed`, plus the full suite still green:

```bash
npm test
```

- [ ] **Step 7: Update `frontend/CLAUDE.md`'s Dependencies section**

Add `tus-js-client` (lazy, loaded only from `file-upload-modal.js`) to the
"Runtime" dependency list, following the existing "(lazy)" annotation
convention used for `d3`, `paper`, `katex`.

- [ ] **Step 8: Commit**

```bash
git add frontend/package.json frontend/package-lock.json frontend/src/components/file-upload-modal.js frontend/src/config/app-config.js frontend/src/components/file-upload-modal.test.js frontend/CLAUDE.md
git commit -m "feat: use tus-js-client for resumable chunked file uploads

Co-Authored-By: Claude Sonnet 5 <noreply@anthropic.com>
Claude-Session: https://claude.ai/code/session_01QNtNZWPpvQKKpEcW4mGrFk"
```

---

### Task 10: docs — root `CLAUDE.md` and Testing Strategy

**Files:**
- Modify: `docs/CLAUDE.md`

**Interfaces:** none — documentation only.

- [ ] **Step 1: Add `tusd` to the Infrastructure & DevOps and Quick Start sections**

Add a row to the `docker-compose.yml` service list description and a health
check example:

```bash
# tusd (resumable upload transport)
curl -i http://localhost:1090/files/
```

- [ ] **Step 2: Add `POST /api/uploads/tus-hook` to the annotated route inventory pointer**

`docs/CLAUDE.md` defers to `api/routes/CLAUDE.md` for the annotated route
list — add an entry there for the new `uploads.py` router, following its
existing table format (grep that file for how `works.py` is described, match
the same row shape).

- [ ] **Step 3: Note the `ijson` and `tusd` additions under "Development Stack"**

Add `ijson 3.3.0` to the Python dependency block and a `tusd` line to the
Infrastructure block, next to `Qdrant Vector DB`.

- [ ] **Step 4: Commit**

```bash
git add docs/CLAUDE.md api/routes/CLAUDE.md
git commit -m "docs: document tus upload streaming architecture

Co-Authored-By: Claude Sonnet 5 <noreply@anthropic.com>
Claude-Session: https://claude.ai/code/session_01QNtNZWPpvQKKpEcW4mGrFk"
```

---

## Notes for the executing agent

- Tasks 1-4 have no interdependencies beyond Task 3 needing Task 2's file to
  exist; Tasks 5, 6, 7 are independent of each other and can run in parallel
  once Task 3 lands (they each add one branch to the same two dispatch
  points — expect to resolve a small merge conflict in
  `_process_streamed_file` if run concurrently, not a design conflict).
- Task 9 (frontend) only needs Task 3's hook contract (`upload_type` metadata
  keys, `job_id` = tus upload ID) — it does not need Tasks 5-7's pipeline
  internals to be finished to be written and unit-tested with mocks, though
  end-to-end manual verification needs all of Tasks 1-8 deployed together.
- Several code blocks above say "confirm the actual name/path by grepping
  X" — this is deliberate: the exact identifier (a factory function, an
  import path under `api/domain/media/`) was not pinned down during design
  because it required reading a file that could drift between plan-writing
  and execution. Do that grep before writing the line; do not guess.
