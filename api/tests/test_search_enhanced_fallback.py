"""
The enhanced search fallback in /api/analytics/search.

It runs whenever hybrid search finds nothing, which is the normal case for a
word prefix such as "kabbal" (the lexical index matches whole tokens only).

Retained behaviour is pinned here; the one deliberate change is that raw
metadata JSON text (m.meta::text, conv.meta::text) is no longer searched,
because that condition forced a scan of every message (18 s on 155k rows).

Write-path test: runs only against a throwaway database (agentic_test_*), see
scripts/pi-pytest.sh.
"""
import json
import uuid

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text


@pytest.fixture(scope="module")
def client():
    from main import app

    return TestClient(app)


@pytest.fixture(autouse=True)
def scratch_db():
    from models import engine

    if not (engine.url.database or "").startswith("agentic_test_"):
        pytest.fail("refusing to write outside a scratch database (agentic_test_*)")
    with engine.begin() as c:
        c.execute(text("TRUNCATE conversations CASCADE"))


def _run(sql, **params):
    from models import engine

    with engine.begin() as c:
        c.execute(text(sql), params)


def conversation(title, meta=None):
    cid = str(uuid.uuid4())
    _run(
        "INSERT INTO conversations(id, session_id, title, meta) VALUES (:id, :sid, :t, CAST(:m AS jsonb))",
        id=cid, sid=f"test_{cid}", t=title, m=json.dumps(meta or {}),
    )
    return cid


def message(conv_id, content, role="user", meta=None):
    mid = str(uuid.uuid4())
    _run(
        "INSERT INTO messages(id, conversation_id, role, content, message_type, meta) "
        "VALUES (:id, :c, :r, :content, 'text', CAST(:m AS jsonb))",
        id=mid, c=conv_id, r=role, content=content, m=json.dumps(meta or {}),
    )
    return mid


def classify(message_id, tag=None, summary=None, intent=None):
    cid = str(uuid.uuid4())
    _run(
        "INSERT INTO classifications(id, message_id, intent, summary) VALUES (:id, :m, :i, :s)",
        id=cid, m=message_id, i=intent, s=summary,
    )
    if tag:
        _run("INSERT INTO classification_tags(classification_id, tag) VALUES (:c, :t)", c=cid, t=tag)


def search(client, query, **extra):
    params = {"query": query, "search_type": "lexical", "limit": 50, **extra}
    response = client.get("/api/analytics/search", params=params)
    assert response.status_code == 200, response.text
    return response.json()["results"]


def ids(results):
    return {r["message_id"] for r in results}


def test_title_match_returns_every_message_of_that_conversation(client):
    mine = conversation("Kabbalistische Quersummen Erklärung")
    expected = {message(mine, f"nichts davon steht hier {i}") for i in range(3)}
    other = message(conversation("Rezepte"), "ganz anderes Thema")
    found = ids(search(client, "kabbal"))
    assert expected <= found
    assert other not in found


def test_content_match_outranks_a_title_only_match(client):
    title_only = message(conversation("Kabbala Notizen"), "gar nichts davon hier")
    content_hit = message(conversation("Rezepte"), "kabbal steht im Text")
    order = [r["message_id"] for r in search(client, "kabbal")]
    assert order.index(content_hit) < order.index(title_only)


def test_tag_summary_and_intent_matches_are_found(client):
    c = conversation("Rezepte")
    by_tag = message(c, "text ohne das gesuchte wort")
    by_summary = message(c, "noch ein text ohne das wort")
    by_intent = message(c, "und ein dritter text hier")
    classify(by_tag, tag="kabbala")
    classify(by_summary, summary="eine Notiz über Kabbala")
    classify(by_intent, intent="kabbala-analyse")
    assert {by_tag, by_summary, by_intent} <= ids(search(client, "kabbal"))


def test_source_file_name_matches_without_extension(client):
    c = conversation("Import")
    hit = message(c, "völlig anderer Inhalt der Datei", meta={"source_file": "Volvo.md"})
    assert hit in ids(search(client, "volvo"))


def test_hashtag_agnostic_content_match(client):
    hit = message(conversation("Rezepte"), "# Notiz\n\n#chatGPT gemerkt")
    assert hit in ids(search(client, "chatgpt"))


def test_prefix_query_reaches_the_fallback_through_hybrid(client):
    """The real-world trigger: hybrid's whole-token index finds nothing for 'kabbal'."""
    hit = message(conversation("Rezepte"), "Kabbalistische Analyse der Zahl")
    results = search(client, "kabbal", search_type="hybrid", semantic="false")
    assert hit in ids(results)


def test_raw_metadata_json_text_is_no_longer_searched(client):
    """Deliberate change: matches that exist only inside meta JSON text are gone."""
    real = message(conversation("Rezepte"), "kabbal steht im Text")  # keeps the 'no match' fallback away
    meta_only = message(
        conversation("Rezepte zwei", meta={"note": "kabbal"}),
        "völlig anderer Text",
        meta={"blob": "kabbal"},
    )
    found = ids(search(client, "kabbal"))
    assert real in found
    assert meta_only not in found
