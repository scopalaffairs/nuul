"""Works HTTP contracts against a throwaway PostgreSQL database."""

import os
import uuid

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text
from sqlalchemy.orm import sessionmaker


pytestmark = [pytest.mark.integration, pytest.mark.api]

ADMIN_URL = os.getenv(
    "DATABASE_URL", "postgresql://agent:secret@postgres:5432/agentic"
)


def _admin_engine():
    return create_engine(ADMIN_URL, isolation_level="AUTOCOMMIT")


@pytest.fixture(scope="module")
def works_app():
    """A route app whose dependencies point only at a disposable database."""
    try:
        admin = _admin_engine()
        with admin.connect() as conn:
            conn.execute(text("SELECT 1"))
    except Exception as err:  # pragma: no cover - environment dependent
        pytest.skip(f"no database reachable: {err}")

    dbname = f"works_routes_test_{uuid.uuid4().hex[:12]}"
    with admin.connect() as conn:
        conn.execute(text(f'CREATE DATABASE "{dbname}"'))

    test_url = ADMIN_URL.rsplit("/", 1)[0] + f"/{dbname}"
    engine = create_engine(test_url)
    try:
        with engine.begin() as conn:
            conn.execute(text("CREATE EXTENSION IF NOT EXISTS vector"))

        import models
        from routes import messages as message_routes
        from routes import works as work_routes

        models.Base.metadata.create_all(bind=engine)
        Session = sessionmaker(bind=engine, autoflush=False)

        def override_get_db():
            db = Session()
            try:
                yield db
            finally:
                db.close()

        app = FastAPI()
        app.include_router(work_routes.router)
        app.include_router(message_routes.router)
        app.dependency_overrides[models.get_db] = override_get_db

        with TestClient(app) as client:
            yield client, Session, models
    finally:
        engine.dispose()
        with admin.connect() as conn:
            conn.execute(
                text(
                    "SELECT pg_terminate_backend(pid) "
                    "FROM pg_stat_activity WHERE datname = :database_name"
                ),
                {"database_name": dbname},
            )
            conn.execute(text(f'DROP DATABASE IF EXISTS "{dbname}"'))
        admin.dispose()


@pytest.fixture
def note(works_app):
    """Create a real stable Note and its initial immutable revision."""
    _client, Session, models = works_app
    note_id = uuid.uuid4()
    content = "A source note"
    db = Session()
    try:
        conversation = models.Conversation(
            session_id=f"works-route-note-{uuid.uuid4()}",
            title="Source",
            meta={},
        )
        db.add(conversation)
        db.flush()
        db.add(
            models.Message(
                id=note_id,
                conversation_id=conversation.id,
                role="user",
                content=content,
            )
        )
        db.commit()
        return note_id
    finally:
        db.close()


def _node(note_id, *, position=0, metadata=None):
    return {
        "node_id": str(uuid.uuid4()),
        "note_id": str(note_id),
        "parent_node_id": None,
        "position": position,
        "kind": "section",
        "node_status": "draft",
        "include_in_compile": True,
        "metadata": metadata or {},
    }


def _create_work(client, *, title="Essay", nodes=None):
    response = client.post(
        "/api/works",
        json={"title": title, "work_type": "essay", "nodes": nodes or []},
    )
    assert response.status_code == 201, response.text
    return response.json()


def test_create_list_get_replace_noop_conflict_and_delete(works_app, note):
    client, _Session, _models = works_app
    created = _create_work(client)
    assert created["title"] == "Essay"
    assert created["nodes"] == []

    listed = client.get("/api/works?limit=20&offset=0")
    assert listed.status_code == 200
    assert any(row["work_id"] == created["work_id"] for row in listed.json())
    assert client.get(f"/api/works/{created['work_id']}").json() == created

    node = _node(note)
    changed = client.put(
        f"/api/works/{created['work_id']}",
        json={
            "title": "Essay",
            "work_type": "essay",
            "status": "active",
            "base_revision_id": created["revision_id"],
            "nodes": [node],
        },
    )
    assert changed.status_code == 200, changed.text
    assert changed.json()["changed"] is True
    assert changed.json()["work"]["nodes"][0]["note_missing"] is False

    current = changed.json()["work"]
    noop = client.put(
        f"/api/works/{created['work_id']}",
        json={**current, "base_revision_id": current["revision_id"]},
    )
    assert noop.status_code == 200, noop.text
    assert noop.json() == {"work": current, "changed": False}

    stale = client.put(
        f"/api/works/{created['work_id']}",
        json={
            "title": "Stale",
            "work_type": "essay",
            "status": "active",
            "base_revision_id": created["revision_id"],
            "nodes": [node],
        },
    )
    assert stale.status_code == 409
    assert stale.json()["detail"]["current_revision_id"] == current["revision_id"]

    deleted = client.delete(f"/api/works/{created['work_id']}")
    assert deleted.status_code == 200
    assert deleted.json() == {"success": True, "work_id": created["work_id"]}
    assert client.get(f"/api/works/{created['work_id']}").status_code == 404
    assert client.delete(f"/api/works/{created['work_id']}").status_code == 404


