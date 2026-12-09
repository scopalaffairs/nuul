"""
POST /api/kb/{id}/suggest-links: unlinked notes found by meaning, picked by the model by number.

Real discover_candidates against seeded 1536-dimension vectors (helpers of test_kb_discovery),
a fake OpenAI client for the model. Write-path test: runs only against a throwaway database
(agentic_test_*), see scripts/pi-pytest.sh.
"""
import asyncio
import json
from types import SimpleNamespace
from uuid import UUID

import pytest
from sqlalchemy import text

from apps import kb_discovery
from apps import kb_suggestion_service as suggestion_module
# scratch_db is autouse: it refuses a non-scratch database and makes any embed call fail the test
from test_kb_discovery import SOURCE_VECTOR, db, edge, note, scratch_db, sounding  # noqa: F401


class FakeLLM:
    """Records every prompt and answers with `answer`, the raw text of the completion."""

    def __init__(self):
        self.answer, self.prompts = "[]", []
        self.chat = SimpleNamespace(completions=self)

    async def create(self, **kwargs):
        self.prompts.append(kwargs["messages"][-1]["content"])
        return SimpleNamespace(
            choices=[SimpleNamespace(message=SimpleNamespace(content=self.answer))],
            usage=SimpleNamespace(total_tokens=7),
        )

    async def close(self):
        pass


@pytest.fixture
def llm(monkeypatch):
    fake = FakeLLM()
    monkeypatch.setattr(suggestion_module, "get_async_openai", lambda: fake, raising=False)
    return fake


def source_note(content="Ein Absatz über das Schreiben und das Erinnern.", embedding=SOURCE_VECTOR):
    return note(content, embedding)


def pick(*entries):
    return json.dumps([{"n": n, "reason": reason, "confidence": confidence} for n, reason, confidence in entries])


def suggest(client, source):
    return client.post(f"/api/kb/{source}/suggest-links", json={})


def edges_of(source):
    from models import engine

    with engine.connect() as c:
        return c.execute(
            text("SELECT id::text AS id, target_id::text AS target, origin, weight, semantic_weight, suggestion_metadata "
                 "FROM kb_edge WHERE source_id = :id"),
            {"id": source},
        ).all()


def pending_targets(client, source):
    response = client.get(f"/api/kb/{source}/pending-suggestions")
    return [p["target_id"] for p in response.json()["pending_suggestions"]]


def test_a_pick_is_stored_as_a_pending_suggested_edge(client, llm):
    source = source_note()
    near = note("Ein früherer Gedanke zum Erinnern.", sounding(0.8))
    llm.answer = pick((1, "Frühere Fassung desselben Gedankens", 0.8))

    response = suggest(client, source)

    assert response.status_code == 200
    body = response.json()
    assert body["empty_reason"] is None
    assert body["candidates_considered"] == 1
    assert body["edges_created"] == 1
    (suggestion,) = body["suggestions"]
    assert suggestion == {
        "target_id": near,
        "reason": "Frühere Fassung desselben Gedankens",
        "confidence": 0.8,
        "similarity": pytest.approx(0.8, abs=1e-5),
    }
    (stored,) = edges_of(source)
    assert stored.target == near
    assert body["edge_ids"] == [stored.id]
    assert stored.origin == "suggested"
    assert stored.suggestion_metadata["llm"] == "suggested"
    assert stored.semantic_weight == pytest.approx(suggestion["similarity"])
    assert stored.weight == pytest.approx(0.8 * 0.85)
    assert pending_targets(client, source) == [near]


def test_the_prompt_numbers_the_candidates_and_never_calls_them_already_connected(client, llm):
    source = source_note("µ" * 600)
    note("Erster Kandidat.", sounding(0.9))
    note("§" * 350, sounding(0.8))

    suggest(client, source)

    (prompt,) = llm.prompts
    assert "1. Erster Kandidat.\n2. " + "§" * 300 + "\n" in prompt
    assert "µ" * 500 + "\n" in prompt
    assert "already connected" not in prompt.lower()
    assert "different from" not in prompt.lower()


