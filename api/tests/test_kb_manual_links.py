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


class TestSyncManualLinks:
    """KBEdgeBuilder.sync_manual_links / get_backlinks."""

    def test_add_and_remove(self, client, test_session_id):
        from models import SessionLocal, KBEdge
        from apps.kb_edge_builder import KBEdgeBuilder

        session_id = f"{test_session_id}_sync"
        created_ids = []
        try:
            a_id = _create_message(client, session_id, "A")
            created_ids.append(a_id)
            b_id = _create_message(client, session_id, "B")
            created_ids.append(b_id)
            c_id = _create_message(client, session_id, "C")
            created_ids.append(c_id)

            db = SessionLocal()
            builder = KBEdgeBuilder()
            try:
                result = asyncio.run(builder.sync_manual_links(db, a_id, [b_id, c_id]))
                assert result == {"added": 2, "removed": 0}
                edges = db.query(KBEdge).filter(
                    KBEdge.source_id == a_id, KBEdge.origin == "manual"
                ).all()
                assert {e.target_id for e in edges} == {b_id, c_id}
                assert all(e.weight == 1.0 for e in edges)

                # Drop c, keep b -> exactly one removal, none added
                result = asyncio.run(builder.sync_manual_links(db, a_id, [b_id]))
                assert result == {"added": 0, "removed": 1}
                edges = db.query(KBEdge).filter(
                    KBEdge.source_id == a_id, KBEdge.origin == "manual"
                ).all()
                assert {e.target_id for e in edges} == {b_id}

                backlinks = asyncio.run(builder.get_backlinks(db, b_id))
                assert len(backlinks) == 1
                assert backlinks[0]["id"] == str(a_id)
            finally:
                db.query(KBEdge).filter(KBEdge.source_id == a_id).delete(synchronize_session=False)
                db.commit()
                db.close()
        finally:
            for mid in created_ids:
                client.delete(f"/api/messages/{mid}")

    def test_rejects_self_reference(self, client, test_session_id):
        from models import SessionLocal, KBEdge
        from apps.kb_edge_builder import KBEdgeBuilder

        session_id = f"{test_session_id}_self"
        created_ids = []
        try:
            a_id = _create_message(client, session_id, "Self-link test")
            created_ids.append(a_id)

            db = SessionLocal()
            builder = KBEdgeBuilder()
            try:
                result = asyncio.run(builder.sync_manual_links(db, a_id, [a_id]))
                assert result == {"added": 0, "removed": 0}
                assert db.query(KBEdge).filter(KBEdge.source_id == a_id).count() == 0
            finally:
                db.close()
        finally:
            for mid in created_ids:
                client.delete(f"/api/messages/{mid}")

    def test_promotes_existing_auto_edge_instead_of_duplicating(self, client, test_session_id):
        from models import SessionLocal, KBEdge
        from apps.kb_edge_builder import KBEdgeBuilder

        session_id = f"{test_session_id}_promote"
        created_ids = []
        try:
            a_id = _create_message(client, session_id, "A")
            created_ids.append(a_id)
            b_id = _create_message(client, session_id, "B")
            created_ids.append(b_id)

            db = SessionLocal()
            builder = KBEdgeBuilder()
            try:
                db.add(KBEdge(
                    source_id=a_id, target_id=b_id, origin="auto", weight=0.55,
                    semantic_weight=0.55, shared_tag_weight=0, conversation_weight=0,
                ))
                db.commit()

                result = asyncio.run(builder.sync_manual_links(db, a_id, [b_id]))
                assert result == {"added": 1, "removed": 0}

                edges = db.query(KBEdge).filter(
                    KBEdge.source_id == a_id, KBEdge.target_id == b_id
                ).all()
                assert len(edges) == 1  # promoted in place, not duplicated
                assert edges[0].origin == "manual"
                assert edges[0].weight == 1.0
                assert edges[0].semantic_weight == 0.55  # untouched
            finally:
                db.query(KBEdge).filter(KBEdge.source_id == a_id).delete(synchronize_session=False)
                db.commit()
                db.close()
        finally:
            for mid in created_ids:
                client.delete(f"/api/messages/{mid}")

    def test_manual_edge_visible_from_both_ego_graphs(self, client, test_session_id):
        """A manual link is a single directed row (source=A, target=B), but it
        must show up in *both* notes' ego-graphs, not just the source's.
        get_ego_graph() must match on target_id as well as source_id."""
        from models import SessionLocal, KBEdge
        from apps.kb_edge_builder import KBEdgeBuilder

        session_id = f"{test_session_id}_egograph"
        created_ids = []
        try:
            a_id = _create_message(client, session_id, "A")
            created_ids.append(a_id)
            b_id = _create_message(client, session_id, "B")
            created_ids.append(b_id)

            db = SessionLocal()
            builder = KBEdgeBuilder()
            try:
                result = asyncio.run(builder.sync_manual_links(db, a_id, [b_id]))
                assert result == {"added": 1, "removed": 0}

                # From A's ego-graph (A is the edge's source) — always worked.
                ego_a = asyncio.run(builder.get_ego_graph(db, a_id, depth=1))
                assert str(b_id) in {n["id"] for n in ego_a["nodes"]}
                assert (str(a_id), str(b_id)) in {(e["source"], e["target"]) for e in ego_a["edges"]}

                # From B's ego-graph (B is the edge's target) — this was the bug:
                # the old query only matched KBEdge.source_id == current_id, so
                # the manual edge (and the A node) never appeared here.
                ego_b = asyncio.run(builder.get_ego_graph(db, b_id, depth=1))
                assert str(a_id) in {n["id"] for n in ego_b["nodes"]}
                b_edges = {(e["source"], e["target"]): e for e in ego_b["edges"]}
                assert (str(a_id), str(b_id)) in b_edges
                assert b_edges[(str(a_id), str(b_id))]["origin"] == "manual"
            finally:
                db.query(KBEdge).filter(KBEdge.source_id == a_id).delete(synchronize_session=False)
                db.commit()
                db.close()
        finally:
            for mid in created_ids:
                client.delete(f"/api/messages/{mid}")

    def test_ego_graph_depth_2_does_not_duplicate_shared_edge(self, client, test_session_id):
        """At depth=2, a chain A->B->C means B is processed by the BFS both as
        A's neighbor (matched via KBEdge.target_id == B) and as the node whose
        own edges get expanded (matched via KBEdge.source_id == B). The A-B
        edge must only be returned once, not once per matching branch."""
        from models import SessionLocal, KBEdge
        from apps.kb_edge_builder import KBEdgeBuilder

        session_id = f"{test_session_id}_depth2"
        created_ids = []
        try:
            a_id = _create_message(client, session_id, "A")
            created_ids.append(a_id)
            b_id = _create_message(client, session_id, "B")
            created_ids.append(b_id)
            c_id = _create_message(client, session_id, "C")
            created_ids.append(c_id)

            db = SessionLocal()
            builder = KBEdgeBuilder()
            try:
                assert asyncio.run(builder.sync_manual_links(db, a_id, [b_id])) == {"added": 1, "removed": 0}
                assert asyncio.run(builder.sync_manual_links(db, b_id, [c_id])) == {"added": 1, "removed": 0}

                ego = asyncio.run(builder.get_ego_graph(db, a_id, depth=2))

                assert {str(a_id), str(b_id), str(c_id)} <= {n["id"] for n in ego["nodes"]}

                pairs = [(e["source"], e["target"]) for e in ego["edges"]]
                assert len(pairs) == len(set(pairs)), f"duplicate edge(s) in ego-graph: {pairs}"
                assert (str(a_id), str(b_id)) in pairs
                assert (str(b_id), str(c_id)) in pairs
                assert pairs.count((str(a_id), str(b_id))) == 1
            finally:
                db.query(KBEdge).filter(KBEdge.source_id.in_([a_id, b_id])).delete(synchronize_session=False)
                db.commit()
                db.close()
        finally:
            for mid in created_ids:
                client.delete(f"/api/messages/{mid}")


