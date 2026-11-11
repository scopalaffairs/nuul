import uuid

import pytest
from fastapi.testclient import TestClient


@pytest.fixture(scope="module")
def client():
    from main import app

    return TestClient(app)


def _note(client, session_id, text):
    resp = client.post(
        "/api/messages",
        json={"session_id": session_id, "content": text, "role": "user"},
        params={"auto_embed": "false", "auto_tag": "false"},
    )
    assert resp.status_code == 200
    return resp.json()["message_id"]


def test_notes_that_keep_failing_are_skipped_so_the_rest_get_their_turn(client):
    """The hourly job takes the 20 newest candidates; a note that fails every
    time must be skippable, or the same 20 are retried forever."""
    from apps.deep_connection_analyzer import get_pending_deep_analysis_messages
    from models import KBEdge, Message, SessionLocal

    ids = [
        _note(client, f"test_deep_queue_{uuid.uuid4().hex}", f"deep analysis queue note number {i}")
        for i in range(3)
    ]
    uuids = [uuid.UUID(i) for i in ids]
    db = SessionLocal()
    try:
        db.query(Message).filter(Message.id.in_(uuids)).update(
            {"embedding": [0.1] * 1536}, synchronize_session=False
        )
        for src, dst in zip(uuids, uuids[1:] + uuids[:1]):
            db.add(KBEdge(
                source_id=src, target_id=dst, weight=0.9,
                semantic_weight=0.9, shared_tag_weight=0, conversation_weight=0,
            ))
        db.commit()

        assert set(ids) <= {str(r.id) for r in get_pending_deep_analysis_messages(db)}

        without_third = {str(r.id) for r in get_pending_deep_analysis_messages(db, skip_ids=[ids[2]])}
        assert ids[2] not in without_third
        assert {ids[0], ids[1]} <= without_third
    finally:
        db.query(KBEdge).filter(KBEdge.source_id.in_(uuids)).delete(synchronize_session=False)
        db.commit()
        db.close()
        for i in ids:
            client.delete(f"/api/messages/{i}", params={"force": "true"})