def test_bad_numbers_and_confidences_are_dropped_or_clamped(client, llm):
    source = source_note()
    first = note("Erster Kandidat.", sounding(0.9))
    note("Zweiter Kandidat.", sounding(0.8))
    third = note("Dritter Kandidat.", sounding(0.7))
    llm.answer = json.dumps([
        {"n": 1, "reason": "Erster Treffer", "confidence": 1.7},
        {"n": 1, "reason": "Doppelte Nummer", "confidence": 0.9},
        {"n": 99, "reason": "Außerhalb der Liste", "confidence": 0.9},
        {"n": 0, "reason": "Nummer null", "confidence": 0.9},
        {"n": "2", "reason": "Nummer als Text", "confidence": 0.9},
        {"n": 2, "reason": "   ", "confidence": 0.9},
        {"n": 2, "reason": "Konfidenz als Text", "confidence": "hoch"},
        "kein Objekt",
        {"n": 3, "reason": "Letzter Treffer", "confidence": -0.2},
    ])

    response = suggest(client, source)

    assert response.status_code == 200
    assert [(s["target_id"], s["confidence"]) for s in response.json()["suggestions"]] == [
        (first, 1.0), (third, 0.0),
    ]
    assert {e.target: e.weight for e in edges_of(source)} == pytest.approx({first: 0.85, third: 0.0})


def test_more_bad_model_entries_are_dropped(client, llm):
    source = source_note()
    first = note("Erster Kandidat.", sounding(0.9))
    note("Zweiter Kandidat.", sounding(0.8))
    llm.answer = json.dumps([
        {"n": True, "reason": "Wahrheitswert als Nummer", "confidence": 0.9},
        {"n": 2.0, "reason": "Nummer als Kommazahl", "confidence": 0.9},
        None,
        {"n": 2, "reason": "Konfidenz NaN", "confidence": float("nan")},
        {"n": 1, "reason": "Einziger Treffer", "confidence": 0.9},
    ])

    response = suggest(client, source)

    assert response.status_code == 200
    assert [(s["target_id"], s["reason"]) for s in response.json()["suggestions"]] == [(first, "Einziger Treffer")]
    assert [e.target for e in edges_of(source)] == [first]


def test_a_valid_answer_in_a_json_code_fence_is_accepted(client, llm):
    source = source_note()
    near = note("Erster Kandidat.", sounding(0.9))
    llm.answer = "```json\n" + pick((1, "Passt dazu", 0.8)) + "\n```"

    response = suggest(client, source)

    assert response.status_code == 200
    assert [s["target_id"] for s in response.json()["suggestions"]] == [near]


@pytest.mark.parametrize("answer", ["das ist kein JSON", '{"n": 1, "reason": "x", "confidence": 0.5}'])
def test_malformed_model_output_is_a_502_not_an_empty_list(client, llm, answer):
    source = source_note()
    note("Ein Kandidat.", sounding(0.8))
    llm.answer = answer

    response = suggest(client, source)

    assert response.status_code == 502
    assert response.json()["detail"] == "Suggestion generation failed"
    assert edges_of(source) == []


@pytest.mark.parametrize("content, embedding", [
    ("Zu kurz.", SOURCE_VECTOR),
    (" " * 40 + "Kurz.", SOURCE_VECTOR),
    ("Zu kurz.", None),  # the autouse fixture fails the test if this note were embedded
])
def test_empty_reason_too_short_makes_no_embedding_or_llm_call(client, llm, content, embedding):
    source = source_note(content, embedding)
    note("Ein naher Nachbar.", sounding(0.9))  # a search would find it and call the model

    response = suggest(client, source)

    assert response.status_code == 200
    body = response.json()
    assert (body["suggestions"], body["candidates_considered"], body["empty_reason"]) == ([], 0, "too_short")
    assert llm.prompts == []


