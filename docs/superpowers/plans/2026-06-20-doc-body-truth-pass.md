# Documentation Body Truth Pass Implementation Plan

> **STATUS: **COMPLETE (2026-07, commits `c2d059e`, `dd283c9`, `9ce8af9`, `d815d5f`;** verified against live `/openapi.json` 2026-07-03).**
>
> The checkboxes below were never ticked — this project does not tick them.
> Do not treat the unchecked boxes as remaining work. The code is the record.

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Fix the confirmed stale content in the CLAUDE.md doc *bodies* (the heads are already correct from the doc-truth pass) so a developer reading below the fold is not misled.

**Architecture:** Documentation-only, two tasks. Task 1 is the substantial one: strip `api/routes/CLAUDE.md`'s body of endpoint sections for 4 dead/unregistered route modules, correct the one drifted live entry, and hand the 4 dead `.py` files off to the phase-1 dead-end inventory. Task 2 is small targeted fixes (`apps/CLAUDE.md` JSONB→JSON, `api/CLAUDE.md` nonexistent-module ref) plus a light verification sweep. Each task verifies with grep and commits.

**Tech Stack:** Markdown docs. Verification via `grep`. Git for commits.

**Source spec:** `docs/superpowers/specs/2026-06-20-doc-body-truth-pass-design.md`.

## Global Constraints

- **Documentation only.** Touch NO `.py` file, delete NO file, change NO code path. The only non-doc-body edit allowed is adding the 4 dead route files to the phase-1 spec's §5.1 inventory (Task 1, Step 5) — that is the coordination record the "remove entirely" decision depends on.
- **No `.py` deletions.** Deleting the 4 dead route modules is the *dead-end removal* pass's job, not this one.
- **No Clean Architecture, no behavior change, no head rewrites.** Heads are already correct.
- **Verify against live code, not the old docs.** Every claim must match the actual files.
- **Repo artifacts stay English.**
- **Authoritative facts (verified 2026-06-20):**
  - The live route surface is the 18-router `_ROUTE_REGISTRY` in `api/main.py`.
  - 4 route modules exist on disk but are NOT registered and NOT imported anywhere: `routes/kb_hooks.py` (defines no router at all), `routes/analytics/classifications.py`, `routes/analytics/status.py`, `routes/analytics/suggest_tags.py`. None serve traffic.
  - The path `/api/analytics/status` IS reachable — but via the registered `routes/analytics/qdrant_export.py` (`@router.get("/status")`, prefix `/api/analytics`), NOT via the dead `status.py` and NOT via `analytics.py` (which serves only `/run-analysis`, `/search`, `/top-themes`, `/auto-update-hook`).
  - `meta` columns are SQLAlchemy `JSON`, not `JSONB` (`api/models.py`).
  - `apps/main_analyzer.py` does not exist.
  - `routes.analytics.duplicates` is correctly documented as "optional/absent" — it is the deliberately known-absent router; do NOT treat it as a fix target.

---

### Task 1: Strip dead-route sections from `api/routes/CLAUDE.md` + hand off to dead-end inventory

**Files:**
- Modify: `api/routes/CLAUDE.md`
- Modify: `docs/superpowers/specs/2026-06-19-refactor-phase-1-cut-dead-ends-and-doc-truth-design.md` (add 4 rows to the §5.1 inventory — coordination record only)

**Interfaces:**
- Produces: a `routes/CLAUDE.md` whose body documents only live (registered) endpoints, and a phase-1 inventory that records the 4 dead route files for later deletion.

- [ ] **Step 1: Remove the three fictional dead-module sections**

