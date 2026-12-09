import asyncio
import threading
import uuid

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text


def _edge(source, target, **fields):
    from models import KBEdge, SessionLocal

    db = SessionLocal()
    try:
        edge = KBEdge(
            source_id=source["message_id"], target_id=target["message_id"],
            weight=0.6, semantic_weight=0.6, shared_tag_weight=0, conversation_weight=0,
            **fields,
        )
        db.add(edge)
        db.commit()
        return str(edge.id)
    finally:
        db.close()


def _row(sql, **params):
    from models import SessionLocal

    db = SessionLocal()
    try:
        return db.execute(text(sql), params).one()
    finally:
        db.close()


SUGGESTED = {"llm": "suggested", "reason": "both about the pump", "confidence": 0.8}


def test_search_names_the_version_behind_each_hit(client, notes):
    token = f"pumpe{uuid.uuid4().hex[:10]}"
    s1 = notes.create(f"Messprotokoll: {token} fördert 40 l/min.")

    def hit():
        response = client.get(
            "/api/analytics/search",
            params={"query": token, "semantic": "false", "session_id": notes.session_id},
        )
        assert response.status_code == 200
        return next(r for r in response.json()["results"] if r["message_id"] == s1["message_id"])

    before = hit()
    assert "40 l/min" in before["content"]
    assert before["revision_id"] == s1["revision_id"]

    r2 = notes.correct(s1, f"Messprotokoll (korrigiert): {token} fördert 25 l/min.")

    after = hit()
    assert "25 l/min" in after["content"]
    assert after["revision_id"] == r2


def test_a_user_action_on_an_edge_does_not_repoint_its_versions(client, notes):
    s1 = notes.create("Messprotokoll: Pumpe P1 fördert 40 l/min.")
    s2 = notes.create("Datenblatt des Herstellers: Pumpe P1 hat eine Nennleistung von 40 l/min.")
    edge_id = _edge(s1, s2, suggestion_metadata=SUGGESTED)
    notes.correct(s1, "Messprotokoll (korrigiert): Pumpe P1 fördert 25 l/min.")

    response = client.post("/api/kb/suggestions/dismiss", json={"edge_ids": [edge_id]})
    assert response.status_code == 200

    pinned = _row("SELECT source_revision_id FROM kb_edge WHERE id = :id", id=edge_id)
    assert str(pinned.source_revision_id) == s1["revision_id"]


def test_related_items_say_when_an_edge_was_built_on_an_older_version(client, notes):
    s1 = notes.create("Messprotokoll: Pumpe P1 fördert 40 l/min.")
    s2 = notes.create("Datenblatt des Herstellers: Pumpe P1 hat eine Nennleistung von 40 l/min.")
    _edge(s1, s2)

    def related():
        response = client.get(f"/api/kb/{s1['message_id']}/related", params={"min_weight": 0})
        assert response.status_code == 200
        return response.json()["related_items"][0]

    assert related()["needs_review"] is False

    notes.correct(s1, "Messprotokoll (korrigiert): Pumpe P1 fördert 25 l/min.")

    item = related()
    assert item["needs_review"] is True
    assert item["source_revision_id"] == s1["revision_id"]


def test_a_new_assistant_suggestion_does_not_undo_a_user_dismissal(client, notes):
    from apps.kb_suggestion_service import KBSuggestionService
    from models import SessionLocal

    s1 = notes.create("Entscheidung: Wir bestellen bei Lieferant A.")
    s2 = notes.create("Angebot von Lieferant B.")
    edge_id = _edge(s1, s2, origin="suggested", suggestion_metadata=SUGGESTED)
    client.post("/api/kb/suggestions/dismiss", json={"edge_ids": [edge_id]})
    before = _row("SELECT * FROM kb_edge WHERE id = :id", id=edge_id)

    db = SessionLocal()
    try:
        created = asyncio.run(KBSuggestionService().create_suggested_edges(
            db, uuid.UUID(s1["message_id"]),
            [{"target_id": s2["message_id"], "reason": "Lieferant B wäre günstiger", "confidence": 0.9}],
        ))
    finally:
        db.close()

    assert created == []
    assert _row("SELECT * FROM kb_edge WHERE id = :id", id=edge_id) == before
    pending = client.get(f"/api/kb/{s1['message_id']}/pending-suggestions").json()
    assert pending["pending_suggestions"] == []


