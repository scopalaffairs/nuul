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