In `api/routes/CLAUDE.md`, delete these three `###` sections in their entirety (each documents a dead, unregistered module and even lists endpoints that don't exist in the dead `.py` files):

- `### Classification Management (`analytics/classifications.py`)` and its `**Purpose**` + `**Endpoints**` bullet list (the `GET/POST/PUT/DELETE /api/analytics/classifications/...` block).
- `### System Status (`analytics/status.py`)` and its `**Purpose**` + `**Endpoints**` bullet list (the `GET /api/analytics/status/health|database|qdrant|openai` block).
- `### Tag Suggestions (`analytics/suggest_tags.py`)` and its `**Purpose**` + `**Endpoints**` bullet list (the `GET/POST /api/analytics/suggest-tags/...` block).

Also delete the `### Usage Examples` block that immediately follows them (the one whose `curl` commands only exercise those dead endpoints: `.../status/health`, `.../suggest-tags/msg-uuid-123`, `.../classifications/batch`). Do NOT delete the *earlier* `### Usage Examples` block (search / cluster-update / clusters) higher in the Analytics section — that one exercises live endpoints.

- [ ] **Step 2: Remove the dead `GET /api/analytics/status` entry**

Higher in the Analytics section there is a `#### `GET /api/analytics/status`` entry whose code block shows `@router.get("/status", response_model=AnalyticsStatus)` — that signature is from the **dead** `status.py`. **Correction (verified against the live container's `/openapi.json` 2026-06-22):** there is **no** bare `/api/analytics/status` path in the live route table. `qdrant_export.py`'s router has its own prefix `/qdrant-export`, which FastAPI composes with the registry prefix `/api/analytics` to give `/api/analytics/qdrant-export/status` (a different path, already documented separately as `GET /api/analytics/qdrant-export`). So `GET /api/analytics/status` is a dead path, not a drifted-attribution one.

Therefore: **delete the entire `#### `GET /api/analytics/status`` entry** (its `**Purpose**` line and the `@router.get("/status", response_model=AnalyticsStatus)` code block) — do not re-attribute it.

Also remove the matching dead line from the *live* Usage Examples block higher up — the two lines:
```bash
# Get system status
curl http://localhost:8000/api/analytics/status
```
(Leave the other live examples in that block — search, cluster-update, clusters — untouched.)

- [ ] **Step 3: Remove the dead `POST /api/kb-hooks` endpoint entry and fix the KB Files list**

- Delete the `#### `POST /api/kb-hooks`` entry and its description ("Post-save webhooks — called after message saves...") — `kb_hooks.py` defines no router and serves nothing.
- In the KB Routes section header, the `**Files**:` line reads `knowledge_graph.py`, `kb_suggestions.py`, `kb_hooks.py`. Remove `, `kb_hooks.py`` so the list names only the live files.

- [ ] **Step 4: Verify the routes doc no longer documents dead modules**

Run:
```bash
cd /Users/mother/projects/apps/agentic
echo "-- dead-module doc sections gone (expect NO output) --"
grep -nE 'Classification Management|System Status \(`analytics/status|Tag Suggestions|POST /api/kb-hooks|status/health|suggest-tags/' api/routes/CLAUDE.md
echo "-- kb_hooks removed from KB Files list (expect NO output) --"
grep -n 'kb_hooks.py' api/routes/CLAUDE.md
echo "-- status entry no longer claims the dead AnalyticsStatus signature (expect NO output) --"
grep -n 'response_model=AnalyticsStatus' api/routes/CLAUDE.md
echo "-- live analytics endpoints still documented (expect matches) --"
grep -nE '/api/analytics/search|/api/analytics/cluster-update|/api/analytics/clusters' api/routes/CLAUDE.md | head
```
Expected: the first three greps print nothing; the last prints ≥1 line.

- [ ] **Step 5: Hand the 4 dead route files off to the phase-1 dead-end inventory**

Open `docs/superpowers/specs/2026-06-19-refactor-phase-1-cut-dead-ends-and-doc-truth-design.md`, find the §5.1 table "Confirmed dead (remove in follow-up)", and add these 4 rows to it:

```markdown
| `api/routes/kb_hooks.py` | 0 importers, defines no router, not in `_ROUTE_REGISTRY` | **DEAD** |
| `api/routes/analytics/classifications.py` | 0 importers, router defined but never registered | **DEAD** |
| `api/routes/analytics/status.py` | 0 importers, router defined but never registered | **DEAD** |
| `api/routes/analytics/suggest_tags.py` | 0 importers, router defined but never registered | **DEAD** |
```

Verify the rows landed:
```bash
cd /Users/mother/projects/apps/agentic
grep -nE 'routes/kb_hooks.py|routes/analytics/classifications.py|routes/analytics/status.py|routes/analytics/suggest_tags.py' docs/superpowers/specs/2026-06-19-refactor-phase-1-cut-dead-ends-and-doc-truth-design.md
```
Expected: 4 lines printed.

- [ ] **Step 6: Confirm no `.py` touched, then commit**

```bash
cd /Users/mother/projects/apps/agentic
echo "-- only docs changed (expect only .md paths) --"
git status --porcelain
git add api/routes/CLAUDE.md docs/superpowers/specs/2026-06-19-refactor-phase-1-cut-dead-ends-and-doc-truth-design.md
git commit -m "docs(truth): drop dead-route endpoint sections from routes body; record them for removal"
```

---

### Task 2: Small targeted body fixes + light verification sweep

**Files:**
- Modify: `api/apps/CLAUDE.md`
- Modify: `api/CLAUDE.md`

**Interfaces:**
- Consumes: nothing from Task 1 (independent files).

- [ ] **Step 1: Fix the `JSONB` claim in `api/apps/CLAUDE.md`**

The line (around line 119) reads:
`- Stores `original_create_time` in `meta` JSONB for both conversations and messages (auditability)`

Change `meta` JSONB → `meta` (SQLAlchemy `JSON`). New line:
`- Stores `original_create_time` in `meta` (SQLAlchemy `JSON`) for both conversations and messages (auditability)`

- [ ] **Step 2: Remove the nonexistent `apps.main_analyzer` reference in `api/CLAUDE.md`**

Around line 326, in a debugging command block, there is:
`cd api && python -c "import apps.main_analyzer"`

`apps/main_analyzer.py` does not exist. Replace it with a real importable module so the debug check still works — use `apps.classifier` (a confirmed real module):
`cd api && python -c "import apps.classifier"`

- [ ] **Step 3: Light verification sweep of both bodies**

Scan `api/apps/CLAUDE.md` and `api/CLAUDE.md` for any other stale fact presented as current. Run:
```bash
cd /Users/mother/projects/apps/agentic
echo "-- forbidden-as-current in these two bodies (expect NO output) --"
grep -niE 'JSONB|async-first|ondelete|CASCADE|GIN index|create_async_engine|AsyncSession|agentic-ui|intelligent_linker|main_analyzer' api/apps/CLAUDE.md api/CLAUDE.md | grep -viE 'not .?JSONB|no .?AsyncSession|do not|don.t|never|removed'
echo "-- nonexistent apps/* module references (expect NO output) --"
for m in $(grep -rhoE 'apps\.[a-z_]+|apps/[a-z_]+\.py' api/apps/CLAUDE.md api/CLAUDE.md | sed -E 's#apps[./]##; s#\.py##' | sort -u); do
  [ -f "api/apps/$m.py" ] || echo "  MISSING: apps/$m.py"
done
```
Expected: both greps print nothing. If either prints a line, fix that stale reference the same way (correct the fact, or point to a real module) before committing.

- [ ] **Step 4: Commit**

```bash
cd /Users/mother/projects/apps/agentic
echo "-- only docs changed (expect only .md paths) --"
git status --porcelain
git add api/apps/CLAUDE.md api/CLAUDE.md
git commit -m "docs(truth): fix meta JSON type and nonexistent module ref in doc bodies"
```

---

## Done criteria (whole plan)

- [ ] `api/routes/CLAUDE.md` documents only live (registered) endpoints; no section remains for `classifications`, `status` (dead), `suggest_tags`, or `kb_hooks`; the `GET /api/analytics/status` entry is correctly attributed to `qdrant_export.py`.
- [ ] `api/apps/CLAUDE.md` says `JSON`, not `JSONB`.
- [ ] `api/CLAUDE.md` references no nonexistent module.
- [ ] The 4 dead route modules are recorded in the phase-1 spec §5.1 inventory.
- [ ] No `.py` file changed; no file deleted. `git diff --name-only` for the two commits shows only `*.md` paths.
```
