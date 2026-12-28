"""
One search for the palette, the Timeline and Gespräche: the same query finds the same notes in
/api/analytics/search, /api/messages/by-date, /date-histogram and /api/conversations/overview.

Write-path test: runs only against a throwaway database (agentic_test_*), see
scripts/pi-pytest.sh.
"""
import json
import uuid
from pathlib import Path

import pytest
from sqlalchemy import text

NEAR = [1.0] + [0.0] * 1535


@pytest.fixture(autouse=True)
def scratch_db(monkeypatch):
    from apps import note_search
    from models import engine

    if not (engine.url.database or "").startswith("agentic_test_"):
        pytest.fail("refusing to write outside a scratch database (agentic_test_*)")
    with engine.begin() as c:
        c.execute(text("DELETE FROM messages"))
        c.execute(text("DELETE FROM conversations"))
    monkeypatch.setattr(note_search, "query_vector", lambda q: None)


def add(content, title="Ohne Bezug", role="user", conv=None, kind=None, embedding=None, message_type="text", mid=None):
    """One message, in its own conversation unless `conv` is given. Returns (message id, conversation id)."""
    from models import engine

    mid, cid = mid or str(uuid.uuid4()), conv or str(uuid.uuid4())
    with engine.begin() as c:
        if not conv:
            c.execute(text("INSERT INTO conversations(id, session_id, title) VALUES (:id, :s, :t)"),
                      {"id": cid, "s": f"test_{cid}", "t": title})
        c.execute(
            text("INSERT INTO messages(id, conversation_id, role, content, message_type, meta, embedding) "
                 "VALUES (:id, :c, :r, :content, :mt, CAST(:m AS jsonb), CAST(:e AS vector))"),
            {"id": mid, "mt": message_type, "c": cid, "r": role, "content": content,
             "m": json.dumps({"nuul_sync": {"kind": kind}} if kind else {}), "e": str(embedding) if embedding else None},
        )
    return mid, cid


def everywhere(client, q):
    """Message ids for `q`, after checking that all four endpoints agree."""
    def get(url, **params):
        response = client.get(url, params=params)
        assert response.status_code == 200, response.text
        return response.json()

    palette = {r["message_id"] for r in get("/api/analytics/search", query=q, limit=500)["results"]}
    timeline = get("/api/messages/by-date", q=q, limit=500)
    assert {r["message_id"] for r in timeline["results"]} == palette
    assert timeline["total"] == get("/api/messages/date-histogram", q=q)["total"] == len(palette)
    items = get("/api/conversations/overview", q=q, limit=100)["items"]
    assert {i["message_id"] for i in items} <= palette
    from models import engine
    with engine.connect() as c:
        owners = {str(r[0]) for r in c.execute(
            text("SELECT DISTINCT conversation_id FROM messages WHERE id = ANY(CAST(:i AS uuid[]))"), {"i": list(palette)})}
    assert {i["id"] for i in items} == owners
    return palette


FILLER = "Ein langer Absatz über ganz andere Dinge. " * 60


@pytest.mark.parametrize("query, content", [
    ("vulkan", "Vulkanische Analyse"),
    ("zahl", "Die Quersummenzahl bleibt gleich"),
    ("chatgpt", "Gespräch mit #ChatGPT gemerkt"),
    ("#chatgpt", "Gespräch mit chatGPT gemerkt"),
    ("übermut", "ÜBERMUT tut selten gut"),
    ("ki", "Was KI mit dem Schreiben macht"),
    ("schreiben morgen", "Am Morgen fällt mir das Schreiben leicht"),
    ("Freiheit?", "Über die Freiheit nachdenken"),
    ("Regen – Wind", "Erst Regen, dann Wind"),
    ("100%", "Zu 100% sicher"),
    ("C++", "Notizen zu C++ Kursen"),
    ("z.b.", "Etwas Warmes, z.B. eine Suppe"),
    ("a_bc", "Die Variable a_bc im Code"),
])
def test_a_word_is_found_deep_in_the_text_and_in_all_views(client, query, content):
    hit, _ = add(FILLER + content + ". " + FILLER)
    add("Rezept für Linsensuppe, 1000 Gramm, a-bc")
    assert everywhere(client, query) == {hit}


def test_every_word_has_to_occur(client):
    both, _ = add("Erst der Regen, viel später der Wind.")
    add("Nur Regen.")
    add("Nur Wind.")
    assert everywhere(client, "wind regen") == {both}


def test_two_letters_match_whole_words_only(client):
    add("In der Kirche")
    assert everywhere(client, "ki") == set()


def test_a_title_match_is_one_entry_not_the_whole_conversation(client):
    first, conv = add("Erste Nachricht", title="Vulkane Gespräch")
    add("Zweite Nachricht", conv=conv, role="assistant")
    assert everywhere(client, "vulkane") == {first}


def test_the_default_title_matches_nothing(client):
    add("Etwas", title="New Conversation")
    assert everywhere(client, "conversation") == set()


