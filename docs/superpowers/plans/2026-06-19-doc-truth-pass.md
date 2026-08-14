# Documentation Truth Pass — Implementation Plan

> **STATUS: **COMPLETE (2026-06, commits `b6823b7`…`f78e7e3`).** The nine backend CLAUDE.md heads were rewritten and have held. Drift is now caught mechanically by `frontend/src/styles/doc-truth.test.js`.**
>
> The checkboxes below were never ticked — this project does not tick them.
> Do not treat the unchecked boxes as remaining work. The code is the record.

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Rewrite the misleading `CLAUDE.md` docs so they describe the real running architecture (routes → apps on a single synchronous engine), and resolve the three-way "Phase 1" naming collision.

**Architecture:** Documentation-only. No code, no behavior change, no file deletions. Each task rewrites one doc (or one tightly-related pair) to match the verified reality from the spec, then verifies with grep that the fiction is gone and the truth is present, then commits.

**Tech Stack:** Markdown docs. Verification via `grep`/`wc`. Git for commits.

**Source spec:** `docs/superpowers/specs/2026-06-19-refactor-phase-1-cut-dead-ends-and-doc-truth-design.md` (Sections 4, 6, 7).

## Global Constraints

- **Behavior-preserving:** docs only. Touch no `.py` file, delete no file, change no code path.
- **No Clean Architecture:** never describe domain/application/presentation layers, a DI container, use-cases, controllers, or DTOs as *current* structure. The layering rule is the two-hop `routes → apps/infrastructure`; `domain/` is media-vertical only.
- **Verify against live code, not docs.** Every factual claim must match the actual files (importer-verified in the spec's Section 5).
- **Repo artifacts stay English** (matches existing docs).
- **Authoritative facts (copy verbatim where needed):**
  - Engine: `models.py` has one synchronous `create_engine(DATABASE_URL, …)` + `SessionLocal = sessionmaker(...)` + `Base = declarative_base()`. Columns use SQLAlchemy `JSON` (not `JSONB`); no foreign keys.
  - Live route surface: 18 routers registered via the `_ROUTE_REGISTRY` / `_register_routers` fail-fast registry in `main.py`. `routes.analytics.duplicates` is the only `optional=True` entry (known-absent).
  - Live media path: `routes/media.py` → `infrastructure/services/media_service.py` (NOT the `production_*` variant).
  - Frontend dir is `frontend/` (NOT `agentic-ui/`). `apps/intelligent_linker.py` does not exist.
  - Async migration is incremental: `infrastructure/db_async.py`, first migrated module `routes/analytics/stats.py`.

---

### Task 1: Canonical architecture truth + phase-naming disambiguation (`docs/CLAUDE.md` + `docs/PHASE1_COMPLETE.md`)

This is the north-star doc; do it first so the rest aligns to it.

**Files:**
- Modify: `docs/CLAUDE.md`
- Modify: `docs/PHASE1_COMPLETE.md`

**Interfaces:**
- Produces: the canonical "Architecture in one paragraph" block and the phase-naming mapping that Tasks 2–6 must stay consistent with.

- [ ] **Step 1: Add the truth header at the top of `docs/CLAUDE.md`**

Insert this as the first content after the H1, replacing the existing "Current Architecture Status" / "Clean Architecture Implementation (Phase 1 Complete)" sections:

```markdown
## Architecture in one paragraph

The Agentic backend is a FastAPI app built as **fat route controllers calling
procedural service modules over a single synchronous SQLAlchemy engine** —
deliberately **not** Clean Architecture. `api/routes/*.py` are the HTTP
controllers; `api/apps/*.py` are procedural ML/AI/business services;
`api/infrastructure/*` holds technical gateways (OpenAI, Qdrant, DB, cache, ML
embedders); `api/models.py` defines one synchronous engine and ORM models (no
foreign keys, plain `JSON`). The `api/domain/` package exists **only** for the
media vertical. A Clean-Architecture layering (domain/application/presentation
plus a DI container) was built earlier, judged over-engineered, and
intentionally removed — do not reintroduce it. An incremental async-DB
migration is in progress (`api/infrastructure/db_async.py`), starting with
`routes/analytics/stats.py`. The frontend lives in `frontend/`.
```

- [ ] **Step 2: Remove the Clean-Architecture fiction from `docs/CLAUDE.md`**

Delete the ASCII layer diagram ("PRESENTATION LAYER ✅ / APPLICATION LAYER ✅ / DOMAIN LAYER ✅ / INFRASTRUCTURE LAYER"), the "Project Structure (Current State)" tree that shows `presentation/ ✅`, `application/ ✅`, `use_cases/`, `controllers/`, `dto/`, and the "Migration Status & Roadmap → Phase 1: Clean Architecture Foundation ✅ (Completed)" section. Replace any remaining `agentic-ui/` references with `frontend/`. Remove the `intelligent_linker.py` reference. Keep the genuinely-true sections (Quick Start, AI/ML component descriptions, media bulk-upload) but strip "Clean Architecture" / "migrated to clean architecture" framing from them.

- [ ] **Step 3: Add the phase-naming map to `docs/CLAUDE.md`**

Add this section (it is the single source of truth for phase numbering):

```markdown
## Phase numbering (read this before using the word "Phase")

There is **one** numbered track — the **Refactor track**:
- **phase-0** (done): fail-fast router registry in `main.py`, env-based CORS,
  central `infrastructure/external_apis/openai_gateway.py`, dead
  message/conversation/classification slice removed, single env-configured sync
  engine in `models.py`, async runway `infrastructure/db_async.py`.
- **phase-1** (in progress): cut dead ends + restore documentation truth +
  document the simple target structure. See
  `docs/superpowers/specs/2026-06-19-refactor-phase-1-cut-dead-ends-and-doc-truth-design.md`.

Two **other** "Phase" usages are NOT this track and must not be confused with it:
- `docs/PHASE1_COMPLETE.md` is the **Cost/Perf Optimization** track (clustering
  cost reduction). Unrelated to architecture.
- Any "Clean-Architecture Phase 1 complete" claim is obsolete — that work was
  reverted.
```

- [ ] **Step 4: Relabel `docs/PHASE1_COMPLETE.md` so it no longer collides**

Change its H1 from `# Phase 1: Clustering Optimization - COMPLETE ✅` to
`# Cost/Perf Optimization Track — Step 1: Clustering Optimization (COMPLETE ✅)`
and insert this banner immediately under the new H1:

```markdown
> **Naming note:** This is the **Cost/Perf Optimization** track, *not* the
> Refactor track's phase-1. See `docs/CLAUDE.md` → "Phase numbering". Its
> later "Phase 2/3/4" headings refer to Cost/Perf steps 2/3/4.
```

Leave the rest of the file's content intact (it is factually true).

- [ ] **Step 5: Verify fiction is gone and truth is present**

Run:
```bash
cd /Users/mother/projects/apps/agentic
echo "-- forbidden-as-current (expect NO output) --"
grep -nE 'agentic-ui|intelligent_linker|LAYER ✅|Clean Architecture Foundation' docs/CLAUDE.md
echo "-- truth present (expect matches) --"
grep -nE 'synchronous|frontend/|Phase numbering' docs/CLAUDE.md
grep -nE 'Cost/Perf Optimization Track' docs/PHASE1_COMPLETE.md
```
Expected: the forbidden grep prints nothing; the truth greps each print ≥1 line.

- [ ] **Step 6: Commit**

```bash
cd /Users/mother/projects/apps/agentic
git add docs/CLAUDE.md docs/PHASE1_COMPLETE.md
git commit -m "docs(truth): rewrite top-level architecture doc + disambiguate phase naming"
```

---

### Task 2: Rewrite `api/CLAUDE.md` to the real structure

**Files:**
- Modify: `api/CLAUDE.md`

**Interfaces:**
- Consumes: the "Architecture in one paragraph" framing from Task 1.
- Produces: the canonical `api/` structure tree + two-hop layering rule that Tasks 3–6 elaborate.

- [ ] **Step 1: Replace the overview + Clean-Architecture tree**

Replace the "Backend Overview" / "Architecture Pattern" / "Clean Architecture Directory Structure" sections at the top of `api/CLAUDE.md` with:

```markdown
## Backend Overview

A FastAPI backend: **fat route controllers calling procedural service modules
over a single synchronous SQLAlchemy engine.** This is deliberate — an earlier
Clean-Architecture layering was judged over-engineered and intentionally
removed. Do not reintroduce domain/application/presentation layers, a DI
container, use-cases, or repository interfaces outside the media vertical.

## Directory structure (real)

​```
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
  domain/          # ONLY the media vertical (entities / value_objects / repository)
  core/            # exceptions + media_settings  (container.py = legacy/gutted)
  middleware/ utils/ scripts/ alembic/
​```

## Layering rule

`routes/` (controllers) → `apps/` (procedural services) and/or
`infrastructure/` (technical gateways). `domain/` is **media-only**; nothing
else imports it. No DI container, use-case objects, or repository interfaces are
expected outside the media vertical.

The DB engine is synchronous today; an incremental async runway exists
(`infrastructure/db_async.py`, first migrated module `routes/analytics/stats.py`).
Describe async as *migration in progress*, never "async-first".
```

(Note: in the real file, the code fence uses three backticks, not the
zero-width-joined ones shown here to keep this plan's fence intact.)

- [ ] **Step 2: Strip remaining Clean-Architecture claims**

Search the rest of `api/CLAUDE.md` and remove/rewrite any reference to
`presentation/`, `application/`, `use_cases/`, `controllers/`, `dto/`, the IoC
container as a current pattern, "async-first", FK cascades, or `JSONB`. Keep
real operational content (commands, endpoints) but align wording to the
structure above.

- [ ] **Step 3: Verify**

Run:
```bash
cd /Users/mother/projects/apps/agentic
echo "-- forbidden-as-current (expect NO output) --"
grep -nE 'presentation/|application/|use_cases|controllers/|dto/|async-first|JSONB' api/CLAUDE.md
echo "-- truth present (expect matches) --"
grep -nE 'synchronous|procedural service|media-only|_register_routers' api/CLAUDE.md
```
Expected: forbidden grep prints nothing; truth grep prints ≥1 line.

- [ ] **Step 4: Commit**

```bash
cd /Users/mother/projects/apps/agentic
git add api/CLAUDE.md
git commit -m "docs(truth): rewrite api/CLAUDE.md to the real routes→apps structure"
```

---

### Task 3: Document the live app layers (`api/routes/CLAUDE.md` + `api/apps/CLAUDE.md`)

**Files:**
- Modify: `api/routes/CLAUDE.md`
- Modify: `api/apps/CLAUDE.md`

**Interfaces:**
- Consumes: the layering rule from Task 2.

- [ ] **Step 1: Rewrite `api/routes/CLAUDE.md` head to the registry reality**

Replace its overview with:

```markdown
## routes/ — the HTTP layer

One controller module per feature. Routers are registered through a
**declarative fail-fast registry** in `main.py` (`_ROUTE_REGISTRY` +
`_register_routers`): a required router that fails to import crashes startup
loudly instead of silently 404-ing. Only `routes.analytics.duplicates` is
`optional=True` (known-absent in this codebase).

Registered routers (18): `analytics/conversation_intelligence`,
`analytics/conversation_batch_management`, `analytics/message_intelligence`,
`wellness`, `knowledge_graph`, `kb_suggestions`, `memory`, `deep_analysis`,
`analytics/tags`, `analytics/stats`, `analytics/analytics`, `bulk_import`,
`conversations`, `messages`, `analytics/qdrant_export`, `media`,
`analytics/clusters`, (`analytics/duplicates` — optional/absent).

Controllers are currently fat (e.g. `bulk_import.py` ~1343 LOC, `messages.py`
~1295, `analytics/analytics.py` ~792, `media.py` ~678). Breaking these up is a
later refactor phase — not done yet. Controllers call `apps/` services and
`infrastructure/` gateways; they do not contain a domain/use-case layer.
```

- [ ] **Step 2: Rewrite `api/apps/CLAUDE.md` head to "procedural service layer"**

Replace its overview with:

```markdown
## apps/ — the procedural service layer

Plain Python modules holding ML / AI / business logic, called directly by
`routes/` controllers. No classes-as-ceremony, no DI — procedural functions.
This is intentional (the Clean-Architecture service layer was removed).

Modules: `ai_clustering`, `centroid_classifier`, `chatgpt_parser`,
`classifier`, `cluster_labeling`, `cluster_lookup`, `conversation_intelligence`,
`conversational_agent`, `deep_connection_analyzer`, `dynamic_clustering`,
`galaxy_graph`, `hybrid_search`, `insights_extractor`, `kb_edge_builder`,
`kb_suggestion_service`, `media_ocr`, `memory_prelude`, `message_intelligence`,
`quick_analyzer_qdrant`, `simple_fast_clustering`, `smart_classifier`.

There is no `intelligent_linker.py` (old docs referenced it — it does not exist).
```

- [ ] **Step 3: Verify**

Run:
```bash
cd /Users/mother/projects/apps/agentic
echo "-- routes doc --"; grep -nE '_register_routers|18|optional' api/routes/CLAUDE.md
echo "-- apps doc: forbidden (expect NO output) --"; grep -nE 'intelligent_linker|Clean Architecture|use_case' api/apps/CLAUDE.md
echo "-- apps doc: truth --"; grep -nE 'procedural' api/apps/CLAUDE.md
```
Expected: routes/apps truth greps print ≥1 line; the apps forbidden grep prints nothing.

- [ ] **Step 4: Commit**

```bash
cd /Users/mother/projects/apps/agentic
git add api/routes/CLAUDE.md api/apps/CLAUDE.md
git commit -m "docs(truth): document routes/ registry and apps/ procedural service layer"
```

---

### Task 4: Correct the infrastructure DB doc (`api/infrastructure/database/CLAUDE.md`)

**Files:**
- Modify: `api/infrastructure/database/CLAUDE.md`

- [ ] **Step 1: Replace async-repository fiction with the sync-engine reality**

Replace the doc's architecture claims with:

```markdown
## Database layer (real)

The live database access is a **single synchronous SQLAlchemy engine** defined
in `api/models.py`:
`engine = create_engine(DATABASE_URL, …)`, `SessionLocal = sessionmaker(...)`,
`Base = declarative_base()`. ORM columns use `JSON` (not `JSONB`). There are
**no foreign keys** — relationships are by plain id columns.

There is no async repository layer and no `AsyncSession` in the live path.
An incremental async runway exists at `api/infrastructure/db_async.py`; the
first endpoint migrated to it is `routes/analytics/stats.py`. Treat async as a
migration in progress, endpoint by endpoint — not the default.

asyncpg gotcha (for migrated endpoints): asyncpg does **not** interpolate
`:params` inside SQL string literals the way psycopg2 did — use
`(:n * INTERVAL '1 day')`, never `INTERVAL ':n days'`.
```

Remove any "FK cascade", "GIN index", `create_async_engine`, or
"async-first repositories" claims.

- [ ] **Step 2: Verify**

Run:
```bash
cd /Users/mother/projects/apps/agentic
echo "-- forbidden (expect NO output) --"; grep -nE 'AsyncSession|create_async_engine|JSONB|FK cascade|GIN' api/infrastructure/database/CLAUDE.md
echo "-- truth --"; grep -nE 'synchronous|db_async|no foreign keys' api/infrastructure/database/CLAUDE.md
```
Expected: forbidden grep prints nothing; truth grep prints ≥1 line.

- [ ] **Step 3: Commit**

```bash
cd /Users/mother/projects/apps/agentic
git add api/infrastructure/database/CLAUDE.md
git commit -m "docs(truth): correct database doc to single sync engine + async runway"
```

---

### Task 5: Trim the external-APIs doc (`api/infrastructure/external_apis/CLAUDE.md`)

The current file is ~982 lines of aspirational detail. Cut it down to the real gateways.

**Files:**
- Modify: `api/infrastructure/external_apis/CLAUDE.md`

- [ ] **Step 1: Replace with a concise truthful version**

Replace the file body with a short doc describing only what exists:

```markdown
# external_apis/ — outbound service gateways

- `openai_gateway.py` — the **central** OpenAI access point (phase-0). New code
  calls OpenAI through this gateway, not the SDK directly.
- `openai_client.py` — legacy OpenAI client. Being superseded by the gateway;
  do not build new callers on it (removal is tracked as a dead-end candidate).
- `qdrant_client.py` — Qdrant vector DB client for semantic search/export.

No other external API clients are live here. Keep this doc short and factual;
do not document planned/aspirational clients.
```

- [ ] **Step 2: Verify the trim and the truth**

Run:
```bash
cd /Users/mother/projects/apps/agentic
echo "-- line count (expect well under 100) --"; wc -l api/infrastructure/external_apis/CLAUDE.md
echo "-- truth present --"; grep -nE 'openai_gateway|central|qdrant_client' api/infrastructure/external_apis/CLAUDE.md
```
Expected: line count is small (under ~100); truth grep prints ≥1 line.

- [ ] **Step 3: Commit**

```bash
cd /Users/mother/projects/apps/agentic
git add api/infrastructure/external_apis/CLAUDE.md
git commit -m "docs(truth): trim external_apis doc to the real OpenAI/Qdrant gateways"
```

---

### Task 6: Constrain the domain docs to media-only (`api/domain/entities/CLAUDE.md` + `api/domain/repositories/CLAUDE.md`)

**Files:**
- Modify: `api/domain/entities/CLAUDE.md`
- Modify: `api/domain/repositories/CLAUDE.md`

- [ ] **Step 1: Add the scope banner to both domain docs**

Insert this banner at the very top of **each** of the two files (right under the H1):

```markdown
> **Scope: media vertical only.** `domain/` is **not** a general-purpose layer.
> The only live consumer is the media path
> (`routes/media.py` → `infrastructure/services/media_service.py` →
> `domain.entities.media` + `domain.value_objects.visibility` +
> `domain.repositories.media_repository`). Do not add non-media entities or
> repositories here, and do not treat this as evidence of Clean Architecture —
> the general domain/application/presentation layers were removed.
```

- [ ] **Step 2: Strip general-layer framing**

In both files, remove any text presenting `domain/` as a general entities or
repository layer for messages/conversations/classifications (those repositories
do not exist in the live code).

- [ ] **Step 3: Verify**

Run:
```bash
cd /Users/mother/projects/apps/agentic
echo "-- both files carry the media-only banner --"
grep -nE 'media vertical only' api/domain/entities/CLAUDE.md api/domain/repositories/CLAUDE.md
echo "-- forbidden general-layer claims (expect NO output) --"
grep -nE 'message_repository|conversation_repository|classification_repository' api/domain/entities/CLAUDE.md api/domain/repositories/CLAUDE.md
```
Expected: the banner grep prints a line for each file; the forbidden grep prints nothing.

- [ ] **Step 4: Commit**

```bash
cd /Users/mother/projects/apps/agentic
git add api/domain/entities/CLAUDE.md api/domain/repositories/CLAUDE.md
git commit -m "docs(truth): constrain domain docs to the media vertical"
```

---

## Done criteria (whole plan)

- [ ] No `CLAUDE.md` under `docs/` or `api/` presents Clean Architecture
      (`presentation/`/`application/`/`use_cases`/`controllers`/`dto`), `agentic-ui/`,
      `intelligent_linker`, `async-first`, `AsyncSession`, or `JSONB` as current.
- [ ] `docs/CLAUDE.md` carries the one-paragraph architecture summary and the
      single phase-numbering map; `PHASE1_COMPLETE.md` is relabelled Cost/Perf.
- [ ] `routes/` and `apps/` docs describe the registry + procedural service layer
      with the real module lists.
- [ ] `database` doc describes one synchronous engine + incremental async runway;
      `external_apis` doc is trimmed to the real gateways.
- [ ] Both `domain/` docs are scoped media-only.
- [ ] No `.py` file changed; no file deleted. `git diff --name-only main...HEAD`
      shows only `*.md` under `docs/` and `api/`.
```
