# Cluster View Removal (QW1+QW2) Implementation Plan

> **STATUS: **COMPLETE (2026-07-28, PR #20, merged `64d8189`).** The Cluster *View* and its consumer-less endpoints are gone; cluster *colouring* survived and still feeds the graph.**
>
> The checkboxes below were never ticked — this project does not tick them.
> Do not treat the unchecked boxes as remaining work. The code is the record.

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Remove the broken Cluster View UI and its nine consumer-less backend endpoints while preserving the cluster-cache production pipeline the 3D graph's node coloring depends on.

**Architecture:** Deletion pass per spec `docs/superpowers/specs/2026-07-28-cluster-view-removal-design.md`. Three tasks: frontend removal + palette rewire (QW1), backend endpoint prune (QW2), docs sync. Each task is one revertable commit gated by the spec's §6 verification (OpenAPI path diff, container pytest, dangling-ref grep).

**Tech Stack:** Vanilla JS (Vite, vitest), FastAPI + SQLAlchemy (sync engine), Docker Compose. Backend tests run **inside the api container**.

## Global Constraints

- Spec of record: `docs/superpowers/specs/2026-07-28-cluster-view-removal-design.md`. Its §4 kept-surface table is untouchable: `GET /api/analytics/clusters`, `POST /api/analytics/clusters/refresh`, `apps/simple_fast_clustering.py`, `apps/cluster_lookup.py`, `apps/cluster_labeling.py`, `apps/galaxy_graph.py`, `GET /api/kb/galaxy`, `scripts/cluster_and_cache.py`, `scripts/label_clusters.py`, `frontend/src/components/cluster-colors.js` (+ its test).
- Do NOT touch `apps/dynamic_clustering.py`, `apps/ai_clustering.py`, `routes/bulk_import.py`, or anything in the dead `app.js` frontend tree (`src/app.js`, `src/dashboard.js`, `src/cluster-explorer.js`, …) — later roadmap steps (M1/M2) own those.
- Backend tests: `docker compose exec -T api python -m pytest tests/ -q`. Frontend tests: `cd frontend && npm run test` (vitest).
- `api/tests/test_routes_integration.py` and `frontend/src/main-focus.js` currently carry **uncommitted local changes** — edit surgically, never revert or reformat surrounding code.
- UI strings German; commit messages follow repo style (`feat:`/`refactor:`/`docs:` prefixes).
- Exactly these 9 OpenAPI paths disappear, nothing else:
  `/api/analytics/cluster-update`, `/api/analytics/cluster-status`, `/api/analytics/cluster-simple`, `/api/analytics/cluster-health`, `/api/analytics/cluster-info-simple/{cluster_id}`, `/api/analytics/similar-messages/{message_id}`, `/api/analytics/run-analysis`, `/api/analytics/top-themes`, `/api/analytics/auto-update-hook`.

---

### Task 1: QW1 — Frontend removal + palette rewire

**Files:**
- Modify: `frontend/index.html` (~line 284)
- Modify: `frontend/src/main-focus.js` (imports ~line 9; constructor ~21; init ~55–62, 110, 119; `setupClusterVizButton` ~356–368; `_setView` ~474–495; `_buildCommands` ~536, 548; new `_refreshClustering` method)
- Delete: `frontend/src/cluster-visualization.js`, `frontend/src/styles/cluster-visualization.css`

**Interfaces:**
- Consumes: existing `this._apiBase()` and `toast` (already imported in `main-focus.js`).
- Produces: palette command "Clustering neu berechnen" now calls `POST /api/analytics/clusters/refresh` directly — Task 2 must keep that endpoint.

- [ ] **Step 1: Record the OpenAPI baseline (stack must be running)**

```bash
docker compose up -d && sleep 5
curl -s http://localhost:8000/openapi.json | python3 -c \
  "import json,sys; [print(p) for p in sorted(json.load(sys.stdin)['paths'])]" \
  > /tmp/openapi_baseline.txt
wc -l /tmp/openapi_baseline.txt
docker compose exec -T api python -m pytest tests/ -q 2>&1 | tail -3
```
Record both outputs in the task report (path count + test summary). If tests already fail, record which — those are pre-existing, not yours to fix.

- [ ] **Step 2: Remove the topbar segment in `frontend/index.html`**

Delete exactly this line inside `<div class="view-seg" id="viewSeg">`:

```html
        <button data-view="clusters">▦ Clusters</button>
```

Editor/Graph/Timeline buttons stay.

- [ ] **Step 3: Edit `frontend/src/main-focus.js` — remove the component wiring**

3a. Delete the import (line ~9):
```js
import { ClusterVisualization } from './cluster-visualization.js';
```

3b. In the constructor, delete:
```js
    this.clusterViz = null;
```

3c. In `init()`, delete the whole block (the `API_BASE` const is used only here):
```js
    // Initialize Cluster Visualization
    const API_BASE = window.location.hostname === 'localhost'
      ? 'http://localhost:8000'
      : '';
    this.clusterViz = new ClusterVisualization(API_BASE);

    // Setup cluster visualization button
    this.setupClusterVizButton();
```

3d. In `init()`, delete:
```js
    window.clusterVisualization = this.clusterViz;
```
and the console hint line:
```js
    console.log('   🎨 Cluster Visualization - Click button in header');
```

3e. Delete the entire `setupClusterVizButton()` method (the one that
`console.warn('Cluster Viz button not found')`s).

- [ ] **Step 4: Edit `main-focus.js` — simplify `_setView`**

Replace the whole method body with:

```js
  _setView(view) {
    const seg = document.getElementById('viewSeg');
    if (seg) seg.querySelectorAll('button').forEach((b) => b.classList.toggle('seg-on', b.dataset.view === view));
    if (view === 'graph') {
      this.timelineView?.hide();
      this.graphView?.show(this.currentEditingNoteId);
    } else if (view === 'timeline') {
      this.graphView?.hide();
      this.timelineView?.show();
    } else {
      this.graphView?.hide();
      this.timelineView?.hide();
      this.focusEditor();
    }
  }
```

- [ ] **Step 5: Edit `main-focus.js` — palette entries + new method**

5a. In `_buildCommands()`, delete:
```js
      { group: 'Navigation', icon: '◳', title: 'Knowledge Clusters öffnen', run: () => this.clusterViz?.show() },
```

5b. Replace:
```js
      { group: 'Aktionen', icon: '🔄', title: 'Clustering neu berechnen', run: () => { this.clusterViz?.show(); this.clusterViz?.refresh?.(); } },
```
with:
```js
      { group: 'Aktionen', icon: '🔄', title: 'Clustering neu berechnen', run: () => this._refreshClustering() },
```

5c. Add this method next to `_buildEdgesForCurrent()`:
```js
  // Rebuilds the cluster cache the graph's node colouring reads
  // (POST /clusters/refresh -> scripts/cluster_and_cache.py).
  async _refreshClustering() {
    try {
      const res = await fetch(`${this._apiBase()}/api/analytics/clusters/refresh`, { method: 'POST' });
      if (!res.ok) throw new Error(`HTTP ${res.status}`);
      const data = await res.json();
      toast.info(data.message || 'Clustering im Hintergrund gestartet');
    } catch (err) {
      console.error('❌ Clustering-Refresh fehlgeschlagen:', err);
      toast.error('Clustering konnte nicht gestartet werden');
    }
  }
```

- [ ] **Step 6: Delete the component files**

```bash
git rm frontend/src/cluster-visualization.js frontend/src/styles/cluster-visualization.css
```

- [ ] **Step 7: Verify — grep, vitest, manual smoke**

```bash
grep -rn "clusterViz\|ClusterVisualization\|cluster-visualization\|openClusterViz\|data-view=\"clusters\"" \
  frontend/src/main-focus.js frontend/index.html frontend/src/components/
# expected: no output

cd frontend && npm run test   # cluster-colors.test.js and friends stay green
```

Manual (browser at http://localhost:5173): topbar shows ✎ Editor · ⟢ Graph · ▤ Timeline only; all three switch correctly; ⌘K → "Clustering neu berechnen" shows the started-toast; console has **no** `Cluster Viz button not found` warning; ego graph still shows cluster-colored nodes.

Note: hits for `ClusterVisualization` remain in the dead `src/app.js` tree — that is expected and out of scope (M1).

- [ ] **Step 8: Commit**

```bash
git add frontend/index.html frontend/src/main-focus.js
git commit -m "refactor: remove Cluster View UI, rewire palette refresh to clusters/refresh"
```
(`git rm` from Step 6 is already staged.)

---

### Task 2: QW2 — Backend endpoint prune

**Files:**
- Modify: `api/routes/analytics/clusters.py` (delete 6 endpoints + helpers; keep `GET /clusters` ~line 156 and `POST /clusters/refresh` ~line 208)
- Modify: `api/routes/analytics/analytics.py` (delete 3 endpoints + the `DynamicClusteringSystem` import, line 6)
- Modify: `api/schemas.py` (remove `ClusterInfo`, `ClusterUpdateResponse`)
- Modify: `api/tests/test_routes_unit.py` (~line 131) and `api/tests/test_routes_integration.py` (~line 92): delete the two `test_top_themes` methods
- Delete: `api/apps/quick_analyzer_qdrant.py`

**Interfaces:**
- Consumes: Task 1 removed the last live caller of the deleted endpoints.
- Produces: the 9-path-smaller OpenAPI surface Task 3 documents.

- [ ] **Step 1: Prune `routes/analytics/clusters.py`**

Delete, in full (decorator through end of function body, including nested
helpers `count_messages_since_last_cluster` and `run_cluster_update` /
`run_clustering_job`-style closures defined inside them):

- `@router.post("/cluster-update", …)` → `trigger_cluster_update` (~22–154)
- `@router.get("/cluster-status", …)` → `get_cluster_status` (~256–321)
- `@router.post("/cluster-simple")` → `simple_pgvector_clustering` (~323–345)
- `@router.get("/similar-messages/{message_id}")` → `find_similar_messages` (~347–369)
- `@router.get("/cluster-health")` → `get_cluster_health` (~371–441)
- `@router.get("/cluster-info-simple/{cluster_id}")` → `get_simple_cluster_info` (~443–end)

Keep untouched: `get_current_clusters` (`GET /clusters`) and
`refresh_clusters` (`POST /clusters/refresh`) with its `run_clustering_job`
subprocess helper.

Then prune the now-unused module head. Expected final head (verify each
remaining import is still used with an in-file grep before deleting it):

```python
import json
import os

from fastapi import APIRouter, BackgroundTasks

router = APIRouter(prefix="/api/analytics")
```

The lazy-import helpers `get_simple_clustering_imports` /
`get_dynamic_clustering_imports` and `from schemas import ClusterInfo,
ClusterUpdateResponse` must be gone (their only users were deleted). If
`datetime`/`asyncio` are still referenced by the two kept handlers, keep
those imports — grep decides, not this list.

- [ ] **Step 2: Prune `routes/analytics/analytics.py`**

Delete, in full:
- `@router.post("/run-analysis")` → `run_knowledge_analysis` (~114–160)
- `@router.get("/top-themes")` → the top-themes handler (~699–777)
- `@router.post("/auto-update-hook")` → the auto-update handler (~779–end)

Delete line 6:
```python
from apps.dynamic_clustering import DynamicClusteringSystem
```

Then verify no survivor references it and prune imports made unused by the
three deletions (`BackgroundTasks` stays only if a kept handler uses it):

```bash
grep -n "DynamicClusteringSystem\|BackgroundTasks\|top_themes" api/routes/analytics/analytics.py
```

- [ ] **Step 3: Remove dead schema classes and the dead module**

```bash
git rm api/apps/quick_analyzer_qdrant.py
grep -rn "ClusterInfo\|ClusterUpdateResponse" api --include="*.py" | grep -v __pycache__ | grep -v schemas.py
# expected: no output → then delete both class definitions from api/schemas.py
```

- [ ] **Step 4: Remove the two `test_top_themes` tests**

In `api/tests/test_routes_unit.py` (~131) and
`api/tests/test_routes_integration.py` (~92): delete each `test_top_themes`
method in full (def line through last assertion). Touch nothing else —
`test_routes_integration.py` has unrelated uncommitted local edits that must
survive verbatim.

- [ ] **Step 5: Run the verification gate**

```bash
docker compose restart api && sleep 5
curl -sf http://localhost:8000/health >/dev/null && echo OK

curl -s http://localhost:8000/openapi.json | python3 -c \
  "import json,sys; [print(p) for p in sorted(json.load(sys.stdin)['paths'])]" \
  > /tmp/openapi_after.txt
diff /tmp/openapi_baseline.txt /tmp/openapi_after.txt
# expected: exactly the 9 paths from Global Constraints, all as deletions ("<"), nothing else

docker compose exec -T api python -m pytest tests/ -q
# expected: 0 collection errors; no new failures vs Task 1 Step 1 baseline

grep -rnE "cluster-update|cluster-status|cluster-simple|cluster-health|cluster-info-simple|similar-messages|run-analysis|top-themes|auto-update-hook|quick_analyzer" \
  api frontend/src/main-focus.js frontend/src/components --include="*.py" --include="*.js" | grep -v __pycache__
# expected: no output (dead app.js-tree files are outside the searched paths by design)
```

- [ ] **Step 6: Commit**

```bash
git add api/routes/analytics/clusters.py api/routes/analytics/analytics.py \
        api/schemas.py api/tests/test_routes_unit.py api/tests/test_routes_integration.py
git commit -m "refactor: prune consumer-less cluster/analytics endpoints + dead quick_analyzer"
```
Caution: `test_routes_integration.py` contains unrelated local edits — stage it
only if those edits are yours to commit; otherwise use
`git add -p api/tests/test_routes_integration.py` and stage only the
test_top_themes deletion hunk.

---

### Task 3: Documentation sync + spec status

**Files:**
- Modify: `README.md`, `docs/CLAUDE.md`, `docs/STATUS.md`, `api/routes/CLAUDE.md`, `api/apps/CLAUDE.md`, `docs/ARCHITECTURE.md`
- Modify (banner only): `docs/CLUSTER_VISUALIZATION.md`, `docs/CLUSTER_VIZ_FIX.md`, `docs/INTEGRATION_COMPLETE.md`
- Modify: `docs/superpowers/specs/2026-07-28-cluster-view-removal-design.md` (status flip)

**Interfaces:** none — docs only.

- [ ] **Step 1: Find every live-doc reference**

```bash
grep -rnE "cluster-update|cluster-health|cluster-status|cluster-simple|cluster-info-simple|similar-messages|run-analysis|top-themes|auto-update-hook|quick_analyzer|Cluster Visualization|cluster-visualization|▦ Clusters" \
  README.md docs/*.md api/CLAUDE.md api/routes/CLAUDE.md api/apps/CLAUDE.md frontend/CLAUDE.md | grep -v superpowers | grep -v SESSION
```

- [ ] **Step 2: Update the live docs**

- `README.md`: in "Features", replace the "Cluster Visualization" subsection
  with two sentences: clustering runs as a batch job feeding the graph view's
  node colors; trigger via the palette command "Clustering neu berechnen" or
  `curl -X POST http://localhost:8000/api/analytics/clusters/refresh`.
  In "API Reference", delete the `cluster-update` example and keep/adjust
  `GET /api/analytics/clusters`.
- `docs/CLAUDE.md`: remove the `cluster-update` curl from Quick Start; in the
  "Mission Phase 3" section, delete the four endpoint curls that no longer
  exist (`cluster-simple`, `cluster-health`, `cluster-update`,
  `cluster-status`) and add one line: "(2026-07: these endpoints were removed
  with the Cluster View; the cache producer is `POST /api/analytics/clusters/refresh`.)"
- `docs/STATUS.md`: in the Clustering table, replace the
  "Cluster visualization (frontend)" row with "Cluster View removed 2026-07 —
  clusters survive as graph-node colors/labels".
- `api/routes/CLAUDE.md`: in the analytics section, remove the
  `cluster-update`/`clusters/{id}/messages`-adjacent endpoint docs that were
  deleted; document the two kept endpoints under `clusters.py`; remove the
  `run-analysis`, `top-themes`, `auto-update-hook` mentions.
- `api/apps/CLAUDE.md`: remove `quick_analyzer_qdrant` from the module list
  (line ~14) and its one-liner (~line 60 region if present).
- `docs/ARCHITECTURE.md`: it already carries a "Historical" banner — only fix
  the module list line mentioning `quick_analyzer_qdrant.py` with
  "(removed 2026-07)".

- [ ] **Step 3: Banner the three component-history docs**

Prepend to `docs/CLUSTER_VISUALIZATION.md`, `docs/CLUSTER_VIZ_FIX.md`,
`docs/INTEGRATION_COMPLETE.md`:

```markdown
> **Historical (component removed 2026-07-28):** the Cluster View this
> document describes was removed — see
> `docs/superpowers/specs/2026-07-28-cluster-view-removal-design.md`.
> Kept as a record.
```

- [ ] **Step 4: Flip the spec status**

In `docs/superpowers/specs/2026-07-28-cluster-view-removal-design.md` change
`- **Status:** Design — awaiting user review` to
`- **Status:** Implemented (2026-07, this plan)` and tick the §8 acceptance
boxes that now hold.

- [ ] **Step 5: Verify and commit**

```bash
# rerun the Step 1 grep: remaining hits may only be in docs/superpowers/ (specs/plans) and SESSION_*/historical files
git add README.md docs api/routes/CLAUDE.md api/apps/CLAUDE.md api/CLAUDE.md frontend/CLAUDE.md
git commit -m "docs: sync docs after cluster-view removal"
```

---

## Self-review notes (already applied)

- Spec §5.1/§5.2 inventory ↔ Tasks 1–2: one-to-one; §4 kept surface is in
  Global Constraints.
- The two `test_top_themes` deletions are required for the "no new failures"
  gate — they test a deleted endpoint.
- `frontend/src/main-focus.js` and `api/tests/test_routes_integration.py`
  carry uncommitted user changes; both tasks warn to edit surgically and
  Task 2 Step 6 shows the `git add -p` escape hatch.
