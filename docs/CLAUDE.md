# CLAUDE.md - Agentic Knowledge System

## Project Overview

**Agentic Knowledge System** is a single-user personal knowledge base built around
writing. Notes are embedded, classified and linked automatically; a knowledge
graph is maintained without manual tagging.

The frontend is a **workspace shell** with four places — Write, Graph, Timeline
and Canvas — plus one panel, Kontext. `frontend/CLAUDE.md` is the authoritative
frontend document and is guarded against drift by `doc-truth.test.js`; prefer it
over this file for anything frontend.

Anything under `docs/archive/` is a historical record, not a current instruction.

## Architecture in one paragraph

The Agentic backend is a FastAPI app built as **fat route controllers calling
procedural service modules over a single synchronous SQLAlchemy engine** —
deliberately **not** Clean Architecture. `api/routes/*.py` are the HTTP
controllers; `api/apps/*.py` are procedural ML/AI/business services;
`api/infrastructure/*` holds technical gateways (OpenAI, DB, cache, ML
embedders); `api/models.py` defines one synchronous engine and ORM models (no
foreign keys, plain `JSON`). The `api/domain/` package exists **only** for the
media vertical. A Clean-Architecture layering (domain/application/presentation
plus a DI container) was built earlier, judged over-engineered, and
intentionally removed — do not reintroduce it. An incremental async-DB
migration is in progress (`api/infrastructure/db_async.py`), starting with
`routes/analytics/stats.py`. The frontend lives in `frontend/`.

## 🏗️ Current System Architecture

### Apps Directory (`api/apps/`)

Procedural service modules. The full list is the directory itself; the ones worth
knowing:

| Module | Role |
|---|---|
| `smart_classifier.py` | Primary classifier (context-aware). `classifier.py` is the plain fallback, still used by bulk import and the ChatGPT parser. |
| `simple_fast_clustering.py` | pgvector K-means. Feeds the graph's node colours. |
| `chatgpt_parser.py`, `llm_export_parser.py` | ChatGPT/Claude export import. |
| `kb_edge_builder.py` | Builds `kb_edge` rows (70% cosine / 20% tag IDF / 10% same-conversation). |
| `kb_suggestion_service.py` | LLM link suggestions behind `/api/kb/{id}/suggest-links`. |
| `hybrid_search.py` | RRF-ranked lexical + semantic search. |
| `canvas_membership.py` | **Owns the Canvas copy-vs-reference decision.** Read its docstring before touching Canvas persistence. |
| `canvas_connections.py` | Canvas-local connection vocabulary. A connection reaches the knowledge base only through explicit promotion (`POST /api/canvas/{canvas_id}/connections/{connection_id}/promote`). |
| `interpretations.py` | Statements that name the note versions they stand on, their review, and `changed_revisions()`, the one staleness rule for all derived data. See `docs/SOURCE_REVISION_REVIEW.md`. |
| `work_composition.py` | Immutable Work schema: canonical hashing, node-tree validation, optimistic-concurrency `replace_work`. Behind `/api/works`; see `api/routes/CLAUDE.md` → "Works Routes". |
| `memory_prelude.py` | Injects persona/preferences as a system message in the chat path. |
| `galaxy_graph.py`, `cluster_lookup.py`, `cluster_labeling.py` | Feed `GET /api/kb/galaxy` and cluster labels. |
| `media_ocr.py`, `deep_connection_analyzer.py`, `conversation_intelligence.py`, `message_intelligence.py` | Analytics. |

## Key Features

### Implemented

- **Writing-first editor** with autosave, wikilinks (`[[`), drag-and-drop media
- **Four workspaces**: Write, Graph, Timeline, Canvas
- **Canvas boards** with typed, board-local connections (see "Canvas" below)
- **Knowledge graph**: automatic `kb_edge` construction, ego-graph, backlinks
- **AI connection suggestions** with a confirm/dismiss loop
  (`api/routes/kb_suggestions.py`) surfaced as *Vorschläge* in Kontext; LLM
  generation is asynchronous, bounded to 30 seconds, and reports timeout or
  upstream failure visibly while leaving the action retryable
