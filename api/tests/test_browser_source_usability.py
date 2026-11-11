"""Source search contracts and the boundary preventing history-to-LLM analysis."""
import json
from types import SimpleNamespace
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text

from main import app
from models import SessionLocal, Message, engine
from apps.deep_connection_analyzer import DeepConnectionAnalyzer


@pytest.fixture
def notes():
    conversation_id = uuid4()
    ids = []
    with engine.begin() as conn:
        conn.execute(text("INSERT INTO conversations (id, session_id) VALUES (:id, :session)"), {"id": conversation_id, "session": f"source_ux_{conversation_id}"})

    def add(content, meta=None):
        note_id = uuid4()
        with engine.begin() as conn:
            conn.execute(text("INSERT INTO messages (id, conversation_id, role, content, meta, embedding) VALUES (:id, :conversation, 'user', :content, CAST(:meta AS json), CAST(:vector AS vector))"), {
                "id": note_id, "conversation": conversation_id, "content": content,
                "meta": json.dumps(meta or {}), "vector": "[1," + ",".join(["0"] * 1535) + "]",
            })
        ids.append(note_id)
        return note_id

    def edge(source_id, target_id, similarity=0.9):
        with engine.begin() as conn:
            conn.execute(text("INSERT INTO kb_edge (id, source_id, target_id, semantic_weight, weight) VALUES (:id, :source, :target, :weight, :weight)"), {"id": uuid4(), "source": source_id, "target": target_id, "weight": similarity})

    yield add, edge
    with engine.begin() as conn:
        if ids:
            conn.execute(text("DELETE FROM kb_edge WHERE source_id = ANY(CAST(:ids AS uuid[])) OR target_id = ANY(CAST(:ids AS uuid[]))"), {"ids": [str(i) for i in ids]})
            conn.execute(text("DELETE FROM messages WHERE conversation_id=:id"), {"id": conversation_id})
        conn.execute(text("DELETE FROM conversations WHERE id=:id"), {"id": conversation_id})


def meta():
    return {"type": "browsing", "source": "brave_history", "title": "Dundee source", "url": "https://example.org/" + "x" * 600, "ts": "2026-09-15T18:53:32.240505Z", "unrelated_private_field": "do not return"}


def test_search_returns_source_time_and_annotation_beyond_the_500_character_preview(notes):
    add, _ = notes
    marker = f"sourceannotation{uuid4().hex}"
    source = meta()
    original = f"Dundee source — {source['url']} — (brave_history, {source['ts']})"
    note_id = add(original + "\n\n" + marker + " — mein Gedanke zur Armut", source)
    client = TestClient(app)
    response = client.get("/api/analytics/search", params={"query": marker, "semantic": "false", "limit": 6})
    assert response.status_code == 200
    result = next(r for r in response.json()["results"] if r["message_id"] == str(note_id))
    assert result["source"]["url"] == source["url"]
    assert result["source"]["visited_at"] == source["ts"]
    assert result["source"]["annotation"] == marker + " — mein Gedanke zur Armut"
    assert "unrelated_private_field" not in result["source"]
    recent = client.get("/api/messages/recent", params={"limit": 20}).json()["results"]
    assert next(r for r in recent if r["message_id"] == str(note_id))["source"]["annotation"].startswith(marker)


def analyzer():
    prompts = []
    class Completions:
        async def create(self, **kwargs):
            prompts.append(kwargs["messages"][-1]["content"])
            return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content='{"has_deep_connection": false}'))])
    return DeepConnectionAnalyzer(SimpleNamespace(chat=SimpleNamespace(completions=Completions()))), prompts


@pytest.mark.asyncio
@pytest.mark.parametrize("history_on_source", [True, False])
@pytest.mark.parametrize("history_meta", [
    {"type": "browsing"}, {"source": "brave_history"},
    {"source": "chrome_history"}, {"source": "firefox_history"},
    {"source": "safari_history"},
])
async def test_history_never_reaches_the_deep_analysis_llm_even_as_a_target(notes, history_on_source, history_meta):
    add, _ = notes
    history = add("Raw browser visit at Dundee", history_meta)
    thought = add("My own reflection about urban landscapes")
    service, prompts = analyzer()
    with SessionLocal() as db:
        source_id, target_id = (history, thought) if history_on_source else (thought, history)
        result = await service.analyze_deep_connection(db.get(Message, source_id), db.get(Message, target_id), 0.95, db)
    assert result is None
    assert prompts == [], "A raw history entry was sent to the LLM"


@pytest.mark.asyncio
async def test_history_neighbors_do_not_consume_the_batch_candidate_limit(notes):
    add, edge = notes
    source = add("My own source thought about architecture")
    history = add("Dundee raw history", meta())
    target = add("Architecture and personal observation")
    edge(source, history, 0.99)
    edge(source, target, 0.9)
    service, prompts = analyzer()
    with SessionLocal() as db:
        await service.analyze_message_batch(source, top_k=1, db=db)
    assert len(prompts) == 1
    assert "Architecture and personal observation" in prompts[0]
    assert "Dundee raw history" not in prompts[0]


def test_manual_history_analysis_is_rejected_before_scheduling_a_job(notes):
    add, _ = notes
    history = add("Dundee raw history", meta())
    response = TestClient(app).post(f"/api/deep-analysis/analyze/{history}")
    assert response.status_code == 409
    assert "Browser" in response.json()["detail"]


def test_hourly_selection_excludes_history_and_still_selects_ordinary_notes(notes):
    from apps.deep_connection_analyzer import get_pending_deep_analysis_messages
    add, edge = notes
    history = add("Dundee raw browser history source", meta())
    legacy_history = add("Older Chrome browser visit at Dundee", {"source": "chrome_history"})
    source = add("My own thought about the landscape")
    target = add("Another meaningful reflection on landscapes")
    edge(history, target)
    edge(legacy_history, target)
    edge(source, target)
    with SessionLocal() as db:
        selected = {row.id for row in get_pending_deep_analysis_messages(db)}
    assert source in selected
    assert history not in selected
    assert legacy_history not in selected


def test_annotation_save_keeps_original_provenance_and_becomes_searchable(notes):
    add, _ = notes
    source = meta()
    original = f"Dundee source — {source['url']} — (brave_history, {source['ts']})"
    note_id = add(original, source)
    client = TestClient(app)
    before = client.get(f"/api/messages/{note_id}").json()
    marker = f"savedannotation{uuid4().hex}"
    response = client.put(
        f"/api/messages/{note_id}?auto_embed=false&auto_build_edges=false",
        json={"content": original + "\n\n" + marker + " — meine Beobachtung", "base_revision_id": before["revision_id"]},
    )
    assert response.status_code == 200
    after = client.get(f"/api/messages/{note_id}").json()
    assert after["meta"] == before["meta"]
    assert after["created_at"] == before["created_at"]
    assert after["content"].startswith(original + "\n\n")
    results = client.get("/api/analytics/search", params={"query": marker, "semantic": "false"}).json()["results"]
    assert next(r for r in results if r["message_id"] == str(note_id))["source"]["annotation"] == marker + " — meine Beobachtung"


def test_analysis_status_exposes_eligibility_for_history_and_ordinary_notes(notes):
    add, _ = notes
    history = add("Raw browser history at Dundee", meta())
    thought = add("My own reflection about urban landscapes")
    client = TestClient(app)
    assert client.get(f"/api/deep-analysis/status/{history}").json()["eligible"] is False
    assert client.get(f"/api/deep-analysis/status/{thought}").json()["eligible"] is True
