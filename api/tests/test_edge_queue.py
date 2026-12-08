import asyncio
import uuid

import pytest
from fastapi.testclient import TestClient


@pytest.fixture(scope="module")
def client():
    from main import app

    return TestClient(app)


def _embedded_notes(client, n):
    from models import Message, SessionLocal

    ids = []
    for i in range(n):
        resp = client.post(
            "/api/messages",
            json={"session_id": f"test_edge_queue_{uuid.uuid4().hex}", "content": f"edge queue note number {i}", "role": "user"},
            params={"auto_embed": "false", "auto_tag": "false"},
        )
        assert resp.status_code == 200
        ids.append(uuid.UUID(resp.json()["message_id"]))
    db = SessionLocal()
    db.query(Message).filter(Message.id.in_(ids)).update({"embedding": [0.1] * 1536}, synchronize_session=False)
    db.commit()
    db.close()
    return ids


def _cleanup(client, ids):
    from models import KBEdge, KBEdgeUpdateLog, SessionLocal

    db = SessionLocal()
    db.query(KBEdge).filter(KBEdge.source_id.in_(ids) | KBEdge.target_id.in_(ids)).delete(synchronize_session=False)
    db.query(KBEdgeUpdateLog).filter(KBEdgeUpdateLog.message_id.in_(ids)).delete(synchronize_session=False)
    db.commit()
    db.close()
    for i in ids:
        client.delete(f"/api/messages/{i}", params={"force": "true"})


def test_a_pass_builds_queued_notes_and_takes_them_off_the_queue(client):
    from apps.kb_edge_builder import KBEdgeBuilder, build_pending_edges, get_pending_edge_message_ids
    from models import SessionLocal

    ids = _embedded_notes(client, 2)
    db = SessionLocal()
    try:
        assert set(ids) <= set(get_pending_edge_message_ids(db, limit=100000))
        asyncio.run(build_pending_edges(db, KBEdgeBuilder(), {}, limit=100000))
        assert not set(ids) & set(get_pending_edge_message_ids(db, limit=100000))
    finally:
        db.close()
        _cleanup(client, ids)


def test_a_note_that_keeps_failing_is_skipped_so_the_rest_get_their_turn(client):
    from apps.kb_edge_builder import EDGE_QUEUE_MAX_FAILURES, build_pending_edges, get_pending_edge_message_ids
    from models import SessionLocal

    ids = _embedded_notes(client, 2)
    broken = ids[0]
    attempts = []

    class Builder:
        async def build_edges_incremental(self, db, message_ids):
            attempts.extend(message_ids)
            if message_ids[0] == broken:
                raise RuntimeError("boom")

    db = SessionLocal()
    failures = {}
    try:
        for _ in range(EDGE_QUEUE_MAX_FAILURES + 1):
            asyncio.run(build_pending_edges(db, Builder(), failures, limit=100000))
        assert attempts.count(broken) == EDGE_QUEUE_MAX_FAILURES
        assert attempts.count(ids[1]) == EDGE_QUEUE_MAX_FAILURES + 1
        assert broken not in get_pending_edge_message_ids(db, limit=100000, skip_ids=[str(broken)])
    finally:
        db.close()
        _cleanup(client, ids)