- **Semantic search**: `hybrid`, `quick`, `lexical`
- **Clustering** as a batch job feeding the graph's node colours — there is no
  Cluster View; it was removed 2026-07-28
- **Bulk import** for ChatGPT/Claude exports, Markdown, ZIP folders
- **Classification** — opt-in per request, not automatic (a cost decision)
- **Installable PWA**, precached shell, prompted updates
- **Work composition foundation**: immutable, versioned Note-reference
  outlines (`/api/works`, `api/apps/work_composition.py`), a lazy Binder and
  Work Inspector in the Write workspace, Binder actions to create/insert Notes
  and sections, and an optional board-level Canvas
  `work_id` field that is fully plumbed and tested but not yet set by any
  shipped UI action — see `frontend/CLAUDE.md` → "Work composition" and
  `api/routes/CLAUDE.md` → "Works Routes". Migration 007 ran against the
  live database on 2026-08-30 (see "Testing Strategy" below).

### Not implemented, despite what older docs may say

- No authentication or multi-user support. Media uploads get a random owner id.
- No CI. There is no `.github/` directory.
- No wellness UI. `api/routes/wellness.py` exists and serves
  `/upload`, `/stats`, `/sessions`, `/trends`; `frontend/src/wellness-dashboard.js`
  is deliberately unwired.
- No real-time collaboration.
- No Composite (assembling multiple Works together) or Compile (Markdown/
  export rendering of a Work) — both are separate, not-yet-started plans:
  `docs/superpowers/plans/2026-08-29-composite-writer.md` and
  `docs/superpowers/plans/2026-08-29-writer-snapshots-markdown-compile.md`.
  The Work composition foundation above is only the versioned outline and
  its editing UI.

## 🛠️ Development Stack

### Backend (Python FastAPI)

```
FastAPI 0.104.1                 # Modern async web framework
PostgreSQL 15 + pgvector        # Primary database with vector support  

SQLAlchemy 2.0.23              # Modern ORM with async support
Pydantic 2.5.0                 # Data validation and serialization
Sentence Transformers 2.2.2    # Embedding models (CPU optimized)
OpenAI 1.102.0                 # GPT-4 for classification and chat
ijson 3.3.0                    # Streaming JSON parsing for ChatGPT/Claude exports
```

### Frontend (Modern JavaScript + D3)

```
Vite 5.x                       # Fast build tool with HMR
Vanilla JavaScript             # No framework overhead
Tiptap 2.x + ProseMirror       # The editor (entry: frontend/src/main-focus.js)
D3.js 7.9.0                    # Timeline histogram and the graph (hand-rolled SVG)
Paper.js 0.12                  # Freehand drawing (lazy)
KaTeX 0.16 / lowlight 3.1      # Formulas and code highlighting (lazy, desktop only)
DOMPurify 3.2.6                # XSS protection for user content
Marked 16.2.0                  # Markdown parsing (lazy)
vite-plugin-pwa 0.20           # Installable PWA, precached shell, prompted updates
Vitest 2.1 + jsdom             # 669 tests in 61 files, incl. the guard suite
```

Force-Graph was removed in 2026-08 — nothing imported it. Font Awesome's CDN
stylesheet is gone too; icons are a local SVG sprite (`src/assets/icons.js`).
Detail lives in `frontend/CLAUDE.md`, which is guarded against drift by
`frontend/src/styles/doc-truth.test.js`.

### Infrastructure & DevOps

```
Docker Compose                 # Multi-container orchestration
PostgreSQL 15 + pgvector       # Vector-enabled database
tusd                          # Resumable upload transport (tus protocol)
Adminer                       # Database admin interface
Hot Module Reload             # Frontend development
Volume Mounting               # Development file sync
```

## 🎮 Quick Start Commands

### Development

```bash
# Start all services (recommended)
docker-compose up -d

# View logs for debugging
docker-compose logs -f api          # Backend logs
docker-compose logs -f frontend      # Frontend logs

# Access services
open http://localhost:5173           # Frontend (Vite dev server)
open http://localhost:8000/docs      # API documentation  
open http://localhost:8080           # Database admin (Adminer)
curl -i http://localhost:1090/api/uploads/tus/ # tusd (resumable upload transport)
```

