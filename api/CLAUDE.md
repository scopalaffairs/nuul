# CLAUDE.md - API Backend

## Backend Overview

A FastAPI backend: **fat route controllers calling procedural service modules
over a single synchronous SQLAlchemy engine.** This is deliberate — an earlier
Clean-Architecture layering (separate domain, application and presentation
layers) was judged over-engineered and intentionally removed. Do not
reintroduce those layers, a DI container, use-case objects, or repository
interfaces outside the media vertical.

## Directory structure (real)

```
api/
  main.py          # app factory + fail-fast router registry (_register_routers)
  models.py        # ONE synchronous SQLAlchemy engine; ORM models (no FKs, plain JSON)
  schemas.py       # Pydantic request/response models
  config.py        # env configuration
  routes/          # HTTP layer: one controller module per feature
    analytics/     #   analytics sub-routers
  apps/            # procedural service modules (ML / AI / business) = the service layer
  infrastructure/  # technical concerns: db engine + async runway, openai_gateway,
                   #   qdrant, cache, ml embedders, media services
  domain/          # ONLY the media vertical (entities / value_objects)
  core/            # exceptions  (container.py = legacy/gutted)
  middleware/ utils/ scripts/ alembic/
```

## Layering rule

`routes/` (controllers) → `apps/` (procedural services) and/or
`infrastructure/` (technical gateways). `domain/` is **media-only**; nothing
else imports it. No DI container, use-case objects, or repository interfaces are
expected outside the media vertical.

The DB engine is synchronous today; an incremental async runway exists
(`infrastructure/db_async.py`, first migrated module `routes/analytics/stats.py`).
Describe async as *migration in progress* — it is not the default and never was.

## Legacy DI container (`core/container.py`)

`core/container.py` is a holdover from the removed Clean-Architecture layering,
not an active pattern to extend. It is **not** fully gutted, though: `main.py`
calls `configure_container_from_env()`, and `routes/analytics/qdrant_export.py`
resolves a Qdrant client singleton from it. That one provider is load-bearing.

The other five providers (`database_engine`, `database_session_factory`,
`openai_client`, `event_bus`, `background_task_service`) are declared but
**never resolved** — and three of them point at modules that are themselves dead
(see `docs/CLAUDE.md` → "Known dead code"). Because `dependency_injector`
resolves provider targets lazily from strings, those declarations cost nothing
at runtime and also prove nothing about the targets being alive.

Do not wire new code through it; new routes call `apps/` service functions
directly.

## Apps (`apps/`) — procedural service modules

### Conversational Agent (`apps/conversational_agent.py`)

**Purpose**: Intelligent AI responses with memory and retrieval-augmented generation

**Key Features**:

- GPT-4 powered conversational AI
- Conversation memory and context management
- RAG using Qdrant vector search
- User profiling and adaptation
- Cross-domain insight extraction

**Usage**:

```python
from apps.conversational_agent import get_ai_response

# Get intelligent response with memory
response = await get_ai_response(session_id, user_message)
# Returns: {"response": "...", "context_used": {...}, "insights_extracted": [...]}
```

### Dynamic Clustering (`apps/dynamic_clustering.py`)

**Purpose**: Auto-updating topic clusters that adapt to new content

**Key Features**:

- Intelligent update detection (only re-cluster when needed)
- Hybrid TF-IDF + AI clustering strategies
- Adaptive cluster count based on data size
- Real-time Qdrant integration

**Usage**:

```python
from apps.dynamic_clustering import auto_cluster_update

# Auto-update clustering if needed
result = await auto_cluster_update()
# Returns: {"updated": True/False, "reason": "...", "clusters": {...}}
```

### Canvas (`apps/canvas_membership.py`, `apps/canvas_connections.py`)

The two modules that own Canvas's domain rules. **Read their docstrings before
changing anything about Canvas persistence** — both encode decisions that are
expensive to reverse.

`canvas_membership.py` owns what a card's `message_id` *refers to*.
`ReferenceMembership` (the default) means a card points at the user's existing
note: adding, moving and removing a card is pure layout and never touches a
message row. `CopyMembership` — snapshot semantics — is sketched, registered,
and **disabled**; it refuses rather than silently referencing, and the route
layer turns that into a 400. Every stored board records the rule that wrote it,
so the two can coexist if the decision is ever made.

Why the asymmetry exists: `messages.conversation_id` is a single scalar column
with no link table, so a message belongs to exactly one conversation. Copy
semantics are what the schema expresses natively; reference semantics *cannot*
be expressed by that FK — re-pointing it would pull the note out of its own
conversation — which is why reference membership lives beside it, in `meta`.

