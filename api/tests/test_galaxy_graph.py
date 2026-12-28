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