def test_no_match_is_empty_instead_of_recent_notes(client):
    add("Etwas ganz anderes")
    assert everywhere(client, "zqgibtesnicht") == set()


def test_tool_steps_stay_hidden(client):
    add("Vulkane im Werkzeugschritt", kind="tool_result")
    assert everywhere(client, "vulkane") == set()


def test_a_note_is_found_by_its_id_and_listed_before_notes_that_mention_it(client):
    note, _ = add("Linsensuppe", mid="0a1b2c3d-4e5f-4a6b-8c7d-9e0f1a2b3c4d")
    mention, _ = add(f"Siehe {note[:8]}, {note[:8]} und {note}")
    add("Eine andere Notiz")
    for query in (note[:8], note[:8].upper(), f" {note[:13]} ", note):
        assert everywhere(client, query) == {note, mention}, query
        results = client.get("/api/analytics/search", params={"query": query, "limit": 1}).json()["results"]
        assert [r["message_id"] for r in results] == [note], query


def test_a_tool_step_stays_hidden_when_its_id_is_typed(client):
    step, _ = add("Ausgabe", kind="tool_result")
    assert everywhere(client, step) == set()


@pytest.mark.parametrize("query, prefix", [
    ("0a1b2c3d", "0a1b2c3d"),
    ("0A1B2C3D-4e5f", "0a1b2c3d-4e5f"),
    ("0a1b2c3", None),
    ("0a1b2c3d-0-1", None),
    ("0a1b2c3d 4e5f", None),
    ("2026-12-25", None),
    ("0a1b2c3d-4e5f-4a6b-8c7d-9e0f1a2b3c4d0", None),
])
def test_what_counts_as_an_id(query, prefix):
    from apps.hybrid_search import id_prefix

    assert id_prefix(query) == prefix


def test_an_id_is_not_searched_by_meaning(monkeypatch):
    from apps import note_search

    monkeypatch.undo()
    monkeypatch.setattr(note_search, "_embed", lambda q: NEAR)
    assert note_search.query_vector("lange genug für Semantik") == NEAR
    assert note_search.query_vector("0a1b2c3d-4e5f-4a6b-8c7d-9e0f1a2b3c4d") is None


def test_notes_close_in_meaning_are_found_in_all_views(client, monkeypatch):
    from apps import note_search
    from routes.analytics import analytics

    close, _ = add("Mir fehlt der Antrieb am Schreibtisch.", embedding=NEAR)
    add("Rezept für Linsensuppe.", embedding=[0.0, 1.0] + [0.0] * 1534)
    for module in (note_search, analytics):
        monkeypatch.setattr(module, "query_vector", lambda q: NEAR)
    assert everywhere(client, "Prokrastination überwinden") == {close}


def test_a_failed_embedding_still_finds_the_words(monkeypatch):
    from apps import note_search

    monkeypatch.undo()

    def broken(_):
        raise TimeoutError("embedding service down")

    monkeypatch.setattr(note_search, "_embed", broken)
    assert note_search.query_vector("lange genug für Semantik") is None
    assert note_search.query_vector("kurz") is None


def test_the_passage_that_matched_is_shown(client):
    mid, _ = add("Überschrift\n\n" + FILLER + "Hier steht die Quersummenzahl im Text. " + FILLER)
    for url, key in (("/api/analytics/search", "query"), ("/api/messages/by-date", "q")):
        row = client.get(url, params={key: "quersummen"}).json()["results"][0]
        assert "die Quersummenzahl im Text" in row["excerpt"], url
    item = client.get("/api/conversations/overview", params={"q": "quersummen"}).json()["items"][0]
    assert item["message_id"] == mid and "die Quersummenzahl im Text" in item["excerpt"]


def test_no_passage_when_the_visible_start_already_shows_the_word():
    from apps.note_search import excerpt

    assert excerpt("Vulkane am Anfang. " + FILLER, "vulkane") is None


def test_a_paragraph_as_query_does_not_search_inside_words(client):
    paragraph = "Heute habe ich lange über die Freiheit und den Mut beim Schreiben nachgedacht."
    mid, _ = add(paragraph)
    assert everywhere(client, paragraph) == {mid}


def test_coding_sessions_are_found_by_word_start_not_inside_words(client):
    session, _ = add("Die Quersummenzahl in kb_edge_log prüfen", kind="human", message_type="nuul_sync_claude")
    note, _ = add("Die Quersummenzahl gefällt mir")
    assert everywhere(client, "quersumme") == {session, note}
    assert everywhere(client, "summenzahl") == {note}
    assert everywhere(client, "kb_edge") == {session}


def test_the_partial_index_uses_the_same_rule_as_the_search():
    from apps.hybrid_search import OWN_TEXT

    sql = (Path(__file__).parent.parent / "migrations/009_own_text_trgm.sql").read_text()
    assert OWN_TEXT.replace("m.", "", 1) in sql