`canvas_connections.py` owns the relation vocabulary and the rule that a
connection is a **Canvas-local interpretation, never a knowledge-graph edge**.
Connections are stored inside the board's own document, so deleting a board
deletes its interpretations and writes nothing to `kb_edge`. A test asserts
exactly that. The module also documents the promotion seam a future "promote
connection to knowledge" would use — which does not exist today, deliberately.

### Work composition (`apps/work_composition.py`)

Owns the immutable Work schema: a stable `works` row points at an
append-only `work_revisions` snapshot whose outline lives in
`work_revision_nodes`. A Work **node** references a Note (`message_id`) by
ID only — it never owns, copies or reparents the Note, mirroring the Canvas
reference-membership rule.

**Key invariants** (see `docs/superpowers/specs/2026-08-29-knowledge-writer-design.md`):

- `canonical_hash()` sorts nodes by `node_id` and normalises text before
  hashing, so input order is presentation noise, but each node's sibling
  `position` is still part of the hash — reordering siblings is a real
  change.
- `replace_work(db, work_id, base_revision_id, document)` locks the `Work`
  row, compares `base_revision_id` against the live pointer (stale → raises
  `WorkConflict`, mapped to HTTP 409 with `current_revision_id`), validates
  every `note_id` in one query, and appends a full new revision only when
  the canonical hash changed since the *current* revision — an identical
  resubmission is a no-op (`{"changed": False}`), never a new row.
- `validate_nodes()` rejects duplicate node IDs, missing parents, duplicate
  sibling positions, and parent cycles before anything touches the DB.
- A Note deleted with `force=true` leaves its Work node as a dangling
  reference; reads annotate it `note_missing: true` rather than erroring.
- `work_revisions(work_id, content_hash)` is a plain non-unique index, not a
  uniqueness constraint. Final review (2026-08-30) found the original
  `UNIQUE (work_id, content_hash)` constraint over-strict: it enforced
  uniqueness across a Work's *entire* history, while `replace_work`'s no-op
  check only ever needs to compare the incoming hash against the *current*
  revision's hash. Reverting a Work's content to match an earlier
  (non-current) revision — e.g. add a node then remove it, or move a node
  down then back up — is a real structural change relative to the current
  revision and now persists as a normal new revision, as it should; it no
  longer raises `IntegrityError`/HTTP 500. See
  `test_replace_work_may_revert_to_an_earlier_non_current_revisions_state`
  and `test_replace_work_may_revert_a_sibling_move_back_to_an_earlier_state`
  in `api/tests/test_work_composition.py`. This also unblocks the planned
  `restore` `change_kind` (already reserved in the CHECK constraint) for the
  follow-on snapshots/compile plan.

### ChatGPT Parser (`apps/chatgpt_parser.py`)

**Purpose**: Production-grade ChatGPT conversation import

**Key Features**:

- Handles any size dataset (small/medium/large strategies)
- Memory-efficient streaming for massive files
- Connection pooling and batch processing
- Comprehensive error handling with partial success

**Usage**:

```python
from apps.chatgpt_parser import ProductionChatGPTParser

async with ProductionChatGPTParser() as parser:
    async for progress in parser.parse_conversations_production(file, session_id):
        print(f"Phase: {progress['phase']}, Progress: {progress.get('progress_percent', 0)}")
```

## 🛣️ API Routes

