# Refactor Phase 1 — Cut Dead Ends & Restore Documentation Truth

- **Date:** 2026-06-19
- **Status:** Implemented (2026-06/07; doc-truth pass `b6823b7`…`f78e7e3`, backend
  dead-end removal merged `b1eb65d`, frontend dead-code removal 2026-08-03).
  The Refactor track's phase-1 is **complete** — see `docs/CLAUDE.md` → "Phase numbering".
- **Track:** Refactor (phase-0 done → **phase-1 = this**)
- **Branch:** `refactor/perf` (current)
- **Behavior change:** None. This is a cleanup + documentation-honesty pass.

---

## 1. Context & Problem

The `api/` backend is hard for a human to understand — not because it lacks
architecture, but because it is the **aftermath of an abandoned one**. The team
built Clean Architecture here (domain / application / presentation layers, a DI
container, async repositories), judged it over-engineered, and deliberately tore
most of it back out. The documentation was never updated, so the docs now
describe a system that does not exist.

Three concrete sources of confusion ("Wirrungen"):

### 1.1 Three contradictory "Phase 1"s

| "Phase 1" | Location | Claims | Reality |
| --- | --- | --- | --- |
| Clustering Optimization | `docs/PHASE1_COMPLETE.md` | Cost −99%, clustering removed from `create_message` | ✅ True — but it is a **cost/perf track**, unrelated to architecture |
| Clean-Architecture Foundation | `docs/CLAUDE.md` | "Domain / Application / Presentation ✅ Complete" | ❌ **Fiction** — `application/` and `presentation/` do not exist on disk |
| Refactor phase-1 | branch `refactor/phase-0`, team intent | dead ends removed, simple structure | 🎯 The **real, live track** — this document |

A reader cannot tell which "Phase 1" any sentence refers to.

### 1.2 Documentation describes code that does not exist

- `docs/CLAUDE.md` renders `presentation/`, `application/`, `use_cases/`,
  `controllers/`, `dto/` as "✅ implemented". None exist.
- It references the frontend as `agentic-ui/`; the real directory is `frontend/`.
- It references `apps/intelligent_linker.py`; no such file exists.
- `api/CLAUDE.md` (447 lines) paints the full Clean-Architecture directory tree
  as the structure — pure aspiration.
- Across `api/`, **7 `CLAUDE.md` files (~4,150 lines)** describe async
  repositories, FK cascades, GIN indexes, a DI container, and `AsyncSession`
  usage — none of which is the running code.

### 1.3 Duplicated "production_" modules

The media vertical carries parallel `production_*` variants alongside the live
modules, with no signpost for which is wired in. This is dead-looking weight
that makes the one live path hard to find.

### 1.4 What is actually running

The live app is **fat route controllers calling procedural service modules over
a single synchronous SQLAlchemy engine**:

- `routes/*.py` — HTTP controllers, several very large
  (`bulk_import.py` 1343 LOC, `messages.py` 1295, `analytics/analytics.py` 792,
  `media.py` 678, `memory.py` 604).
- `apps/*.py` — procedural ML / AI / business modules
  (`dynamic_clustering.py` 1105, `chatgpt_parser.py` 814, …).
- `models.py` — one synchronous engine, ORM models, **no foreign keys, plain
  JSON (not JSONB)**.
- `main.py` — a fail-fast router registry (`_register_routers`), product of
  the phase-0 refactor.
- `domain/` survives **only** for the media vertical.

---

## 2. Goals

1. Make the documentation tell the truth about the running architecture so a
   human (and an agent) can understand the code from the docs again.
2. Inventory every dead end and duplicate with a verified status, so removal is
   a safe, mechanical follow-up.
3. Establish **one** phase-numbering scheme and remove the collision.
4. Write down the simple, honest target structure as the canonical reference.

## 3. Non-Goals (scope fences)

- ❌ **No Clean Architecture.** The team rejected it as over-engineered; we stay
  with that decision. No new entities/use-cases/repositories/DI ceremony.
- ❌ **No behavior change.** Pure cleanup + documentation.
- ❌ **No deletions in this round.** Dead ends are *inventoried* here; removal is
  a separate, reviewed follow-up step.
- ❌ **No breaking up the fat controllers.** Extracting a service seam out of
  `bulk_import.py` / `messages.py` is a *later* refactor phase, explicitly out of
  scope for phase-1.
- ❌ **No touching the live media vertical** beyond documentation.

---

## 4. Target Architecture (the honest, simple structure to document as truth)