def test_a_later_user_confirmation_replaces_an_earlier_dismissal(client, notes):
    s1 = notes.create("Entscheidung: Wir bestellen bei Lieferant A.")
    s2 = notes.create("Angebot von Lieferant B.")
    edge_id = _edge(s1, s2, suggestion_metadata=SUGGESTED)
    client.post("/api/kb/suggestions/dismiss", json={"edge_ids": [edge_id]})

    client.post("/api/kb/suggestions/confirm", json={"edge_ids": [edge_id]})

    assert _row("SELECT origin FROM kb_edge WHERE id = :id", id=edge_id).origin == "manual"


def test_a_late_embedding_job_for_an_old_version_writes_nothing(client, notes, monkeypatch):
    from apps.message_intelligence import MessageIntelligenceService
    from routes.messages import process_embedding_with_debounce

    old_content = "Messprotokoll: Pumpe P1 fördert 40 l/min."
    s1 = notes.create(old_content)
    notes.correct(s1, "Messprotokoll (korrigiert): Pumpe P1 fördert 25 l/min.")

    calls = []

    async def embed(self, *args, **kwargs):
        calls.append(args)
        return {"status": "embedded"}

    monkeypatch.setattr(MessageIntelligenceService, "embed_message", embed)
    asyncio.run(process_embedding_with_debounce(
        s1["message_id"], old_content, 0, False, s1["revision_id"]
    ))

    assert calls == []


def test_deep_analysis_that_finishes_after_an_edit_does_not_count_as_current(
    client, notes, monkeypatch
):
    import routes.deep_analysis as deep_analysis
    from main import app

    s1 = notes.create("Messprotokoll: Pumpe P1 fördert 40 l/min.")
    s2 = notes.create("Datenblatt des Herstellers: Pumpe P1 hat eine Nennleistung von 40 l/min.")
    _edge(s1, s2)

    async def analyse_while_the_note_is_edited(self, message_id, top_k, db):
        await asyncio.to_thread(
            type(notes)(TestClient(app)).correct, s1, "Messprotokoll (korrigiert): Pumpe P1 fördert 25 l/min."
        )
        return [{
            "target_id": s2["message_id"],
            "connection_type": "confirms",
            "relationship_axis": ["pump", "flow"],
            "explanation": "Both notes report 40 l/min.",
            "suggested_weight_boost": 0.2,
        }]

    monkeypatch.setattr(
        deep_analysis.DeepConnectionAnalyzer, "analyze_message_batch",
        analyse_while_the_note_is_edited,
    )

    response = client.post(f"/api/deep-analysis/analyze/{s1['message_id']}")
    assert response.status_code == 200

    status = client.get(f"/api/deep-analysis/status/{s1['message_id']}").json()
    assert status["is_analyzed"] is False

    connections = client.get(f"/api/deep-analysis/connections/{s1['message_id']}").json()
    assert [c["needs_review"] for c in connections["deep_connections"]] == [True]


def test_a_reclassification_names_the_version_it_classified(client, notes, monkeypatch):
    import routes.messages as messages
    from models import Classification, SessionLocal

    old_content = "Messprotokoll: Pumpe P1 fördert 40 l/min."
    new_content = "Messprotokoll (korrigiert): Pumpe P1 fördert 25 l/min."
    s1 = notes.create(old_content)

    db = SessionLocal()
    try:
        db.add(Classification(
            message_id=s1["message_id"], intent="measurement", confidence=90,
            summary="P1 delivers 40 l/min",
        ))
        db.commit()
    finally:
        db.close()

    r2 = notes.correct(s1, new_content)

    async def classify(text, **kwargs):
        return {"intent": "measurement", "confidence": 0.9, "summary": "P1 delivers 25 l/min", "tags": []}

    monkeypatch.setattr(messages, "classify_with_context", classify)
    asyncio.run(messages.process_reclassification(
        s1["message_id"], old_content, new_content, r2, force=True
    ))

    row = _row(
        "SELECT revision_id FROM classifications WHERE message_id = :id AND summary = :summary",
        id=s1["message_id"], summary="P1 delivers 25 l/min",
    )
    assert str(row.revision_id) == r2


