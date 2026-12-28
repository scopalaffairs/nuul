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
