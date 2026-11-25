# CLAUDE.md - API Routes Directory

## routes/ — the HTTP layer

One controller module per feature. Routers are registered through a
**declarative fail-fast registry** in `main.py` (`_ROUTE_REGISTRY` +
`_register_routers`): a required router that fails to import crashes startup
loudly instead of silently 404-ing. Only `routes.analytics.duplicates` is
`optional=True` (known-absent in this codebase).

Registered routers (21 required): `analytics/conversation_intelligence`,
`analytics/conversation_batch_management`, `analytics/message_intelligence`,
`wellness`, `knowledge_graph`, **`lookup`**, `kb_suggestions`, `memory`,
`deep_analysis`, `analytics/tags`, `analytics/stats`, `analytics/analytics`,
`bulk_import`, `conversations`, **`canvas`**, **`interpretations`**, `messages`,
`media`, `analytics/clusters`, **`works`**, **`uploads`**,
(`analytics/duplicates` — optional/absent).

**This file documents a subset.** There are ~108 endpoints; the sections below
cover the ones with non-obvious behaviour. `http://localhost:8000/docs` is the
complete and always-current list — prefer it when you need certainty.

Controllers are currently fat (e.g. `bulk_import.py` ~1343 LOC, `messages.py`
~1295, `analytics/analytics.py` ~792, `media.py` ~678). Breaking these up is a
later refactor phase — not done yet. Controllers call `apps/` services and
`infrastructure/` gateways; they do not contain a domain/use-case layer.

## Route Structure

```
routes/
├── messages.py              # Message CRUD, chat, insights, timeline feeds
├── conversations.py         # Conversation retrieval & management
├── canvas.py                # Canvas boards (a board IS a conversation)
├── works.py                 # Work compositions: versioned Note-reference outlines
├── interpretations.py       # Statements that cite note versions, and their review
├── lookup.py                # External term lookup + lookup_cache
├── bulk_import.py           # File upload & batch processing
├── media.py                 # Media upload, retrieval, presigned URLs
├── uploads.py               # tus protocol hooks for resumable uploads
├── wellness.py              # Wellness analytics
├── memory.py                # Session memory management
├── knowledge_graph.py       # KG visualization data
├── kb_suggestions.py        # KB content suggestions
├── deep_analysis.py         # Deep edge analysis
├── analytics/               # Analytics endpoints (modularized)
│   ├── analytics.py                     # Search & clustering
│   ├── clusters.py                      # Cluster information
│   ├── stats.py                         # Statistics endpoint
│   ├── tags.py                          # Tag management
│   ├── conversation_batch_management.py # Batch conversation ops
│   ├── conversation_intelligence.py     # Conversation insights
│   ├── message_intelligence.py          # Message insights
│   └── __init__.py                      # package marker (comment only)
└── __init__.py              # docstring only; it deliberately re-exports nothing
```

## Messages Routes

**File**: `messages.py`
**Purpose**: Handle message creation, conversational AI, and insight extraction

### Core Endpoints

#### `POST /api/messages`

**Purpose**: Create a stable note/message identity and its initial immutable revision

```python
@router.post("", response_model=dict)
async def create_message(message: MessageCreate, background_tasks: BackgroundTasks):
    # Creates message, triggers classification, updates analytics
```

The body may carry an optional `title`: it names the conversation when this
message creates it (default "New Conversation") and is ignored for an existing
session. Used by the Hermes weekly digest (`Korrelationen KW<nn> <Jahr>`).

#### `PUT /api/messages/{message_id}`

**Purpose**: Append a full-content revision and advance the stable message ID.
Identical content is a no-op; `base_revision_id` protects against stale-editor
overwrites with HTTP 409.

#### `GET /api/messages/{message_id}/revisions`

**Purpose**: Return the immutable revision chain, newest first, including edit
session and save-kind metadata used to group autosaves in the UI.

#### `POST /api/messages/{message_id}/revisions/{revision_id}/restore`