def test_search_says_when_tags_describe_an_older_version(client, notes):
    from models import Classification, SessionLocal

    token = f"pumpe{uuid.uuid4().hex[:10]}"
    s1 = notes.create(f"Messprotokoll: {token} fördert 40 l/min.")
    db = SessionLocal()
    try:
        db.add(Classification(message_id=s1["message_id"], intent="measurement", confidence=90))
        db.commit()
    finally:
        db.close()

    def hit():
        response = client.get(
            "/api/analytics/search",
            params={"query": token, "semantic": "false", "session_id": notes.session_id},
        )
        return next(r for r in response.json()["results"] if r["message_id"] == s1["message_id"])

    assert hit()["tags_need_review"] is False
    notes.correct(s1, f"Messprotokoll (korrigiert): {token} fördert 25 l/min.")
    assert hit()["tags_need_review"] is True


def test_an_edge_build_that_started_before_an_edit_writes_nothing(client, notes):
    from apps.kb_edge_builder import KBEdgeBuilder
    from models import Message, SessionLocal

    s1 = notes.create("Messprotokoll: Pumpe P1 fördert 40 l/min.")
    s2 = notes.create("Datenblatt des Herstellers: Pumpe P1 hat eine Nennleistung von 40 l/min.")

    db = SessionLocal()
    try:
        db.query(Message).filter(
            Message.id.in_([s1["message_id"], s2["message_id"]])
        ).update({"embedding": [0.1] * 1536}, synchronize_session=False)
        db.commit()
        loaded_before_the_edit = db.query(Message).filter(Message.id == s1["message_id"]).one()
        assert loaded_before_the_edit.embedding is not None

        notes.correct(s1, "Messprotokoll (korrigiert): Pumpe P1 fördert 25 l/min.")
        asyncio.run(KBEdgeBuilder()._compute_edges_for_message(db, loaded_before_the_edit))
    finally:
        db.close()

    edges = _row("SELECT COUNT(*) AS n FROM kb_edge WHERE source_id = :id", id=s1["message_id"])
    assert edges.n == 0


def test_a_suggestion_run_after_a_correction_is_made_for_the_new_version(client, notes, monkeypatch):
    from apps import kb_suggestion_service as suggestion_module
    from apps.kb_discovery import Candidate
    from apps.kb_suggestion_service import KBSuggestionService
    from models import SessionLocal

    opening = "Messprotokoll der Pumpe P1. " * 25
    s1 = notes.create(opening + "Ergebnis: 40 l/min.")
    calls = []

    async def suggest(self, message, candidates, tags, max_suggestions=5):
        calls.append(message.content)
        return [], 0

    monkeypatch.setattr(KBSuggestionService, "_generate_suggestions_llm", suggest)
    monkeypatch.setattr(
        suggestion_module, "discover_candidates",
        lambda db, message_id: [Candidate(str(uuid.uuid4()), 0.8, "Datenblatt der Pumpe P1.")],
    )

    db = SessionLocal()
    try:
        message_id = uuid.UUID(s1["message_id"])
        before = asyncio.run(KBSuggestionService().suggest_connections(db, message_id))

        r2 = notes.correct(s1, opening + "Ergebnis (korrigiert): 25 l/min.")
        db.expire_all()
        after = asyncio.run(KBSuggestionService().suggest_connections(db, message_id))
    finally:
        db.close()

    assert before["source_revision_id"] == s1["revision_id"]
    assert after["source_revision_id"] == r2
    assert len(calls) == 2