```
api/
  main.py          # app factory + fail-fast router registry (phase-0)
  models.py        # ONE synchronous SQLAlchemy engine; ORM models (no FKs, plain JSON)
  schemas.py       # Pydantic request/response models
  config.py        # env configuration
  routes/          # HTTP layer: one controller module per feature
    analytics/     #   analytics sub-routers
  apps/            # procedural service modules (ML / AI / business) = the "service layer"
  infrastructure/  # technical concerns: db engine + async runway, openai_gateway,
                   #   qdrant, cache, ml embedders, media services
  domain/          # ONLY the media vertical (entities / value_objects / repository)
                   #   — NOT a general-purpose layer
  core/            # exceptions + media_settings  (container.py = legacy/gutted)
  middleware/ utils/ scripts/ alembic/
```

**Layering rule (simple, two-hop):**
`routes/` (controllers) → `apps/` (procedural services) and/or `infrastructure/`
(technical gateways). The `domain/` package is **media-only**; nothing else
should import it. No dependency-injection container, use-case objects, or
repository interfaces are expected outside the media vertical.

**Async note:** the engine is synchronous today; an incremental async runway
exists (`infrastructure/db_async.py`, first migrated module
`routes/analytics/stats.py`). Docs should describe this as *incremental
migration in progress*, not as "async-first" (which the current docs falsely
claim).

---

## 5. Dead-End Inventory

Verified via static importer analysis on 2026-06-19. Status legend:
**DEAD** = 0 live importers, safe to remove after review ·
**VERIFY** = duplicate-suspect, must confirm liveness before any action ·
**LIVE** = keep, do not touch.

### 5.1 Confirmed dead (remove in follow-up)

| Path | Evidence | Status |
| --- | --- | --- |
| `api/core/settings.py` | 0 live importers (only dead modules reference it) | **REMOVED** (2026-07 dead-end-removal pass) |
| `api/core/media_dependencies.py` | 0 live importers | **REMOVED** (2026-07 dead-end-removal pass) |
| `api/routes/messages.py.bak` | backup file | **REMOVED** (2026-07 dead-end-removal pass) |
| `api/routes/messages.py.bak2` | backup file | **REMOVED** (2026-07 dead-end-removal pass) |
| `api/routes/kb_hooks.py` | 0 importers, defines no router, not in `_ROUTE_REGISTRY` | **REMOVED** (2026-07 dead-end-removal pass) |
| `api/routes/analytics/classifications.py` | imported only by routes/__init__.py (line 11), router never registered in _ROUTE_REGISTRY — removal must also prune that import | **REMOVED** (2026-07 dead-end-removal pass) |
| `api/routes/analytics/status.py` | imported only by routes/__init__.py (line 13), router never registered in _ROUTE_REGISTRY — removal must also prune that import | **REMOVED** (2026-07 dead-end-removal pass) |
| `api/routes/analytics/suggest_tags.py` | imported only by routes/__init__.py (line 14), router never registered in _ROUTE_REGISTRY — removal must also prune that import | **REMOVED** (2026-07 dead-end-removal pass) |

> Note: `core/settings.py` and `core/media_dependencies.py` *do* reference
> media services/repos, but they are themselves unreferenced — dead pointing at
> live. Removing them does not affect the live media path.

### 5.2 Duplicate-suspects (verify, do NOT blind-delete)

The live media path is `routes/media.py` →
`infrastructure/services/media_service.py` (confirmed: `routes/media.py:16`
imports `MediaService` from there, **not** the `production_` variant). The
parallel `production_*` modules are referenced only by dead code, integration
tests, and `infrastructure/services/media_token_renderer.py`.

| Live module | Duplicate-suspect | Referenced by | Status |
| --- | --- | --- | --- |
| `infrastructure/services/media_service.py` | `…/production_media_service.py` | `media_dependencies.py` (dead), `media_token_renderer.py`, `test_media_integration.py` | **REMOVED** (2026-07: renderer was test-only → cluster dead) |
| `infrastructure/database/repositories/media_repository.py` | `…/database/production_media_repository.py` | `media_dependencies.py` (dead), `media_token_renderer.py`, `test_media_integration.py` | **REMOVED** (2026-07: renderer was test-only → cluster dead) |
| `infrastructure/services/storage_adapters.py` | `…/production_storage_adapters.py` | — (confirm) | **REMOVED** (2026-07: 0 live importers) |
| `infrastructure/external_apis/openai_gateway.py` (new central) | `…/external_apis/openai_client.py` (legacy) | confirm importers | **RESOLVED — LIVE, keep** (10 live importers incl. main.py; consolidation onto openai_gateway is a later phase) |

**Verification gate before removing any VERIFY item:** confirm whether
`infrastructure/services/media_token_renderer.py` is itself live (imported by a
registered router). If `media_token_renderer` is dead, the whole `production_*`
cluster collapses to dead. If it is live, the `production_*` variants stay and
the *non-production* ones may be the duplicates — resolve direction before
touching anything.

> **Gate answer (2026-07-03):** `media_token_renderer.py` was imported only by
> `tests/test_media_integration.py` and `tests/run_tests.py` → the entire
> `production_*` cluster was dead and has been removed. See
> `2026-07-03-refactor-phase-1-dead-end-removal-design.md`.