def test_referenced_note_delete_requires_force_and_keeps_work_editable(
    works_app, note
):
    client, _Session, _models = works_app
    node = _node(note)
    work = _create_work(client, title="Referenced Essay", nodes=[node])

    references = client.get(f"/api/works/references/note/{note}")
    assert references.status_code == 200
    assert references.json() == [
        {
            "work_id": work["work_id"],
            "work_title": "Referenced Essay",
            "node_id": node["node_id"],
        }
    ]

    blocked = client.delete(f"/api/messages/{note}")
    assert blocked.status_code == 409
    assert blocked.json()["detail"] == {
        "code": "note_referenced_by_work",
        "message": "The note is referenced by one or more Works",
        "references": references.json(),
    }

    deleted = client.delete(f"/api/messages/{note}?force=true")
    assert deleted.status_code == 200
    reopened = client.get(f"/api/works/{work['work_id']}")
    assert reopened.status_code == 200
    assert reopened.json()["nodes"][0]["note_missing"] is True

    # The same dangling Note ID was present in this base revision. Changing
    # layout/metadata must remain possible after an explicit force deletion.
    reordered = client.put(
        f"/api/works/{work['work_id']}",
        json={
            **reopened.json(),
            "base_revision_id": reopened.json()["revision_id"],
            "nodes": [{**reopened.json()["nodes"][0], "metadata": {"moved": True}}],
        },
    )
    assert reordered.status_code == 200, reordered.text
    assert reordered.json()["changed"] is True
    assert reordered.json()["work"]["nodes"][0]["note_missing"] is True

    newly_missing = _node(uuid.uuid4(), position=1)
    rejected = client.put(
        f"/api/works/{work['work_id']}",
        json={
            **reordered.json()["work"],
            "base_revision_id": reordered.json()["work"]["revision_id"],
            "nodes": [reordered.json()["work"]["nodes"][0], newly_missing],
        },
    )
    assert rejected.status_code == 400
    assert "missing Note reference" in rejected.json()["detail"]


@pytest.mark.parametrize(
    "method,path,json_body",
    [
        ("get", "/api/works/not-a-uuid", None),
        ("delete", "/api/works/not-a-uuid", None),
        (
            "put",
            "/api/works/not-a-uuid",
            {"title": "Bad ID", "base_revision_id": str(uuid.uuid4())},
        ),
        ("get", "/api/works/references/note/not-a-uuid", None),
    ],
)
def test_malformed_ids_return_400(works_app, method, path, json_body):
    client, _Session, _models = works_app
    response = getattr(client, method)(path, json=json_body) if json_body else getattr(
        client, method
    )(path)
    assert response.status_code == 400


def test_missing_works_return_404_and_new_missing_notes_return_400(works_app):
    client, _Session, _models = works_app
    missing_work_id = uuid.uuid4()
    assert client.get(f"/api/works/{missing_work_id}").status_code == 404
    assert client.delete(f"/api/works/{missing_work_id}").status_code == 404
    replace = client.put(
        f"/api/works/{missing_work_id}",
        json={"title": "Missing", "base_revision_id": str(uuid.uuid4())},
    )
    assert replace.status_code == 404

    missing_note = uuid.uuid4()
    invalid = client.post(
        "/api/works",
        json={"title": "Invalid", "nodes": [_node(missing_note)]},
    )
    assert invalid.status_code == 400
    assert str(missing_note) in invalid.json()["detail"]