def test_a_late_classification_is_not_recorded_for_a_newer_version(client, notes, monkeypatch):
    import routes.messages as messages

    old_content = "Messprotokoll: Pumpe P1 fördert 40 l/min."
    s1 = notes.create(old_content)
    r2 = notes.correct(s1, "Messprotokoll (korrigiert): Pumpe P1 fördert 25 l/min.")

    async def classify(text, **kwargs):
        return {"intent": "measurement", "confidence": 0.9, "summary": "P1 delivers 40 l/min", "tags": []}

    monkeypatch.setattr(messages, "classify_with_context", classify)
    asyncio.run(messages.process_classification(
        s1["message_id"], old_content, s1["revision_id"]
    ))

    row = _row(
        "SELECT COUNT(*) AS n FROM classifications WHERE message_id = :id AND revision_id = :r2",
        id=s1["message_id"], r2=r2,
    )
    assert row.n == 0


def test_the_graph_marks_an_edge_built_on_an_older_version(client, notes):
    s1 = notes.create("Messprotokoll: Pumpe P1 fördert 40 l/min.")
    s2 = notes.create("Datenblatt des Herstellers: Pumpe P1 hat eine Nennleistung von 40 l/min.")
    edge_id = _edge(s1, s2, reasons=["cosine: 0.82"])

    def edge():
        response = client.get(f"/api/kb/{s1['message_id']}/ego-graph")
        assert response.status_code == 200
        return response.json()["edges"][0]

    assert edge()["needs_review"] is False
    assert edge()["reasons"] == ["cosine: 0.82"]

    notes.correct(s1, "Messprotokoll (korrigiert): Pumpe P1 fördert 25 l/min.")

    assert edge()["needs_review"] is True
    assert edge()["reasons"] == ["cosine: 0.82", "ältere Fassung"]
    assert _row("SELECT reasons FROM kb_edge WHERE id = :id", id=edge_id).reasons == ["cosine: 0.82"]


def test_a_pending_suggestion_says_when_its_note_changed_since(client, notes):
    from apps.kb_suggestion_service import KBSuggestionService
    from models import SessionLocal

    s1 = notes.create("Messprotokoll: Pumpe P1 fördert 40 l/min.")
    s2 = notes.create("Datenblatt des Herstellers: Pumpe P1 hat eine Nennleistung von 40 l/min.")
    db = SessionLocal()
    try:
        asyncio.run(KBSuggestionService().create_suggested_edges(
            db, uuid.UUID(s1["message_id"]),
            [{"target_id": s2["message_id"], "reason": "Beide nennen 40 l/min", "confidence": 0.9}],
            s1["revision_id"],
        ))
    finally:
        db.close()

    def pending():
        return client.get(f"/api/kb/{s1['message_id']}/pending-suggestions").json()["pending_suggestions"]

    assert [p["needs_review"] for p in pending()] == [False]
    notes.correct(s1, "Messprotokoll (korrigiert): Pumpe P1 fördert 25 l/min.")
    assert [p["needs_review"] for p in pending()] == [True]


def test_a_pending_suggestion_says_when_its_target_changed_since(client, notes):
    from apps.kb_suggestion_service import KBSuggestionService
    from models import SessionLocal

    s1 = notes.create("Messprotokoll: Pumpe P1 fördert 40 l/min.")
    s2 = notes.create("Datenblatt des Herstellers: Pumpe P1 hat eine Nennleistung von 40 l/min.")
    db = SessionLocal()
    try:
        asyncio.run(KBSuggestionService().create_suggested_edges(
            db, uuid.UUID(s1["message_id"]),
            [{"target_id": s2["message_id"], "reason": "Beide nennen 40 l/min", "confidence": 0.9}],
            s1["revision_id"],
        ))
    finally:
        db.close()

    notes.correct(s2, "Datenblatt (korrigiert): Nennleistung 25 l/min.")

    pending = client.get(f"/api/kb/{s1['message_id']}/pending-suggestions").json()
    assert [p["needs_review"] for p in pending["pending_suggestions"]] == [True]


