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
