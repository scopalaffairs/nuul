"""
A suggestion the user has not confirmed is not a relationship.

/related, /ego-graph and /galaxy skip kb_edge rows with origin 'suggested', a confirmed one (promoted
to 'manual') shows up there and in /backlinks and survives a save of its note, an edge rebuild leaves a
suggested row as it is, and the hourly deep analysis ignores suggestions until they are confirmed.

Write-path test: runs only against a throwaway database (agentic_test_*), see scripts/pi-pytest.sh.
"""
import asyncio
from uuid import UUID

import pytest
from sqlalchemy import text

from apps import cluster_lookup
from apps.kb_edge_builder import KBEdgeBuilder
# scratch_db is autouse: it refuses a non-scratch database and makes any embed call fail the test
from test_kb_discovery import db, edge, note, scratch_db, sounding  # noqa: F401
from test_kb_suggestion_discovery import edges_of, llm, pending_targets, pick, source_note, suggest  # noqa: F401


@pytest.fixture(autouse=True)
def one_cluster(monkeypatch):
    """The galaxy needs a cluster map: every note goes into cluster 0."""
    from models import engine

    def every_note():
        with engine.connect() as c:
            return {str(i): 0 for (i,) in c.execute(text("SELECT id FROM messages"))}

    monkeypatch.setattr(cluster_lookup, "get_cluster_map", every_note)
    monkeypatch.setattr(cluster_lookup, "get_clusters", lambda: [{"cluster_id": 0, "label": "Alles", "count": 2}])


def pending_suggestion(client, llm):
    source = source_note()
    target = note("Ein früherer Gedanke zum Erinnern.", sounding(0.8))
    llm.answer = pick((1, "Frühere Fassung desselben Gedankens", 0.8))
    (edge_id,) = suggest(client, source).json()["edge_ids"]
    return source, target, edge_id


def decide(client, action, edge_id):
    response = client.post(f"/api/kb/suggestions/{action}", json={"edge_ids": [edge_id]})
    assert (response.status_code, response.json()["count"]) == (200, 1)


def readers(client, source, target):
    """What every reader that presents relationships shows for the pair source -> target."""
    ego = client.get(f"/api/kb/{source}/ego-graph").json()
    ego_of_target = client.get(f"/api/kb/{target}/ego-graph").json()
    galaxy = client.get("/api/kb/galaxy").json()
    return {
        "related": [r["id"] for r in client.get(f"/api/kb/{source}/related").json()["related_items"]],
        "ego_graph": [(e["source"], e["target"]) for e in ego["edges"]],
        "ego_graph_of_target": [(e["source"], e["target"]) for e in ego_of_target["edges"]],
        "galaxy_edges": [(e["source"], e["target"]) for e in galaxy["edges"]],
        "galaxy_degrees": {n["id"]: n["degree"] for n in galaxy["nodes"]},
        "backlinks": [b["id"] for b in client.get(f"/api/kb/{target}/backlinks").json()["backlinks"]],
    }


def unrelated(source, target):
    return {
        "related": [], "ego_graph": [], "ego_graph_of_target": [], "galaxy_edges": [],
        "galaxy_degrees": {source: 0, target: 0}, "backlinks": [],
    }


def related(source, target):
    return {
        "related": [target],
        "ego_graph": [(source, target)],
        "ego_graph_of_target": [(source, target)],
        "galaxy_edges": [(source, target)],
        "galaxy_degrees": {source: 1, target: 1},
        "backlinks": [source],
    }


def test_pending_suggestion_is_not_in_related_ego_graph_or_galaxy(client, llm):
    source, target, _ = pending_suggestion(client, llm)

    assert readers(client, source, target) == unrelated(source, target)


def test_ego_graph_depth_two_shows_no_pending_suggestion_of_the_start_note_or_a_neighbour(client, llm):
    source, suggested, _ = pending_suggestion(client, llm)
    neighbour, neighbour_suggested = note("Ein Nachbar."), note("Ein Vorschlag des Nachbarn.")
    edge(source, neighbour)
    edge(neighbour, neighbour_suggested, origin="suggested", metadata={"llm": "suggested"})

    ego = client.get(f"/api/kb/{source}/ego-graph", params={"depth": 2}).json()

    assert [(e["source"], e["target"]) for e in ego["edges"]] == [(source, neighbour)]
    assert {n["id"] for n in ego["nodes"]} == {source, neighbour}


def test_dismissed_suggestion_is_not_in_related_ego_graph_or_galaxy(client, llm):
    source, target, edge_id = pending_suggestion(client, llm)
    decide(client, "dismiss", edge_id)

    assert readers(client, source, target) == unrelated(source, target)


def test_confirmed_suggestion_is_in_related_ego_graph_and_backlinks(client, llm):
    source, target, edge_id = pending_suggestion(client, llm)
    decide(client, "confirm", edge_id)

    assert readers(client, source, target) == related(source, target)