**Purpose**: Restore historical content by appending a new `restore` revision.
It never rewinds or mutates the existing chain.

#### `POST /api/messages/chat`

**Purpose**: Conversational AI with memory and RAG

```python
@router.post("/chat", response_model=dict)
async def chat_with_ai(message: MessageCreate, background_tasks: BackgroundTasks):
    # Enhanced chat with AI responses, memory, and context
```

**Response Example**:

```json
{
  "success": true,
  "user_message": { "id": "...", "content": "...", "created_at": "..." },
  "ai_response": {
    "content": "Intelligent response based on context...",
    "context_used": {
      "recent_messages": 5,
      "relevant_memories": 2,
      "user_interests": ["ai", "programming"]
    },
    "insights_extracted": 3
  }
}
```

#### `POST /api/messages/extract-knowledge`

**Purpose**: Generate structured knowledge documents

```python
@router.post("/extract-knowledge")
async def extract_knowledge_from_conversation(
    session_id: str = Query(...),
    format_type: str = Query("markdown", regex="^(markdown|json)$")
):
    # Extracts insights and generates knowledge documents
```

#### `GET /api/messages/insights/{session_id}`

**Purpose**: Get AI-extracted insights for a session

```python
@router.get("/insights/{session_id}")
async def get_session_insights(session_id: str, limit: int = Query(10)):
    # Returns cross-domain connections, project ideas, recurring themes
```

#### `DELETE /api/messages/{message_id}?force=false`

**Purpose**: Delete a Note. If any live Work currently references it,
returns `409 {"detail": {"code": "note_referenced_by_work", "references":
[{"work_id", "work_title", "node_id"}, ...]}}` unless `?force=true`. A forced
delete proceeds and leaves the Work node as a dangling reference — reads of
that Work annotate it `note_missing: true`. Deleting a Note never deletes or
mutates a Work; see `works.py` below.

#### Note visibility (`include_steps`)

`GET /api/messages/recent`, `/date-histogram`, `/by-date` and
`GET /api/analytics/search` (every branch: hybrid lexical + pgvector, quick,
lexical, the broad "newest" fallback) hide tool steps and harness noise by
default: messages whose `meta.nuul_sync.kind` is `thinking`, `tool_call`,
`tool_result`, `system`, `internal` or `subagent`. Messages without a `kind`
(web imports, notes) and kinds `human` / `assistant` are always visible.
`?include_steps=true` turns the rule off. The one rule lives in
`apps/note_visibility.py` (`visible_as_note_sql(alias)` for raw SQL,
`visible_as_note()` for ORM queries). Session-scoped analysis endpoints
(`/extract-knowledge`, `/insights/{session_id}`) are not note views and read
every message of the session.

### Key Features

- **GPT-Powered Insights**: Uses GPT-4 for intelligent insight extraction
- **Background Processing**: Classification and clustering happen asynchronously
- **Memory Integration**: Conversational AI with persistent memory
- **Knowledge Generation**: Markdown and JSON knowledge document export

### Usage Examples

```bash
# Send conversational message
curl -X POST http://localhost:8000/api/messages/chat \
  -H "Content-Type: application/json" \
  -d '{"session_id": "user_123", "content": "I want to build an AI app", "role": "user"}'

# Extract knowledge from session
curl -X POST "http://localhost:8000/api/messages/extract-knowledge?session_id=user_123&format_type=markdown"

# Get session insights
curl "http://localhost:8000/api/messages/insights/user_123?limit=10"
```

## Conversations Routes

**File**: `conversations.py`
**Purpose**: Retrieve and manage conversation data

### Core Endpoints

#### `GET /api/conversations/{conversation_id}`

**Purpose**: Get complete conversation with classifications

```python
@router.get("/{conversation_id}", response_model=ConversationResponse)
async def get_conversation(conversation_id: str):
    # Supports both UUID and session_id lookup
    # Returns messages with classification data and tags
```

