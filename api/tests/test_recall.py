"""
POST /api/recall: verbatim passages for a paragraph, from two questions kept apart.

"similar" finds what sounds like the paragraph (vector search, no cutoff at 0.70).
"mentions" finds where its rare words were used, which reaches messages that have
no embedding and messages that talk about the text without sounding like it.

Write-path test: runs only against a throwaway database (agentic_test_*), see
scripts/pi-pytest.sh.
"""
import uuid

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text

PARAGRAPH = "Der Wind an der Treppe, hier im Leuchtturm, zwischen den gestapelten Kisten."
NEAR = [1.0] + [0.0] * 1535
ALSO_NEAR = [0.9, 0.436] + [0.0] * 1534
FAR = [0.0, 1.0] + [0.0] * 1534


@pytest.fixture(scope="module")
def client():
    from main import app

    return TestClient(app)


@pytest.fixture(autouse=True)
def scratch_db(monkeypatch):
    from apps import recall
    from models import engine

    if not (engine.url.database or "").startswith("agentic_test_"):
        pytest.fail("refusing to write outside a scratch database (agentic_test_*)")
    with engine.begin() as c:
        c.execute(text("TRUNCATE conversations CASCADE"))
    monkeypatch.setattr(recall, "embed", lambda paragraph: NEAR)


def conversation(title="Gespräch"):
    from models import engine

    conv = str(uuid.uuid4())
    with engine.begin() as c:
        c.execute(
            text("INSERT INTO conversations(id, session_id, title) VALUES (:id, :sid, :t)"),
            {"id": conv, "sid": f"chatgpt_{conv}", "t": title},
        )
    return conv


def message(content, role="user", embedding=None, message_type="text", title="Gespräch", conv=None):
    from models import engine

    conv, mid = conv or conversation(title), str(uuid.uuid4())
    with engine.begin() as c:
        c.execute(
            text(
                "INSERT INTO messages(id, conversation_id, role, content, message_type) "
                "VALUES (:id, :c, :r, :content, :mt)"
            ),
            {"id": mid, "c": conv, "r": role, "content": content, "mt": message_type},
        )
        if embedding:
            c.execute(
                text("UPDATE messages SET embedding = CAST(:e AS vector) WHERE id = :id"),
                {"e": str(embedding), "id": mid},
            )
    return mid


def recall(client, paragraph=PARAGRAPH, **body):
    response = client.post("/api/recall", json={"text": paragraph, **body})
    assert response.status_code == 200, response.text
    return response.json()


def ids(hits):
    return [hit["message_id"] for hit in hits]


def test_similar_passages_come_back_split_into_own_and_assistant(client):
    mine = message("Alte Boote im Hafen, eines fehlt.", embedding=NEAR)
    theirs = message("Du beschreibst Geduld als Arbeitsweise.", role="assistant", embedding=ALSO_NEAR)
    message("Rezept für Linsensuppe.", embedding=FAR)

    found = recall(client)

    assert ids(found["own"]) == [mine]
    assert ids(found["assistant"]) == [theirs]
    assert found["own"][0]["similarity"] == pytest.approx(1.0, abs=1e-3)
    assert found["assistant"][0]["similarity"] == pytest.approx(0.9, abs=1e-2)
    assert found["legs"] == {"similar": "ok", "mentions": "no rare words"}


def test_a_message_about_the_text_is_found_by_its_rare_word_without_an_embedding(client):
    talk = conversation()
    about = message("Eher Nebel trifft Leuchtturm. Ich sehe heute nichts.", conv=talk)
    answer = message("Der Leuchtturm steht dort für einen ruhigen Abend.", role="assistant", conv=talk)

    found = recall(client)

    assert ids(found["own"]) == [about]
    assert ids(found["assistant"]) == [answer]
    assert found["own"][0]["words"] == ["leuchtturm"]
    assert found["own"][0]["similarity"] is None
    assert found["rare_words"] == ["leuchtturm"]
    assert found["legs"]["mentions"] == "ok"


def test_one_shared_word_in_an_unrelated_conversation_is_a_coincidence(client):
    message("Im Urlaub gab es auch einen Leuchtturm, sonst nichts dazu.")

    found = recall(client)

    assert found["own"] == [] and found["rare_words"] == ["leuchtturm"]


def test_the_note_being_written_and_its_verbatim_copies_are_left_out(client):
    source = message(f"# Dienstage\n\n{PARAGRAPH}\n\nUnd weiter.", embedding=NEAR)
    message(f"Kopie: {PARAGRAPH}", embedding=NEAR)
    other = message("Dienstags im Leuchtturm, zweite Fassung mit anderem Wortlaut.", embedding=ALSO_NEAR)

    found = recall(client, source_message_id=source)

    assert ids(found["own"]) == [other]


