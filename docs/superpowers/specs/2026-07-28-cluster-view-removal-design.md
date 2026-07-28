# Cluster View Removal — Design

- **Date:** 2026-07-28
- **Status:** Implemented (2026-07, this plan)
- **Track:** Modernization (step QW1+QW2 of the 2026-07-28 roadmap; see
  `2026-07-28-supermemory-architecture-design.md` §9 for the full sequence)
- **Branch:** `main` (current)
- **Behavior change:** Yes, deliberate — the Cluster View UI and a set of
  consumer-less cluster/analytics endpoints are removed. Everything else
  (Editor, Graph, Timeline, context panel, galaxy cache production) must be
  identical before and after.

---

## 1. Context & Problem

The "▦ Clusters" view (`ClusterVisualization`, `frontend/src/cluster-visualization.js`)
no longer earns its place:

1. **It renders broken.** `cluster-visualization.css` is not `<link>`ed in
   `frontend/index.html` and the component injects no styles — the overlay is
   an unstyled DOM dump (the known dead-CSS-chain failure mode, same class of
   bug as the file-upload-modal and conversation-modal incidents).
2. **It shows fake data.** On a slow `GET /api/analytics/clusters` (>5s) it
   silently falls back to hardcoded demo clusters from 2025-12
   (17,966 messages, invented quality scores).
3. **It wires a ghost.** `setupClusterVizButton()` looks for an
   `openClusterViz` header button that no longer exists in `index.html` and
   logs a warning on every boot.
4. **Nothing live depends on it.** The only other consumers of its backend
   endpoints are in the dead `app.js` frontend tree (never loaded).

Meanwhile the *cluster concept* is still load-bearing in one place: the 3D
graph view colors ego-graph nodes by `cluster_id`
(`graph-view.js` → `cluster-colors.js`; enrichment in
`kb_edge_builder.get_ego_graph` via `apps/cluster_lookup.py`), and the hover
card shows "Cluster N". That pipeline reads a cache
(`/app/data/clustering_state.json`, `/tmp` fallback) whose **only producer**
is `scripts/cluster_and_cache.py`, triggered by
`POST /api/analytics/clusters/refresh`.

Verified 2026-07-28 (importer/caller sweep against the working tree):

- `graph-view.js` is **ego-only**; the Galaxie mode of the 2026-06-18 3D
  spec was never wired into the live frontend. `GET /api/kb/galaxy` therefore
  has zero frontend callers today (kept anyway — see §4).
- Live frontend cluster references: `main-focus.js` (import/init/button/
  `_setView('clusters')`/palette entries), `cluster-visualization.js`,
  `graph-view.js` + `cluster-colors.js` + `node-hover-card.js` +
  `context-panel.js` (coloring only).
- `apps/quick_analyzer_qdrant.py` has **zero importers** anywhere.

## 2. Goals

1. Remove the Cluster View UI completely; topbar becomes Editor · Graph · Timeline.
2. Prune the cluster backend to the minimal surface the graph view needs:
   one producer trigger, one cache reader.
3. Preserve the ability to (re)build the cluster cache from the UI (palette
   command) and CLI.
4. Delete the consumer-less analytics endpoints and the dead
   `quick_analyzer_qdrant.py` module.

## 3. Non-Goals (scope fences)

- ❌ No change to ego-graph cluster coloring, `cluster_lookup`,
  `cluster_labeling`, `galaxy_graph`, `simple_fast_clustering`, or the two
  cluster scripts. They stay.
- ❌ No removal of `dynamic_clustering.py` / `ai_clustering.py` — they are
  still imported by `bulk_import.py` and `conversational_agent.py`; they fall
  in the memory-scaffolding teardown (roadmap step M2), not here.
- ❌ No touching the dead `app.js` frontend tree (`cluster-explorer.js`,
  `dashboard.js`, …) — that is the M1 forest-removal pass with its own
  per-file evidence table.
- ❌ No `bulk_import.py` changes (its auto-cluster path is M2 scope).
- ❌ No Clean Architecture, no new layers.

## 4. Kept surface (do not touch)

| Path | Why it stays |
| --- | --- |
| `POST /api/analytics/clusters/refresh` | The only producer trigger: runs `scripts/cluster_and_cache.py` → writes `/app/data/clustering_state.json` (the cache `cluster_lookup` and the graph coloring depend on) |
| `GET /api/analytics/clusters` | Cheap cache reader; the refresh response itself points at it for verification |
| `apps/simple_fast_clustering.py` | Engine used by `cluster_and_cache.py` and `bulk_import.py` |
| `apps/cluster_lookup.py`, `apps/cluster_labeling.py`, `apps/galaxy_graph.py` | Ego-graph enrichment + topic labels; galaxy support |
| `GET /api/kb/galaxy` (`routes/knowledge_graph.py`) | No frontend caller yet, but it is the approved Galaxie direction (2026-06-18 spec) and costs nothing to keep; removal would be a separate product decision |
| `scripts/cluster_and_cache.py`, `scripts/label_clusters.py` | Cache + label producers |
| `frontend/src/components/cluster-colors.js` (+ test) | Used by `graph-view.js` and `context-panel.js` |