**Response Structure**:

```json
{
  "id": "uuid",
  "session_id": "session_123",
  "title": "Conversation Title",
  "messages": [
    {
      "id": "msg_uuid",
      "role": "user",
      "content": "User message...",
      "classification": {
        "intent": "project_idea",
        "confidence": 85,
        "summary": "User wants to build an AI application",
        "tags": ["ai", "development", "startup"]
      }
    }
  ],
  "message_count": 15
}
```

### Key Features

- **Flexible Lookup**: Find conversations by UUID or session_id
- **Rich Metadata**: Includes classification data and extracted tags
- **Complete History**: Full conversation context with timestamps

### Usage Example

```bash
# Get conversation by session ID
curl http://localhost:8000/api/conversations/user_123

# Get conversation by UUID
curl http://localhost:8000/api/conversations/550e8400-e29b-41d4-a716-446655440000
```

## Works Routes

**File**: `works.py`
**Prefix**: `/api/works`
**Purpose**: Immutable, versioned Note-reference compositions — the writing
foundation for a Binder-driven project (essay, book, film treatment). A
Work **node** references a Note by ID; it never owns, copies or reparents
it, mirroring Canvas's reference-membership rule.

| Method | Path | Notes |
|---|---|---|
| `POST` | `/api/works` | Create; 201, first revision `change_kind="initial"`. |
| `GET` | `/api/works` | List current (non-deleted) Works, `limit`/`offset`. |
| `GET` | `/api/works/references/note/{note_id}` | Live Works currently referencing one Note — powers the delete-confirmation warning. |
| `GET` | `/api/works/{work_id}` | Current revision's title/type/status/node tree; a node whose Note was force-deleted carries `note_missing: true`. |
| `PUT` | `/api/works/{work_id}` | Full-document replace. Body must include `base_revision_id`; stale base → 409 `{detail, current_revision_id}`. Canonically identical resubmission is a no-op: `{"changed": false, "work": ...}`, no new revision row. |
| `DELETE` | `/api/works/{work_id}` | Soft delete (`deleted_at`); never touches `messages`. |

Three things worth knowing:

1. **Every structural write is optimistic-concurrency protected.** The
   client always sends the revision ID it started from; a 409 means someone
   else (or another tab) changed the Work first, and the response carries
   the live `current_revision_id` to re-base on.
2. **A canonical no-op never grows the revision chain.** Node input order
   and canonicalized formatting don't matter; sibling `position` does.
3. **Reverting to an earlier state is a normal write.** Replacing a Work
   back to content matching an *earlier* (non-current) revision — not just
   its immediate predecessor, e.g. add a node then remove it — persists as
   a normal new revision, same as any other structural change; it does not
   raise or 500. The DB only indexes `(work_id, content_hash)` for lookups
   now, it does not enforce uniqueness across history — see
   `apps/work_composition.py`'s note in `api/CLAUDE.md` for detail (fixed in
   final review, 2026-08-30).

**Composite** (assembling multiple Works) and **Compile** (Markdown export)
are separate, not-yet-started plans — do not expect their endpoints here.

## Uploads Routes

**File**: `uploads.py`
**Prefix**: `/api/uploads`
**Purpose**: tus protocol hooks for resumable uploads. The separate `tusd`
transport container writes files and calls these endpoints to validate uploads
and dispatch finished files to processing pipelines.

| Method | Path | Notes |
|---|---|---|
| `POST` | `/api/uploads/tus-hook` | Handles `pre-create` and `post-finish` hooks from tusd. Pre-create validates `upload_type` metadata and enforces size limits per type (100MB for bulk/chatgpt, 512MB for media); rejects unknown types. Post-finish dispatches the finished upload by type to the bulk import job queue. |
| `POST` | `/api/uploads/tus-hook/replay/{upload_id}` | Replay a finished upload hook from stored `.info` metadata. Used for recovery when the post-finish handler fails. |