### 5.3 Live — keep, do not touch

| Path | Live importers |
| --- | --- |
| `api/core/exceptions.py` | 8 |
| ~~`api/core/media_settings.py`~~ | correction 2026-07: both counted importers (`core/settings.py`, `core/media_dependencies.py`) were themselves in §5.1 — **REMOVED** in the dead-end pass |
| `api/core/container.py` | 2 since the 2026-07 pass (`main.py`, `routes/analytics/qdrant_export.py`) — legacy/gutted DI; keep, verify before any change |
| `api/domain/entities/media.py`, `…/value_objects/visibility.py` | media vertical (live via `media_service`); the abstract `…/repositories/media_repository.py` had only dead implementors — **REMOVED** in the 2026-07 pass |

---

## 6. Documentation Truth Pass

Rewrite the misleading docs to describe Section 4 (the real structure). Each
doc's target intent:

| Doc | Change |
| --- | --- |
| `docs/CLAUDE.md` | Remove Clean-Arch "Phase 1 ✅" claim and the layer diagram; replace with the routes→apps-on-sync-engine reality. Fix `agentic-ui/`→`frontend/`. Drop references to non-existent files (`intelligent_linker.py`, controllers, use_cases, dto). |
| `api/CLAUDE.md` | Replace the Clean-Architecture directory tree with the Section 4 structure + layering rule. State explicitly the layers were intentionally removed. |
| `api/routes/CLAUDE.md` | Align to reality: controllers per feature, the `_register_routers` registry, current largest files. |
| `api/apps/CLAUDE.md` | Describe `apps/` as the procedural service layer; list the real modules. |
| `api/infrastructure/database/CLAUDE.md` | Replace async-repository / FK-cascade / GIN claims with the single synchronous engine + incremental async runway reality. |
| `api/infrastructure/external_apis/CLAUDE.md` (982 lines) | Trim to the real OpenAI/Qdrant gateways; mark `openai_gateway.py` as the central one. |
| `api/domain/entities/CLAUDE.md`, `api/domain/repositories/CLAUDE.md` | Constrain scope explicitly to "media vertical only — `domain/` is not a general layer." |

Add a short "Architecture in one paragraph" header to `docs/CLAUDE.md` and
`api/CLAUDE.md` so the truth is the first thing a reader sees.

---

## 7. Phase-Naming Disambiguation

Adopt **one** numbered track and relabel the rest:

- **Refactor track (the numbered one):** `phase-0` = done (fail-fast router
  registry, env CORS, central OpenAI gateway, dead message/conversation slice
  removed, single env-configured engine, async runway). **`phase-1` = this**
  (cut dead ends + doc truth + simple structure).
- **`docs/PHASE1_COMPLETE.md`:** relabel as a **Cost/Perf Optimization** track
  with its own non-conflicting headings (its phases 2–4 stay, renamed to e.g.
  "Cost/Perf step 2…"). It is no longer "Phase 1".
- **Clean-Architecture "Phase 1 ✅ Complete":** delete the claim entirely; it
  describes work that was reverted.

Capture this mapping in `docs/CLAUDE.md` so the numbering is unambiguous.

---

## 8. Sequencing

1. **This document** — design, reviewed by user.
2. **Doc-truth pass** — rewrite the docs in Section 6 (no code behavior change).
3. **Removal follow-up** *(separate, reviewed)* — run the Section 5.2
   verification gate, then delete confirmed-dead files (5.1) and resolved
   duplicates.

Steps 2 and 3 each get their own implementation plan via `writing-plans`. This
round produces the spec; per the agreed scope, code deletions wait for review.

---

## 9. Risks & Mitigations

| Risk | Mitigation |
| --- | --- |
| Deleting a `production_*` module that is actually the live one | Section 5.2 verification gate; confirm `media_token_renderer` liveness first |
| Docs drift again after rewrite | Keep the "Architecture in one paragraph" header authoritative and short; prefer fewer, truthful lines over large aspirational trees |
| Scope creep into controller refactor | Section 3 non-goals; controller decomposition is a later phase |
| Memory/CLAUDE.md says X but code changed | Always verify against live code, not docs (this is why 5.x is importer-verified) |

---

## 10. Acceptance Criteria

- [ ] Docs in Section 6 describe the real structure; no references to
      `presentation/`, `application/`, `use_cases/`, `controllers/`, `dto/`,
      `agentic-ui/`, or `intelligent_linker.py` remain as "current".
- [ ] Exactly one numbered phase track exists; the three-way "Phase 1"
      collision is resolved and documented.
- [ ] Dead-end inventory (Section 5) is complete with verified status for every
      listed path.
- [ ] No code behavior changed; no files deleted in this round.
- [ ] The simple target structure (Section 4) is recorded as the canonical
      reference.
