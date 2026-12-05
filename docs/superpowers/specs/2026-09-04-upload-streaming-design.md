# Upload Streaming Design

**Date:** 2026-09-04
**Status:** Approved
**Driver:** the Raspberry Pi (`scopallab`) production host runs out of RAM and/or
blocks its single event loop on large file uploads (bulk-import ChatGPT/Claude
exports, media files). Both causes apply equally: full-file buffering drives the
RAM peak, and synchronous `json.loads()` on the buffered bytes blocks the event
loop, making the whole API unresponsive while a large import parses.

## 1. Problem

Three upload endpoints buffer the entire request body in memory before doing
anything with it:

| Endpoint | File | Buffering |
|---|---|---|
| `POST /api/bulk-import/upload` | `api/routes/bulk_import.py:817` | eager `await file.read()` per file (comment: "UploadFile streams are closed after the response is sent, so we must eager-read") |
| `POST /api/bulk-import/chatgpt-production` | `api/routes/bulk_import.py:1012` → `api/apps/chatgpt_parser.py` | `await json_file.read()` + `json.loads()` fully in memory despite a "memory-efficient streaming" docstring claim |
| `POST /api/media/upload` | `api/routes/media.py:117` | `file_data = await file.read()` |

Size limits (100MB bulk-import, 512MB media) are checked only after the full
buffer already exists, so they cannot prevent the RAM peak they're meant to
guard against. There is no reverse proxy in front of Uvicorn
(`docker-compose.yml` binds `127.0.0.1:8000:8000` directly) and no request
body size limit at that layer either. The frontend (`file-upload-modal.js`)
sends the whole file as one `fetch(FormData)` call — no chunking, no resume,
no progress.

## 2. Decisions from brainstorming

- **Scope:** all three endpoints, in one iteration.
- **Root cause to fix:** both RAM buffering and event-loop blocking during
  parsing.
- **Frontend behavior:** real resumable chunked upload (not just a streaming
  backend) — a flaky Tailscale link to the Pi must not force a multi-hundred-MB
  re-upload from byte zero.