def test_empty_reason_no_candidates_makes_no_llm_call(client, llm):
    source = source_note()
    note("Zu weit entfernt.", sounding(0.3))
    already_linked = note("Schon verknüpft.", sounding(0.9))
    edge(source, already_linked)

    response = suggest(client, source)

    assert response.status_code == 200
    body = response.json()
    assert (body["suggestions"], body["candidates_considered"], body["empty_reason"]) == ([], 0, "no_candidates")
    assert llm.prompts == []


def test_empty_reason_declined_when_the_model_returns_an_empty_array(client, llm):
    source = source_note()
    note("Erster Kandidat.", sounding(0.9))
    note("Zweiter Kandidat.", sounding(0.8))
    llm.answer = "[]"

    response = suggest(client, source)

    assert response.status_code == 200
    body = response.json()
    assert (body["suggestions"], body["candidates_considered"], body["empty_reason"]) == ([], 2, "declined")
    assert edges_of(source) == []

    suggest(client, source)  # an empty answer is not remembered behind a time limit
    assert len(llm.prompts) == 2


def test_second_click_excludes_the_first_clicks_suggestions(client, llm):
    source = source_note()
    alpha = note("Alpha-Notiz.", sounding(0.9))
    beta = note("Beta-Notiz.", sounding(0.8))
    note("Gamma-Notiz.", sounding(0.7))
    llm.answer = pick((1, "Passt dazu", 0.8))

    first = suggest(client, source).json()
    second = suggest(client, source).json()

    assert first["suggestions"][0]["target_id"] == alpha
    assert "Alpha-Notiz." not in llm.prompts[1]
    assert "Beta-Notiz." in llm.prompts[1] and "Gamma-Notiz." in llm.prompts[1]
    assert second["candidates_considered"] == 2
    assert second["suggestions"][0]["target_id"] == beta
    assert sorted(pending_targets(client, source)) == sorted([alpha, beta])


def test_a_dismissed_suggestion_never_returns(client, llm):
    source = source_note()
    alpha = note("Alpha-Notiz.", sounding(0.9))
    llm.answer = pick((1, "Passt dazu", 0.8))
    (edge_id,) = suggest(client, source).json()["edge_ids"]
    client.post("/api/kb/suggestions/dismiss", json={"edge_ids": [edge_id]})

    again = suggest(client, source).json()

    assert (again["suggestions"], again["empty_reason"]) == ([], "no_candidates")
    assert len(llm.prompts) == 1
    assert pending_targets(client, source) == []
    assert [e.target for e in edges_of(source)] == [alpha]


@pytest.mark.parametrize("origin, metadata", [
    ("auto", None),
    ("manual", None),
    ("suggested", {"llm": "suggested", "reason": "Früher vorgeschlagen", "confidence": 0.5}),
    ("suggested", {"llm": "suggested", "dismissed": True}),
])
def test_an_existing_edge_is_never_relabelled_by_a_suggestion(db, origin, metadata):
    from models import engine
    from apps.kb_suggestion_service import KBSuggestionService

    source, target = source_note(), note("Ein Kandidat.")
    edge(source, target, origin=origin, metadata=metadata)

    def row():
        with engine.connect() as c:
            return c.execute(text("SELECT to_jsonb(e) FROM kb_edge e WHERE source_id = :id"), {"id": source}).scalar_one()

    before = row()
    created = asyncio.run(KBSuggestionService().create_suggested_edges(
        db, UUID(source), [{"target_id": target, "reason": "Neu", "confidence": 0.9, "similarity": 0.8}]
    ))

    assert created == []
    assert row() == before


def test_route_maps_embedding_failure_to_502(client, llm, monkeypatch):
    source = source_note(embedding=None)

    def broken(paragraph):
        raise TimeoutError("openai too slow")

    monkeypatch.setattr(kb_discovery, "embed", broken)

    response = suggest(client, source)

    assert response.status_code == 502
    assert response.json()["detail"] == "Suggestion generation failed"
    assert llm.prompts == []