## Canvas Routes

**File**: `canvas.py`
**Prefix**: `/api/canvas`
**Purpose**: Save, list, reopen, replace and delete Canvas boards.

| Method | Path | Notes |
|---|---|---|
| `POST` | `/api/canvas` | Create a board. Returns `canvas_id`. |
| `GET` | `/api/canvas` | List boards with card counts. |
| `GET` | `/api/canvas/{canvas_id}` | Reopen: ids + geometry. Card *content* is fetched per note by the client. |
| `PUT` | `/api/canvas/{canvas_id}` | Replace the arrangement. |
| `DELETE` | `/api/canvas/{canvas_id}` | Delete the board. **Never deletes the notes on it.** |

Three things about this module are load-bearing and easy to break:

1. **A board is a conversation.** `session_id = "canvas_<uuid>"`, title in
   `title`, arrangement in `conversations.meta`. No new table, no migration —
   which is also why a saved board appears in `/api/conversations`.
2. **A card is `{message_id, x, y, z}` and nothing else.** Content never crosses
   this wire. Adding it would silently decide the open copy-vs-reference
   question by creating copies. See `apps/canvas_membership.py`.
3. **Connections are board-local and never `kb_edge` rows.** They live in the
   board's own document; deleting a board writes nothing to `kb_edge`
   (`tests/test_canvas_routes.py::test_a_connection_is_never_a_kb_edge`).
   `POST /api/canvas/{canvas_id}/connections/{connection_id}/promote` records a
   connection as an `interpretations` row (201, or 200 with the existing row on a
   repeat). It writes no `kb_edge` row and does not change the board.

`membership` is validated twice: unknown names are refused, and a *known but
disabled* rule (`copy`) is also refused — both 400. Changing a saved board's
membership is a 409, because that is a migration rather than an edit.

**Optional `work_id`**: a Canvas document may carry an optional board-level
`work_id` (validated as a UUID string) pointing at a Work. This is a
plumbed, tested seam — schema, routes, and wire mapping all support it —
but no shipped frontend action currently sets it: "Zum Werk hinzufügen" on
a Canvas card calls `WorkStore.insertNote`, which adds that Note as a node
inside the Work, and never assigns the board's `work_id`. It is also never
written implicitly by card movement or hydration. `PUT` preserves the
existing `work_id` when the field is omitted from the request body and
clears it only when the client sends `work_id: null` explicitly. A document
saved before this field existed (version 1) remains valid with `work_id:
null`; the Canvas document version did not change to add it.

## Interpretations Routes

**File**: `interpretations.py`
**Prefix**: `/api/interpretations`
**Purpose**: Statements that name the note versions they stand on. Rules and
limits are in `docs/SOURCE_REVISION_REVIEW.md`.

| Method | Path | Notes |
|---|---|---|
| `POST` | `/api/interpretations` | Create; 201. Body `{statement, kind, author, evidence: [{message_id, stance, revision_id?}], replaces_id?}`. Each cited note is pinned at its current version. 409 `revision_moved` when a supplied `revision_id` is no longer current. |
| `GET` | `/api/interpretations/{id}?as_of=` | The view: `status`, live `evidence`, `retired` evidence, `support`. With `as_of`, the state the knowledge base held at that time. |
| `POST` | `/api/interpretations/{id}/evidence/{evidence_id}/review` | Body `{verdict, revision_id?}`: `still_supports` or `no_longer_supports`. `still_supports` needs the `revision_id` that was reviewed and returns 409 `revision_moved` if the note has moved on. Repeating a verdict changes nothing; a different verdict on a retired row is 409. |

`kind` is `claim`, `interpretation`, `decision` or `proposal`. A `decision`
needs `author: "user"`, only a decision may replace a decision, and a decision
is replaced once (409 `already_replaced` otherwise).