def test_a_confirmed_suggestion_survives_a_save_without_wikilinks(client, llm):
    source, target, edge_id = pending_suggestion(client, llm)
    decide(client, "confirm", edge_id)

    # the editor syncs the wikilinks of the note text on every save, and the text never held this link
    saved = client.put(f"/api/kb/{source}/manual-links", json={"target_ids": []})

    assert (saved.status_code, saved.json()["removed"]) == (200, 0)
    (stored,) = edges_of(source)
    assert (stored.target, stored.origin) == (target, "manual")
    assert readers(client, source, target) == related(source, target)


def test_a_suggestion_promoted_by_a_typed_wikilink_is_no_longer_pending(client, llm):
    def total_pending():
        return client.get("/api/kb/suggestions/stats").json()["suggestions"]["total_pending"]

    source, target, _ = pending_suggestion(client, llm)
    assert pending_targets(client, source) == [target]
    before = total_pending()

    # typing the wikilink promotes the pending row to origin 'manual' in place
    saved = client.put(f"/api/kb/{source}/manual-links", json={"target_ids": [target]})

    assert (saved.status_code, saved.json()["added"]) == (200, 1)
    (stored,) = edges_of(source)
    assert (stored.target, stored.origin) == (target, "manual")
    assert pending_targets(client, source) == []
    assert total_pending() == before - 1


def test_edge_rebuild_does_not_make_a_dismissed_suggestion_visible(client, llm, db):
    from models import Message

    source, target, edge_id = pending_suggestion(client, llm)
    decide(client, "dismiss", edge_id)
    (before,) = edges_of(source)

    _, reached = asyncio.run(
        KBEdgeBuilder()._compute_edges_for_message(db, db.query(Message).get(UUID(source)))
    )

    assert reached == 1  # the builder met the pair, so the upsert ran against the suggested row
    (after,) = edges_of(source)
    assert (after.origin, after.suggestion_metadata) == (before.origin, before.suggestion_metadata)
    assert after.origin == "suggested" and after.suggestion_metadata["dismissed"] is True
    assert readers(client, source, target) == unrelated(source, target)


def test_a_suggested_edge_with_deep_analysis_is_not_a_deep_connection_until_confirmed(client, llm):
    from models import engine

    source, target, edge_id = pending_suggestion(client, llm)
    with engine.begin() as c:  # what the hourly deep analysis writes when it picks the pending edge
        c.execute(
            text("UPDATE kb_edge SET deep_analysis_weight = 0.3, connection_type = 'echo' WHERE id = :id"),
            {"id": edge_id},
        )

    def deep_connections():
        status = client.get(f"/api/deep-analysis/status/{source}").json()
        listed = client.get(f"/api/deep-analysis/connections/{source}").json()
        return status["deep_connections_count"], [c["target_id"] for c in listed["deep_connections"]]

    assert deep_connections() == (0, [])

    decide(client, "confirm", edge_id)

    assert deep_connections() == (1, [target])


def test_a_note_whose_only_edge_is_a_suggestion_is_not_queued_for_deep_analysis_until_confirmed(client, llm, db):
    from apps.deep_connection_analyzer import get_pending_deep_analysis_messages

    source, _, edge_id = pending_suggestion(client, llm)

    def queued():
        return [str(row.id) for row in get_pending_deep_analysis_messages(db)]

    assert source not in queued()

    decide(client, "confirm", edge_id)

    assert source in queued()


def test_a_note_whose_only_edge_is_a_suggestion_is_not_deep_analysed_on_request_until_confirmed(client, llm, monkeypatch):
    from routes import deep_analysis

    source, _, edge_id = pending_suggestion(client, llm)
    analysed = []

    async def fake_analysis(self, message_id, top_k, db):
        analysed.append(str(message_id))
        return []

    monkeypatch.setattr(deep_analysis.DeepConnectionAnalyzer, "analyze_message_batch", fake_analysis)

    refused = client.post(f"/api/deep-analysis/analyze/{source}")

    assert refused.status_code == 400
    assert "Layer 1" in refused.json()["detail"]
    assert analysed == []

    decide(client, "confirm", edge_id)

    assert client.post(f"/api/deep-analysis/analyze/{source}").status_code == 200
    assert analysed == [source]


def test_deep_analysis_candidates_skip_suggestions_until_confirmed(client, llm, db, monkeypatch):
    from apps.deep_connection_analyzer import DeepConnectionAnalyzer

    source, target, edge_id = pending_suggestion(client, llm)
    analyzed = []

    async def fake_analysis(self, source_message, target_message, cosine_similarity, db):
        analyzed.append(str(target_message.id))
        return {"connection_type": "echo"}

    monkeypatch.setattr(DeepConnectionAnalyzer, "analyze_deep_connection", fake_analysis)
    analyzer = DeepConnectionAnalyzer(openai_client=None)

    assert asyncio.run(analyzer.analyze_message_batch(UUID(source), top_k=5, db=db)) == []
    assert analyzed == []

    decide(client, "confirm", edge_id)

    assert [c["target_id"] for c in asyncio.run(analyzer.analyze_message_batch(UUID(source), top_k=5, db=db))] == [target]
