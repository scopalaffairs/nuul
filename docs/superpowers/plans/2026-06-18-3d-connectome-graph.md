# 3D Connectome Knowledge Graph Implementation Plan

> **STATUS: **COMPLETED IN PART, THEN SUPERSEDED (2026-06).** The backend landed and is still live: `apps/cluster_lookup.py`, `apps/cluster_labeling.py`, `apps/galaxy_graph.py`, `GET /api/kb/galaxy`, `scripts/label_clusters.py`, `components/cluster-colors.js`. The **3D frontend was reverted** in `1799f68` and replaced by a 2D force-directed SVG graph — the bloom looked worse the more it was tuned (the reasoning is preserved in `frontend/src/components/graph-view.js`). There is no Galaxie toggle in the UI, though the endpoint that fed it is still served.**
>
> The checkboxes below were never ticked — this project does not tick them.
> Do not treat the unchecked boxes as remaining work. The code is the record.

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Turn the Graph tab into a 3D, bloom-lit connectome — cluster-colored glowing nodes, hover-only labels, and an Ego/Galaxie mode toggle backed by a sampled galaxy endpoint with LLM topic-labeled clusters.

**Architecture:** Backend stays additive — a `cluster_lookup` helper reads the existing pgvector-KMeans cache, an offline `label_clusters` script writes topic labels, the ego-graph response gains an optional `cluster_id`, and a new `GET /api/kb/galaxy` returns a per-cluster-sampled global graph. Frontend swaps `force-graph` (2D) for `3d-force-graph` (three.js) + `UnrealBloomPass`, reuses the existing `graph-semantics.js`, adds a pure `cluster-colors.js`, and rewrites `graph-view.js` for two modes.

**Tech Stack:** FastAPI + SQLAlchemy (Postgres/pgvector), pytest; vanilla ES modules, Vite, vitest; `3d-force-graph` + `three` (new frontend deps); existing `openai` SDK via `infrastructure.external_apis.openai_gateway`.

## Global Constraints