- **Protocol:** the [tus](https://tus.io) resumable upload standard, via
  `tus-js-client` in the frontend.
- **Server-side tus implementation:** `tusd` (the Go reference server) as its
  own container, not a Python library bolted onto FastAPI. `tusd` owns the
  chunked transport; FastAPI is only told about finished uploads via HTTP
  hooks.
- **Mid-stream parse failure semantics:** partial commit. A conversation
  already parsed and stored before a later conversation in the same file fails
  stays stored — matches `bulk_import.py`'s existing per-conversation commit
  behavior (see section 6) rather than introducing a stricter guarantee than
  what's already shipped.

## 3. Architecture overview

A new `tusd` container handles the resumable chunked transport and writes
finished uploads to a shared Docker volume. It never touches the database or
any parsing/import logic. `tusd` calls two HTTP hooks on the existing `api`
container:

- `pre-create`: validate `upload_type` and declared size before accepting a
  single byte.
- `post-finish`: hand the finished file off to the right import pipeline.

The `api` container gets one new route module, `api/routes/uploads.py`,
exposing `POST /api/uploads/tus-hook`. It dispatches by `upload_type` metadata
to one of three thin adapter functions, each of which reads the file
**from disk, streaming**, and feeds the existing pipelines — never loading
the whole file into one Python object.

The frontend replaces its single `fetch(FormData)` call in
`file-upload-modal.js` with `tus-js-client`, which handles chunking, resume
after a dropped connection, and upload progress natively.

```
Browser (tus-js-client)
   │  PATCH chunks
   ▼
tusd container  ──pre-create hook──▶  POST /api/uploads/tus-hook (api)
   │  writes finished file to
   ▼
shared volume (./volumes/tus-uploads)
   │
   └──post-finish hook──▶ POST /api/uploads/tus-hook (api)
                                │
                                ▼
                     upload_type dispatch (uploads.py)
                       ├─ bulk-import  → streaming adapter → existing bulk_import pipeline
                       ├─ chatgpt      → streaming adapter → chatgpt_parser (ijson)
                       └─ media        → streaming adapter → media_service.ingest_file
```

## 4. Components

### 4.1 `tusd` container (`docker-compose.yml`)

New service, modeled on the existing `api` service's binding pattern
(`127.0.0.1:<port>:<port>`, on `agentic-network`):

- Image: `tusproject/tusd:latest` pinned to a specific tag at implementation
  time (not literal `latest` in the committed compose file — resolve and pin
  the current stable tag, consistent with the qdrant-pin lesson already in
  this repo's `CLAUDE.md`).
- Command: `-hooks-http http://api:8000/api/uploads/tus-hook -hooks-enabled-events pre-create,post-finish -behind-proxy=false -upload-dir /data -expire-in-seconds 86400`
- Port: `127.0.0.1:1090:1080` (tusd's default internal port is 1080).
- Volume: `./volumes/tus-uploads:/data`, and the **same** volume mounted
  read-only into `api` at `/tus_uploads` (already-established pattern: `api`
  mounts `./volumes/media:/media_storage`).
- `depends_on: api` (hooks must have somewhere to land).

### 4.2 `api/routes/uploads.py` (new)

- `POST /api/uploads/tus-hook`: single endpoint, tusd sends the hook name in
  the `Hook-Name` header (`pre-create` or `post-finish`) and a JSON body
  (`Upload.MetaData`, `Upload.Size`, `Upload.Storage.Path`, etc. per the
  [tusd hooks payload](https://tus.github.io/tusd/advanced-topics/hooks/)).
  - `pre-create`: validate `upload_type` is one of
    `{"bulk_import", "chatgpt_production", "media"}`; validate `Upload.Size`
    against the existing per-type ceiling (100MB bulk-import/chatgpt, 512MB
    media); reject with a JSON body `{"RejectUpload": true, "HTTPResponse": {"StatusCode": 400, "Body": "..."}}` on failure (this is tusd's documented
    rejection contract for hook responses).
  - `post-finish`: look up `upload_type` from metadata, resolve the file path
    from `Upload.Storage.Path` remapped from `/data/...` (tusd's view) to
    `/tus_uploads/...` (api's view), create the job record as today, kick off
    the background task with the **file path**, and return `200` immediately
    — the hook does not wait for import to finish.
- `POST /api/uploads/tus-hook/replay/{upload_id}`: manual recovery for the
  case where `post-finish` never reached the API at all (container restart
  mid-hook-call — tusd's own retry only covers hook calls it knows failed).
  Re-reads metadata from the still-present file on the shared volume and
  re-runs the `post-finish` path.

### 4.3 Streaming adapters

One thin function per `upload_type`, replacing the "read full bytes, then
call the existing pipeline" pattern with "pass a file path or stream to a
pipeline entry point that reads incrementally":

- `bulk_import`: existing `BulkImportManager._process_file_content()` already
  operates on parsed Python data; only the read step
  (`bulk_import.py:817`) changes from `await file.read()` to opening the path
  on disk and passing a file handle.
- `chatgpt_production`: `chatgpt_parser.py`'s `parse_conversations_production()`
  input changes from a fully-materialized `List[dict]` to an `ijson`-driven
  generator over the file on disk (`ijson.items(f, "conversations.item")`),
  so no single Python object ever holds the whole conversation list. The
  parsing/generator step runs via `asyncio.to_thread` so `ijson`'s synchronous
  iteration doesn't block the event loop.
- `media`: `media_service.ingest_file()`'s `file_data: bytes` parameter gains
  a path-based streaming variant that hashes and stores the file in chunks
  instead of requiring the full byte string up front.

### 4.4 Frontend (`file-upload-modal.js`)

Replace the `fetch(..., {method: "POST", body: formData})` call with:

```js
import * as tus from "tus-js-client";

const upload = new tus.Upload(file, {
  endpoint: `${resolveApiBase()}/uploads/tus/files/`, // proxied to tusd
  chunkSize: 5 * 1024 * 1024,
  retryDelays: [0, 1000, 3000, 5000, 10000],
  metadata: { upload_type: uploadType, original_filename: file.name, ...extra },
  onProgress: (bytesSent, bytesTotal) => updateProgressBar(bytesSent / bytesTotal),
  onSuccess: () => pollJobStatus(upload.url.split("/").pop()),
  onError: (err) => showUploadError(err),
});
upload.start();
```

`TUS_BASE`/routing resolution follows the existing `resolveApiBase()` pattern
in `app-config.js`; a reverse-proxy path (`/api/uploads/tus/...` → tusd) keeps
the browser talking to one origin rather than a second port, matching the
Tailscale-only-exposes-8000-today setup.

## 5. Data flow

1. **Init:** `tus-js-client` `POST`s to tusd with `Upload-Metadata`. tusd
   fires `pre-create` against the API. Invalid `upload_type` or oversized
   `Upload.Size` → tusd returns the hook's rejection to the browser before any
   bytes are accepted.
2. **Transfer:** `tus-js-client` `PATCH`es chunks directly to tusd. No byte
   passes through FastAPI. A dropped connection is retried per
   `retryDelays`; a page reload before completion resumes from the last
   acknowledged offset via `tus-js-client`'s `localStorage` fingerprint, as
   long as the same File object can be re-selected.
3. **Finish:** tusd fires `post-finish`. The hook handler creates the job
   record (reusing the tus upload ID as `job_id` — no separate mapping table),
   schedules the background import task with the file path, and returns `200`
   immediately.
4. **Processing:** the background task streams the file from disk through the
   adapter for its `upload_type` (section 4.3). Conversations are stored one
   at a time (bulk_import: already true today, see section 6; chatgpt: fixed
   to match, see section 6).
5. **Status:** the frontend keeps polling the existing
   `GET /api/bulk-import/status/{job_id}` — unchanged, since `job_id` now
   equals the tus upload ID.
6. **Cleanup:** on successful processing, the background task deletes the file
   from the shared volume. Orphaned/incomplete uploads are removed by tusd's
   own `-expire-in-seconds 86400` plus its documented periodic cleanup hook.

## 6. Error handling and partial-commit semantics

A code audit of the current pipelines (`api/routes/bulk_import.py`,
`api/apps/chatgpt_parser.py`) found:

- **`bulk_import.py`'s `_store_llm_conversations()`** (line 568-590) already
  commits **per conversation** via SQLAlchemy (`db.add()` + `db.commit()`
  per conversation, then per message). A failure partway through a file
  already leaves earlier conversations persisted, and a bad conversation is
  caught, rolled back individually, and skipped (`bulk_import.py:607-612`) —
  the rest of the file continues. **No change needed here.**
- **`chatgpt_parser.py`'s SMALL strategy** (<100 conversations,
  `_process_small_batch()`) wraps the **entire file** in one
  `async with conn.transaction():` block (`chatgpt_parser.py:283-286`).
  Per-conversation exceptions are already caught inside that block and don't
  abort it (line 319), but an *uncaught* error (e.g. a dropped DB connection
  mid-file) rolls back every conversation already inserted for that file.
  **Fix:** remove the outer `conn.transaction()` wrapper so each conversation
  insert in the SMALL path commits independently, matching the MEDIUM
  (batch-of-25 transactions, `chatgpt_parser.py:344-345`) and LARGE
  (per-statement autocommit, `chatgpt_parser.py:376-460`) strategies. This is
  the one behavior change partial-commit requires; everything else in the
  existing pipelines already behaves this way.
- **`pre-create` rejection:** invalid `upload_type` or oversized declared
  length is rejected before transfer — no bytes written, no cleanup needed.
- **`post-finish` hook delivery failure:** tusd retries the hook call per its
  own retry config; if the API process is down for the entire retry window,
  the file remains on the shared volume (no data loss) and
  `POST /api/uploads/tus-hook/replay/{upload_id}` (section 4.2) re-triggers
  processing manually.
- **Parse/import failure mid-file:** job status becomes `failed` with an error
  message, as today, but conversations already committed before the failure
  point remain in the database (see partial-commit fix above) rather than
  requiring a full re-upload and re-parse of an already-mostly-successful
  500MB file.
- **RAM ceiling:** `ijson`'s incremental parsing holds at most one
  `conversations.item` in memory at a time, replacing the whole-tree
  `json.loads()`. As a second safety net, the background task commits in
  batches (matching the existing MEDIUM strategy's batch-of-25 pattern)
  rather than accumulating an unbounded in-memory result list across an
  entire large file.

## 7. Non-negotiable invariants

- No byte of an uploaded file is ever fully buffered in the FastAPI process
  before this change is complete for all three endpoints.
- `json.loads()` (or any equivalent whole-tree parse) is never called on an
  upload's full content in the request/background-task path.
- `GET /api/bulk-import/status/{job_id}` keeps working unmodified for the
  frontend polling loop.
- A dropped connection during transfer never requires restarting an upload
  from byte zero, as long as the original File object is still available to
  the browser.
- Existing pipelines' idempotency/dedup-by-source-id behavior
  (`chatgpt_parser.py:644-650`, `bulk_import.py:537-552`) is preserved.
- `tusd` never talks to Postgres, Qdrant, or any application table directly —
  it only writes files and calls the two HTTP hooks.