### API Testing & Usage

```bash
# Health check
curl http://localhost:8000/health

# Send chat message
curl -X POST http://localhost:8000/api/messages/chat \
  -H "Content-Type: application/json" \
  -d '{"session_id": "test", "content": "Hello AI!", "role": "user"}'

# Semantic search
curl "http://localhost:8000/api/analytics/search?query=AI&limit=5"

# Conversation batch analysis
curl -X POST "http://localhost:8000/api/analytics/conversation-batch/batch-analyze-smart"

# Wellness stats
curl "http://localhost:8000/api/wellness/stats"

# Canvas boards
curl "http://localhost:8000/api/canvas"
```

The authoritative, always-current route list is `http://localhost:8000/docs`.
`api/routes/CLAUDE.md` carries the annotated inventory.

### Bulk Import Examples

```bash
# Import ChatGPT conversations
curl -X POST http://localhost:8000/api/bulk-import/chatgpt-production \
  -F "file=@conversations.json" \
  -F "session_id=import_session"

# Import markdown files
curl -X POST http://localhost:8000/api/bulk-import/upload \
  -F "files=@notes.md" \
  -F "auto_tag=true"

# Import folder as ZIP
curl -X POST http://localhost:8000/api/bulk-import/folder \
  -F "folder_zip=@knowledge.zip" 
```

## Canvas

A spatial board of note cards. Two persistence layers answer different questions,
and conflating them is the main way to break Canvas:

| Layer | Question | Where |
|---|---|---|
| Working board | "where is the plane right now?" | `localStorage` key `agentic_canvas_layout`, via `canvas-store.js` |
| Saved board | "what boards has the user kept?" | a **conversation** (`session_id = "canvas_<uuid>"`), arrangement in `conversations.meta`, via `canvas-conversation.js` and `/api/canvas` |

Load-bearing rules:

- **A card crosses the wire as `{ message_id, x, y, z }` and nothing else.**
  Sending content with a card would silently decide the open copy-vs-reference
  question by creating copies.
- **Copy vs. reference is deliberately NOT decided.** `ReferenceMembership` is
  active; `CopyMembership` exists but refuses. Every stored board records which
  rule wrote it. The reasoning — including why `messages.conversation_id` being a
  single scalar column forces the asymmetry — is in
  `api/apps/canvas_membership.py`.
- **A connection is Canvas-local and never a knowledge-graph edge.** Connections
  live in the board's own document; deleting a board touches neither the notes
  nor `kb_edge`. A backend test asserts exactly that
  (`api/tests/test_canvas_routes.py::test_a_connection_is_never_a_kb_edge`).
  Explicit promotion records a connection as an `interpretations` row that cites both
  notes at their current versions and remembers the board it came from. It writes no
  `kb_edge` row and does not change the board (`docs/SOURCE_REVISION_REVIEW.md`).
- The connection model is a **multigraph** keyed on connection `id`, not on
  `{source, target}` — two notes may carry both `supports` and `contrasts`.
- A board may carry an optional board-level `work_id` linking it to a Work
  (`api/apps/canvas_membership.py`, `api/routes/canvas.py`). The field is
  fully implemented end-to-end — schema, `build_doc`, routes, wire mapping,
  backend tests — but no shipped UI action currently sets it. "Zum Werk
  hinzufügen" on a Canvas card adds that Note as a node inside the Work
  (`WorkStore.insertNote`); it does not touch the board's `work_id`. It is
  never written implicitly by card movement or hydration either. A document
  saved before this field existed remains valid with `work_id: null`; the
  Canvas document version did not change to add it.

Frontend detail, gesture ownership and rendering are in `frontend/CLAUDE.md`
→ "Canvas boards" and "Work composition: Binder, Work Inspector, and the
Canvas handshake".

## Dead code removed 2026-08-11

The backend carried a layer of modules reachable from nothing. They were
deleted, not documented — listing dead code is how it survives. Recover any of
them with `git log --diff-filter=D -- api/`.