- **Backend changes are additive and backward-compatible only:** new files, a new endpoint, and one new **optional** field (`cluster_id`) on the ego-graph node. No clustering-algorithm change. No change to existing response shapes beyond that optional field.
- **No change to Editor or Clusters views**, `index.html`, or `main-focus.js`.
- **Preserve `GraphView`'s public API:** constructor `({ apiBase = "", onOpenNote = null })`, `show(noteId)`, `hide()`, settable `onClose`, window-resize handling, and ego click-to-recenter (clicking a node calls `onOpenNote(id)` then reloads the ego-graph centered on it).
- **Preserve the ego empty-state German copy:** no note open → `"Keine Notiz geöffnet — öffne oder speichere zuerst eine Notiz."`; note with <2 nodes or 0 edges → `"Diese Notiz hat noch keine KB-Edges. Baue zuerst Layer 1 (⌘K → KB-Edges bauen)."`
- **Galaxy must be sampled:** never return ~18k nodes. Per-cluster top-k (`per_cluster` default 50), edges filtered by `min_weight` default 0.3 and capped at `max_edges` default 5000.
- **The LLM is only ever called by `scripts/label_clusters.py`** (offline). The ego-graph and galaxy request paths read cached labels only — never call the LLM inline.
- **`connection_type` is open-vocabulary; `cluster_id` and all Layer-2 edge fields are nullable** — handle with safe fallbacks.
- **Cluster colors are deterministic** (golden-angle HSL), never a hardcoded per-id table.
- Backend pytest runs in the api container: `docker compose exec -T api python -m pytest <path> -v` (run from the repo root; the container's workdir is `/app`, tests live at `/app/tests`). Frontend tests: `npx vitest run <path>` from `frontend/`.

## File Structure

| File | New/Changed | Responsibility |
|---|---|---|
| `api/apps/cluster_lookup.py` | new | Read cluster cache + labels cache → `message_id→cluster_id` map and per-cluster metadata (topic label, count). Pure builders + thin loaders. |
| `api/apps/cluster_labeling.py` | new | Pure helpers for topic-labeling (prompt build, response parse, doc assembly) + async `generate_labels`. |
| `api/scripts/label_clusters.py` | new | Thin CLI entrypoint calling `cluster_labeling`. |
| `api/apps/galaxy_graph.py` | new | Pure sampling/edge-filter helpers for the galaxy. |
| `api/apps/kb_edge_builder.py` | changed | `get_ego_graph` attaches `cluster_id` to each node. |
| `api/routes/knowledge_graph.py` | changed | `GraphNode` gains optional `cluster_id`; new `GET /api/kb/galaxy`. |
| `frontend/src/components/cluster-colors.js` | new | Pure cluster→color ramp + constants. Unit-tested. |
| `frontend/src/components/graph-semantics.js` | reused | Ego edge classification/colors/legend (unchanged). |
| `frontend/src/components/graph-view.js` | rewritten | 3D engine, bloom, ego mode (Task 6) + galaxy mode & toggle (Task 7). |
| `frontend/package.json` | changed | add `3d-force-graph` + `three`. |

**Note on a deliberate simplification vs. the spec:** the spec mentions memoizing the cluster-cache read "keyed on mtime." This plan reads the cache file per request instead — the files are small and the endpoint is low-QPS. This keeps the loaders trivial and side-effect-free for testing. (Transparent, justified YAGNI deviation.)

---

## Task 1: `cluster_lookup` — cache → cluster map + metadata

**Files:**
- Create: `api/apps/cluster_lookup.py`
- Test: `api/tests/test_cluster_lookup.py`

**Interfaces:**
- Consumes: nothing (reads JSON cache files).
- Produces (used by Tasks 3, 4):
  - `signature_of(state: dict|None) -> str`
  - `build_cluster_map(state: dict|None) -> dict[str,int]`
  - `build_clusters(state: dict|None, labels_doc: dict|None) -> list[dict]` — each `{cluster_id:int, label:str, count:int}`
  - `attach_cluster_ids(nodes: list[dict], cluster_map: dict[str,int]) -> None` — sets `node["cluster_id"]` (or `None`) in place
  - `get_cluster_map() -> dict[str,int]`, `get_clusters() -> list[dict]`

- [ ] **Step 1: Write the failing tests**

Create `api/tests/test_cluster_lookup.py`:

```python
from apps.cluster_lookup import (
    signature_of, build_cluster_map, build_clusters, attach_cluster_ids,
)

STATE = {
    "last_update": "2026-06-18T00:00:00",
    "cluster_count": 2,
    "clusters": {
        "0": {"message_count": 2, "message_ids": ["a", "b"]},
        "1": {"message_count": 1, "message_ids": ["c"]},
    },
}


def test_build_cluster_map_inverts_message_ids():
    assert build_cluster_map(STATE) == {"a": 0, "b": 0, "c": 1}


def test_build_cluster_map_empty():
    assert build_cluster_map(None) == {}
    assert build_cluster_map({}) == {}


def test_signature_of():
    assert signature_of(STATE) == "2026-06-18T00:00:00::2"
    assert signature_of(None) == ""


def test_build_clusters_uses_labels_on_signature_match():
    labels_doc = {"signature": signature_of(STATE), "labels": {"0": "Dreams", "1": "Projects"}}
    assert build_clusters(STATE, labels_doc) == [
        {"cluster_id": 0, "label": "Dreams", "count": 2},
        {"cluster_id": 1, "label": "Projects", "count": 1},
    ]


def test_build_clusters_falls_back_on_stale_labels():
    labels_doc = {"signature": "OLD::9", "labels": {"0": "Dreams"}}
    clusters = build_clusters(STATE, labels_doc)
    assert [c["label"] for c in clusters] == ["Cluster 0", "Cluster 1"]


def test_build_clusters_without_labels_doc():
    assert [c["label"] for c in build_clusters(STATE, None)] == ["Cluster 0", "Cluster 1"]


def test_attach_cluster_ids_sets_known_and_none():
    nodes = [{"id": "a"}, {"id": "x"}]
    attach_cluster_ids(nodes, {"a": 3})
    assert nodes[0]["cluster_id"] == 3
    assert nodes[1]["cluster_id"] is None
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `docker compose exec -T api python -m pytest tests/test_cluster_lookup.py -v`
Expected: FAIL — `ModuleNotFoundError: No module named 'apps.cluster_lookup'`.

- [ ] **Step 3: Implement the module**

Create `api/apps/cluster_lookup.py`:

```python
"""
Cluster lookup: read the cached pgvector-KMeans clustering state and expose a
message_id -> cluster_id map plus per-cluster metadata (with topic labels).

The LLM is never called here; topic labels are read from cluster_labels.json
(produced offline by scripts/label_clusters.py).
"""
import json
import os

CLUSTERING_CACHE_PATHS = [
    "/app/data/clustering_state.json",
    "/tmp/clustering_state.json",
]
LABELS_CACHE_PATHS = [
    "/app/data/cluster_labels.json",
    "/tmp/cluster_labels.json",
]


def _load_json(paths):
    for p in paths:
        if os.path.exists(p):
            try:
                with open(p, "r") as f:
                    return json.load(f)
            except (json.JSONDecodeError, OSError):
                return None
    return None


def load_clustering_state():
    return _load_json(CLUSTERING_CACHE_PATHS)


def load_labels():
    return _load_json(LABELS_CACHE_PATHS)


def signature_of(state) -> str:
    """Stable signature of a clustering run; used to detect stale labels."""
    if not state:
        return ""
    return f"{state.get('last_update')}::{state.get('cluster_count')}"


def build_cluster_map(state) -> dict:
    """Invert clusters[cid].message_ids into {message_id(str): cluster_id(int)}."""
    out = {}
    if not state:
        return out
    for cid, cluster in (state.get("clusters") or {}).items():
        try:
            cid_int = int(cid)
        except (TypeError, ValueError):
            continue
        for mid in (cluster.get("message_ids") or []):
            out[str(mid)] = cid_int
    return out


def build_clusters(state, labels_doc) -> list:
    """Per-cluster metadata [{cluster_id, label, count}].

    Topic labels from labels_doc are used only when its signature matches this
    clustering state; otherwise label falls back to "Cluster {id}".
    """
    if not state:
        return []
    labels = {}
    if labels_doc and labels_doc.get("signature") == signature_of(state):
        labels = labels_doc.get("labels") or {}
    out = []
    for cid, cluster in (state.get("clusters") or {}).items():
        try:
            cid_int = int(cid)
        except (TypeError, ValueError):
            continue
        label = labels.get(str(cid_int)) or f"Cluster {cid_int}"
        out.append({
            "cluster_id": cid_int,
            "label": label,
            "count": cluster.get("message_count", len(cluster.get("message_ids") or [])),
        })
    out.sort(key=lambda c: c["cluster_id"])
    return out


def attach_cluster_ids(nodes, cluster_map) -> None:
    """Set node['cluster_id'] from the map (None if unknown), in place."""
    for n in (nodes or []):
        n["cluster_id"] = cluster_map.get(str(n.get("id")))


def get_cluster_map() -> dict:
    return build_cluster_map(load_clustering_state())


def get_clusters() -> list:
    state = load_clustering_state()
    if not state:
        return []
    return build_clusters(state, load_labels())
```

- [ ] **Step 4: Run the tests to verify they pass**

Run: `docker compose exec -T api python -m pytest tests/test_cluster_lookup.py -v`
Expected: PASS — 7 passed.

- [ ] **Step 5: Commit**

```bash
git add api/apps/cluster_lookup.py api/tests/test_cluster_lookup.py
git commit -m "feat(api): cluster_lookup — cache to cluster map + labeled metadata

Co-Authored-By: Claude Opus 4.8 <noreply@anthropic.com>"
```

---

## Task 2: `cluster_labeling` + `label_clusters` script

**Files:**
- Create: `api/apps/cluster_labeling.py`
- Create: `api/scripts/label_clusters.py`
- Test: `api/tests/test_cluster_labeling.py`

**Interfaces:**
- Consumes: `cluster_lookup.signature_of`, `cluster_lookup.load_clustering_state`; `config.OPENAI_MODEL`; `infrastructure.external_apis.openai_gateway.resilient_chat`.
- Produces:
  - `build_label_prompt(content_samples: list[str]|None) -> str`
  - `parse_label_response(content: str) -> str`
  - `build_labels_doc(state: dict, label_by_id: dict[str,str]) -> dict`
  - `async generate_labels(state: dict) -> dict[str,str]`

- [ ] **Step 1: Write the failing tests**

Create `api/tests/test_cluster_labeling.py`:

```python
from apps.cluster_labeling import (
    build_label_prompt, parse_label_response, build_labels_doc,
)


def test_build_label_prompt_includes_samples_and_json_hint():
    p = build_label_prompt(["alpha note", "beta note"])
    assert "alpha note" in p and "beta note" in p
    assert "JSON" in p


def test_build_label_prompt_caps_at_eight_samples():
    p = build_label_prompt([f"s{i}" for i in range(20)])
    assert "s7" in p and "s8" not in p


def test_parse_label_response_extracts_label():
    assert parse_label_response('{"label": "Graph Theory"}') == "Graph Theory"


def test_parse_label_response_trims_to_five_words():
    assert parse_label_response('{"label": "one two three four five six"}') == "one two three four five"


def test_parse_label_response_bad_json():
    assert parse_label_response("not json") == ""
    assert parse_label_response('{"nope": 1}') == ""


def test_build_labels_doc_carries_signature():
    state = {"last_update": "T", "cluster_count": 1, "clusters": {}}
    assert build_labels_doc(state, {"0": "X"}) == {"signature": "T::1", "labels": {"0": "X"}}
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `docker compose exec -T api python -m pytest tests/test_cluster_labeling.py -v`
Expected: FAIL — `ModuleNotFoundError: No module named 'apps.cluster_labeling'`.

- [ ] **Step 3: Implement the module**

Create `api/apps/cluster_labeling.py`:

```python
"""
LLM topic-labeling for clusters. Pure helpers + an async generator that calls
the project's resilient OpenAI gateway. Invoked offline by
scripts/label_clusters.py — never from a request path.
"""
import json

from apps.cluster_lookup import signature_of
from config import OPENAI_MODEL
from infrastructure.external_apis.openai_gateway import resilient_chat


def build_label_prompt(content_samples) -> str:
    samples = "\n".join(f"- {s}" for s in (content_samples or [])[:8])
    return (
        "Below are sample notes from one cluster of a personal knowledge base. "
        "Give a concise topic label of 2-4 words capturing their common theme. "
        'Return JSON: {"label": "..."}.\n\n'
        f"Samples:\n{samples}"
    )


def parse_label_response(content: str) -> str:
    """Extract and clean the label from the LLM JSON response."""
    try:
        data = json.loads(content)
    except (json.JSONDecodeError, TypeError):
        return ""
    if not isinstance(data, dict):
        return ""
    label = (data.get("label") or "").strip().strip('"').strip()
    return " ".join(label.split()[:5])


def build_labels_doc(state, label_by_id) -> dict:
    return {"signature": signature_of(state), "labels": dict(label_by_id)}


async def _label_one(cluster) -> str:
    resp = await resilient_chat(
        model=OPENAI_MODEL,
        messages=[
            {"role": "system", "content": "You label clusters of notes with short topic names."},
            {"role": "user", "content": build_label_prompt(cluster.get("content_samples"))},
        ],
        response_format={"type": "json_object"},
        temperature=0.2,
    )
    return parse_label_response(resp.choices[0].message.content)


async def generate_labels(state) -> dict:
    """Return {cluster_id(str): label} for every cluster that labels successfully."""
    label_by_id = {}
    for cid, cluster in (state.get("clusters") or {}).items():
        try:
            label = await _label_one(cluster)
        except Exception as e:  # noqa: BLE001 - keep labeling resilient
            print(f"⚠️ Cluster {cid} labeling failed: {e}")
            label = ""
        if label:
            label_by_id[str(int(cid))] = label
            print(f"🔹 Cluster {cid}: {label}")
    return label_by_id
```

- [ ] **Step 4: Run the tests to verify they pass**

Run: `docker compose exec -T api python -m pytest tests/test_cluster_labeling.py -v`
Expected: PASS — 6 passed.

- [ ] **Step 5: Create the CLI entrypoint**

Create `api/scripts/label_clusters.py`:

```python
#!/usr/bin/env python3
"""
Generate concise LLM topic labels for clusters and cache them.

Reads clustering_state.json and writes cluster_labels.json next to it. Run
after clustering:

    docker compose exec api python scripts/label_clusters.py
"""
import asyncio
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))

from apps.cluster_labeling import build_labels_doc, generate_labels
from apps.cluster_lookup import load_clustering_state

OUTPUT_PATH = Path("/app/data/cluster_labels.json")


async def main():
    state = load_clustering_state()
    if not state:
        print("⚠️ No clustering cache found. Run clustering first.")
        return
    label_by_id = await generate_labels(state)
    doc = build_labels_doc(state, label_by_id)
    OUTPUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    with open(OUTPUT_PATH, "w") as f:
        json.dump(doc, f, indent=2)
    print(f"✅ Wrote {len(label_by_id)} labels to {OUTPUT_PATH}")


if __name__ == "__main__":
    asyncio.run(main())
```

- [ ] **Step 6: Commit**

```bash
git add api/apps/cluster_labeling.py api/scripts/label_clusters.py api/tests/test_cluster_labeling.py
git commit -m "feat(api): offline LLM cluster topic-labeling

Co-Authored-By: Claude Opus 4.8 <noreply@anthropic.com>"
```

---

## Task 3: Ego-graph `cluster_id` enrichment

**Files:**
- Modify: `api/apps/kb_edge_builder.py` (`get_ego_graph`)
- Modify: `api/routes/knowledge_graph.py` (`GraphNode` schema)

**Interfaces:**
- Consumes: `cluster_lookup.get_cluster_map`, `cluster_lookup.attach_cluster_ids` (Task 1).
- Produces: ego-graph node dicts now carry `cluster_id: Optional[int]`; `GraphNode` schema accepts it.

This task has no new unit test — `attach_cluster_ids` is already tested in Task 1, and `get_ego_graph` requires a live DB. Verification is the build/import check plus the manual ego check in Task 6.

- [ ] **Step 1: Attach cluster ids in `get_ego_graph`**

In `api/apps/kb_edge_builder.py`, the `get_ego_graph` method currently ends:

```python
        return {
            "nodes": list(nodes.values()),
            "edges": edges
        }
```

Replace that return with:

```python
        from apps.cluster_lookup import attach_cluster_ids, get_cluster_map

        node_list = list(nodes.values())
        attach_cluster_ids(node_list, get_cluster_map())
        return {
            "nodes": node_list,
            "edges": edges
        }
```

(Local import avoids any import-time coupling and matches the file's existing in-method import style.)

- [ ] **Step 2: Add the optional field to the response schema**

In `api/routes/knowledge_graph.py`, the `GraphNode` model is:

```python
class GraphNode(BaseModel):
    id: str
    content: str
    created_at: Optional[str]
    depth: int
```

Add the optional field:

```python
class GraphNode(BaseModel):
    id: str
    content: str
    created_at: Optional[str]
    depth: int
    cluster_id: Optional[int] = None
```

- [ ] **Step 3: Verify import/collection is clean**

Run: `docker compose exec -T api python -m pytest tests/ -k "ego or cluster" -q`
Expected: collection succeeds and the cluster_lookup/labeling tests pass (no import errors from the edited modules). If a pre-existing ego characterization test exists it should remain green.

- [ ] **Step 4: Commit**

```bash
git add api/apps/kb_edge_builder.py api/routes/knowledge_graph.py
git commit -m "feat(api): attach optional cluster_id to ego-graph nodes

Co-Authored-By: Claude Opus 4.8 <noreply@anthropic.com>"
```

---

## Task 4: `GET /api/kb/galaxy` (sampled global graph)

**Files:**
- Create: `api/apps/galaxy_graph.py`
- Test: `api/tests/test_galaxy_graph.py`
- Modify: `api/routes/knowledge_graph.py` (new endpoint)

**Interfaces:**
- Consumes: `cluster_lookup.get_cluster_map`, `cluster_lookup.get_clusters` (Task 1); models `Message`, `KBEdge`.
- Produces:
  - `select_top_k_per_cluster(cluster_map: dict[str,int], degree_map: dict[str,int], per_cluster: int) -> set[str]`
  - `filter_edges_within(edges: list[dict], node_ids: set[str], min_weight: float, max_edges: int) -> list[dict]`
  - HTTP `GET /api/kb/galaxy` → `{nodes, edges, clusters, clustered}`

- [ ] **Step 1: Write the failing tests**

Create `api/tests/test_galaxy_graph.py`:

```python
from apps.galaxy_graph import select_top_k_per_cluster, filter_edges_within


def test_select_top_k_per_cluster_balances_and_caps():
    cluster_map = {"a": 0, "b": 0, "c": 0, "d": 1, "e": 1}
    degree = {"a": 5, "b": 3, "c": 1, "d": 9, "e": 2}
    assert select_top_k_per_cluster(cluster_map, degree, 2) == {"a", "b", "d", "e"}


def test_select_top_k_tie_breaks_by_id():
    cluster_map = {"b": 0, "a": 0}
    degree = {"a": 1, "b": 1}
    assert select_top_k_per_cluster(cluster_map, degree, 1) == {"a"}


def test_filter_edges_within_respects_set_weight_and_sorts():
    edges = [
        {"source": "a", "target": "b", "weight": 0.9},
        {"source": "a", "target": "z", "weight": 0.95},  # z not in set
        {"source": "a", "target": "c", "weight": 0.2},   # below min
        {"source": "b", "target": "c", "weight": 0.8},
    ]
    assert filter_edges_within(edges, {"a", "b", "c"}, 0.3, 10) == [
        {"source": "a", "target": "b", "weight": 0.9},
        {"source": "b", "target": "c", "weight": 0.8},
    ]


def test_filter_edges_within_caps():
    edges = [
        {"source": "a", "target": "b", "weight": 0.9},
        {"source": "b", "target": "c", "weight": 0.8},
    ]
    kept = filter_edges_within(edges, {"a", "b", "c"}, 0.3, 1)
    assert len(kept) == 1 and kept[0]["weight"] == 0.9
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `docker compose exec -T api python -m pytest tests/test_galaxy_graph.py -v`
Expected: FAIL — `ModuleNotFoundError: No module named 'apps.galaxy_graph'`.

- [ ] **Step 3: Implement the pure helpers**

Create `api/apps/galaxy_graph.py`:

```python
"""Pure sampling/edge helpers for the galaxy (global) knowledge graph."""
from collections import defaultdict


def select_top_k_per_cluster(cluster_map, degree_map, per_cluster) -> set:
    """Pick the top `per_cluster` highest-degree message ids in each cluster.

    Tie-break by message id ascending so the selection is deterministic.
    """
    by_cluster = defaultdict(list)
    for mid, cid in cluster_map.items():
        by_cluster[cid].append(mid)
    selected = set()
    for mids in by_cluster.values():
        mids.sort(key=lambda m: (-degree_map.get(m, 0), m))
        selected.update(mids[:per_cluster])
    return selected


def filter_edges_within(edges, node_ids, min_weight, max_edges) -> list:
    """Keep edges with both endpoints in node_ids and weight >= min_weight,
    sorted by weight desc, capped at max_edges."""
    node_ids = set(node_ids)
    kept = [
        e for e in edges
        if e["source"] in node_ids and e["target"] in node_ids
        and (e.get("weight") or 0) >= min_weight
    ]
    kept.sort(key=lambda e: -(e.get("weight") or 0))
    return kept[:max_edges]
```

- [ ] **Step 4: Run the tests to verify they pass**

Run: `docker compose exec -T api python -m pytest tests/test_galaxy_graph.py -v`
Expected: PASS — 4 passed.

- [ ] **Step 5: Add the endpoint**

In `api/routes/knowledge_graph.py`, add this endpoint after the existing `get_ego_graph` endpoint (the router has `prefix="/api/kb"`; `Query`, `Depends`, `Session`, `get_db`, `Message`, `KBEdge` are already imported in this module — if `func` from sqlalchemy is not imported, the local import below covers it):

```python
@router.get("/galaxy")
async def get_galaxy(
    per_cluster: int = Query(50, ge=1, le=500, description="Top-degree nodes per cluster"),
    min_weight: float = Query(0.3, ge=0.0, le=1.0, description="Minimum edge weight"),
    max_edges: int = Query(5000, ge=1, le=50000, description="Hard cap on returned edges"),
    db: Session = Depends(get_db),
):
    """Sampled global cluster-graph for the 'Galaxie' view.

    Returns per-cluster top-degree nodes, weight-thresholded edges among them,
    and cluster metadata. `clustered` is False when no clustering cache exists.
    """
    from uuid import UUID
    from sqlalchemy import func
    from apps.cluster_lookup import get_cluster_map, get_clusters
    from apps.galaxy_graph import select_top_k_per_cluster, filter_edges_within

    cluster_map = get_cluster_map()
    if not cluster_map:
        return {"nodes": [], "edges": [], "clusters": [], "clustered": False}

    # Degree per message from kb_edge, both endpoints.
    degree = {}
    for col in (KBEdge.source_id, KBEdge.target_id):
        for mid, cnt in db.query(col, func.count()).group_by(col).all():
            degree[str(mid)] = degree.get(str(mid), 0) + cnt

    selected = select_top_k_per_cluster(cluster_map, degree, per_cluster)
    if not selected:
        return {"nodes": [], "edges": [], "clusters": [], "clustered": True}

    sel_uuids = [UUID(s) for s in selected]
    msgs = db.query(Message).filter(Message.id.in_(sel_uuids)).all()
    nodes = [{
        "id": str(m.id),
        "content": (m.content or "")[:100],
        "cluster_id": cluster_map.get(str(m.id)),
        "degree": degree.get(str(m.id), 0),
    } for m in msgs]

    raw_edges = [{
        "source": str(e.source_id),
        "target": str(e.target_id),
        "weight": e.weight,
    } for e in db.query(KBEdge).filter(
        KBEdge.source_id.in_(sel_uuids),
        KBEdge.target_id.in_(sel_uuids),
        KBEdge.weight >= min_weight,
    ).all()]
    edges = filter_edges_within(raw_edges, selected, min_weight, max_edges)

    present = {n["cluster_id"] for n in nodes}
    clusters = [c for c in get_clusters() if c["cluster_id"] in present]
    return {"nodes": nodes, "edges": edges, "clusters": clusters, "clustered": True}
```

- [ ] **Step 6: Verify the endpoint responds (integration, after stack is up)**

Bring the stack up if not running. Then:

Run: `curl -s "http://localhost:8000/api/kb/galaxy?per_cluster=50" | python -m json.tool | head -40`
Expected: JSON with `clustered: true`, a `nodes` array (≤ `per_cluster × cluster_count`, each with `cluster_id` and `degree`), an `edges` array (length ≤ 5000, all weights ≥ 0.3), and a `clusters` array of `{cluster_id, label, count}`. If clustering has never run, expect `clustered: false` and empty arrays (then run clustering + `scripts/label_clusters.py`).

- [ ] **Step 7: Commit**

```bash
git add api/apps/galaxy_graph.py api/tests/test_galaxy_graph.py api/routes/knowledge_graph.py
git commit -m "feat(api): GET /api/kb/galaxy — sampled global cluster graph

Co-Authored-By: Claude Opus 4.8 <noreply@anthropic.com>"
```

---

## Task 5: `cluster-colors.js` (pure color ramp)

**Files:**
- Create: `frontend/src/components/cluster-colors.js`
- Test: `frontend/src/components/cluster-colors.test.js`

**Interfaces:**
- Produces (used by Tasks 6, 7): `clusterColor(clusterId: number|null) -> string`, `CENTER_COLOR: string`, `UNCLUSTERED_COLOR: string`.

- [ ] **Step 1: Write the failing tests**

Create `frontend/src/components/cluster-colors.test.js`:

```js
import { describe, it, expect } from "vitest";
import { clusterColor, CENTER_COLOR, UNCLUSTERED_COLOR } from "./cluster-colors.js";

describe("clusterColor", () => {
  it("is deterministic for the same id", () => {
    expect(clusterColor(3)).toBe(clusterColor(3));
  });
  it("returns distinct values for different ids", () => {
    expect(clusterColor(0)).not.toBe(clusterColor(1));
  });
  it("returns an hsl string in the tuned ramp", () => {
    expect(clusterColor(2)).toMatch(/^hsl\(\d+(\.\d+)?, 70%, 62%\)$/);
  });
  it("falls back for null / non-finite", () => {
    expect(clusterColor(null)).toBe(UNCLUSTERED_COLOR);
    expect(clusterColor(undefined)).toBe(UNCLUSTERED_COLOR);
    expect(clusterColor(NaN)).toBe(UNCLUSTERED_COLOR);
  });
  it("exports the constants", () => {
    expect(CENTER_COLOR).toBe("#f5f3ff");
    expect(UNCLUSTERED_COLOR).toBe("#5b6573");
  });
});
```

- [ ] **Step 2: Run the tests to verify they fail**

Run (in `frontend/`): `npx vitest run src/components/cluster-colors.test.js`
Expected: FAIL — cannot resolve `./cluster-colors.js`.

- [ ] **Step 3: Implement the module**

Create `frontend/src/components/cluster-colors.js`:

```js
/**
 * Deterministic cluster color ramp — golden-angle hue stepping for ~25 distinct,
 * legible hues on black. Pure; no DOM. Unit-tested.
 */
export const CENTER_COLOR = "#f5f3ff";       // ego center note
export const UNCLUSTERED_COLOR = "#5b6573";  // node with no cluster

export function clusterColor(clusterId) {
  if (clusterId == null || !Number.isFinite(clusterId)) return UNCLUSTERED_COLOR;
  const hue = (clusterId * 137.508) % 360;
  return `hsl(${hue.toFixed(1)}, 70%, 62%)`;
}
```

- [ ] **Step 4: Run the tests to verify they pass**

Run (in `frontend/`): `npx vitest run src/components/cluster-colors.test.js`
Expected: PASS — 5 passed.

- [ ] **Step 5: Commit**

```bash
git add frontend/src/components/cluster-colors.js frontend/src/components/cluster-colors.test.js
git commit -m "feat(graph): deterministic cluster color ramp

Co-Authored-By: Claude Opus 4.8 <noreply@anthropic.com>"
```

---

## Task 6: `graph-view.js` 3D rewrite — Ego mode

**Files:**
- Modify: `frontend/package.json` (add `3d-force-graph`, `three`)
- Modify: `frontend/src/components/graph-view.js` (full rewrite, ego mode)

**Interfaces:**
- Consumes: `graph-semantics.js` (`classifyEdges`, `buildColorMap`, `summarize`, `humanizeType`, `formatAxis`, `SIMILARITY_COLOR`), `cluster-colors.js` (`clusterColor`, `CENTER_COLOR`).
- Produces: a 3D `GraphView` with the same public API. Internal methods Task 7 extends: `_ensureGraph`, `_loadEgo`, `_renderStats`, `_renderLegend`, `_setMode` (introduced here as ego-only, extended in Task 7), `_build` head markup.

This task delivers a working 3D ego view (no toggle yet). Verified by build + the manual checklist. Galaxy + toggle are Task 7.

- [ ] **Step 1: Add the dependencies**

Edit `frontend/package.json` `dependencies` — add:

```json
        "3d-force-graph": "^1.73.0",
        "three": "^0.161.0",
```

Then install (host shell, in `frontend/`):

Run: `npm install`
Expected: `3d-force-graph` and `three` appear under `node_modules/`. (Registry confirmed reachable. If the resolved `3d-force-graph` lacks `postProcessingComposer`, the bloom step's try/catch degrades gracefully — report it as a concern.)

- [ ] **Step 2: Rewrite the component**

Overwrite `frontend/src/components/graph-view.js` with:

```js
/**
 * GraphView — 3D knowledge graph (3d-force-graph + UnrealBloom).
 *
 * Ego mode: per-note neighbourhood from /api/kb/:id/ego-graph. Nodes coloured
 * by cluster, edges by semantic connection_type. Clicking a node recenters and
 * loads that note. Labels appear on hover only.
 */
import ForceGraph3D from "3d-force-graph";
import { UnrealBloomPass } from "three/examples/jsm/postprocessing/UnrealBloomPass.js";
import {
  classifyEdges, buildColorMap, summarize, humanizeType, formatAxis, SIMILARITY_COLOR,
} from "./graph-semantics.js";
import { clusterColor, CENTER_COLOR } from "./cluster-colors.js";

let stylesInjected = false;

const esc = (s) => String(s == null ? "" : s)
  .replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;").replace(/"/g, "&quot;");

const hexToRgba = (hex, a) => {
  const h = String(hex).replace("#", "");
  return `rgba(${parseInt(h.slice(0, 2), 16)},${parseInt(h.slice(2, 4), 16)},${parseInt(h.slice(4, 6), 16)},${a})`;
};

export class GraphView {
  constructor({ apiBase = "", onOpenNote = null } = {}) {
    this.apiBase = apiBase;
    this.onOpenNote = onOpenNote;
    this.onClose = null;
    this.graph = null;
    this.centerId = null;
    this._typeFilter = null;
    this._maxW = 1;
    this._injectStyles();
    this._build();
  }

  _injectStyles() {
    if (stylesInjected) return;
    stylesInjected = true;
    const css = `
    .gv-overlay{position:fixed;inset:0;z-index:9000;display:none;flex-direction:column;
      background:radial-gradient(1100px 700px at 70% -10%,rgba(139,92,246,.12),transparent 60%),
                 radial-gradient(900px 600px at 8% 112%,rgba(59,130,246,.10),transparent 55%),#05060a}
    .gv-overlay.gv-on{display:flex}
    .gv-head{display:flex;align-items:center;justify-content:space-between;padding:14px 18px;
      border-bottom:1px solid rgba(255,255,255,.08);flex-shrink:0;gap:14px}
    .gv-title{font-size:1.05rem;font-weight:700;color:#f8fafc;white-space:nowrap}
    .gv-sub{font-size:12px;color:#8b95a5;margin-left:10px;font-weight:400}
    .gv-close{width:34px;height:34px;border-radius:8px;background:rgba(255,255,255,.06);
      border:1px solid rgba(255,255,255,.1);color:#cbd5e1;font-size:15px;cursor:pointer}
    .gv-close:hover{background:rgba(255,255,255,.12);color:#fff}
    .gv-canvas{flex:1;position:relative;min-height:0}
    .gv-hint{position:absolute;inset:0;display:flex;align-items:center;justify-content:center;
      color:#8b95a5;font-size:14px;text-align:center;padding:24px;z-index:2;pointer-events:none}
    .gv-panel{position:absolute;background:rgba(20,22,28,.82);border:1px solid rgba(255,255,255,.1);
      border-radius:10px;backdrop-filter:blur(8px);box-shadow:0 8px 32px rgba(0,0,0,.45);z-index:3}
    .gv-stats{left:16px;bottom:16px;display:flex;gap:18px;padding:12px 16px}
    .gv-stat .n{font-size:20px;font-weight:800;color:#f8fafc;line-height:1}
    .gv-stat .k{font-size:10px;text-transform:uppercase;letter-spacing:.06em;color:#8b95a5;margin-top:4px}
    .gv-legend{right:16px;bottom:16px;max-width:280px;padding:10px 12px;max-height:46vh;overflow:auto}
    .gv-legend h4{font-size:10px;text-transform:uppercase;letter-spacing:.07em;color:#8b95a5;margin:0 0 8px;font-weight:700}
    .gv-legend-row{display:flex;align-items:center;gap:8px;padding:4px 6px;border-radius:6px;cursor:pointer;
      font-size:12.5px;color:#cbd5e1;transition:background .12s}
    .gv-legend-row:hover{background:rgba(255,255,255,.06)}
    .gv-legend-row.on{background:rgba(255,255,255,.10)}
    .gv-legend-row i{width:9px;height:9px;border-radius:99px;flex-shrink:0}
    .gv-legend-row .lbl{flex:1;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
    .gv-legend-row .cnt{color:#8b95a5;font-variant-numeric:tabular-nums}
    .gv-legend-row.sim i{background:${SIMILARITY_COLOR};opacity:.7}
    .gv-legend-note{font-size:11px;color:#5b6573;margin-top:8px;line-height:1.4}`;
    const el = document.createElement("style");
    el.textContent = css;
    document.head.appendChild(el);
  }

  _build() {
    this.overlay = document.createElement("div");
    this.overlay.className = "gv-overlay";
    this.overlay.innerHTML = `
      <div class="gv-head">
        <div class="gv-title">⟢ Knowledge Graph <span class="gv-sub" id="gvSub"></span></div>
        <button class="gv-close" id="gvClose" aria-label="Schließen">✕</button>
      </div>
      <div class="gv-canvas" id="gvCanvas">
        <div class="gv-hint" id="gvHint">Öffne oder speichere eine Notiz (und baue KB-Edges), um den Graphen zu sehen.</div>
        <div class="gv-panel gv-stats" id="gvStats" style="display:none"></div>
        <div class="gv-panel gv-legend" id="gvLegend" style="display:none"></div>
      </div>`;
    document.body.appendChild(this.overlay);
    this.canvasEl = this.overlay.querySelector("#gvCanvas");
    this.hintEl = this.overlay.querySelector("#gvHint");
    this.subEl = this.overlay.querySelector("#gvSub");
    this.statsEl = this.overlay.querySelector("#gvStats");
    this.legendEl = this.overlay.querySelector("#gvLegend");
    this.overlay.querySelector("#gvClose").addEventListener("click", () => {
      this.hide();
      if (this.onClose) this.onClose();
    });
    window.addEventListener("resize", () => this._resize());
  }

  _resize() {
    if (this.graph && this.overlay.classList.contains("gv-on")) {
      this.graph.width(this.canvasEl.clientWidth).height(this.canvasEl.clientHeight);
    }
  }

  async show(noteId) {
    this.overlay.classList.add("gv-on");
    if (!noteId) {
      this._showHint("Keine Notiz geöffnet — öffne oder speichere zuerst eine Notiz.");
      this._hidePanels();
      return;
    }
    await this._loadEgo(noteId);
  }

  hide() { this.overlay.classList.remove("gv-on"); }

  _showHint(msg) { if (this.hintEl) { this.hintEl.textContent = msg; this.hintEl.style.display = "flex"; } }
  _hideHint() { if (this.hintEl) this.hintEl.style.display = "none"; }
  _hidePanels() {
    if (this.statsEl) this.statsEl.style.display = "none";
    if (this.legendEl) this.legendEl.style.display = "none";
  }

  _ensureGraph() {
    if (this.graph) return;
    this.graph = ForceGraph3D()(this.canvasEl)
      .backgroundColor("#05060a")
      .showNavInfo(false)
      .nodeRelSize(4)
      .nodeOpacity(0.95)
      .nodeLabel((n) => esc(n.label))
      .onNodeClick((n) => this._onNode(n));
    this._enableBloom();
  }

  _enableBloom() {
    try {
      const composer = this.graph.postProcessingComposer();
      const bloom = new UnrealBloomPass(undefined, 1.6, 0.5, 0.2);
      composer.addPass(bloom);
    } catch (e) {
      console.warn("GraphView: bloom unavailable, continuing without it:", e);
    }
  }

  async _loadEgo(noteId) {
    this.centerId = noteId;
    this._typeFilter = null;
    let data = { nodes: [], edges: [] };
    try {
      const res = await fetch(`${this.apiBase}/api/kb/${noteId}/ego-graph`);
      if (res.ok) data = await res.json();
    } catch (_) { /* offline */ }

    const nodes = data.nodes || [];
    const edges = data.edges || [];
    if (nodes.length < 2 || edges.length === 0) {
      this._showHint("Diese Notiz hat noch keine KB-Edges. Baue zuerst Layer 1 (⌘K → KB-Edges bauen).");
      this._hidePanels();
      return;
    }
    this._hideHint();

    const { semantic, similarity } = classifyEdges(edges);
    const { colorOf, legend } = buildColorMap(semantic);
    const summary = summarize(nodes, semantic, similarity);

    const degree = new Map();
    for (const e of edges) {
      degree.set(e.source, (degree.get(e.source) || 0) + 1);
      degree.set(e.target, (degree.get(e.target) || 0) + 1);
    }
    this._maxW = Math.max(...edges.map((e) => e.weight || 0), 0.0001);

    const gnodes = nodes.map((n) => ({
      id: n.id,
      label: (n.content || "").replace(/<[^>]*>/g, " ").replace(/\s+/g, " ").trim().slice(0, 60) || "Notiz",
      isCenter: n.id === noteId,
      cluster: n.cluster_id ?? null,
      degree: degree.get(n.id) || 0,
    }));
    const links = edges.map((e) => {
      const isSemantic = !!e.connection_type;
      return {
        source: e.source, target: e.target, w: e.weight || 0, type: e.connection_type || null,
        color: isSemantic ? (colorOf.get(e.connection_type) || SIMILARITY_COLOR) : SIMILARITY_COLOR,
        isSemantic, axis: formatAxis(e.relationship_axis), explanation: e.deep_explanation || "",
        reasons: Array.isArray(e.reasons) ? e.reasons : [],
      };
    });

    if (this.subEl) this.subEl.textContent = `${gnodes.length} Knoten · ${links.length} Kanten`;
    this._renderStats(summary);
    this._renderLegend(legend, similarity.length);

    try {
      this._ensureGraph();
      this.graph
        .nodeColor((n) => (n.isCenter ? CENTER_COLOR : clusterColor(n.cluster)))
        .nodeVal((n) => (n.isCenter ? 10 : 3 + Math.min(n.degree, 8)))
        .linkColor((l) => this._linkColor(l))
        .linkWidth((l) => this._linkWidth(l))
        .linkOpacity(0.5)
        .linkLabel((l) => this._linkTooltip(l))
        .width(this.canvasEl.clientWidth)
        .height(this.canvasEl.clientHeight)
        .graphData({ nodes: gnodes, links });
      setTimeout(() => { try { this.graph.zoomToFit(600, 80); } catch (_) {} }, 500);
    } catch (err) {
      console.error("GraphView render failed:", err);
      this._showHint("Graph konnte nicht gerendert werden.");
    }
  }

  _linkColor(l) {
    if (this._typeFilter && l.type !== this._typeFilter) return "rgba(120,130,145,0.05)";
    if (l.isSemantic) return hexToRgba(l.color, 0.85);
    return "rgba(91,101,115,0.3)";
  }

  _linkWidth(l) {
    if (this._typeFilter && l.type !== this._typeFilter) return 0.2;
    const base = l.isSemantic ? 0.8 : 0.3;
    return base + (l.w / this._maxW) * (l.isSemantic ? 1.6 : 0.8);
  }

  _linkTooltip(l) {
    if (l.isSemantic) {
      const out = [`<b>${esc(humanizeType(l.type))}</b>`];
      if (l.axis) out.push(`<span style="color:#a78bfa">${esc(l.axis)}</span>`);
      if (l.explanation) out.push(`<div style="max-width:280px;margin-top:4px">${esc(l.explanation)}</div>`);
      return out.join("<br>");
    }
    const reasons = l.reasons.length ? l.reasons.map(esc).join("<br>") : "Ähnlichkeit";
    return `<b>Ähnlichkeit</b><div style="max-width:280px;margin-top:4px">${reasons}</div>`;
  }

  _renderStats(summary) {
    if (!this.statsEl) return;
    const cell = (n, k) => `<div class="gv-stat"><div class="n">${n}</div><div class="k">${k}</div></div>`;
    this.statsEl.innerHTML =
      cell(summary.nodes, "Knoten") + cell(summary.edges, "Kanten") +
      cell(summary.semanticCount, "Semantisch") + cell(summary.typeCount, "Typen");
    this.statsEl.style.display = "flex";
  }

  _renderLegend(legend, similarityCount) {
    if (!this.legendEl) return;
    let html = `<h4>Verbindungstypen</h4>`;
    for (const row of legend) {
      const on = this._typeFilter === row.type ? " on" : "";
      html += `<div class="gv-legend-row${on}" data-type="${esc(row.type)}">
        <i style="background:${row.color}"></i>
        <span class="lbl">${esc(row.label)}</span>
        <span class="cnt">${row.count}</span></div>`;
    }
    if (similarityCount > 0) {
      html += `<div class="gv-legend-row sim" data-type="__similarity__">
        <i></i><span class="lbl">Ähnlichkeit</span><span class="cnt">${similarityCount}</span></div>`;
    }
    if (legend.length === 0) {
      html += `<div class="gv-legend-note">Noch keine semantischen Verbindungen. Baue Layer-2
        (Deep Analysis), um die Kanten nach Bedeutung einzufärben.</div>`;
    }
    this.legendEl.innerHTML = html;
    this.legendEl.style.display = "block";
    this.legendEl.querySelectorAll(".gv-legend-row").forEach((el) => {
      el.addEventListener("click", () => {
        const t = el.dataset.type;
        if (t === "__similarity__") return;
        this._setTypeFilter(this._typeFilter === t ? null : t);
      });
    });
  }

  _setTypeFilter(type) {
    this._typeFilter = type;
    this.legendEl.querySelectorAll(".gv-legend-row").forEach((el) =>
      el.classList.toggle("on", el.dataset.type === type));
    this._refresh();
  }

  // Re-setting a styling accessor re-applies link materials (3d-force-graph
  // renders continuously, so the change is picked up on the next frame).
  _refresh() { if (this.graph) this.graph.linkColor(this.graph.linkColor()); }

  _onNode(n) {
    if (!n) return;
    if (this.onOpenNote) this.onOpenNote(n.id);
    if (n.id !== this.centerId) this._loadEgo(n.id);
  }
}

export default GraphView;
```

- [ ] **Step 3: Build to confirm no import/syntax errors**

Run (in `frontend/`): `npx vite build`
Expected: build completes; no errors referencing `graph-view.js`, `3d-force-graph`, `three`, `cluster-colors.js`, or `graph-semantics.js`. (A chunk-size warning is pre-existing and fine.)

- [ ] **Step 4: Manual verification (after stack is up)**

Reload the app, open a note that has KB edges, open the Graph tab. Confirm:

- [ ] Nodes render as glowing 3D spheres; colors differ by cluster; the center note is bright (`CENTER_COLOR`) and largest.
- [ ] No always-on text labels; hovering a node shows its content; hovering an edge shows the semantic tooltip (type/axis/explanation) or `reasons`.
- [ ] Drag rotates the graph; scroll zooms (3D controls).
- [ ] Bottom-right legend lists connection types with counts + the dim "Ähnlichkeit" row; clicking a type isolates it; the stats panel shows Knoten/Kanten/Semantisch/Typen.
- [ ] Clicking a node loads that note in the editor and recenters the graph.
- [ ] Closing (✕) returns to the editor; Editor/Clusters tabs unchanged.
- [ ] Console is clean (no `createRadialGradient`/non-finite or other errors). If bloom is unavailable a single benign warning is acceptable.

- [ ] **Step 5: Commit**

```bash
git add frontend/package.json frontend/package-lock.json frontend/src/components/graph-view.js
git commit -m "feat(graph): 3D ego view (3d-force-graph + bloom, cluster-colored nodes)

Co-Authored-By: Claude Opus 4.8 <noreply@anthropic.com>"
```

---

## Task 7: Galaxy mode + Ego/Galaxie toggle

**Files:**
- Modify: `frontend/src/components/graph-view.js`

**Interfaces:**
- Consumes: Task 6's `GraphView` internals; `cluster-colors.js` `clusterColor`; the `GET /api/kb/galaxy` response from Task 4 (`{nodes:[{id,content,cluster_id,degree}], edges:[{source,target,weight}], clusters:[{cluster_id,label,count}], clustered}`).
- Produces: a header segmented toggle ("Diese Notiz" / "Galaxie"), `_loadGalaxy()`, cluster legend + cluster isolate filter, galaxy node→ego drill-in.

This task is additive to the working Task 6 ego view. Verified by build + manual checklist.

- [ ] **Step 1: Add toggle styles**

In `_injectStyles()`, append these rules to the `css` template string (just before the closing backtick of `css`):

```css
    .gv-seg{display:flex;background:rgba(255,255,255,.05);border:1px solid rgba(255,255,255,.1);
      border-radius:8px;padding:3px;gap:2px}
    .gv-seg button{padding:5px 12px;border-radius:6px;font-size:12.5px;font-weight:600;color:#8b95a5;
      background:none;border:none;cursor:pointer;transition:.15s}
    .gv-seg button.on{background:linear-gradient(135deg,#8b5cf6,#3b82f6);color:#fff}
    .gv-seg button:not(.on):hover{color:#f8fafc}
```

- [ ] **Step 2: Add the toggle to the header markup**

In `_build()`, replace the `<div class="gv-head">…</div>` block with the version that includes the segmented control:

```js
    this.overlay.innerHTML = `
      <div class="gv-head">
        <div class="gv-title">⟢ Knowledge Graph <span class="gv-sub" id="gvSub"></span></div>
        <div class="gv-seg" id="gvSeg">
          <button data-mode="ego" class="on">Diese Notiz</button>
          <button data-mode="galaxy">Galaxie</button>
        </div>
        <button class="gv-close" id="gvClose" aria-label="Schließen">✕</button>
      </div>
      <div class="gv-canvas" id="gvCanvas">
        <div class="gv-hint" id="gvHint">Öffne oder speichere eine Notiz (und baue KB-Edges), um den Graphen zu sehen.</div>
        <div class="gv-panel gv-stats" id="gvStats" style="display:none"></div>
        <div class="gv-panel gv-legend" id="gvLegend" style="display:none"></div>
      </div>`;
```

Then, still in `_build()`, after the existing `#gvClose` listener, add the segment wiring:

```js
    this.segEl = this.overlay.querySelector("#gvSeg");
    this.segEl.querySelectorAll("button").forEach((b) =>
      b.addEventListener("click", () => this._setMode(b.dataset.mode)));
```

- [ ] **Step 3: Add mode state + `_setMode`, and track the current note**

In the constructor, add after `this._maxW = 1;`:

```js
    this.mode = "ego";
    this.noteId = null;
    this._clusterFilter = null;
```

Change `show(noteId)` to remember the note and respect the current mode:

```js
  async show(noteId) {
    this.overlay.classList.add("gv-on");
    this.noteId = noteId || this.noteId;
    if (this.mode === "galaxy") { await this._loadGalaxy(); return; }
    if (!this.noteId) {
      this._showHint("Keine Notiz geöffnet — öffne oder speichere zuerst eine Notiz.");
      this._hidePanels();
      return;
    }
    await this._loadEgo(this.noteId);
  }
```

Add `_setMode` (place it next to `_onNode`):

```js
  _setMode(mode) {
    if (mode === this.mode) return;
    this.mode = mode;
    if (this.segEl) this.segEl.querySelectorAll("button").forEach((b) =>
      b.classList.toggle("on", b.dataset.mode === mode));
    if (mode === "galaxy") this._loadGalaxy();
    else if (this.noteId) this._loadEgo(this.noteId);
    else { this._showHint("Keine Notiz geöffnet — öffne oder speichere zuerst eine Notiz."); this._hidePanels(); }
  }
```

- [ ] **Step 4: Add `_loadGalaxy` and the cluster legend/filter**

Add these methods to the class (e.g. after `_loadEgo`):

```js
  async _loadGalaxy() {
    this._typeFilter = null;
    this._clusterFilter = null;
    let data = { nodes: [], edges: [], clusters: [], clustered: true };
    try {
      const res = await fetch(`${this.apiBase}/api/kb/galaxy`);
      if (res.ok) data = await res.json();
    } catch (_) { /* offline */ }

    if (data.clustered === false) {
      this._showHint("Noch keine Cluster berechnet. Öffne den Clusters-Tab → „Neu berechnen“.");
      this._hidePanels();
      return;
    }
    const nodes = data.nodes || [];
    const edges = data.edges || [];
    if (nodes.length === 0) {
      this._showHint("Keine Galaxie-Daten verfügbar.");
      this._hidePanels();
      return;
    }
    this._hideHint();

    const clusters = data.clusters || [];
    const gnodes = nodes.map((n) => ({
      id: n.id,
      label: (n.content || "").replace(/<[^>]*>/g, " ").replace(/\s+/g, " ").trim().slice(0, 60) || "Notiz",
      cluster: n.cluster_id ?? null,
      degree: n.degree || 0,
    }));
    const nodeCluster = new Map(gnodes.map((n) => [n.id, n.cluster]));
    const links = edges.map((e) => ({
      source: e.source, target: e.target,
      cluster: nodeCluster.get(e.source) ?? null,
    }));

    if (this.subEl) this.subEl.textContent = `${gnodes.length} Knoten · ${links.length} Kanten · ${clusters.length} Cluster`;
    this._renderStats({ nodes: gnodes.length, edges: links.length, semanticCount: clusters.length, typeCount: clusters.length });
    this._renderStatsGalaxy(gnodes.length, links.length, clusters.length);
    this._renderClusterLegend(clusters);

    try {
      this._ensureGraph();
      this.graph
        .nodeColor((n) => this._galaxyNodeColor(n))
        .nodeVal((n) => 2 + Math.min(n.degree, 12) * 0.6)
        .nodeLabel((n) => esc(n.label))
        .linkColor((l) => this._galaxyLinkColor(l))
        .linkWidth(0)
        .linkOpacity(0.18)
        .width(this.canvasEl.clientWidth)
        .height(this.canvasEl.clientHeight)
        .graphData({ nodes: gnodes, links });
      setTimeout(() => { try { this.graph.zoomToFit(600, 60); } catch (_) {} }, 500);
    } catch (err) {
      console.error("GraphView galaxy render failed:", err);
      this._showHint("Graph konnte nicht gerendert werden.");
    }
  }

  // three.js node/link materials ignore color alpha (opacity is the global
  // nodeOpacity/linkOpacity); use solid colors and let the cluster tint + the
  // low global linkOpacity produce the muted look. Filtered-out items recede
  // by returning a dark near-background grey.
  _galaxyNodeColor(n) {
    if (this._clusterFilter != null && n.cluster !== this._clusterFilter) return "#2a2f35";
    return clusterColor(n.cluster);
  }

  _galaxyLinkColor(l) {
    if (this._clusterFilter != null && l.cluster !== this._clusterFilter) return "#15181d";
    return clusterColor(l.cluster);
  }

  _renderStatsGalaxy(nodeN, edgeN, clusterN) {
    if (!this.statsEl) return;
    const cell = (n, k) => `<div class="gv-stat"><div class="n">${n}</div><div class="k">${k}</div></div>`;
    this.statsEl.innerHTML = cell(nodeN, "Knoten") + cell(edgeN, "Kanten") + cell(clusterN, "Cluster");
    this.statsEl.style.display = "flex";
  }

  _renderClusterLegend(clusters) {
    if (!this.legendEl) return;
    let html = `<h4>Cluster</h4>`;
    for (const c of clusters) {
      const on = this._clusterFilter === c.cluster_id ? " on" : "";
      html += `<div class="gv-legend-row${on}" data-cluster="${c.cluster_id}">
        <i style="background:${clusterColor(c.cluster_id)}"></i>
        <span class="lbl">${esc(c.label)}</span>
        <span class="cnt">${c.count}</span></div>`;
    }
    if (clusters.length === 0) {
      html += `<div class="gv-legend-note">Keine Cluster vorhanden.</div>`;
    }
    this.legendEl.innerHTML = html;
    this.legendEl.style.display = "block";
    this.legendEl.querySelectorAll(".gv-legend-row").forEach((el) => {
      el.addEventListener("click", () => {
        const cid = Number(el.dataset.cluster);
        this._setClusterFilter(this._clusterFilter === cid ? null : cid);
      });
    });
  }

  _setClusterFilter(cid) {
    this._clusterFilter = cid;
    this.legendEl.querySelectorAll(".gv-legend-row").forEach((el) =>
      el.classList.toggle("on", Number(el.dataset.cluster) === cid));
    this._refreshGalaxy();
  }

  _refreshGalaxy() {
    if (this.graph) this.graph.nodeColor(this.graph.nodeColor()).linkColor(this.graph.linkColor());
  }
```

- [ ] **Step 5: Galaxy node click drills into Ego**

Update `_onNode` to branch by mode:

```js
  _onNode(n) {
    if (!n) return;
    if (this.onOpenNote) this.onOpenNote(n.id);
    if (this.mode === "galaxy") {
      this.noteId = n.id;
      this._setMode("ego");
      return;
    }
    if (n.id !== this.centerId) this._loadEgo(n.id);
  }
```

(Note: `_setMode("ego")` only reloads when the mode actually changes; since we are in `galaxy` here, switching to `ego` triggers `_loadEgo(this.noteId)`.)

- [ ] **Step 6: Build to confirm no syntax errors**

Run (in `frontend/`): `npx vite build`
Expected: build completes with no errors.

- [ ] **Step 7: Manual verification (after stack is up; run clustering + `scripts/label_clusters.py` first)**

- [ ] The header shows a "Diese Notiz" / "Galaxie" toggle; Ego mode still works exactly as Task 6.
- [ ] Switching to **Galaxie** loads the sampled multi-cluster graph: many glowing nodes colored by cluster, bloom visible, faint cluster-tinted edges, drag-rotate/scroll-zoom.
- [ ] Bottom-right legend lists clusters with **topic labels** + counts; clicking a cluster isolates it (others dim); clicking again restores. Stats show Knoten/Kanten/Cluster.
- [ ] Clicking a galaxy node opens that note and switches to Ego centered on it.
- [ ] If clustering/labels have not run, Galaxie shows the "Cluster berechnen" hint (and ego still works).
- [ ] Console clean; Editor/Clusters tabs unchanged.

- [ ] **Step 8: Commit**

```bash
git add frontend/src/components/graph-view.js
git commit -m "feat(graph): Galaxie mode + Ego/Galaxie toggle with cluster legend

Co-Authored-By: Claude Opus 4.8 <noreply@anthropic.com>"
```

---

## Self-Review Notes

- **Spec coverage:** cluster_lookup map+labels (Task 1); offline LLM labeling script + cache (Task 2); ego `cluster_id` enrichment + schema (Task 3); sampled galaxy endpoint with `clustered` flag (Task 4); pure cluster color ramp (Task 5); 3D engine + bloom + cluster-colored nodes + hover-only labels + reused semantics + ego legend/stats/recenter (Task 6); Ego/Galaxie toggle, cluster legend with topic labels + isolate, cluster-tinted edges, galaxy→ego drill-in, graceful `clustered:false` hint (Task 7). Empty/ego states and public API preserved (Tasks 6/7). Per-cluster top-k sampling + min_weight + max_edges caps (Task 4). The memoization optimization is intentionally dropped (documented under File Structure).
- **Placeholder scan:** every code step contains complete code; every run step has an exact command + expected result; no TBD/TODO.
- **Type consistency:** `cluster_id` (backend) ↔ node `cluster` (frontend `gnodes`) mapping is explicit in `_loadEgo`/`_loadGalaxy`; `clusterColor(number|null)` consumes the nullable `cluster`; galaxy response keys (`nodes/edges/clusters/clustered`, `cluster_id`, `label`, `count`, `degree`, `weight`) match between Task 4's endpoint and Task 7's consumer; `signature_of`/`build_labels_doc`/`build_clusters` share the `"<last_update>::<cluster_count>"` signature format across Tasks 1–2; `select_top_k_per_cluster`/`filter_edges_within` signatures match the endpoint wiring in Task 4.
- **Known runtime caveat carried into manual checks:** `3d-force-graph`'s `postProcessingComposer()` availability and `three` example-module import are verified at build + first run; the bloom step degrades gracefully via try/catch if the resolved versions differ.