class TestSuggestionServiceGuards:
    """kb_suggestion_service must never downgrade a manual edge, and
    confirming a suggestion must promote it to a full-weight manual edge."""

    def test_create_suggested_edges_does_not_downgrade_manual(self, client, test_session_id):
        from models import SessionLocal, KBEdge
        from apps.kb_suggestion_service import KBSuggestionService

        session_id = f"{test_session_id}_sugmanual"
        created_ids = []
        try:
            a_id = _create_message(client, session_id, "A")
            created_ids.append(a_id)
            b_id = _create_message(client, session_id, "B")
            created_ids.append(b_id)

            db = SessionLocal()
            service = KBSuggestionService()
            try:
                db.add(KBEdge(
                    source_id=a_id, target_id=b_id, origin="manual", weight=1.0,
                    semantic_weight=0, shared_tag_weight=0, conversation_weight=0,
                    reasons=[],
                ))
                db.commit()

                asyncio.run(service.create_suggested_edges(db, a_id, [
                    {"target_id": str(b_id), "reason": "test", "confidence": 0.9}
                ]))

                edge = db.query(KBEdge).filter(
                    KBEdge.source_id == a_id, KBEdge.target_id == b_id
                ).first()
                assert edge.origin == "manual"
                assert edge.weight == 1.0
                assert edge.suggestion_metadata == {}
            finally:
                db.query(KBEdge).filter(KBEdge.source_id == a_id).delete(synchronize_session=False)
                db.commit()
                db.close()
        finally:
            for mid in created_ids:
                client.delete(f"/api/messages/{mid}")

    def test_confirm_suggestion_promotes_to_manual_full_weight(self, client, test_session_id):
        from models import SessionLocal, KBEdge
        from apps.kb_suggestion_service import KBSuggestionService

        session_id = f"{test_session_id}_confirm"
        created_ids = []
        try:
            a_id = _create_message(client, session_id, "A")
            created_ids.append(a_id)
            b_id = _create_message(client, session_id, "B")
            created_ids.append(b_id)

            db = SessionLocal()
            service = KBSuggestionService()
            try:
                edge = KBEdge(
                    source_id=a_id, target_id=b_id, origin="suggested", weight=0.595,
                    semantic_weight=0, shared_tag_weight=0, conversation_weight=0,
                    reasons=[],
                    suggestion_metadata={"llm": "suggested", "confidence": 0.7, "reason": "test"},
                )
                db.add(edge)
                db.commit()
                db.refresh(edge)
                edge_id = edge.id

                confirmed = asyncio.run(service.confirm_suggestion(db, edge_id))
                assert confirmed is True

                edge = db.query(KBEdge).filter(KBEdge.id == edge_id).first()
                assert edge.origin == "manual"
                assert edge.weight == 1.0
                assert edge.suggestion_metadata["confirmed"] is True
            finally:
                db.query(KBEdge).filter(KBEdge.source_id == a_id).delete(synchronize_session=False)
                db.commit()
                db.close()
        finally:
            for mid in created_ids:
                client.delete(f"/api/messages/{mid}")


