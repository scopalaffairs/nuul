"""
Canvas endpoints, end to end against a real Postgres.

These run against a THROWAWAY database created and dropped by the fixture, not
the app's database — they insert notes and boards freely and never touch real
data. A real Postgres rather than a stub because two of the properties under
test only exist there:

  * conversations.meta is mapped as JSON, not JSONB, so SQLAlchemy does not
    track in-place mutation. A fake session cannot fail that way; Postgres can,
    by quietly storing the pre-edit document.
  * the notes-survive-the-canvas guarantee is a statement about the messages
    table and its ON DELETE CASCADE, which is exactly what a stub would fake.

Skipped automatically when no database is reachable.
"""
import os
import uuid

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text
from sqlalchemy.orm import sessionmaker

pytestmark = [pytest.mark.integration, pytest.mark.api]

ADMIN_URL = os.getenv("DATABASE_URL", "postgresql://agent:secret@postgres:5432/agentic")


def _admin_engine():
    # AUTOCOMMIT: CREATE/DROP DATABASE cannot run inside a transaction.
    return create_engine(ADMIN_URL, isolation_level="AUTOCOMMIT")


@pytest.fixture(scope="module")
def canvas_app():
    try:
        admin = _admin_engine()
        with admin.connect() as conn:
            conn.execute(text("SELECT 1"))
    except Exception as err:                       # pragma: no cover - env dependent
        pytest.skip(f"no database reachable: {err}")

    dbname = f"canvas_test_{uuid.uuid4().hex[:12]}"
    with admin.connect() as conn:
        conn.execute(text(f'CREATE DATABASE "{dbname}"'))

    test_url = ADMIN_URL.rsplit("/", 1)[0] + f"/{dbname}"
    engine = create_engine(test_url)
    try:
        with engine.connect() as conn:
            conn.execute(text("CREATE EXTENSION IF NOT EXISTS vector"))
            conn.commit()

        import models
        from fastapi import FastAPI
        from routes import canvas as canvas_routes

        models.Base.metadata.create_all(bind=engine)
        Session = sessionmaker(bind=engine, autoflush=False)

        def override_get_db():
            db = Session()
            try:
                yield db
            finally:
                db.close()

        app = FastAPI()
        app.include_router(canvas_routes.router)
        app.dependency_overrides[models.get_db] = override_get_db

        with TestClient(app) as client:
            yield client, Session, models
    finally:
        engine.dispose()
        with admin.connect() as conn:
            conn.execute(text(
                "SELECT pg_terminate_backend(pid) FROM pg_stat_activity WHERE datname = :d"
            ), {"d": dbname})
            conn.execute(text(f'DROP DATABASE IF EXISTS "{dbname}"'))


@pytest.fixture
def note(canvas_app):
    """A note in its own ordinary conversation — the thing a card points at."""
    _client, Session, models = canvas_app
    db = Session()
    try:
        conv = models.Conversation(session_id=f"src_{uuid.uuid4()}", title="Quelle", meta={})
        db.add(conv)
        db.flush()
        msg = models.Message(conversation_id=conv.id, role="user", content="# Titel\n\nText")
        db.add(msg)
        db.commit()
        return {"message_id": str(msg.id), "conversation_id": str(conv.id)}
    finally:
        db.close()


def _cards(*notes, start=0.0):
    return [
        {"message_id": n["message_id"], "x": start + i * 10, "y": start + i * 5, "z": i}
        for i, n in enumerate(notes)
    ]


# ------------------------------------------------------------------- create

def test_saving_a_canvas_creates_a_first_class_conversation(canvas_app, note):
    client, Session, models = canvas_app
    res = client.post("/api/canvas", json={
        "title": "Mein Board",
        "camera": {"x": 12, "y": -40, "k": 1.5},
        "cards": _cards(note),
    })
    assert res.status_code == 200, res.text
    body = res.json()
    assert body["title"] == "Mein Board"
    assert body["membership"] == "reference"
    assert body["camera"] == {"x": 12.0, "y": -40.0, "k": 1.5}
    assert body["cards"] == [{"message_id": note["message_id"], "x": 0.0, "y": 0.0, "z": 0}]

    db = Session()
    try:
        conv = db.query(models.Conversation).filter(
            models.Conversation.id == uuid.UUID(body["canvas_id"])).first()
        assert conv is not None, "the canvas is not a conversation row"
        assert conv.session_id.startswith("canvas_")
        assert conv.meta["kind"] == "canvas"
    finally:
        db.close()


def test_the_canvas_conversation_holds_no_messages_of_its_own(canvas_app, note):
    """Reference membership: the board is an arrangement, not a container."""
    client, Session, models = canvas_app
    canvas_id = client.post("/api/canvas", json={"cards": _cards(note)}).json()["canvas_id"]
    db = Session()
    try:
        owned = db.query(models.Message).filter(
            models.Message.conversation_id == uuid.UUID(canvas_id)).count()
        assert owned == 0
        src = db.query(models.Message).filter(
            models.Message.id == uuid.UUID(note["message_id"])).first()
        assert str(src.conversation_id) == note["conversation_id"], \
            "adding a note to a canvas moved it out of its own conversation"
    finally:
        db.close()


def test_a_note_can_sit_on_two_canvases_at_once(canvas_app, note):
    client, _Session, _models = canvas_app
    a = client.post("/api/canvas", json={"title": "A", "cards": _cards(note)}).json()
    b = client.post("/api/canvas", json={"title": "B", "cards": _cards(note)}).json()
    assert a["canvas_id"] != b["canvas_id"]
    assert a["cards"][0]["message_id"] == b["cards"][0]["message_id"]