def test_deep_analysis_during_an_edit_of_the_other_note_is_marked(client, notes, monkeypatch):
    import routes.deep_analysis as deep_analysis
    from main import app

    s1 = notes.create("Messprotokoll: Pumpe P1 fördert 40 l/min.")
    s2 = notes.create("Datenblatt des Herstellers: Pumpe P1 hat eine Nennleistung von 40 l/min.")
    _edge(s1, s2)

    async def analyse_while_the_other_note_is_edited(self, message_id, top_k, db):
        await asyncio.to_thread(
            type(notes)(TestClient(app)).correct, s2, "Datenblatt (korrigiert): Nennleistung 25 l/min."
        )
        return [{
            "target_id": s2["message_id"],
            "connection_type": "confirms",
            "relationship_axis": ["pump", "flow"],
            "explanation": "Both notes report 40 l/min.",
            "suggested_weight_boost": 0.2,
        }]

    monkeypatch.setattr(
        deep_analysis.DeepConnectionAnalyzer, "analyze_message_batch",
        analyse_while_the_other_note_is_edited,
    )
    client.post(f"/api/deep-analysis/analyze/{s1['message_id']}")

    connections = client.get(f"/api/deep-analysis/connections/{s1['message_id']}").json()
    assert [c["needs_review"] for c in connections["deep_connections"]] == [True]
    graph = client.get(f"/api/kb/{s1['message_id']}/ego-graph").json()
    assert [e["deep_needs_review"] for e in graph["edges"]] == [True]



def test_a_suggestion_from_before_versions_were_recorded_is_reported_as_unknown(client, notes):
    s1 = notes.create("Messprotokoll: Pumpe P1 fördert 40 l/min.")
    s2 = notes.create("Datenblatt des Herstellers: Pumpe P1 hat eine Nennleistung von 40 l/min.")
    _edge(s1, s2, origin="suggested", suggestion_metadata=SUGGESTED)
    notes.correct(s1, "Messprotokoll (korrigiert): Pumpe P1 fördert 25 l/min.")

    pending = client.get(f"/api/kb/{s1['message_id']}/pending-suggestions").json()

    assert [p["needs_review"] for p in pending["pending_suggestions"]] == [None]


def test_two_notes_that_are_each_other_s_neighbours_can_build_edges_at_once(client, notes, monkeypatch):
    from apps.kb_edge_builder import KBEdgeBuilder
    from models import Message, SessionLocal
    from routes.messages import process_edge_building

    a = notes.create("Pumpe A: Messung 40 l/min.")
    b = notes.create("Pumpe B: Messung 40 l/min.")
    db = SessionLocal()
    try:
        db.query(Message).filter(
            Message.id.in_([a["message_id"], b["message_id"]])
        ).update({"embedding": [0.1] * 1536}, synchronize_session=False)
        db.commit()
    finally:
        db.close()

    both_hold_their_note = threading.Barrier(2, timeout=20)
    find_neighbours = KBEdgeBuilder._get_semantic_neighbors

    def find_neighbours_then_wait_for_the_other_build(self, db, message, k=None):
        neighbours = find_neighbours(self, db, message, k)
        try:
            both_hold_their_note.wait()
        except threading.BrokenBarrierError:
            pass
        return neighbours

    monkeypatch.setattr(
        KBEdgeBuilder, "_get_semantic_neighbors", find_neighbours_then_wait_for_the_other_build
    )
    builds = [
        threading.Thread(
            target=lambda note=note: asyncio.run(
                process_edge_building(note["message_id"], note["revision_id"])
            )
        )
        for note in (a, b)
    ]
    for build in builds:
        build.start()
    for build in builds:
        build.join(60)

    between = _row(
        "SELECT COUNT(*) AS n FROM kb_edge "
        "WHERE source_id = ANY(CAST(:ids AS uuid[])) AND target_id = ANY(CAST(:ids AS uuid[]))",
        ids=[a["message_id"], b["message_id"]],
    )
    assert between.n == 2