| Removed | Why it was dead |
|---|---|
| `apps/centroid_classifier.py`, `apps/insights_extractor.py` | Exploratory "North Star T5/T6" experiments in graph centering. Never wired up, never product features. The ideas are summarised in `docs/archive/2026-08-11-graph-centering-experiments.md`. |
| `infrastructure/database/models.py` | Redeclared the `media` tables on the same `Base` as root `models.py` — **importing it raised** `InvalidRequestError`. Safe only because nothing imported it. |
| `infrastructure/database/session.py` | Superseded by root `models.py` + `infrastructure/db_async.py`. |
| `infrastructure/messaging/background_service.py` | Every method faked its work with `asyncio.sleep`. |
| `infrastructure/external_apis/openai_client.py` | Superseded by `openai_gateway.py`. Zero import statements. |
| `infrastructure/ml/` | Only ever re-exported by its own `__init__`. |
| `infrastructure/services/media_security.py` | 580 lines of scanner/ACL/audit, zero importers. |
| `middleware/error_handlers.py` | `setup_error_handlers()` was never called, so its error envelope never reached a client. |

The `core/container.py` DI container went with them (five of its providers
pointed at the dead modules, and `dependency_injector` resolves provider targets
from strings, so they were the only "references" a grep would find). Its one
live provider, the Qdrant client, went when Qdrant itself was removed (below);
the `dependency-injector` package is gone.

**Qdrant was removed on 2026-11-04.** It only held derived exports
(`source=pgvector_curated_export`, last written 2025-12-28, every sampled
`conversation_id` present in Postgres); embeddings, `kb_edge` and search all run
on pgvector. Gone with it: `routes/analytics/qdrant_export.py` and its
`infrastructure/export_services/`, `infrastructure/external_apis/qdrant_client.py`,
`apps/dynamic_clustering.py`, `apps/conversational_agent.py` (its only importer was an
unused import in `routes/messages.py` — `POST /api/messages/chat` calls OpenAI
directly), the orphaned `apps/ai_clustering.py`, `search_type=qdrant`,
`POST /api/analytics/messages/migrate-from-qdrant`, the Qdrant fallback in bulk-import
clustering, the compose service and the `qdrant-client` package.

`infrastructure/database/engine.py` also stays — `alembic/env.py` imports
`Base` from it.

Still unreachable, deliberately: `infrastructure/services/storage_adapters.py`'s
`create_storage_adapter()` and `S3StorageAdapter`. `routes/media.py` constructs
`LocalStorageAdapter` directly. Kept because the adapter interface is the seam
that makes swapping storage possible at all; the `STORAGE_BACKEND` env var that
implied it was switchable has been removed.


## 🧠 AI & ML Components (Current Implementation)

### Enhanced pgvector Clustering (`apps/simple_fast_clustering.py`)

- **Purpose**: High-performance clustering with advanced quality metrics and health monitoring
- **Technology**: pgvector embeddings, K-means clustering, quality analysis
- **Performance**: Fast, memory-efficient, CPU-optimized with comprehensive metrics
- **Usage**: Primary clustering system (migrated from Qdrant to pgvector)
- **Features**: quality scoring (separation ratio, size balance), logged
  optimization hints. These are **log output only** — the
  `/api/analytics/cluster-health` endpoint that once exposed them was removed
  with the Cluster View in 2026-07.
- **Note**: `search_similar_messages()` in this module is a stub that returns
  `[]`. It has no callers; semantic search lives in `apps/hybrid_search.py`.

### Classification System (`apps/classifier.py`)

- **Purpose**: OpenAI-powered intent classification and tag extraction  
- **Technology**: GPT-3.5/GPT-4, batch processing, confidence scoring
- **Features**: Tag extraction, error handling, fallback strategies

### Conversation Intelligence (`apps/conversation_intelligence.py`)

- **Purpose**: Advanced conversation analysis and batch processing
- **Technology**: OpenAI API, statistical analysis, pattern recognition
- **Features**: Batch insights, conversation metrics, trend analysis

## Migration Status & Roadmap

### Workspace shell + Canvas ✅ (Implemented 2026-08)

