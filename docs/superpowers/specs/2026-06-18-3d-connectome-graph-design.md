# 3D Connectome Knowledge Graph — Design

**Date:** 2026-06-18
**Status:** Backend **Implemented** and live; 3D frontend **Superseded** (reverted in `1799f68` for a 2D force-directed SVG graph). `GET /api/kb/galaxy`, cluster labels and `cluster-colors.js` all came from this spec and are still in use; the Three.js/bloom renderer and the Ego/Galaxie toggle are gone. Why 3D lost is recorded in `frontend/src/components/graph-view.js`.
**Supersedes:** the *rendering* approach of `2026-06-18-constellation-knowledge-graph-design.md`. That spec's pure semantics module (`graph-semantics.js`), the `createRadialGradient` crash fix, and the `esc()` hardening are **kept and reused**; only the 2D canvas rendering in `graph-view.js` is replaced.

## Problem

The 2D constellation redesign shipped, but the result diverges sharply from the
"Connectome Constellation" reference the user wants: a 3D, rotatable, bloom-lit
galaxy of cluster-colored stars. Concretely, the 2D version (a) drew every
node's note text as always-on labels that pile into an unreadable wall
(a font-scaling bug: `Math.max(10, 11/globalScale)` in `nodeCanvasObject`
produces huge on-screen text when zoomed in), (b) renders monochrome nodes
while the reference's primary visual signal is **nodes colored by cluster**,
and (c) is a flat 2D canvas with painted pseudo-halos instead of real 3D depth
and bloom. The user: "so kann ich den knowledge graphen nicht nutzen."

## Goals

- Match the reference aesthetic: a **3D**, drag-to-rotate, scroll-to-zoom graph
  with **UnrealBloom** glow on a dark space background.
