"""
What /api/analytics/search finds beyond whole words: word beginnings, titles, and, when
neither text nor title answers, tags, summaries, intents and file names.

Raw metadata JSON text (m.meta::text, conv.meta::text) is deliberately not searched,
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


def test_title_match_returns_the_conversation_once(client):
    mine = conversation("Vulkanische Gesteine Erklärung")
    expected = {message(mine, f"nichts davon steht hier {i}") for i in range(3)}
    message(conversation("Rezepte"), "ganz anderes Thema")
    found = ids(search(client, "vulkan"))
    assert len(found) == 1 and found <= expected


def test_content_match_outranks_a_title_only_match(client):
    title_only = message(conversation("Vulkane Notizen"), "gar nichts davon hier")
    content_hit = message(conversation("Rezepte"), "vulkan steht im Text")
    order = [r["message_id"] for r in search(client, "vulkan")]
    assert order.index(content_hit) < order.index(title_only)


def test_tag_summary_and_intent_matches_are_found(client):
    c = conversation("Rezepte")
    by_tag = message(c, "text ohne das gesuchte wort")
    by_summary = message(c, "noch ein text ohne das wort")
    by_intent = message(c, "und ein dritter text hier")
    classify(by_tag, tag="vulkane")
    classify(by_summary, summary="eine Notiz über Vulkane")
    classify(by_intent, intent="vulkane-analyse")
    assert {by_tag, by_summary, by_intent} <= ids(search(client, "vulkan"))


def test_source_file_name_matches_without_extension(client):
    c = conversation("Import")
    hit = message(c, "völlig anderer Inhalt der Datei", meta={"source_file": "Fahrrad.md"})
    assert hit in ids(search(client, "fahrrad"))


def test_hashtag_agnostic_content_match(client):
    hit = message(conversation("Rezepte"), "# Notiz\n\n#chatGPT gemerkt")
    assert hit in ids(search(client, "chatgpt"))


def test_prefix_query_matches_through_hybrid(client):
    hit = message(conversation("Rezepte"), "Vulkanische Analyse der Zahl")
    results = search(client, "vulkan", search_type="hybrid", semantic="false")
    assert hit in ids(results)


def test_raw_metadata_json_text_is_no_longer_searched(client):
    """Deliberate change: matches that exist only inside meta JSON text are gone."""
    real = message(conversation("Rezepte"), "vulkan steht im Text")  # keeps the 'no match' fallback away
    meta_only = message(
        conversation("Rezepte zwei", meta={"note": "vulkan"}),
        "völlig anderer Text",
        meta={"blob": "vulkan"},
    )
    found = ids(search(client, "vulkan"))
    assert real in found
    assert meta_only not in found