Write / Graph / Timeline / Canvas as swappable workspaces behind a three-method
contract, then Canvas boards and Canvas connections. See `frontend/CLAUDE.md`
→ "Workspaces and panels" and "Canvas boards", and the specs dated
2026-08-03/04/10.

### Async DB migration 🔄 (in progress, incremental)

The engine is synchronous. `infrastructure/db_async.py` is the runway; the only
migrated module is `routes/analytics/stats.py`. This is deliberately slow — there
is no deadline and no phase number attached to it.

### Mobile-First UI & PWA ✅ (Implemented 2026-08)

The frontend is mobile-first: phone-first CSS with `min-width` restores at 640
and 1024, a bottom nav and bottom sheets on touch, safe-area and software-
keyboard tokens, an installable PWA with a precached shell and prompted
updates, and no external origin on the boot path. The knowledge-graph UI ships
as part of it (hand-rolled D3 SVG, not Force-Graph).

- Design: `docs/superpowers/specs/2026-07-30-mobile-first-kb-upgrade-design.md`
- Plans: `docs/superpowers/plans/2026-07-30-mobile-0{1,2,3}-*.md`
- **Known limitations and the untested device matrix**:
  `docs/superpowers/qa/2026-07-30-mobile-qa-report.md`

### Source correction and evidenced answers ✅ (Implemented 2026-11, migration 008 not yet live)

Statements (`interpretations`) cite note versions through evidence rows. A corrected note
makes them `needs_review`, never false. Search and Kontext name the versions they used and
mark derived data built on older text. `docs/SOURCE_REVISION_REVIEW.md` has the problem, the
rules, the limits and the migration step.

### Supermemory 📐 (approved direction, largely unstarted)

The current north star for the memory engine:
`docs/superpowers/specs/2026-07-28-supermemory-architecture-design.md`. Two of its
steps have landed (cluster-view removal, frontend dead-code removal). The memory
model itself — interpretation objects, event-driven consolidation — is not built,
and everything it would replace (`routes/memory.py`, `apps/memory_prelude.py`,
`POST /api/messages/chat`) is still live.

### Advanced Features ⏳ (Planned, unscheduled)

- **Real-time Collaboration**: Multi-user support and sharing. Blocked on there
  being any authentication at all.

### Production Hardening 📅 (Future, unscheduled)

- **Performance Scaling**: Caching layers, database optimization
- **Security Hardening**: Authentication, authorization, rate limiting
- **Monitoring & Observability**: Metrics, logging, health checks
- **Cloud Deployment**: Kubernetes, CI/CD, auto-scaling

## Phase numbering (read this before using the word "Phase")

There is **one** numbered track — the **Refactor track**:
- **phase-0** (done): fail-fast router registry in `main.py`, env-based CORS,
  central `infrastructure/external_apis/openai_gateway.py`, dead
  message/conversation/classification slice removed, single env-configured sync
  engine in `models.py`, async runway `infrastructure/db_async.py`.
- **phase-1** (**done**, 2026-06 → 2026-08): cut dead ends + restore
  documentation truth + document the simple target structure. Backend dead-end
  removal merged `b1eb65d`; the frontend half landed 2026-08-03; the doc-truth
  passes landed `b6823b7`…`f78e7e3`. See
  `docs/superpowers/specs/2026-06-19-refactor-phase-1-cut-dead-ends-and-doc-truth-design.md`.

**There is no phase-2 and no active Refactor-track work.** The next architectural
move is the Supermemory direction, which is *not* numbered as a phase — see
`docs/superpowers/specs/2026-07-28-supermemory-architecture-design.md`.

Two **other** "Phase" usages are NOT this track and must not be confused with it:
- `docs/archive/PHASE1_COMPLETE.md` is the **Cost/Perf Optimization** track
  (clustering cost reduction). Unrelated to architecture, and now archived.
- Any "Clean-Architecture Phase 1 complete" claim is obsolete — that work was
  reverted.

## 🐛 Debugging & Development

### Common Development Commands

```bash
# Check system health
python api/scripts/init_db.py health

# Run comprehensive API tests  
python api/scripts/test_api.py

# Check database connection
docker-compose exec postgres psql -U agent -d agentic

# Monitor container resources
docker stats

# Check application logs
docker-compose logs -f api | grep ERROR
```