class TestManualLinksRoutes:
    """PUT /api/kb/{id}/manual-links and GET /api/kb/{id}/backlinks."""

    def test_put_and_get_backlinks_roundtrip(self, client, test_session_id):
        session_id = f"{test_session_id}_routes"
        created_ids = []
        try:
            a_id = str(_create_message(client, session_id, "A"))
            created_ids.append(a_id)
            b_id = str(_create_message(client, session_id, "B"))
            created_ids.append(b_id)

            put_response = client.put(f"/api/kb/{a_id}/manual-links", json={"target_ids": [b_id]})
            assert put_response.status_code == 200
            assert put_response.json()["added"] == 1
            assert put_response.json()["removed"] == 0

            get_response = client.get(f"/api/kb/{b_id}/backlinks")
            assert get_response.status_code == 200
            data = get_response.json()
            assert data["count"] == 1
            assert data["backlinks"][0]["id"] == a_id

            # Removing the link: empty target_ids
            put_response = client.put(f"/api/kb/{a_id}/manual-links", json={"target_ids": []})
            assert put_response.json()["removed"] == 1

            get_response = client.get(f"/api/kb/{b_id}/backlinks")
            assert get_response.json()["count"] == 0
        finally:
            for mid in created_ids:
                client.delete(f"/api/messages/{mid}")

    def test_invalid_message_id_returns_400(self, client):
        response = client.put("/api/kb/not-a-uuid/manual-links", json={"target_ids": []})
        assert response.status_code == 400

    def test_missing_message_returns_404(self, client):
        response = client.put(f"/api/kb/{uuid.uuid4()}/manual-links", json={"target_ids": []})
        assert response.status_code == 404