def test_reopening_reconstructs_the_arrangement(canvas_app, note):
    client, _Session, _models = canvas_app
    created = client.post("/api/canvas", json={
        "title": "Board", "camera": {"x": 3, "y": 4, "k": 0.75},
        "cards": [{"message_id": note["message_id"], "x": 111, "y": 222, "z": 7}],
    }).json()

    reopened = client.get(f"/api/canvas/{created['canvas_id']}").json()
    assert reopened["camera"] == {"x": 3.0, "y": 4.0, "k": 0.75}
    assert reopened["cards"] == [{"message_id": note["message_id"], "x": 111.0, "y": 222.0, "z": 7}]


def test_card_order_is_preserved_as_paint_order(canvas_app, note):
    client, Session, models = canvas_app
    db = Session()
    try:
        conv = db.query(models.Conversation).filter(
            models.Conversation.id == uuid.UUID(note["conversation_id"])).first()
        extra = []
        for i in range(4):
            m = models.Message(conversation_id=conv.id, role="user", content=f"note {i}")
            db.add(m)
            db.flush()
            extra.append({"message_id": str(m.id)})
        db.commit()
    finally:
        db.close()

    ordered = _cards(*extra)
    canvas_id = client.post("/api/canvas", json={"cards": ordered}).json()["canvas_id"]
    got = client.get(f"/api/canvas/{canvas_id}").json()["cards"]
    assert [c["message_id"] for c in got] == [c["message_id"] for c in ordered]


# ------------------------------------------------------------------- update

def test_moving_a_card_actually_reaches_the_database(canvas_app, note):
    """The JSON-column mutation trap: meta must be reassigned, not mutated in
    place, or this update silently does nothing."""
    client, _Session, _models = canvas_app
    canvas_id = client.post("/api/canvas", json={
        "title": "Board", "cards": [{"message_id": note["message_id"], "x": 0, "y": 0}],
    }).json()["canvas_id"]

    res = client.put(f"/api/canvas/{canvas_id}", json={
        "title": "Board", "camera": {"x": 1, "y": 2, "k": 2},
        "cards": [{"message_id": note["message_id"], "x": 900, "y": 800, "z": 3}],
    })
    assert res.status_code == 200, res.text

    reread = client.get(f"/api/canvas/{canvas_id}").json()
    assert reread["cards"] == [{"message_id": note["message_id"], "x": 900.0, "y": 800.0, "z": 3}]
    assert reread["camera"] == {"x": 1.0, "y": 2.0, "k": 2.0}


def test_removing_a_card_leaves_the_note_alone(canvas_app, note):
    client, Session, models = canvas_app
    canvas_id = client.post("/api/canvas", json={"cards": _cards(note)}).json()["canvas_id"]
    client.put(f"/api/canvas/{canvas_id}", json={"cards": []})

    assert client.get(f"/api/canvas/{canvas_id}").json()["cards"] == []
    db = Session()
    try:
        assert db.query(models.Message).filter(
            models.Message.id == uuid.UUID(note["message_id"])).first() is not None
    finally:
        db.close()


def test_a_board_keeps_the_rule_it_was_written_under(canvas_app, note):
    """Rewriting a reference canvas as a copy canvas is a migration, not an
    edit — and silently accepting it is how the undecided semantic would leak."""
    client, _Session, _models = canvas_app
    canvas_id = client.post("/api/canvas", json={"cards": _cards(note)}).json()["canvas_id"]
    res = client.put(f"/api/canvas/{canvas_id}",
                     json={"cards": _cards(note), "membership": "copy"})
    assert res.status_code == 409


# ------------------------------------------------------------ list / delete

def test_listing_returns_saved_boards_with_their_card_counts(canvas_app, note):
    client, _Session, _models = canvas_app
    client.post("/api/canvas", json={"title": "Gelistet", "cards": _cards(note)})
    rows = client.get("/api/canvas").json()
    assert any(r["title"] == "Gelistet" and r["card_count"] == 1
               and r["membership"] == "reference" for r in rows)


def test_deleting_a_reference_canvas_never_deletes_the_notes(canvas_app, note):
    client, Session, models = canvas_app
    canvas_id = client.post("/api/canvas", json={"cards": _cards(note)}).json()["canvas_id"]

    assert client.delete(f"/api/canvas/{canvas_id}").json()["success"] is True
    assert client.get(f"/api/canvas/{canvas_id}").status_code == 404

    db = Session()
    try:
        assert db.query(models.Message).filter(
            models.Message.id == uuid.UUID(note["message_id"])).first() is not None, \
            "deleting a board cascaded into the user's notes"
    finally:
        db.close()


# -------------------------------------------------------------- validation

def test_an_ordinary_conversation_is_not_reachable_as_a_canvas(canvas_app, note):
    """This router must never reinterpret a conversation it did not write."""
    client, _Session, _models = canvas_app
    assert client.get(f"/api/canvas/{note['conversation_id']}").status_code == 404


def test_a_malformed_card_is_refused_rather_than_stored(canvas_app):
    client, _Session, _models = canvas_app
    res = client.post("/api/canvas", json={"cards": [{"message_id": "nope", "x": 1, "y": 2}]})
    assert res.status_code == 400


def test_an_unknown_membership_is_refused(canvas_app, note):
    client, _Session, _models = canvas_app
    res = client.post("/api/canvas", json={"cards": _cards(note), "membership": "borrow"})
    assert res.status_code == 400


def test_a_bad_canvas_id_is_a_400_not_a_500(canvas_app):
    client, _Session, _models = canvas_app
    assert client.get("/api/canvas/not-a-uuid").status_code == 400