### Configuration Files

```bash
# Environment variables
.env                        # Local environment (not in git)
api/config.py              # Configuration management
docker-compose.yml         # Service orchestration

# Frontend configuration  
frontend/vite.config.js    # Vite build settings
frontend/package.json      # Dependencies and scripts
```

### Database Management

```bash
# Access database directly
docker-compose exec postgres psql -U agent -d agentic

# Common database queries
SELECT COUNT(*) FROM messages;
SELECT COUNT(*) FROM conversations;  
SELECT COUNT(*) FROM classifications;

# Check pgvector extension
SELECT * FROM pg_extension WHERE extname = 'vector';
```

## 🔒 Security & Production Considerations

### Environment Variables (Required)

```bash
# Core configuration
DATABASE_URL=postgresql://agent:secret@postgres:5432/agentic
OPENAI_API_KEY=sk-...                    # OpenAI API access

# Optional configuration
ENVIRONMENT=development                   # development/production
CORS_ORIGINS=http://localhost:5173        # CORS allowed origins (never * — there is no login)
```

### Security Features

- **Input Sanitization**: DOMPurify for XSS protection in frontend
- **SQL Injection Protection**: SQLAlchemy ORM with parameterized queries
- **API Validation**: Pydantic models for request/response validation
- **CORS Configuration**: Configurable cross-origin resource sharing
- **Error Handling**: No sensitive information in error responses

### Production Deployment Notes

- Use environment-specific configuration files
- Enable HTTPS with proper SSL certificates
- Implement rate limiting on API endpoints  
- Set up monitoring and logging aggregation
- Use secrets management for API keys
- Implement backup strategies for PostgreSQL data

## Bulk Media Upload Tool

`api/scripts/media_bulk_upload.py` — resumable, SHA256-deduplicated bulk
upload of a directory tree, with a JSONL state file and a CSV report.

```bash
python -m api.scripts.media_bulk_upload --dir /path/to/photos --dry-run
```

Run it with `--help` for the current flag set. The full option table used to
be transcribed here and drifted from the script; the script is the reference.

## 🧪 Testing Strategy

There are two real suites. `api/scripts/test_*.py` are **not** among them —
those are manual smoke scripts that curl a running server.

### Frontend — `npm test` (61 files, 669 tests)

```bash
cd frontend
npm run build && npm test    # build first: several guards read dist/
```

A large part of the suite guards architectural invariants that are invisible in
the UI. Read the guard table in `frontend/CLAUDE.md` before deleting one.

### Backend — pytest, **in a container, on the Pi**

The stack runs on the Raspberry Pi (`scopallab`), and the host Mac has none of
the backend dependencies. `docker compose exec api pytest` does **not** test your
working tree — the Pi's `api` container bind-mounts its own checkout. Sync to a
scratch copy and run a throwaway container against it:

```bash
ssh scopallab 'mkdir -p /tmp/agentic-ci/api'
rsync -a --delete --exclude '__pycache__' --exclude '*.pyc' \
  api/ scopallab:/tmp/agentic-ci/api/
ssh scopallab 'docker run --rm --network agentic_agentic-network \
  -e DATABASE_URL=postgresql://agent:secret@postgres:5432/agentic \
  -e OPENAI_API_KEY=sk-dummy-for-tests \
  -v /tmp/agentic-ci/api:/app -w /app agentic-api \
  python -m pytest tests/ -q'
```

Re-run the rsync after every `api/` edit. `OPENAI_API_KEY` must be set to
*something* or `tests/test_openai_gateway.py` fails at client construction.

**Migration `api/migrations/007_work_compositions.sql` (the Work-composition
schema — see `frontend/CLAUDE.md` → "Work composition" and
`api/routes/CLAUDE.md` → "Works Routes") was applied to the live `agentic`
database on 2026-08-30**, after an idempotent dry run on a throwaway
database and a second live idempotency check (both re-runs exit 0 and
no-op every object). Numbered SQL migrations here remain a manual
pre-deploy operator step, never an application-startup side effect — this
one has now run:

