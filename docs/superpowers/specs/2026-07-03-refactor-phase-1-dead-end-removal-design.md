# Refactor Phase 1 — Dead-End Removal Pass

- **Date:** 2026-07-03
- **Status:** Implemented (2026-07, branch refactor/dead-end-removal)
- **Track:** Refactor phase-1 (the removal follow-up promised in
  `2026-06-19-refactor-phase-1-cut-dead-ends-and-doc-truth-design.md` §8 step 3)
- **Branch:** `main` (current)
- **Behavior change:** None intended. The live route surface (102 OpenAPI
  paths), all live imports, and all passing tests must be identical before and
  after. Deletions touch only files with zero live importers.

---

## 1. Context

Phase-1 so far has been documentation-only: the doc-truth pass (heads) and the
doc-body truth pass are done and merged to `main`. What remains is the one
code-touching chunk: **deleting the inventoried dead ends**. The 2026-06-19
spec deliberately gated deletions behind (a) a reviewed follow-up spec — this
document — and (b) the §5.2 verification gate for the media duplicates.

A fresh importer sweep (2026-07-03, verified against the working tree and the
live container's `/openapi.json`) re-confirmed the §5.1 inventory **and
resolved the §5.2 gate**. It also surfaced three second-order dead files and
two dead test artifacts that the 2026-06-19 analysis missed or misclassified.

## 2. The §5.2 verification gate — resolved

The gate question was: *is `infrastructure/services/media_token_renderer.py`
live (imported by a registered router)?*

**Answer: no.** Its only importers are `tests/test_media_integration.py` and
`tests/run_tests.py` (a runner script exclusively for that test). Therefore,
per the gate's own logic, **the whole `production_*` cluster collapses to
dead**:

| Module | Importers found (2026-07-03) | Verdict |
| --- | --- | --- |
| `infrastructure/services/media_token_renderer.py` | tests only | **DEAD** |
| `infrastructure/services/production_media_service.py` | `media_dependencies.py` (dead), `media_token_renderer.py` (dead), tests | **DEAD** |
| `infrastructure/services/production_storage_adapters.py` | `media_dependencies.py` (dead), `production_media_service.py` (dead), tests | **DEAD** |
| `infrastructure/database/production_media_repository.py` | `media_dependencies.py` (dead), `media_token_renderer.py` (dead), tests | **DEAD** |
| `infrastructure/external_apis/openai_client.py` | **10 live files** incl. `main.py`, `routes/deep_analysis.py`, `routes/analytics/analytics.py`, 5 `apps/` modules | **LIVE — keep** |
| `infrastructure/services/storage_adapters.py` | `routes/media.py`, `media_service.py`, `tests/test_media.py` | **LIVE — keep** |
| `infrastructure/services/media_service.py` | `routes/media.py` (registered) | **LIVE — keep** |

`openai_client.py` resolves the last §5.2 row in the *keep* direction: it is
the legacy-but-live client. Consolidating its 10 callers onto
`openai_gateway.py` is a behavior-touching refactor for a later phase, not a
deletion.

**The live media path, fully traced:** `routes/media.py` (registered, prefix
`/api/media`) → `MediaService` (`infrastructure/services/media_service.py`) +
`LocalStorageAdapter` (`infrastructure/services/storage_adapters.py`) →
`domain/entities/media.py` + `domain/value_objects/visibility.py`, with
persistence through the ORM models in root `models.py` directly
(`from models import get_db, Media, MediaRendition` in the route). **No
repository class is on the live path.**

## 3. Second-order dead (new findings, not in the 2026-06-19 inventory)

Once the first-order dead files fall, three more files have zero importers.
The 2026-06-19 spec listed one of them as LIVE because it counted importers
without checking whether the importers were themselves dead:

| Path | Evidence | Note |
| --- | --- | --- |
| `core/media_settings.py` | importers: `core/settings.py` (dead), `core/media_dependencies.py` (dead), `tests/test_media_integration.py` (dead test) | §5.3 of the 2026-06-19 spec said "LIVE (2)" — both of those importers are in the §5.1 dead list. Dead-pointing-at-dead. |
| `infrastructure/database/repositories/media_repository.py` (`SQLMediaRepository`, 28K) | sole importer: `core/settings.py` (dead) | leaves `repositories/` empty except `__init__.py` → remove the directory |
| `domain/repositories/media_repository.py` (abstract interface) | sole importers: the two (dead) concrete repositories | last repository-interface remnant of the removed Clean Architecture; `domain/entities` and `domain/value_objects` stay (live via `media_service`). Remove the `domain/repositories/` directory incl. its `CLAUDE.md`. |

Two dead **test artifacts** must fall with the production cluster:

| Path | Evidence |
| --- | --- |
| `tests/test_media_integration.py` | Cannot even be collected today: imports `moto` (not installed in the api image) **and** `..application.use_cases.media_upload_usecase` — the `application/` package was deleted with the Clean-Architecture rollback. It exclusively tests the dead `production_*` cluster. No coverage is lost because it has never run in this codebase's current form. |
| `tests/run_tests.py` | Runner wrapper exclusively for `test_media_integration.py`. (Not to be confused with the live `api/scripts/run_tests.sh`, which stays.) |

## 4. Explicitly kept despite suspicion

| Path | Why it stays |
| --- | --- |
| `infrastructure/database/engine.py`, `session.py`, `models.py` | `alembic/env.py` imports `engine.Base`; `core/container.py` (live, gutted) references `engine`/`session` as DI provider strings. Entangled — classify as **VERIFY** for a later pass, do not touch now. |
| `infrastructure/external_apis/openai_client.py` | 10 live importers (see §2). |
| `core/container.py` | Live importers (`main.py`, `routes/analytics/qdrant_export.py`); documented as legacy/gutted. Note: after this pass its importer count drops by one (`media_dependencies.py` gone) — update the doc line that enumerates its importers. |
| `apps/kb_edge_builder.py` | Live (3+ importers: `routes/knowledge_graph.py`, `routes/messages.py`, `apps/kb_suggestion_service.py`). `kb_hooks.py`'s functions (`on_message_embedded` etc.) have **zero callers**, so deleting `kb_hooks.py` orphans nothing on this path. |

## 5. Removal plan

Five tasks. Tasks 1–3 are deletion tasks, each an independently revertable
commit, each verified by the full gate (§6) before committing; Task 4 is a
test-only repair, Task 5 the doc/inventory sync. Task ordering matters:
Task 2's first-order deletions are what make Task 3's targets zero-importer.

### Task 1 — §5.1 routes + core cluster (the reviewed inventory)

Delete:

- `api/core/settings.py` (0 importers)
- `api/core/media_dependencies.py` (0 importers; its `configure_media_dependencies()` has 0 callers)
- `api/routes/messages.py.bak`, `api/routes/messages.py.bak2`
- `api/routes/kb_hooks.py` (no router, 0 importers, 0 function callers)
- `api/routes/analytics/classifications.py`
- `api/routes/analytics/status.py`
- `api/routes/analytics/suggest_tags.py`

Edit `api/routes/__init__.py`:

- **Must:** remove the three dead imports (lines 11, 13, 14:
  `classifications`, `status`, `suggest_tags`) — without this the package
  import breaks at startup and every required router fails.
- **Should (same file, zero users verified):** the remaining re-exports
  (`analytics_router`, `clusters_router`, `conversations_router`,
  `messages_router`) and `__all__` also have zero external users — reduce the
  file to its docstring. If review prefers minimal touch, prune only the three
  dead lines. **Default for the plan: reduce to docstring.**

### Task 2 — resolved §5.2 production cluster + its dead tests

Delete:

- `api/infrastructure/services/production_media_service.py`
- `api/infrastructure/services/production_storage_adapters.py`
- `api/infrastructure/services/media_token_renderer.py`
- `api/infrastructure/database/production_media_repository.py`
- `api/tests/test_media_integration.py`
- `api/tests/run_tests.py`

### Task 3 — second-order dead (droppable at review)

This task goes beyond the reviewed 2026-06-19 inventory; it is isolated so it
can be struck from the spec without affecting Tasks 1–2.

Delete:

- `api/core/media_settings.py`
- `api/infrastructure/database/repositories/` (whole directory:
  `media_repository.py` + `__init__.py`)
- `api/domain/repositories/` (whole directory: `media_repository.py`,
  `__init__.py`, `CLAUDE.md`)

Pre-deletion gate for Task 3: re-run the importer grep for each target *after*
Tasks 1–2 land, and confirm zero importers remain. If any new importer
appeared, stop and reclassify.

### Task 4 — repair `tests/test_media.py` collection (test-only fix)

`tests/test_media.py` tests the **live** media path but fails collection with
`ModuleNotFoundError: No module named 'api'` — it uses `from api.domain...`
/ `from api.infrastructure...` prefixes that don't resolve inside the
container (where the api root is the working directory). Fix: strip the `api.`
prefix from its imports. Together with Task 2 this makes `pytest tests/`
collect cleanly for the first time — today the suite is interrupted by 2
collection errors, which also means the documented `scripts/run_tests.sh all`
path is broken.

If any repaired test then fails for pre-existing reasons, mark it
`xfail`/`skip` with a reason rather than fixing product code — this pass stays
behavior-preserving. Report such cases in the PR description.

### Task 5 — documentation + inventory sync

- Flip the removed rows in the 2026-06-19 spec §5.1/§5.2 from **DEAD**/
  **VERIFY** to **REMOVED (2026-07, this pass)**; record the §5.2 gate answer
  and the openai_client keep-decision; correct the §5.3 `media_settings`
  "LIVE (2)" row.
- Sweep the CLAUDE.md files for references to deleted files
  (`grep -rn 'production_media\|production_storage\|media_token_renderer\|media_settings\|media_dependencies\|kb_hooks\|core/settings' --include='CLAUDE.md' .`)
  and update: at minimum `api/CLAUDE.md` (container importer list, `core/`
  tree line "exceptions + media_settings"), `api/infrastructure/**` docs if
  they mention `production_*`, and `api/domain/repositories/CLAUDE.md` is
  deleted with its directory (Task 3).
- Mark this spec Implemented.

## 6. Verification gate (run after every task, before its commit)

```bash
# 1. App boots and the route surface is unchanged
docker compose restart api && sleep 5
curl -sf http://localhost:8000/health >/dev/null
curl -s http://localhost:8000/openapi.json | python3 -c \
  "import json,sys; print(len(json.load(sys.stdin)['paths']))"   # expect 102

# 2. Test suite: no collection errors, no new failures
docker compose exec -T api python -m pytest tests/ -q   # after Task 2+4: 0 errors

# 3. No dangling references to deleted modules. After intermediate tasks,
#    matches may only come from files scheduled for deletion in a LATER task
#    (they reference each other); after Task 3 the grep must be empty.
grep -rnE "kb_hooks|analytics\.(classifications|status|suggest_tags)|production_media|production_storage|media_token_renderer|media_dependencies|core\.settings|media_settings|SQLMediaRepository|domain\.repositories" \
  api --include="*.py" | grep -v __pycache__
```

Baseline recorded 2026-07-03: 102 OpenAPI paths; 72 tests collected with 2
pre-existing collection errors (`test_media.py`, `test_media_integration.py`).
Target end state: 102 paths, ≥72 tests collected, 0 collection errors, no new
failures. (Known constraint from the integration-test baseline: TestClient
runs BackgroundTasks in-process — keep the existing ML-pipeline opt-outs.)

## 7. Risks & mitigations

| Risk | Mitigation |
| --- | --- |
| `routes/__init__.py` prune missed → startup crash on package import | Verification step 1 (restart + `/health`) after Task 1; fail-fast registry crashes loudly by design |
| A deleted module is imported dynamically (string import) | Gate grep in §6 step 3 covers string occurrences, not just import statements; `container.py` provider strings were checked — they reference `infrastructure.database.*`, none of the deletion targets |
| Task 3 deletes something a concurrent change started using | Task 3's own pre-deletion re-grep after Tasks 1–2 land |
| Deleting `test_media_integration.py` loses S3 coverage | It never ran (missing `moto`, imports a nonexistent package); nothing green is lost. Live-path media coverage comes from `test_media.py`, repaired in Task 4 |
| `kb_hooks.py` contained wanted-someday logic | Content stays in git history; the live edge-building path (`apps/kb_edge_builder.py`) is untouched and has 3+ live importers |
| Docs drift (again) | Task 5 is part of the pass, not a follow-up |

## 8. Non-goals

- ❌ No consolidation of `openai_client.py` onto `openai_gateway.py` (live, 10 callers — later phase).
- ❌ No touching `infrastructure/database/{engine,session,models}.py` (alembic/container entanglement — VERIFY later).
- ❌ No product-code changes; test repairs limited to import paths and skip markers.
- ❌ No controller decomposition, no Clean Architecture, no new layers.

## 9. Acceptance criteria

- [ ] All Task 1–3 files are deleted (or Task 3 struck at review) and `git log` shows one revertable commit per task.
- [ ] `/openapi.json` path set identical to baseline (102 paths).
- [ ] `docker compose exec api python -m pytest tests/` → 0 collection errors, no new failures.
- [ ] Gate grep (§6 step 3) returns nothing.
- [ ] 2026-06-19 spec inventory updated (REMOVED flips, §5.2 answer, §5.3 correction); no CLAUDE.md references a deleted file.
- [ ] This spec marked Implemented.

## 10. Sequencing

1. **This document** — reviewed by user (spec-first).
2. **Implementation plan** via `writing-plans` (one task per §5 task).
3. Execution task-by-task, each with the §6 gate, on a feature branch → PR.