The same module's `changed_revisions()` feeds new response fields elsewhere:
`revision_id`, `role`, `tags_need_review`, `interpretations` and the `as_of`
parameter on `GET /api/analytics/search`; `needs_review` on
`/api/kb/{id}/related`, `/ego-graph`, `/pending-suggestions` and
`/api/deep-analysis/connections/{id}`.

## Lookup Routes

**File**: `lookup.py`
**Prefix**: `/api/lookup`
**Purpose**: External term lookup, cached in `lookup_cache` so each term costs
external calls exactly once. `GET /api/lookup`, `GET /api/lookup/terms`,
`POST /api/lookup/mark-saved`.

## Analytics Routes Module

**Directory**: `analytics/`
**Purpose**: Modularized analytics endpoints for search, clustering, system monitoring, and AI-powered features

### Core Endpoints

#### `GET /api/analytics/search`

**Purpose**: Multi-modal semantic search across knowledge base

```python
@router.get("/search", response_model=SearchResponse)
async def semantic_search(
    query: str = Query(...),
    limit: int = Query(10, ge=1, le=50),
    search_type: str = Query("hybrid", regex="^(hybrid|quick|lexical)$")
):
    # Hybrid database + vector search with fallback strategies
```

**Search Types**:

- `hybrid` — lexical ts_rank_cd + semantic pgvector + RRF merge (recommended)
- `quick` — fast database text search with TF-IDF vectors
- `lexical` — full-text search only (ts_rank_cd)

#### `GET /api/analytics/clusters` (`clusters.py`)

**Purpose**: Get cluster overview — cluster structure, tags, and metadata.
Reads the cache written by the refresh endpoint below; feeds the graph
view's node coloring.

```python
@router.get("/clusters")
async def get_current_clusters():
    # Returns cluster overview with tags and metadata
```

#### `POST /api/analytics/clusters/refresh` (`clusters.py`)

**Purpose**: The only cluster-cache producer — runs
`scripts/cluster_and_cache.py` in the background to rebuild
`/app/data/clustering_state.json`. Triggered by the palette command
"Clustering neu berechnen".

```python
@router.post("/clusters/refresh")
async def refresh_clusters(background_tasks: BackgroundTasks):
    # Kicks off the clustering script as a background job
```

(2026-07: `cluster-update`, `cluster-status`, `cluster-simple`,
`cluster-health`, `cluster-info-simple/{id}`, `similar-messages/{id}`,
`run-analysis`, `top-themes`, and `auto-update-hook` were removed with the
Cluster View — see
`docs/superpowers/specs/2026-07-28-cluster-view-removal-design.md`.)

### Additional Analytics Endpoints

#### `/api/analytics/stats/*` (`stats.py`)

Statistics and aggregate metrics. **There is no bare `/api/analytics/stats`** —
only sub-paths: `/overview`, `/intent-distribution`, `/confidence-distribution`,
`/activity-timeline`. This is the first module migrated to async DB access
(`infrastructure/db_async.py`).

#### `/api/analytics/tags/*` (`tags.py`)

Tag management. **No bare `/api/analytics/tags`** — sub-paths only: `/all`,
`/frequent`, `/cooccurrence/{tag}`, `/search`, `/stats`, `/messages/{tag}`,
`/cloud`.

#### `/api/analytics/conversation-batch/*` (`conversation_batch_management.py`)

Batch conversation operations: `batch-analyze-smart`, `batch-analyze-range`,
`batch-status`, `analyze-priority-conversations`. All POST except `batch-status`.

#### `/api/analytics/conversation-intelligence/*` (`conversation_intelligence.py`)

Conversation analysis (6 endpoints).

#### `/api/analytics/messages/*` (`message_intelligence.py`)

Message-level intelligence (8 endpoints). Note the prefix is `/messages`, not
`/message-insights`.

### Key Features

- **Hybrid Search**: Combines database queries with vector similarity
- **Batch Clustering**: cache rebuilt on demand via `POST /api/analytics/clusters/refresh`
- **Fallback Strategies**: Graceful degradation when advanced features unavailable
- **Real-time Status**: Live monitoring of analytics components

