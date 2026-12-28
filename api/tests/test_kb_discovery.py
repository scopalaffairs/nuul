"""
kb_discovery.discover_candidates: notes that sound like a note and are not yet linked to it.

Vectors are built from two basis directions, so the cosine similarity of every seeded note
to the source (which sits on the first direction) is exactly the number it is created with.

Write-path test: runs only against a throwaway database (agentic_test_*), see
scripts/pi-pytest.sh.
"""
import json
import uuid

import pytest
from sqlalchemy import text

from apps import recall
from apps.kb_discovery import CANDIDATES, Candidate, discover_candidates

SOURCE_VECTOR = [1.0] + [0.0] * 1535


def sounding(similarity):
    """A vector whose cosine similarity to SOURCE_VECTOR is `similarity`."""
    return [similarity, (1 - similarity**2) ** 0.5] + [0.0] * 1534


@pytest.fixture(autouse=True)
def scratch_db(monkeypatch):
    from apps import kb_discovery
    from models import engine

    if not (engine.url.database or "").startswith("agentic_test_"):
        pytest.fail("refusing to write outside a scratch database (agentic_test_*)")
    with engine.begin() as c:
        c.execute(text("TRUNCATE conversations CASCADE"))

    def never(paragraph):
        raise AssertionError("embed must not be called for a note that has a stored embedding")

    monkeypatch.setattr(kb_discovery, "embed", never)


@pytest.fixture
def db():
    from models import SessionLocal

    session = SessionLocal()
    yield session
    session.close()


def conversation():
    from models import engine

    conv = str(uuid.uuid4())
    with engine.begin() as c:
        c.execute(
            text("INSERT INTO conversations(id, session_id, title) VALUES (:id, :sid, 'Gespräch')"),
            {"id": conv, "sid": f"chatgpt_{conv}"},
        )
    return conv


def note(content, embedding=None, role="user", message_type="text", conv=None):
    from models import engine

    conv, mid = conv or conversation(), str(uuid.uuid4())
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


def edge(source, target, origin="auto", metadata=None):
    from models import engine

    with engine.begin() as c:
        c.execute(
            text(
                "INSERT INTO kb_edge(id, source_id, target_id, semantic_weight, weight, origin, suggestion_metadata) "
                "VALUES (:id, :s, :t, 0.8, 0.8, :o, CAST(:m AS json))"
            ),
            {"id": str(uuid.uuid4()), "s": source, "t": target, "o": origin, "m": json.dumps(metadata or {})},
        )


def source_note(content="Ein Absatz über das Schreiben und das Erinnern.", embedding=SOURCE_VECTOR, conv=None):
    return uuid.UUID(note(content, embedding, conv=conv))


def test_returns_nearest_unlinked_notes_by_similarity_descending(db):
    source = source_note()
    far = note("Entfernt verwandt.", sounding(0.55))
    near = note("Sehr nah.", sounding(0.95))
    middle = note("Mittendrin.", sounding(0.75))

    found = discover_candidates(db, source)

    assert [c.id for c in found] == [near, middle, far]
    assert [c.similarity for c in found] == pytest.approx([0.95, 0.75, 0.55], abs=1e-5)
    assert [c.content for c in found] == ["Sehr nah.", "Mittendrin.", "Entfernt verwandt."]
    assert all(isinstance(c, Candidate) for c in found)


def test_never_returns_the_note_itself_or_notes_of_its_conversation(db):
    conv = conversation()
    source = source_note(conv=conv)
    note("Gleiches Gespräch, gleicher Klang.", sounding(0.95), conv=conv)
    note("Gleiches Gespräch, Antwort.", sounding(0.9), role="assistant", conv=conv)
    elsewhere = note("Anderes Gespräch.", sounding(0.8))

    found = discover_candidates(db, source)

    assert [c.id for c in found] == [elsewhere]


def test_never_returns_a_note_with_an_edge_in_either_direction(db):
    source = source_note()
    out_auto = note("Auto-Kante nach außen.", sounding(0.95))
    in_manual = note("Manuelle Kante nach innen.", sounding(0.9))
    dismissed = note("Abgelehnter Vorschlag.", sounding(0.85))
    free = note("Noch nicht verbunden.", sounding(0.8))
    edge(str(source), out_auto, origin="auto")
    edge(in_manual, str(source), origin="manual")
    edge(str(source), dismissed, origin="suggested", metadata={"dismissed": True})

    found = discover_candidates(db, source)

    assert [c.id for c in found] == [free]


def test_drops_candidates_below_recall_min_similarity(db):
    source = source_note()
    above = note("Knapp darüber.", sounding(recall.MIN_SIMILARITY + 0.05))
    note("Knapp darunter.", sounding(recall.MIN_SIMILARITY - 0.05))

    found = discover_candidates(db, source)

    assert [c.id for c in found] == [above]


def test_includes_assistant_answers_and_excludes_synced_sessions(db):
    source = source_note()
    answer = note("Eine Antwort des Assistenten.", sounding(0.9), role="assistant")
    note("Ein Werkzeugprotokoll.", sounding(0.95), message_type="nuul_sync")
    mine = note("Eine eigene Notiz.", sounding(0.8))

    found = discover_candidates(db, source)

    assert [c.id for c in found] == [answer, mine]


def test_embeds_the_text_when_the_note_has_no_stored_embedding(db, monkeypatch):
    from apps import kb_discovery

    source = source_note("Eine gesyncte Sitzung ohne Embedding.", embedding=None)
    near = note("Nah dran.", sounding(0.9))
    calls = []

    def fake_embed(paragraph):
        calls.append(paragraph)
        return SOURCE_VECTOR

    monkeypatch.setattr(kb_discovery, "embed", fake_embed)

    found = discover_candidates(db, source)

    assert calls == ["Eine gesyncte Sitzung ohne Embedding."]
    assert [c.id for c in found] == [near]


def test_embedding_failure_raises_runtime_error(db, monkeypatch):
    from apps import kb_discovery

    source = source_note(embedding=None)

    def broken(paragraph):
        raise TimeoutError("openai too slow")

    monkeypatch.setattr(kb_discovery, "embed", broken)

    with pytest.raises(RuntimeError, match="embedding failed"):
        discover_candidates(db, source)


def test_returns_at_most_limit_candidates(db):
    source = source_note()
    ranked = [note(f"Nachbar {n}", sounding(0.95 - n * 0.03)) for n in range(CANDIDATES + 2)]

    assert [c.id for c in discover_candidates(db, source, limit=3)] == ranked[:3]
    assert [c.id for c in discover_candidates(db, source)] == ranked[:CANDIDATES]