- **Nodes colored by cluster** (the reference's "By School" signal), sized by
  degree, with **LLM-generated topic labels** per cluster (e.g. "Foundations &
  Graph Theory") shown in the legend — like the reference.
- **Labels off by default**, shown only on hover/click (kills the text wall).
- Two modes via a header toggle: **Ego** (per-note neighborhood, today's data)
  and **Galaxie** (a sampled global cluster-graph approximating the reference's
  density).
- Reuse the existing `graph-semantics.js` for ego-mode edge semantics.

## Non-goals / constraints

- **No clustering algorithm change.** Reuse the existing pgvector-KMeans
  clustering and its cached output (`/app/data/clustering_state.json`,
  ~18k messages → ~25 clusters).
- **No change to Editor or Clusters views**, the view switcher in `index.html`
  / `main-focus.js`, or any other component.
- **Preserve `GraphView`'s public API and ego behavior:** constructor
  `({ apiBase, onOpenNote })`, `show(noteId)`, `hide()`, `onClose`, resize
  handling, click-to-recenter in ego mode.
- **Backend changes must be additive and backward-compatible.** New fields are
  optional; the new endpoint is net-new; the ego-graph response shape only
  gains an optional field.
- **Galaxy must be sampled** — never ship ~18k nodes / ~200k edges to the
  client. Target ~1,250 nodes / ≤5k edges (the reference itself renders only
  244 nodes / ~5k edges).

## Architecture overview

```
Frontend (graph-view.js, 3D)                Backend (FastAPI, additive)
─────────────────────────────              ──────────────────────────────
3d-force-graph + three UnrealBloom          cluster_lookup helper
  ├─ Ego mode  ──fetch──▶ GET /api/kb/:id/ego-graph  (+ optional cluster_id on nodes)
  └─ Galaxie   ──fetch──▶ GET /api/kb/galaxy          (new: sampled cluster graph)
  reuses graph-semantics.js (ego edge color/legend)
  reuses cluster-colors.js  (cluster → hue, pure)
```

### Backend

**1. Cluster lookup helper** — new `api/apps/cluster_lookup.py`.
- Reads the clustering cache (`/app/data/clustering_state.json`, with the
  existing `/tmp/clustering_state.json` fallback the route already uses).
- Builds and memoizes (keyed on the cache file's mtime):
  - `message_id (str) → cluster_id (int)` map (inverted from each cluster's
    `message_ids`).
  - `clusters: [{ cluster_id, label, count }]` where `label` is the
    **topic label** from the label cache (see below), falling back to
    `"Cluster {id}"` when no label exists; `count` from `message_count`.
- `get_cluster_map() -> dict[str,int]` and `get_clusters() -> list[dict]`.
- If no cache exists: both return empty; callers degrade gracefully.

**1b. Cluster topic-labeling** — new `api/scripts/label_clusters.py` +
`cluster_labels.json` cache (next to the clustering cache).
- Reads `clustering_state.json`; for each cluster, builds a prompt from that
  cluster's `content_samples` and asks the LLM for a concise 2–4 word topic
  label. Uses the project's canonical gateway:
  `from infrastructure.external_apis.openai_gateway import resilient_chat`,
  `model=OPENAI_MODEL` (from `config`), `response_format={"type":"json_object"}`,
  low temperature. Mirrors the existing `deep_connection_analyzer` LLM pattern.
- Writes `{ signature, labels: { "<cluster_id>": "Topic Name" } }` to
  `/app/data/cluster_labels.json` (with the `/tmp` fallback the cluster route
  already uses). `signature` = the clustering cache's `last_update` +
  `cluster_count`, so labels are detectably stale after re-clustering.
- **The LLM is only ever called by this script** — run manually / after
  clustering. The ego-graph and galaxy request paths never call the LLM
  inline (latency/cost); they only read the cached labels via `cluster_lookup`.
- `cluster_lookup.get_clusters()` reads `cluster_labels.json`; if the signature
  matches the current clustering cache it uses the topic labels, otherwise it
  falls back to `"Cluster {id}"`.

**2. Ego-graph enrichment** — `api/apps/kb_edge_builder.py::get_ego_graph` and
the `EgoGraphResponse` node schema in `api/routes/knowledge_graph.py`.
- After building `nodes`, look up `cluster_id` for each via the helper and add
  it to each node dict (key `cluster_id`, `Optional[int]`, default `None`).
- Schema: add `cluster_id: Optional[int] = None` to the node model. Purely
  additive — existing consumers ignore it.

**3. New galaxy endpoint** — `GET /api/kb/galaxy` in
`api/routes/knowledge_graph.py` (prefix `/api/kb`).
- Query params: `per_cluster: int = 50` (top-k per cluster), `min_weight:
  float = 0.3` (edge threshold), `max_edges: int = 5000` (hard cap).
- Logic:
  1. `cluster_map = get_cluster_map()`. If empty → return
     `{ nodes: [], edges: [], clusters: [], clustered: false }` (frontend shows
     a "run clustering" hint).
  2. Degree per message: one query over `KBEdge` —
     `SELECT source_id, COUNT(*) ... GROUP BY source_id` (plus target side);
     combine into a degree map.
  3. For each cluster, take its `message_ids`, sort by degree desc, take the
     top `per_cluster`. Union → selected node id set `S` (≈ `per_cluster ×
     cluster_count`, ~1,250).
  4. Fetch those messages (`id`, `content[:100]`); attach `cluster_id` and
     `degree`.
  5. Edges: `SELECT source_id, target_id, weight FROM kb_edge WHERE source_id
     IN S AND target_id IN S AND weight >= :min_weight ORDER BY weight DESC
     LIMIT :max_edges`.
  6. `clusters = get_clusters()` filtered to those present in `S`.
  7. Return `{ nodes:[{id,content,cluster_id,degree}],
     edges:[{source,target,weight}], clusters:[{cluster_id,label,count}],
     clustered:true }`.
- Perf: the degree query and selection run server-side over indexed columns;
  result is cacheable (memoize on cluster-cache mtime + params). Acceptable for
  an interactive but not high-QPS endpoint.

### Frontend

**4. Dependencies** — add to `frontend/package.json`:
`3d-force-graph` (three.js force graph, same author/API family as `force-graph`)
and `three` (needed to import `UnrealBloomPass` from
`three/examples/jsm/postprocessing/UnrealBloomPass.js`). `force-graph` (2D) may
be removed once `graph-view.js` no longer imports it.

**5. Cluster color ramp** — new pure module
`frontend/src/components/cluster-colors.js`, unit-tested:
- `clusterColor(clusterId: number) -> string` — deterministic golden-angle HSL:
  `hue = (clusterId * 137.508) % 360`, fixed S/L tuned for vivid, distinct
  colors on black (e.g. `hsl(h, 70%, 62%)`). Stable across renders, ~25 legible
  hues, no fixed table needed.
- `CENTER_COLOR`, `UNCLUSTERED_COLOR` constants.

**6. `graph-view.js` — 3D rewrite.** Keeps the class, public API, overlay
chrome, hint/empty states, `esc()`. Changes:
- **Engine:** `import ForceGraph3D from "3d-force-graph"`; build with
  `ForceGraph3D()(canvasEl)`; dark `backgroundColor`. After first data load,
  attach bloom: get `.postProcessingComposer()`, add a tuned `UnrealBloomPass`
  (moderate strength/radius/threshold).
- **Mode state:** `this.mode ∈ {"ego","galaxy"}`. Header gets a segmented
  toggle ("Diese Notiz" / "Galaxie"). `show(noteId)` defaults to ego.
- **Ego mode:** fetch `/api/kb/:id/ego-graph` (now with `cluster_id`). Nodes
  colored by `clusterColor(cluster_id)` (center note overridden to
  `CENTER_COLOR`, largest). Edges colored by `connection_type` via the reused
  `graph-semantics.js` (`classifyEdges`/`buildColorMap`), thin + faint;
  similarity-only edges dim. Legend = connection types (existing behavior).
  Hover edge → semantic tooltip. Click node → `onOpenNote` + recenter (reload
  ego on the clicked node). Preserved.
- **Galaxie mode:** fetch `/api/kb/galaxy`. Nodes colored by cluster, sized by
  degree. Edges thin, **tinted by their source node's cluster color** at low
  opacity. Legend = clusters (color + label + count, click-to-isolate). Click
  node → switch to ego mode on that note (`onOpenNote` + `show` ego).
- **Labels:** `nodeLabel` only (hover HTML tooltip via `esc()`); **no always-on
  text**. Removes the text wall.
- **Stats panel:** nodes / edges / (ego: semantic count, types) | (galaxy:
  clusters).
- **Perf knobs:** reasonable `cooldownTicks`/`warmupTicks`; no directional
  particles; galaxy edge opacity low; bloom params tuned to avoid white-out.
- **Graceful degradation:** galaxy with `clustered:false` → hint "Cluster zuerst
  berechnen (Clusters-Tab → Neu berechnen)"; ego node without `cluster_id` →
  `UNCLUSTERED_COLOR`.

## Components / responsibilities

| File | New/Changed | Responsibility |
|---|---|---|
| `api/apps/cluster_lookup.py` | new | Read cluster cache → id↔cluster map + cluster metadata (with topic labels); memoized. |
| `api/scripts/label_clusters.py` | new | LLM topic-labeling of clusters → `cluster_labels.json` (offline/triggered). |
| `api/apps/kb_edge_builder.py` | changed | `get_ego_graph` adds `cluster_id` per node. |
| `api/routes/knowledge_graph.py` | changed | `EgoGraphResponse` node gains optional `cluster_id`; new `GET /api/kb/galaxy`. |
| `frontend/src/components/cluster-colors.js` | new | Pure cluster→color ramp + constants. Unit-tested. |
| `frontend/src/components/graph-semantics.js` | reused | Ego edge classification/colors/legend (unchanged). |
| `frontend/src/components/graph-view.js` | rewritten | 3D engine, bloom, ego/galaxy modes, toggle, cluster node colors, hover labels, legend, stats. |
| `frontend/package.json` | changed | `3d-force-graph` + `three` added; `force-graph` removable. |

## Data flow

```
Ego:    toggle=ego  → GET /api/kb/:id/ego-graph
        nodes: clusterColor(cluster_id), center highlighted
        edges: connection_type colors (graph-semantics), faint
        click node → onOpenNote + reload ego (recenter)

Galaxie: toggle=galaxy → GET /api/kb/galaxy?per_cluster=50&min_weight=0.3
        nodes: clusterColor(cluster_id), size ∝ degree
        edges: source-cluster tint, low opacity
        legend: clusters (isolate on click)
        click node → onOpenNote + switch to ego on that note
```

## Error handling

- Galaxy fetch fails / offline → empty graph + existing render guard + hint.
- `clustered:false` (no cluster cache) → explicit "run clustering" hint; nodes
  that do render use `UNCLUSTERED_COLOR`.
- Missing/nullable fields (`cluster_id`, `connection_type`, `content`,
  `degree`) → safe fallbacks (cluster→unclustered color, content→"Notiz",
  degree→0).
- Bloom/composer unavailable (WebGL/init failure) → catch and fall back to
  no-bloom rendering rather than throwing; log once.
- Keep the finite-coordinate guard discipline: never feed non-finite values to
  rendering APIs (3d-force-graph handles node positions internally, but any
  custom object sizing must guard).

## Testing / verification

- **Pure units (vitest):** `cluster-colors.js` — determinism (same id → same
  color), distinctness/format of output, constant exports. `graph-semantics.js`
  tests remain green (reused).
- **Backend:** `cluster_lookup` map inversion, topic-label merge with
  signature match/mismatch (uses label vs `"Cluster N"` fallback), and
  empty-cache degradation;
  `/api/kb/galaxy` returns ≤ `per_cluster × clusters` nodes, edges respect
  `min_weight` + `max_edges`, every node carries a `cluster_id`, and
  `clustered:false` path when no cache. (Run via the project's pytest in the
  api container.)
- **Manual / interactive (required — this is the gap that bit us before):**
  open a note with edges → Ego mode shows cluster-colored glowing nodes, no
  text wall, hover reveals labels/explanations, drag rotates, scroll zooms,
  click recenters. Toggle → Galaxie shows the sampled multi-cluster galaxy with
  bloom; legend isolates a cluster; clicking a node opens it in Ego. Verify
  Editor/Clusters tabs unaffected. Confirm the console is clean.

## Risks

- **3D perf with bloom** at ~1,250 nodes / 5k edges: should be smooth; bloom is
  the main cost. Mitigate with tuned bloom params, low edge opacity, no
  particles, and the `max_edges` cap.
- **Bundle size:** three.js is heavy. Acceptable given the visual goal; consider
  dynamic import of the graph module so the editor path isn't penalized
  (optional optimization, not required for correctness).
- **Cluster cache staleness/absence:** galaxy depends on clustering having run;
  handled by the `clustered:false` degradation path.
- **Topic-label staleness/cost:** labels are produced offline by
  `label_clusters.py` (LLM cost is bounded — one call per cluster, ~25). After
  re-clustering the signature mismatches and the legend shows `"Cluster N"`
  until the script is rerun. The request paths never call the LLM inline.
- **Ego data density unchanged:** a per-note ego (~24 nodes) is inherently small;
  the Galaxie mode is what delivers the reference's density.