### Usage Examples

```bash
# Search knowledge base (hybrid mode)
curl "http://localhost:8000/api/analytics/search?query=machine%20learning&limit=5&search_type=hybrid"

# Get cluster overview
curl http://localhost:8000/api/analytics/clusters

# Rebuild the cluster cache (also triggered by palette: "Clustering neu berechnen")
curl -X POST http://localhost:8000/api/analytics/clusters/refresh
```

## Knowledge Base (KB) Routes

**Files**: `knowledge_graph.py`, `kb_suggestions.py`
**Purpose**: Knowledge graph edge access, ego graph visualization, content suggestions

### Core Endpoints

#### `GET /api/kb/{message_id}/related`

Get pre-computed related items from the `kb_edges` table (cached Layer-1 edges).

```bash
curl http://localhost:8000/api/kb/msg-uuid-123/related
```

#### `GET /api/kb/{message_id}/ego-graph`

Get the ego graph subgraph for a node — the message itself plus all its direct neighbors and connecting edges.

```bash
curl http://localhost:8000/api/kb/msg-uuid-123/ego-graph
```

#### `POST /api/kb/build-edges`

Trigger incremental edge building. Computes or recomputes edges for new/updated messages using `kb_edge_builder.py`.

```bash
curl -X POST http://localhost:8000/api/kb/build-edges
```

#### `GET /api/kb/galaxy`

Whole-graph feed for the d3 view: top-k nodes per cluster with edges filtered to
that set. Backed by `apps/galaxy_graph.py` and `apps/cluster_lookup.py`.

#### `PUT /api/kb/{id}/manual-links`, `GET /api/kb/{id}/backlinks`

Wikilink sync and reverse lookup. `manual-links` writes `kb_edge` rows with
`origin='manual'`; `backlinks` matches from either end.

#### `/api/kb/{message_id}/suggest-links` and siblings (`kb_suggestions.py`)

LLM link suggestions with a confirm/dismiss loop, cached in
`kb_suggestion_cache`. Five endpoints, all under the `/api/kb` prefix — there is
**no `/api/kb-suggestions` path**.

## Deep Analysis Routes

**File**: `deep_analysis.py`
**Purpose**: On-demand LLM-powered deep analysis of knowledge graph edges

Calls `deep_connection_analyzer.py` to add `connection_type`, `deep_explanation`, and `relationship_axis` to existing edges.

```bash
# The message id is in the path; top_k is a query param. There is no
# {source_id, target_id} body form.
curl -X POST "http://localhost:8000/api/deep-analysis/analyze/msg-uuid-a?top_k=5"
```

## Media Routes

**File**: `media.py`
**Prefix**: `/api/media`
**Purpose**: Media upload, retrieval, and presigned URL generation

## Wellness Routes

**File**: `wellness.py`
**Prefix**: `/api/wellness`
**Purpose**: Wellness tracking data import and analysis. Four endpoints:
`POST /upload`, `GET /stats`, `GET /sessions`, `GET /trends`. There is **no
`/analyze`** endpoint. No frontend surface consumes these today.

```bash
curl "http://localhost:8000/api/wellness/stats"
```

## Memory Routes

**File**: `memory.py`
**Prefix**: `/api/memory`
**Purpose**: Persona / preferences / projects / lexicon CRUD, plus
`GET /summary/{session_id}`. 15 endpoints.

Note: `memory.py` does **not** import `apps/memory_prelude.py`. The prelude's
only consumer is `routes/messages.py`, which injects it as a system message in
the chat path. Both are slated for replacement under the Supermemory direction.

## Bulk Import Routes

**File**: `bulk_import.py`
**Purpose**: Production-grade file upload and batch processing system

### Core Endpoints

#### `POST /api/bulk-import/upload`

**Purpose**: Multi-file upload with background processing

