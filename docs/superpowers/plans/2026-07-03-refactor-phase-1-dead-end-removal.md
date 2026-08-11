# Refactor Phase-1 Dead-End Removal Implementation Plan

> **STATUS: **COMPLETE (2026-07, PR #19, merged `b1eb65d`).** 20 dead backend files removed behind a 102-path contract gate.**
>
> The checkboxes below were never ticked — this project does not tick them.
> Do not treat the unchecked boxes as remaining work. The code is the record.

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Delete the 15 verified-dead files (plus 2 dead test artifacts) inventoried and gate-resolved in the source spec, without changing the live route surface or any live import.

**Architecture:** Pure deletion pass in three staged, independently revertable commits (first-order §5.1 inventory → resolved production_* media cluster → second-order dead), followed by a test-only repair that makes `pytest tests/` collect cleanly for the first time, and a doc/inventory sync. Every deletion commit passes the same verification gate: app boots, `/openapi.json` has exactly 102 paths, test suite green, reference-grep clean.

**Tech Stack:** Python/FastAPI in Docker Compose; pytest inside the `api` container; git/gh.

**Source spec:** `docs/superpowers/specs/2026-07-03-refactor-phase-1-dead-end-removal-design.md` (approved: full cut incl. second-order; `routes/__init__.py` reduced to docstring).

## Global Constraints

- **Behavior-preserving.** The live route surface must stay identical: `/openapi.json` has exactly **102 paths** before and after every task. No live import may break.
- **Delete only what a task lists.** Do NOT touch `infrastructure/database/engine.py`, `session.py`, or `infrastructure/database/models.py` (alembic imports `engine.Base`; `container.py` references them as DI strings). Do NOT touch `infrastructure/external_apis/openai_client.py` (10 live importers).
- **No product-code changes.** The only non-deletion code edits are `api/routes/__init__.py` (Task 2) and `api/tests/test_media.py` (Task 5). If a repaired test fails for pre-existing reasons, mark it `xfail`/`skip` with a reason — never "fix" product code to make it pass.
- **All commands run from** `/Users/mother/projects/apps/agentic`. Tests run inside Docker: `docker compose exec -T api python -m pytest …`. Ignore the api container's "unhealthy" status in `docker compose ps` — it is a known-cosmetic healthcheck bug; trust `curl /health` instead.
- **Do not remove the existing ML-pipeline opt-outs in tests** (TestClient runs BackgroundTasks in-process; without the opt-outs the ML pipeline OOM-kills pytest).
- **Repo artifacts stay English.** Commit messages end with `Co-Authored-By: Claude Fable 5 <noreply@anthropic.com>`.

---

### Task 1: Branch + record the baseline

**Files:** none created; baseline numbers are recorded in the task log/PR description.

**Interfaces:**
- Produces: branch `refactor/dead-end-removal`; the baseline numbers (102 paths; test counts) every later gate compares against.

- [ ] **Step 1: Create the feature branch**

```bash
cd /Users/mother/projects/apps/agentic
git checkout -b refactor/dead-end-removal
```

- [ ] **Step 2: Record the OpenAPI baseline**

```bash
curl -s http://localhost:8000/openapi.json | python3 -c \
  "import json,sys; print(len(json.load(sys.stdin)['paths']))"
```
Expected: `102`. If not 102, STOP — the baseline drifted since 2026-07-03; re-verify against the spec before deleting anything.

- [ ] **Step 3: Record the pytest baseline (excluding the two known collection-broken files)**

```bash
docker compose exec -T api python -m pytest tests/ \
  --ignore=tests/test_media.py --ignore=tests/test_media_integration.py -q 2>&1 | tail -3
```
Expected: 72 collected, **0 failed** (a mix of passed/skipped is fine). Write down the exact `N passed, M skipped` line — it is the reference for every later gate. If anything FAILS here, STOP: the suite is not at its green baseline and deletions must not proceed on a red base.

---

### Task 2: Delete the §5.1 inventory (8 files) + reduce `routes/__init__.py` to a docstring

**Files:**
- Delete: `api/core/settings.py`, `api/core/media_dependencies.py`, `api/routes/messages.py.bak`, `api/routes/messages.py.bak2`, `api/routes/kb_hooks.py`, `api/routes/analytics/classifications.py`, `api/routes/analytics/status.py`, `api/routes/analytics/suggest_tags.py`
- Modify: `api/routes/__init__.py` (replace entire content)

**Interfaces:**
- Consumes: baseline numbers from Task 1.
- Produces: a `routes` package whose `__init__.py` imports nothing (later tasks and the app rely on routers being imported ONLY via `_ROUTE_REGISTRY` module paths in `api/main.py`).

- [ ] **Step 1: Delete the 8 files (all git-tracked, incl. the `.bak`s)**

```bash
git rm api/core/settings.py api/core/media_dependencies.py \
  api/routes/messages.py.bak api/routes/messages.py.bak2 \
  api/routes/kb_hooks.py \
  api/routes/analytics/classifications.py \
  api/routes/analytics/status.py \
  api/routes/analytics/suggest_tags.py
```

- [ ] **Step 2: Replace `api/routes/__init__.py` entirely with a docstring**

The current file imports the three deleted modules (lines 11/13/14) — without this step the `routes` package import crashes app startup. The remaining re-exports have zero external users (verified 2026-07-03), so the approved default is docstring-only:

```python
"""
Routes package for the Agentic Knowledge API.

Modules in this package are HTTP controllers. They are registered
exclusively through the fail-fast _ROUTE_REGISTRY in api/main.py;
this package intentionally re-exports nothing — import routers via
their full module path.
"""
```

- [ ] **Step 3: Reference-grep for the deleted modules (expect NO output)**

```bash
grep -rnE "kb_hooks|analytics\.(classifications|status|suggest_tags)|core\.settings|media_dependencies|from routes import|classifications_router|status_router|suggest_tags_router" \
  api --include="*.py" | grep -v __pycache__
```
Expected: no output. (Note: a bare `analytics.status`-style grep can false-positive on unrelated words — if you get a hit, read the line before panicking; only actual imports/usages of the deleted modules count.)

- [ ] **Step 4: Clear stale bytecode, restart, health-check**

```bash
docker compose exec -T api sh -c 'find . -name "__pycache__" -type d -prune -exec rm -rf {} + 2>/dev/null; true'
docker compose restart api
curl -sf --retry 15 --retry-delay 2 --retry-all-errors http://localhost:8000/health >/dev/null && echo HEALTHY
```
Expected: `HEALTHY`. If the container crash-loops, the `routes/__init__.py` prune was missed/wrong — check `docker compose logs api | tail -30` for the failing import.

- [ ] **Step 5: OpenAPI unchanged + tests at baseline**

```bash
curl -s http://localhost:8000/openapi.json | python3 -c \
  "import json,sys; print(len(json.load(sys.stdin)['paths']))"
docker compose exec -T api python -m pytest tests/ \
  --ignore=tests/test_media.py --ignore=tests/test_media_integration.py -q 2>&1 | tail -3
```
Expected: `102`; same `N passed, M skipped` as the Task 1 baseline.

- [ ] **Step 6: Commit**

```bash
git add api/routes/__init__.py   # the deletions are already staged by git rm
git status --porcelain           # verify: ONLY the 8 deletions + routes/__init__.py are staged;
                                 # .claude/settings.local.json etc. must stay unstaged
git commit -m "refactor(dead-ends): remove §5.1 dead route/core modules and .bak files

All eight files verified 0-live-importer (spec 2026-07-03 §5 Task 1).
routes/__init__.py reduced to docstring: its re-exports had zero
external users and three of its imports pointed at the deleted modules.

Co-Authored-By: Claude Fable 5 <noreply@anthropic.com>"
```

---

### Task 3: Delete the resolved production_* media cluster + its dead tests (6 files)

**Files:**
- Delete: `api/infrastructure/services/production_media_service.py`, `api/infrastructure/services/production_storage_adapters.py`, `api/infrastructure/services/media_token_renderer.py`, `api/infrastructure/database/production_media_repository.py`, `api/tests/test_media_integration.py`, `api/tests/run_tests.py`

**Interfaces:**
- Consumes: Task 2 must be committed first (it removed `media_dependencies.py`, one of this cluster's importers).
- Produces: the preconditions for Task 4's zero-importer gate; one of the two pytest collection errors disappears.

- [ ] **Step 1: Delete the 6 files**

```bash
git rm api/infrastructure/services/production_media_service.py \
  api/infrastructure/services/production_storage_adapters.py \
  api/infrastructure/services/media_token_renderer.py \
  api/infrastructure/database/production_media_repository.py \
  api/tests/test_media_integration.py \
  api/tests/run_tests.py
```

(`tests/run_tests.py` was the runner exclusively for `test_media_integration.py`. Do NOT confuse it with `api/scripts/run_tests.sh`, which is live and stays.)

- [ ] **Step 2: Reference-grep (expect NO output)**

```bash
grep -rnE "production_media|production_storage|media_token_renderer|MediaTokenRenderer|ProductionMedia|ProductionStorage" \
  api --include="*.py" | grep -v __pycache__
```
Expected: no output.

- [ ] **Step 3: Restart, health, OpenAPI, tests**

```bash
docker compose restart api
curl -sf --retry 15 --retry-delay 2 --retry-all-errors http://localhost:8000/health >/dev/null && echo HEALTHY
curl -s http://localhost:8000/openapi.json | python3 -c \
  "import json,sys; print(len(json.load(sys.stdin)['paths']))"
docker compose exec -T api python -m pytest tests/ --ignore=tests/test_media.py -q 2>&1 | tail -3
```
Expected: `HEALTHY`; `102`; same `N passed, M skipped` as baseline (note the pytest command now ignores only `test_media.py` — the other broken file no longer exists).

- [ ] **Step 4: Commit**

```bash
# git rm already staged everything this task changes — do NOT `git add -A`
# (it would sweep up unrelated local files like .claude/settings.local.json)
git commit -m "refactor(dead-ends): remove dead production_* media cluster and its never-run tests

§5.2 gate answer (spec 2026-07-03 §2): media_token_renderer was
imported only by tests, so the whole cluster is dead. The deleted
integration test could not even be collected (missing moto, imports
the removed application/ package). The live media path
(routes/media.py -> media_service.py -> storage_adapters.py) is
untouched.

Co-Authored-By: Claude Fable 5 <noreply@anthropic.com>"
```

---

### Task 4: Delete the second-order dead (media_settings + both repository remnants)

**Files:**
- Delete: `api/core/media_settings.py`
- Delete (whole directories): `api/infrastructure/database/repositories/` (`media_repository.py`, `__init__.py`), `api/domain/repositories/` (`media_repository.py`, `__init__.py`, `CLAUDE.md`)

**Interfaces:**
- Consumes: Tasks 2 and 3 committed — they removed every importer of these targets.
- Produces: a fully clean tree; the state Task 6's doc sync describes.

- [ ] **Step 1: MANDATORY pre-deletion gate — re-verify zero importers (expect NO output)**

```bash
grep -rnE "media_settings|MediaStorageSettings|SQLMediaRepository|repositories\.media_repository|domain\.repositories|database\.repositories" \
  api --include="*.py" | grep -v __pycache__ \
  | grep -vE "api/(core/media_settings\.py|infrastructure/database/repositories/|domain/repositories/)"
```
(The final `grep -v` excludes the deletion targets themselves — they self-match and reference each other; only importers *outside* the targets matter.)

Expected: no output. **If ANY line prints, STOP — do not delete.** A new importer appeared since 2026-07-03; reclassify that target in the spec instead.

- [ ] **Step 2: Delete**

```bash
git rm api/core/media_settings.py
git rm -r api/infrastructure/database/repositories api/domain/repositories
```

- [ ] **Step 3: Restart, health, OpenAPI, tests**

```bash
docker compose restart api
curl -sf --retry 15 --retry-delay 2 --retry-all-errors http://localhost:8000/health >/dev/null && echo HEALTHY
curl -s http://localhost:8000/openapi.json | python3 -c \
  "import json,sys; print(len(json.load(sys.stdin)['paths']))"
docker compose exec -T api python -m pytest tests/ --ignore=tests/test_media.py -q 2>&1 | tail -3
```
Expected: `HEALTHY`; `102`; baseline `N passed, M skipped`.

- [ ] **Step 4: Commit**

```bash
# git rm already staged everything this task changes — do NOT `git add -A`
git commit -m "refactor(dead-ends): remove second-order dead media settings and repository remnants

media_settings' only importers were themselves in the §5.1 dead list
(the 2026-06-19 spec's 'LIVE (2)' row counted dead importers);
SQLMediaRepository's sole importer was the deleted core/settings.py;
the domain repository interface had only those two dead implementors.
The live media path persists through the ORM models in root models.py
and uses no repository layer.

Co-Authored-By: Claude Fable 5 <noreply@anthropic.com>"
```

---

### Task 5: Repair `tests/test_media.py` so the full suite collects cleanly

**Files:**
- Modify: `api/tests/test_media.py` (imports at lines 14–18; delete class `TestMediaUploadUseCase` at lines ~341–412)

**Interfaces:**
- Consumes: nothing from Tasks 2–4 (the file tests the live media path).
- Produces: `pytest tests/` with **zero collection errors** — the gate Task 6 and the PR rely on.

- [ ] **Step 1: Fix the imports**

The file currently fails collection with `ModuleNotFoundError: No module named 'api'` — inside the container the api root IS the working directory, so the `api.` prefix must go. Line 18 additionally imports the `application/` package deleted with the Clean-Architecture rollback, so it is removed outright. Replace:

```python
from api.domain.entities.media import Media, MediaRendition
from api.domain.value_objects.visibility import Visibility
from api.infrastructure.services.media_service import MediaService, guess_mime_type
from api.infrastructure.services.storage_adapters import LocalStorageAdapter
from api.application.use_cases.media_upload_usecase import MediaUploadUseCase, MediaUploadRequest
```

with:

```python
from domain.entities.media import Media, MediaRendition
from domain.value_objects.visibility import Visibility
from infrastructure.services.media_service import MediaService, guess_mime_type
from infrastructure.services.storage_adapters import LocalStorageAdapter
```

- [ ] **Step 2: Delete the tests of the deleted use case**

Delete the entire `class TestMediaUploadUseCase:` block — from the line `class TestMediaUploadUseCase:` (around line 341) down to, but not including, the line `def create_test_image_data() -> bytes:` (around line 415). It instantiates `MediaUploadUseCase`/`MediaUploadRequest`, which no longer exist anywhere in the codebase. Leave everything else (the entity/value-object/adapter/service test classes and the bottom fixtures) untouched.

- [ ] **Step 3: Run the repaired file**

```bash
docker compose exec -T api python -m pytest tests/test_media.py -q 2>&1 | tail -5
```
Expected: collection succeeds (no `ModuleNotFoundError`), tests run. If individual tests FAIL for pre-existing reasons (these tests have never run in this codebase's current form), mark each failing test — not the whole file — like this, and note it for the PR description:

```python
@pytest.mark.xfail(reason="pre-existing: never ran since Clean-Arch rollback; product code out of scope for the dead-end pass")
```

- [ ] **Step 4: Full suite, no ignores — the first clean collection**

```bash
docker compose exec -T api python -m pytest tests/ -q 2>&1 | tail -3
```
Expected: **0 collection errors**; total collected ≥ 72 + the repaired tests; 0 unexpected failures (xfails/skips allowed).

- [ ] **Step 5: Commit**

```bash
git add api/tests/test_media.py
git commit -m "fix(tests): repair test_media.py imports; drop tests of deleted use case

Strips the api. import prefix that never resolved inside the container
and removes TestMediaUploadUseCase (its subject was deleted with the
Clean-Architecture rollback). pytest tests/ collects with zero errors
for the first time, which also un-breaks scripts/run_tests.sh all.

Co-Authored-By: Claude Fable 5 <noreply@anthropic.com>"
```

---

### Task 6: Sync the inventory + docs, mark the spec implemented

**Files:**
- Modify: `docs/superpowers/specs/2026-06-19-refactor-phase-1-cut-dead-ends-and-doc-truth-design.md` (§5.1 rows, §5.2 table + gate answer, §5.3 corrections)
- Modify: `api/CLAUDE.md` (2 lines), `api/domain/entities/CLAUDE.md` (1 bullet)
- Modify: `docs/superpowers/specs/2026-07-03-refactor-phase-1-dead-end-removal-design.md` (Status line)

**Interfaces:**
- Consumes: all deletions committed (Tasks 2–5).
- Produces: docs that match the tree; both specs closed out.

- [ ] **Step 1: Flip the 8 §5.1 rows to REMOVED**

In the 2026-06-19 spec, replace **all 8 occurrences** of the cell `| **DEAD** |` (they exist only in the §5.1 table) with:

```
| **REMOVED** (2026-07 dead-end-removal pass) |
```

- [ ] **Step 2: Resolve the §5.2 table and record the gate answer**

In the §5.2 table, replace the four `**VERIFY**` cells row-by-row:

- `production_media_service.py` row → `**REMOVED** (2026-07: renderer was test-only → cluster dead)`
- `production_media_repository.py` row → `**REMOVED** (2026-07: renderer was test-only → cluster dead)`
- `production_storage_adapters.py` row → `**REMOVED** (2026-07: 0 live importers)`
- `openai_client.py` row → `**RESOLVED — LIVE, keep** (10 live importers incl. main.py; consolidation onto openai_gateway is a later phase)`

Directly after the "**Verification gate before removing any VERIFY item:**" paragraph, append:

```markdown
> **Gate answer (2026-07-03):** `media_token_renderer.py` was imported only by
> `tests/test_media_integration.py` and `tests/run_tests.py` → the entire
> `production_*` cluster was dead and has been removed. See
> `2026-07-03-refactor-phase-1-dead-end-removal-design.md`.
```

- [ ] **Step 3: Correct the two wrong §5.3 rows**

Replace:

```
| `api/core/media_settings.py` | 2 |
```
with:
```
| ~~`api/core/media_settings.py`~~ | correction 2026-07: both counted importers (`core/settings.py`, `core/media_dependencies.py`) were themselves in §5.1 — **REMOVED** in the dead-end pass |
```

Replace:

```
| `api/core/container.py` | 3 (legacy/gutted DI — keep; re-document as legacy, verify before any change) |
```
with:
```
| `api/core/container.py` | 2 since the 2026-07 pass (`main.py`, `routes/analytics/qdrant_export.py`) — legacy/gutted DI; keep, verify before any change |
```

Replace:

```
| `api/domain/entities/media.py`, `…/repositories/media_repository.py`, `…/value_objects/visibility.py` | media vertical (live via `media_service`) |
```
with:
```
| `api/domain/entities/media.py`, `…/value_objects/visibility.py` | media vertical (live via `media_service`); the abstract `…/repositories/media_repository.py` had only dead implementors — **REMOVED** in the 2026-07 pass |
```

- [ ] **Step 4: Fix the two stale `api/CLAUDE.md` lines**

Replace:
```
  core/            # exceptions + media_settings  (container.py = legacy/gutted)
```
with:
```
  core/            # exceptions  (container.py = legacy/gutted)
```

Replace:
```
`core/container.py` still exists and is still imported (`main.py`,
`core/media_dependencies.py`, `routes/analytics/qdrant_export.py`), but its
```
with:
```
`core/container.py` still exists and is still imported (`main.py`,
`routes/analytics/qdrant_export.py`), but its
```

Also in `api/CLAUDE.md`, the directory tree still lists the removed repository package. Replace:
```
  domain/          # ONLY the media vertical (entities / value_objects / repository)
```
with:
```
  domain/          # ONLY the media vertical (entities / value_objects)
```

- [ ] **Step 5: Fix the dangling reference in `api/domain/entities/CLAUDE.md`**

Replace the bullet (lines 61–63):
```
- `domain/repositories/media_repository.py` — the abstract repository
  interface that persists `Media`/`MediaRendition` (see that directory's
  `CLAUDE.md`).
```
with:
```
- Persistence: `Media`/`MediaRendition` rows are written through the ORM
  models in root `models.py` (see `routes/media.py`); there is no
  repository layer (removed 2026-07, dead-end pass).
```

- [ ] **Step 6: Mark the removal spec implemented**

In `docs/superpowers/specs/2026-07-03-refactor-phase-1-dead-end-removal-design.md`, replace:
```
- **Status:** Design — awaiting review
```
with:
```
- **Status:** Implemented (2026-07, branch refactor/dead-end-removal)
```

- [ ] **Step 7: Doc-reference sweep (expect NO output)**

```bash
grep -rnE "production_media|production_storage|media_token_renderer|media_dependencies|kb_hooks|core/settings\.py|media_settings|SQLMediaRepository|domain/repositories" \
  --include="CLAUDE.md" . | grep -v node_modules | grep -v docs/superpowers
```
Expected: no output. (`docs/superpowers` is excluded — specs/plans are historical records and may name the deleted files.) If anything prints, fix that doc line the same way as Steps 4–5 before committing.

- [ ] **Step 8: Commit**

```bash
git add docs/superpowers/specs/2026-06-19-refactor-phase-1-cut-dead-ends-and-doc-truth-design.md \
  docs/superpowers/specs/2026-07-03-refactor-phase-1-dead-end-removal-design.md \
  api/CLAUDE.md api/domain/entities/CLAUDE.md
git commit -m "docs(truth): sync inventory and docs after dead-end removal; mark spec implemented

Co-Authored-By: Claude Fable 5 <noreply@anthropic.com>"
```

---

### Task 7: Final gate + PR

**Files:** none.

**Interfaces:**
- Consumes: all six commits on `refactor/dead-end-removal`.
- Produces: an open PR against `main`.

- [ ] **Step 1: Run the complete spec §6 gate one last time**

```bash
docker compose restart api
curl -sf --retry 15 --retry-delay 2 --retry-all-errors http://localhost:8000/health >/dev/null && echo HEALTHY
curl -s http://localhost:8000/openapi.json | python3 -c \
  "import json,sys; print(len(json.load(sys.stdin)['paths']))"
docker compose exec -T api python -m pytest tests/ -q 2>&1 | tail -3
grep -rnE "kb_hooks|analytics\.(classifications|status|suggest_tags)|production_media|production_storage|media_token_renderer|media_dependencies|core\.settings|media_settings|SQLMediaRepository|domain\.repositories" \
  api --include="*.py" | grep -v __pycache__
```
Expected: `HEALTHY`; `102`; 0 collection errors and 0 unexpected failures; final grep prints nothing.

- [ ] **Step 2: Confirm the branch is deletion-only + the two allowed edits**

```bash
git diff main..HEAD --stat | tail -5
git diff main..HEAD --name-only --diff-filter=M
```
Expected: the modified-files list contains ONLY `api/routes/__init__.py`, `api/tests/test_media.py`, the two spec files, `api/CLAUDE.md`, `api/domain/entities/CLAUDE.md`. Everything else is deletions.

- [ ] **Step 3: Push and open the PR**

```bash
git push -u origin refactor/dead-end-removal
gh pr create --base main --title "refactor(phase-1): dead-end removal pass" --body "$(cat <<'EOF'
Executes docs/superpowers/specs/2026-07-03-refactor-phase-1-dead-end-removal-design.md (approved: full cut).

- Deletes the 8-file §5.1 inventory, the gate-resolved production_* media cluster (4 files + its 2 never-run test artifacts), and 3 second-order dead files (media_settings, SQLMediaRepository, domain repository interface).
- routes/__init__.py reduced to a docstring (its re-exports had zero users; three imports pointed at deleted modules).
- test_media.py repaired (api. import prefix; tests of the deleted use case dropped) — pytest tests/ collects with 0 errors for the first time.
- Behavior-preserving: /openapi.json path count 102 before and after; live media path and openai_client untouched.
- Inventory + CLAUDE.md docs synced; spec marked Implemented.

[List any xfail/skip markers added in Task 5 here, with reasons — or state "none".]

🤖 Generated with [Claude Code](https://claude.com/claude-code)
EOF
)"
```

---

## Done criteria (whole plan)

- [ ] 20 files deleted (Task 2: 8, Task 3: 6, Task 4: 6 — counting the removed directories' `__init__.py`/`CLAUDE.md`); `infrastructure/database/{engine,session,models}.py` and `openai_client.py` untouched.
- [ ] `/openapi.json` = 102 paths at every gate.
- [ ] `docker compose exec -T api python -m pytest tests/ -q` → 0 collection errors, 0 unexpected failures.
- [ ] Final reference grep (Task 7 Step 1) empty.
- [ ] Both specs closed out (inventory flipped, Status: Implemented); no CLAUDE.md names a deleted file.
- [ ] PR open against `main` with one revertable commit per deletion cluster.
