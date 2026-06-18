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