```python
@router.post("/upload", response_model=BulkImportResponse)
async def bulk_upload_files(
    files: List[UploadFile] = File(...),
    auto_tag: bool = Form(True),
    cluster: bool = Form(True)
):
    # Supports Markdown, JSON, TXT files with auto-classification
```

#### `POST /api/bulk-import/folder`

**Purpose**: Upload entire folder structure as ZIP

```python
@router.post("/folder")
async def bulk_upload_folder(
    folder_zip: UploadFile = File(...),
    file_filter: str = Form("*")  # Glob pattern filtering
):
    # Extract and process entire folder structures
```

#### `POST /api/bulk-import/chatgpt-production`

**Purpose**: Advanced ChatGPT conversation import

```python
@router.post("/chatgpt-production")
async def import_chatgpt_production(
    file: UploadFile = File(...),
    enable_clustering: bool = Form(True),
    auto_classify: bool = Form(True)
):
    # Production-grade ChatGPT import with adaptive processing
    # Reads original timestamps from create_time field
```

#### `GET /api/bulk-import/status/{job_id}`

**Purpose**: Monitor bulk import job progress

```python
@router.get("/status/{job_id}", response_model=BulkImportStatus)
async def get_import_status(job_id: str):
    # Real-time progress tracking with error details
```

#### `POST /api/bulk-import/classify-bulk/{session_prefix}`

**Purpose**: Bulk classification for imported data

```python
@router.post("/classify-bulk/{session_prefix}")
async def classify_bulk_session(
    session_prefix: str,
    limit: int = Query(100),
    force: bool = Query(False)
):
    # Classify unclassified messages matching session prefix
```

### Supported File Formats

- **Markdown**: `.md`, `.txt` files processed as single messages
- **LLM conversation exports** (`.json`): ChatGPT and Claude `conversations.json`
  are auto-detected (`apps/llm_export_parser.py` — ChatGPT via `mapping` node
  graph, Claude via `chat_messages`) and imported structure-preserving: one
  conversation row per exported conversation, one message row per user/assistant
  message, original timestamps kept (`create_time` unix / `created_at` ISO).
  Sessions are prefixed `llm_import_{format}_`. Inline classification is capped
  at 200 user messages per job (`MAX_INLINE_CLASSIFICATIONS`); the rest via
  `POST /api/bulk-import/classify-bulk/llm_import`. JSON size limit: 512MB.
- **Generic JSON**: anything not detected as an LLM export falls back to the
  legacy flattening path (all user texts combined into one message)
- **ZIP Archives**: Bulk folder uploads with filtering (same auto-detection)

### Processing Features

- **Background Jobs**: Async processing with progress tracking
- **Auto-classification**: Optional AI tagging of imported content
- **Auto-clustering**: Trigger clustering updates after import
- **Error Resilience**: Partial success handling, detailed error logs
- **Memory Efficiency**: Streaming processing for large files

### Usage Examples

```bash
# Upload single file
curl -X POST http://localhost:8000/api/bulk-import/upload \
  -F "files=@notes.md" -F "auto_tag=true" -F "cluster=true"

# Upload folder as ZIP
curl -X POST http://localhost:8000/api/bulk-import/folder \
  -F "folder_zip=@knowledge.zip" -F "file_filter=*.md"

# Advanced ChatGPT import
curl -X POST http://localhost:8000/api/bulk-import/chatgpt-production \
  -F "file=@conversations.json" -F "auto_classify=true"

# Check job status
curl http://localhost:8000/api/bulk-import/status/job-uuid-123
```

Search results and recent notes have an additive optional `source` object for
browser imports (`kind`, `title`, `url`, `visited_at`, `provider`, `annotation`).
`/api/deep-analysis/analyze/{message_id}` returns 409 for browser-history sources,
without scheduling work. Search and ordinary note saving remain available.

Deep Analysis status has an additive boolean `eligible` field. The UI hides its
analysis action when false; the POST and analyzer still enforce the same policy.