## 5. Removal inventory

### 5.1 Frontend (QW1)

| Target | Action |
| --- | --- |
| `frontend/index.html` | Remove the `<button data-view="clusters">▦ Clusters</button>` segment |
| `frontend/src/main-focus.js` | Remove: `ClusterVisualization` import, `this.clusterViz` init, `setupClusterVizButton()` + its call, `window.clusterVisualization`, the `'clusters'` branch in `_setView`, palette entry "Knowledge Clusters öffnen". **Rewire** palette entry "Clustering neu berechnen" to `POST /api/analytics/clusters/refresh` directly (fire-and-forget + toast with the endpoint's status message) so the cache stays rebuildable from the UI |
| `frontend/src/cluster-visualization.js` | Delete file |
| `frontend/src/styles/cluster-visualization.css` | Delete file (never linked) |

### 5.2 Backend (QW2) — endpoints with zero live callers after 5.1

| Target | Evidence |
| --- | --- |
| `routes/analytics/clusters.py`: `POST /cluster-update`, `GET /cluster-status`, `POST /cluster-simple`, `GET /cluster-health`, `GET /cluster-info-simple/{id}`, `GET /similar-messages/{id}` | Callers: `cluster-visualization.js` (deleted in 5.1) and the dead `app.js` tree only |
| `routes/analytics/analytics.py`: `POST /run-analysis`, `GET /top-themes`, `POST /auto-update-hook` | Callers: dead `sidebar-panel.js` / `dashboard.js` only. Also remove the now-unused module-top `from apps.dynamic_clustering import DynamicClusteringSystem` from `analytics.py` (the module itself stays, per §3) |
| `apps/quick_analyzer_qdrant.py` | 0 importers anywhere |

Documentation sync in the same pass: `docs/CLAUDE.md`, `README.md`,
`api/routes/CLAUDE.md`, `api/apps/CLAUDE.md`, `docs/STATUS.md` — remove/adjust
the sections describing the deleted endpoints and the Cluster Visualization
feature (keep the "cluster metadata for the graph" description).

## 6. Verification gate (run after each of QW1 / QW2, before its commit)

```bash
# 1. App boots; route surface = baseline minus exactly the 9 removed paths
docker compose restart api && sleep 5
curl -sf http://localhost:8000/health >/dev/null
curl -s http://localhost:8000/openapi.json | python3 -c \
  "import json,sys; print(sorted(json.load(sys.stdin)['paths']))"
# (record the baseline path list at implementation start; diff must equal the §5.2 list)

# 2. Tests: no collection errors, no new failures
docker compose exec -T api python -m pytest tests/ -q

# 3. No dangling references
grep -rnE "cluster-visualization|clusterViz|openClusterViz|cluster-update|cluster-status|cluster-simple|cluster-health|cluster-info-simple|similar-messages|run-analysis|top-themes|auto-update-hook|quick_analyzer" \
  frontend api --include="*.js" --include="*.py" --include="*.html" | grep -v __pycache__
# (scope widened post-review: root-level frontend HTML was missed)
# after QW2: hits may remain only in the dead app.js tree (M1 scope) and docs history
```

Manual checks: Editor/Graph/Timeline unaffected; ego graph still colors nodes
by cluster; palette "Clustering neu berechnen" returns the started-toast and
`GET /api/analytics/clusters` shows a fresh `last_update` after a few minutes;
console free of the `Cluster Viz button not found` warning.

## 7. Risks & mitigations

| Risk | Mitigation |
| --- | --- |
| Deleting the endpoint that produces the graph's cluster cache | §4 pins the producer (`clusters/refresh` → `cluster_and_cache.py`); verified as the only writer of `/app/data/clustering_state.json` |
| A dead-tree file imports a deleted endpoint path (string) and M1 later trips on it | Gate grep step 3 records remaining hits; M1's inventory inherits them |
| `analytics.py` import removal breaks `search` (same file) | `search` uses `hybrid_search`, not `DynamicClusteringSystem`; gate step 1+2 verify |
| User muscle-memory for the Clusters tab | Palette keeps "Clustering neu berechnen"; the graph view is the surviving cluster surface |

## 8. Acceptance criteria

- [x] Topbar shows Editor · Graph · Timeline only; no cluster UI code in the live tree.
- [x] Exactly the 9 §5.2 paths gone from `/openapi.json`; everything else identical.
- [x] `pytest tests/` → 0 collection errors, no new failures.
- [ ] Palette command rebuilds the cluster cache; ego-graph coloring unchanged.
- [ ] Gate grep clean outside the dead `app.js` tree; docs synced.
- [ ] One revertable commit per sub-step (QW1 frontend, QW2 backend).

## 9. Sequencing

1. **This document** — user review (spec-first).
2. Implementation plan via `writing-plans` (two tasks: QW1, QW2).
3. Execution with the §6 gate per task, on a feature branch → PR.