Route modules are plain FastAPI `APIRouter` controllers, registered by the
`_register_routers` fail-fast registry in `api/main.py` (see "Directory
structure" above). They call into `apps/` service functions; they do not call
use-cases or go through a container.

### Messages (`routes/messages.py`)

**Endpoints**:

- `POST /api/messages` - Create message with classification
- `POST /api/messages/chat` - Conversational AI with memory
- `POST /api/messages/extract-knowledge` - Generate knowledge documents
- `GET /api/messages/insights/{session_id}` - Extract session insights

**Key Features**:

- Classification processing (calls `apps/classifier.py` / `apps/smart_classifier.py`)
- GPT-powered insight extraction
- Knowledge document generation (Markdown/JSON)

### Works (`routes/works.py`)

**Prefix**: `/api/works`
**Purpose**: HTTP boundary for immutable Work compositions — versioned
Note-reference outlines (essays, books, film treatments). See
`apps/work_composition.py` above for the invariants; this router is a thin
mapping of `InvalidWork` → 400, malformed UUID → 400, missing/deleted Work →
404, `WorkConflict` → 409 (`{detail, current_revision_id}`).

| Method | Path | Notes |
|---|---|---|
| `POST` | `/api/works` | Create; 201. |
| `GET` | `/api/works` | List current (non-deleted) Works, paginated. |
| `GET` | `/api/works/references/note/{note_id}` | Live Works currently referencing one Note — feeds the delete-confirmation UI. |
| `GET` | `/api/works/{work_id}` | Current revision + node tree; missing-Note nodes carry `note_missing: true`. |
| `PUT` | `/api/works/{work_id}` | Full-document replace; requires `base_revision_id`. |
| `DELETE` | `/api/works/{work_id}` | Soft delete (`deleted_at`); never touches Message rows. |

This is the foundation the plan shipped — **Composite** (multi-Work
assembly) and **Compile** (Markdown export) are separate, not-yet-started
plans (`docs/superpowers/plans/2026-08-29-composite-writer.md`,
`docs/superpowers/plans/2026-08-29-writer-snapshots-markdown-compile.md`).
Do not treat their endpoints as existing.

`routes/messages.py`'s `DELETE /api/messages/{message_id}` calls
`current_work_references()` before deleting: a Note referenced by a live
Work returns 409 (`{"detail": {"code": "note_referenced_by_work",
"references": [...]}}`) unless the caller passes `?force=true`, in which
case the delete proceeds and the Work node is left dangling
(`note_missing: true` on next read).

### Analytics (`routes/analytics/analytics.py`)

**Endpoints**:

- `GET /api/analytics/search` - Multi-modal semantic search

Cluster endpoints (`GET /api/analytics/clusters`, `POST
/api/analytics/clusters/refresh`) live in the sibling module
`routes/analytics/clusters.py`; the refresh endpoint is the cache producer
feeding the graph view's node coloring. (2026-07: `run-analysis`,
`top-themes`, `auto-update-hook`, `cluster-update`, `cluster-status`,
`cluster-simple`, `cluster-health`, `cluster-info-simple/{id}`, and
`similar-messages/{id}` were removed with the Cluster View — see
`docs/superpowers/specs/2026-07-28-cluster-view-removal-design.md`.)

**Key Features**:

- Database + vector hybrid search
- Fallback strategies for reliability
- Real-time analytics status

### Bulk Import (`routes/bulk_import.py`)

**Endpoints**:

- `POST /api/bulk-import/upload` - Multi-file upload
- `POST /api/bulk-import/folder` - ZIP folder import
- `POST /api/bulk-import/chatgpt-production` - Advanced ChatGPT import
- `GET /api/bulk-import/status/{job_id}` - Job monitoring

**Key Features**:

- Supports Markdown, JSON, TXT files
- Background job processing with progress tracking
- Automatic classification and clustering
- Error handling with partial success

## 🗄️ Database Layer

### Models (`models.py`)

**Tables**:

```sql
conversations        # Session-based conversation containers
messages             # Individual messages with metadata
classifications      # AI-generated intent and confidence
classification_tags  # Extracted tags (separate table for flexibility)
works                # Stable Work identity; current_revision_id is the only mutable pointer
work_revisions        # Append-only full-document snapshots (migration 007)
work_revision_nodes   # One outline per revision; note_id points at messages.id, never a FK
```

**Key Design Decisions**:

- UUID primary keys for scalability
- Plain `JSON` columns for metadata (not the binary Postgres variant; no FK
  constraints — see "Directory structure" above)
- Optimized indexes for common queries

### Database Operations

```python
# Connection management
from models import get_db, engine

# ORM usage (recommended)
with get_db() as db:
    messages = db.query(Message).filter(...).all()

# Raw SQL for analytics (when needed)
with engine.connect() as conn:
    result = conn.execute(text("SELECT ..."))
```

## 🔧 Configuration

### Environment Variables

```bash
# Required
OPENAI_API_KEY=sk-...                    # OpenAI API access
DATABASE_URL=postgresql://...            # Database connection

# Optional
QDRANT_URL=http://qdrant:6333           # Vector database
ENVIRONMENT=development                  # Environment mode
CORS_ORIGINS=*                          # CORS configuration
```

### Configuration Management

```python
from config import get_settings

settings = get_settings()
print(settings.database_url)            # Environment-aware config
```

## 🧪 Testing & Development

### The test suite is `api/tests/` (17 files, ~183 cases)

`api/scripts/test_*.py` are **not** the test suite — they are manual smoke
scripts that curl a running server, and some target endpoints that no longer
exist.

Backend tests must run **in a container, on the Pi**: the host Mac has none of
the dependencies, and `docker compose exec api pytest` would test the Pi's own
checkout rather than your working tree. The recipe is in `docs/CLAUDE.md`
→ "Testing Strategy". Short version:

```bash
rsync -a --delete --exclude '__pycache__' api/ scopallab:/tmp/agentic-ci/api/
ssh scopallab 'docker run --rm --network agentic_agentic-network \
  -e DATABASE_URL=postgresql://agent:secret@postgres:5432/agentic \
  -e OPENAI_API_KEY=sk-dummy-for-tests \
  -v /tmp/agentic-ci/api:/app -w /app agentic-api python -m pytest tests/ -q'
```

Two things worth knowing before you read a result:

