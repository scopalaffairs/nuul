import json
import apps.cluster_lookup as cl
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


def test_get_cluster_map_reads_file_end_to_end(tmp_path, monkeypatch):
    state_file = tmp_path / "clustering_state.json"
    state_file.write_text(json.dumps(STATE))
    monkeypatch.setattr(cl, "CLUSTERING_CACHE_PATHS", [str(state_file)])
    assert cl.get_cluster_map() == {"a": 0, "b": 0, "c": 1}


def test_get_clusters_uses_matching_labels_file(tmp_path, monkeypatch):
    state_file = tmp_path / "clustering_state.json"
    state_file.write_text(json.dumps(STATE))
    labels_file = tmp_path / "cluster_labels.json"
    labels_file.write_text(json.dumps({"signature": cl.signature_of(STATE), "labels": {"0": "Dreams", "1": "Projects"}}))
    monkeypatch.setattr(cl, "CLUSTERING_CACHE_PATHS", [str(state_file)])
    monkeypatch.setattr(cl, "LABELS_CACHE_PATHS", [str(labels_file)])
    assert [c["label"] for c in cl.get_clusters()] == ["Dreams", "Projects"]


def test_get_clusters_falls_back_when_labels_stale(tmp_path, monkeypatch):
    state_file = tmp_path / "clustering_state.json"
    state_file.write_text(json.dumps(STATE))
    labels_file = tmp_path / "cluster_labels.json"
    labels_file.write_text(json.dumps({"signature": "OLD::9", "labels": {"0": "Dreams"}}))
    monkeypatch.setattr(cl, "CLUSTERING_CACHE_PATHS", [str(state_file)])
    monkeypatch.setattr(cl, "LABELS_CACHE_PATHS", [str(labels_file)])
    assert [c["label"] for c in cl.get_clusters()] == ["Cluster 0", "Cluster 1"]


def test_get_functions_degrade_when_no_file(tmp_path, monkeypatch):
    missing = str(tmp_path / "nope.json")
    monkeypatch.setattr(cl, "CLUSTERING_CACHE_PATHS", [missing])
    monkeypatch.setattr(cl, "LABELS_CACHE_PATHS", [missing])
    assert cl.get_cluster_map() == {}
    assert cl.get_clusters() == []