def test_a_word_that_only_the_note_being_written_uses_is_not_searched_for(client):
    source = message(f"{PARAGRAPH} Dazu die Fundstellle.", embedding=FAR)
    talk = conversation()
    about = message("Nebel trifft Leuchtturm.", conv=talk)
    message("Der Leuchtturm als Haltung.", role="assistant", conv=talk)
    message("Fundstellle steht auch in einer Coding-Sitzung.", message_type="nuul_sync")

    found = recall(client, f"{PARAGRAPH} Dazu die Fundstellle.", source_message_id=source)

    assert found["rare_words"] == ["leuchtturm"]
    assert ids(found["own"]) == [about]


def test_every_passage_is_a_verbatim_slice_of_the_stored_message(client):
    long_content = ("Vorrede ohne Belang. " * 200) + "Dann der Leuchtturm, endlich." + (" Nachsatz." * 300)
    short_content = "Kurz: Leuchtturm."
    talk = conversation()
    message(long_content, conv=talk)
    message(short_content, embedding=NEAR, conv=talk)

    hits = recall(client)["own"]

    assert len(hits) == 2
    for hit in hits:
        stored = long_content if hit["truncated"] else short_content
        assert hit["passage"] in stored
        assert "Leuchtturm" in hit["passage"]
    assert {hit["truncated"] for hit in hits} == {True, False}


def test_a_failed_embedding_is_reported_and_mentions_still_answer(client, monkeypatch):
    from apps import recall as recall_module

    def broken(paragraph):
        raise TimeoutError("embedding service down")

    monkeypatch.setattr(recall_module, "embed", broken)
    message("Alte Boote im Hafen.", embedding=NEAR)
    talk = conversation()
    about = message("Nebel trifft Leuchtturm.", conv=talk)
    message("Noch einmal Leuchtturm, anderswo.", role="assistant", conv=talk)

    found = recall(client)

    assert found["legs"]["similar"] == "failed: TimeoutError"
    assert ids(found["own"]) == [about]


def test_a_failed_query_in_one_leg_leaves_the_other_leg_standing(client, monkeypatch):
    from apps import recall as recall_module

    def broken(db, vector, role):
        db.execute(text("SELECT 1 / 0"))

    monkeypatch.setattr(recall_module, "similar", broken)
    talk = conversation()
    about = message("Nebel trifft Leuchtturm.", conv=talk)
    message("Noch einmal Leuchtturm, anderswo.", role="assistant", conv=talk)

    found = recall(client)

    assert found["legs"] == {"mentions": "ok", "similar": "failed: DataError"}
    assert ids(found["own"]) == [about]


def test_at_equal_rank_the_passage_that_sounds_alike_comes_before_the_one_that_shares_a_word(client):
    alike = message("Alte Boote im Hafen, eines fehlt.", embedding=NEAR)
    talk = conversation()
    shares_word = message("Nebel trifft Leuchtturm.", conv=talk)
    message("Noch einmal Leuchtturm, anderswo.", role="assistant", conv=talk)

    assert ids(recall(client)["own"]) == [alike, shares_word]


def test_a_paragraph_with_nothing_like_it_in_the_corpus_returns_nothing(client):
    message("Rezept für Linsensuppe.", embedding=FAR)
    message("Steuererklärung abgeben.", role="assistant", embedding=FAR)

    found = recall(client, "Quetzalcoatl vermisst Zirkoniumschrauben im Hyperraumhafen.")

    assert found["own"] == [] and found["assistant"] == []


def test_synced_coding_sessions_are_not_part_of_the_memory(client):
    message("Leuchtturm kommt in einer Coding-Sitzung vor.", message_type="nuul_sync", embedding=NEAR)
    talk = conversation()
    kept = message("Leuchtturm im Gespräch.", conv=talk)
    message("Leuchtturm, die Antwort.", role="assistant", conv=talk)

    assert ids(recall(client)["own"]) == [kept]


def test_hits_carry_provenance_and_an_honest_date(client):
    message("Alte Boote im Hafen.", embedding=NEAR, title="Dienstage besprochen")

    hit = recall(client)["own"][0]

    assert hit["role"] == "user" and hit["family"] == "chatgpt" and hit["title"] == "Dienstage besprochen"
    assert hit["date_reliable"] is True and len(hit["date"]) == 10


def test_a_fragment_too_short_to_mean_anything_is_rejected(client):
    assert client.post("/api/recall", json={"text": "kurz"}).status_code == 422
