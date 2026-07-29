"""
Integration tests for manual (wikilink) kb_edge links.

Hits the real database, same pattern as test_routes_integration.py.
Run with: docker compose exec api python -m pytest tests/test_kb_manual_links.py -v
"""

import asyncio
import uuid

import pytest
from fastapi.testclient import TestClient


@pytest.fixture(scope="module")
def client():
    from main import app
    return TestClient(app)


@pytest.fixture(scope="module")
def test_session_id():
    from datetime import datetime
    return f"test_wikilinks_{datetime.utcnow().timestamp()}"


def _create_message(client, session_id, content):
    response = client.post(
        "/api/messages",
        json={"session_id": session_id, "content": content, "role": "user"},
        params={"auto_embed": "false"},
    )
    assert response.status_code == 200
    return uuid.UUID(response.json()["message_id"])


class TestAutoBuilderGuard:
    """The auto edge-builder must never downgrade a manual edge."""

    def test_auto_builder_does_not_downgrade_manual_edge(self, client, test_session_id):
        from models import SessionLocal, KBEdge, Message
        from apps.kb_edge_builder import KBEdgeBuilder

        session_id = f"{test_session_id}_guard"
        created_ids = []
        try:
            source_id = _create_message(client, session_id, "Guard test source")
            created_ids.append(source_id)
            target_id = _create_message(client, session_id, "Guard test target")
            created_ids.append(target_id)

            db = SessionLocal()
            try:
                # Identical embeddings -> pgvector cosine similarity 1.0, comfortably
                # above the 0.4 min_weight threshold, with no OpenAI call needed.
                fixed_vector = [0.1] * 1536
                db.query(Message).filter(Message.id.in_([source_id, target_id])).update(
                    {"embedding": fixed_vector}, synchronize_session=False
                )
                db.add(KBEdge(
                    source_id=source_id, target_id=target_id,
                    origin="manual", weight=1.0,
                    semantic_weight=0, shared_tag_weight=0, conversation_weight=0,
                ))
                db.commit()

                source_msg = db.query(Message).filter(Message.id == source_id).first()
                builder = KBEdgeBuilder()
                asyncio.run(builder._compute_edges_for_message(db, source_msg))

                edge = db.query(KBEdge).filter(
                    KBEdge.source_id == source_id, KBEdge.target_id == target_id
                ).first()
                assert edge.origin == "manual"
                assert edge.weight == 1.0
            finally:
                db.query(KBEdge).filter(KBEdge.source_id == source_id).delete(synchronize_session=False)
                db.commit()
                db.close()
        finally:
            for mid in created_ids:
                client.delete(f"/api/messages/{mid}")