- **Migration 007 (`api/migrations/007_work_compositions.sql`) has not been
  applied to the live `agentic` database as of 2026-08-30.** Numbered SQL
  migrations in this repo are a deliberate pre-deploy operator step, never an
  application-startup side effect (see `api/apps/CLAUDE.md`-adjacent ruling in
  the Task 3 ledger). Until an operator runs migration 007 against the real
  `agentic` database, `python -m pytest tests/ -q` against it is **red**: 13
  failures — 11 are `relation "works" does not exist` (any test that deletes a
  Message trips `routes/messages.py`'s unconditional
  `current_work_references()` call), and 2 are `tests/characterization/
  test_contract.py` snapshot tests that have not been regenerated for the new
  `/api/works/*` paths and the changed root-endpoint payload. This is expected
  and does not mean your working tree is broken — it means deployment is
  blocked pending that one manual step:

  ```bash
  ssh scopallab "docker exec -i agentic-postgres psql -U agent -d agentic -v ON_ERROR_STOP=1" \
    < api/migrations/007_work_compositions.sql
  ```

  A **throwaway** database is safe to migrate freely for a dry run — never run
  DDL against `agentic` itself outside a deliberate deploy step:

  ```bash
  ssh scopallab 'docker exec agentic-postgres psql -U agent -d agentic -c "CREATE DATABASE agentic_dryrun;"'
  # apply tables.sql / migrations 001-007 against agentic_dryrun, verify, then:
  ssh scopallab 'docker exec agentic-postgres psql -U agent -d agentic -c "DROP DATABASE agentic_dryrun;"'
  ```

- **Before migration 007 runs on `agentic`, focused writer/canvas gates stay
  green**: `python -m pytest tests/test_work_composition.py
  tests/test_works_routes.py tests/test_canvas_membership.py
  tests/test_canvas_routes.py tests/test_router_registry.py -q` — 236 of 249
  collected tests pass; only the 13 above fail, all attributable to the
  pending migration or its unregenerated contract snapshot. A red run outside
  that list is your change.
- **`test_canvas_routes.py` skips itself when no database is reachable**, so a
  clean run outside the compose network can mean 24 canvas tests never ran.
- There is **no** conftest opt-out for the ML background pipeline. `TESTING=true`
  is set in `tests/conftest.py` but nothing reads it. Tests that create messages
  should pass `auto_embed=false` / `auto_tag=false`, or TestClient will run the
  real embedding pipeline in-process and can OOM-kill pytest.

### Database Management (`scripts/init_db.py`)

**Commands**:

```bash
# Initialize database with tables
python scripts/init_db.py init

# Health check all services
python scripts/init_db.py health
```

### Development Workflow

1. **Code Changes**: Edit Python files (auto-reload enabled)
2. **Database Changes**: Update `models.py` and run migration
3. **API Testing**: Use `/docs` endpoint for interactive testing
4. **Integration Testing**: Run `test_api.py` suite

## Error Handling

**There is no custom global error handler.** `api/middleware/error_handlers.py`
exists and defines `setup_error_handlers(app)`, but **nothing calls it** —
`main.py` adds only `CORSMiddleware`. Clients therefore get FastAPI's default
error shapes (`{"detail": ...}`), not the `{error, status_code, timestamp,
request_id}` envelope that module would produce.

This file previously documented that envelope as live. It never reached a
client. Routes raise `HTTPException` directly and that is the working pattern —
wiring the middleware up would change every error response in the API, so it is
a deliberate decision, not an oversight to quietly fix.

## ⚡ Performance Optimizations

### Database

- Connection pooling via SQLAlchemy
- Optimized indexes on common query patterns
- Synchronous engine today; async migration in progress (`infrastructure/db_async.py`)
- Query optimization for analytics

### AI/ML

- CPU-optimized models with fallbacks
- Batch processing for bulk operations
- Caching of embedding computations
- Memory-efficient streaming for large datasets

### API

- Async route handlers where migrated (`Depends(get_async_db)`); most routes
  still call the synchronous engine
- Background task processing
- Request/response compression
- Connection keep-alive

## 🐛 Debugging Tips

### Common Issues

```bash
# Database connection issues
docker-compose logs postgres
docker-compose exec postgres psql -U agent -d agentic

# Python import issues
cd api && python -c "import apps.classifier"

# OpenAI API issues
echo $OPENAI_API_KEY | cut -c1-10  # Check key prefix

# Memory issues
docker stats  # Monitor container resources
```

### Debug Mode

```python
# Enable debug logging
import logging
logging.basicConfig(level=logging.DEBUG)

# FastAPI debug mode
uvicorn main:app --reload --log-level debug
```

---

**🔧 Development Notes**: The API is designed for production use with comprehensive error handling, resource adaptation, and monitoring. Use the test suite regularly during development to ensure stability.