```bash
ssh scopallab "docker exec -i agentic-postgres psql -U agent -d agentic -v ON_ERROR_STOP=1" \
  < api/migrations/007_work_compositions.sql
```

`python -m pytest tests/ -q` against `agentic` is **256 passed, 0 failed**
(2026-08-30). The `tests/characterization/test_contract.py` snapshot files
(`api_surface.json`, `baseline_root.json`) were regenerated for the new
`/api/works/*` paths and the changed root-endpoint payload as part of this
run — review their diff the same way for any future route change
(`python tests/characterization/generate_surface.py`, then `git diff`).

`api/tests/test_canvas_routes.py` skips itself when no database is reachable, so
a green run outside the compose network may mean 24 canvas tests never ran.

**Migration `api/migrations/008_interpretations.sql` is not applied to the live
`agentic` database.** `tests/test_interpretations.py` and
`tests/test_source_correction.py` need it and write rows, so the recipe above
fails for them against `agentic`. Run the suite against a throwaway database
with 008 applied; `docs/SOURCE_REVISION_REVIEW.md` → "Migration" has the
commands.

### Manual smoke checklist

- [ ] Write a note, confirm autosave and that Kontext populates after
      `context_ready`
- [ ] Switch Write → Graph → Timeline → Canvas and back; confirm each keeps its
      camera/zoom/filters
- [ ] Canvas: add a note, drag a connector between two cards, retype and label
      the edge, drag into empty space to make a new note, save as a board
- [ ] Reopen a saved board; confirm cards and connections return
- [ ] Search with each `search_type`
- [ ] Load on a phone viewport; confirm bottom nav and sheets

### Performance Testing

```bash
# Load testing with curl
for i in {1..10}; do
  curl -X POST http://localhost:8000/api/messages/chat \
    -H "Content-Type: application/json" \
    -d "{\"session_id\": \"load_test_$i\", \"content\": \"Test message $i\", \"role\": \"user\"}" &
done
```

## 📊 Key Metrics & Monitoring

### Application Metrics

- Message processing rate and response times
- Classification accuracy and confidence scores  
- Clustering quality and update frequency
- Search relevance and result quality
- Import success rates and processing times

### System Metrics

- Container resource usage (CPU, memory, disk)
- Database query performance and connection pool status
- Vector database indexing and search performance
- API endpoint response times and error rates
- Frontend page load times and user interactions

### Development Metrics

- Code coverage from automated tests
- Refactor track progress (see "Phase numbering")
- Technical debt and code quality scores
- Documentation completeness and accuracy

## 🤝 Contributing & Development

### Development Setup

1. **Clone Repository**: `git clone <repo-url>`
2. **Environment Setup**: Copy `.env.example` to `.env` and configure
3. **Start Services**: `docker-compose up -d`
4. **Initialize Database**: automatic on first run from `tables.sql`
5. **Run Tests**: see "Testing Strategy" above — `npm test` in `frontend/`, and
   the Pi container recipe for backend

### Code Standards

- **Fat Routes, Procedural Services**: Routes in `api/routes/*.py` call service
  functions in `api/apps/*.py`; do not introduce a new domain/application/
  presentation layering (see "Architecture in one paragraph" above)
- **Type Hints**: Use Python type hints for better code quality
- **Async/Await**: Prefer async functions for I/O operations; new DB access
  should go through `infrastructure/db_async.py` where practical
- **Error Handling**: Implement comprehensive error handling with logging
- **Documentation**: Update CLAUDE.md when making architectural changes

### Migration Guidelines

- **Legacy Code**: `apps/` is the standing pattern for business logic, not
  legacy to be replaced — extend it rather than reaching for a new layer
- **Async Migration**: Incremental; see "Phase numbering" above
- **Backwards Compatibility**: Keep existing routes working during refactors
- **Testing**: Maintain test coverage during refactoring
- **Documentation**: Update the nearest `CLAUDE.md` when making architectural
  changes. `frontend/CLAUDE.md`'s module table is enforced by `doc-truth.test.js`
  — if you add or remove a frontend module, that test tells you.
