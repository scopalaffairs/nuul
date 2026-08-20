"""
Integration tests for API routes

These tests hit the actual database and test full request/response cycles.
Run with: pytest tests/test_routes_integration.py -v
"""

import pytest
from fastapi.testclient import TestClient
from datetime import datetime


@pytest.fixture(scope="module")
def client():
    """Create test client with real app."""
    from main import app
    return TestClient(app)


@pytest.fixture(scope="module")
def test_session_id():
    """Generate unique test session ID."""
    return f"test_session_{datetime.utcnow().timestamp()}"


class TestIntegrationHealth:
    """Integration tests for health endpoints."""
    
    def test_health_check_database_connection(self, client):
        """Test health check verifies database connectivity."""
        response = client.get("/health")
        assert response.status_code == 200
        
        data = response.json()
        assert data["status"] in ["healthy", "degraded"]
        assert "PostgreSQL + pgvector" in data["components"]["database"]


class TestIntegrationMessages:
    """Integration tests for message operations."""
    
    def test_create_and_retrieve_message(self, client, test_session_id):
        """Test full message lifecycle: create → classify → retrieve."""
        # Create message
        create_response = client.post("/api/messages", json={
            "session_id": test_session_id,
            "content": "This is an integration test message",
            "role": "user"
        })
        
        assert create_response.status_code == 200
        message_data = create_response.json()
        assert message_data["success"] is True
        assert message_data["content"] == "This is an integration test message"

        message_id = message_data["message_id"]

        # Retrieve conversation
        conv_response = client.get(f"/api/conversations/{test_session_id}")
        assert conv_response.status_code == 200

        conv_data = conv_response.json()
        assert conv_data["session_id"] == test_session_id
        assert message_id in [m["id"] for m in conv_data["messages"]]
    
    def test_chat_with_ai(self, client, test_session_id):
        """Test AI chat endpoint with conversation context."""
        response = client.post("/api/messages/chat", json={
            "session_id": f"{test_session_id}_chat",
            "content": "What is 2+2?",
            "role": "user"
        })
        
        assert response.status_code == 200
        data = response.json()
        assert "user_message" in data
        assert "ai_response" in data


class TestIntegrationAnalytics:
    """Integration tests for analytics."""
    
    def test_search_returns_results(self, client):
        """Test search returns actual database results."""
        response = client.get("/api/analytics/search?query=test&limit=5")
        
        assert response.status_code == 200
        data = response.json()
        assert "results" in data
        assert isinstance(data["results"], list)


class TestIntegrationBulkImport:
    """Integration tests for bulk import."""
    
    def test_upload_markdown_file(self, client):
        """Test uploading a markdown file."""
        import io
        
        markdown_content = b"# Test Document\n\nThis is a test markdown file."
        files = {"files": ("test.md", io.BytesIO(markdown_content), "text/markdown")}

        # auto_tag/cluster must be off here: TestClient runs the endpoint's
        # background task synchronously in this process, and the full
        # classification+clustering pipeline gets the test runner OOM-killed
        # (exit 137) inside the container's 4GiB cgroup.
        response = client.post(
            "/api/bulk-import/upload",
            files=files,
            data={"auto_tag": "false", "cluster": "false"},
        )

        assert response.status_code == 200
        data = response.json()
        assert data["status"] == "processing"
        assert data["job_id"]


class TestIntegrationErrorCases:
    """Integration tests for error handling."""
    
    def test_invalid_session_id_format(self, client):
        """Test error handling for invalid input."""
        response = client.post("/api/messages", json={
            "session_id": "",  # Empty session_id
            "content": "Test",
            "role": "user"
        })
        
        # Should return validation error or handle gracefully
        assert response.status_code in [200, 422]
    
    def test_nonexistent_conversation(self, client):
        """Test retrieving non-existent conversation."""
        response = client.get("/api/conversations/nonexistent_session_999999")

        # Should return 404 or empty conversation
        assert response.status_code in [200, 404]


class TestIntegrationRecentMessages:
    """Integration tests for GET /api/messages/recent."""

    def test_recent_includes_newly_created_message(self, client, test_session_id):
        create_response = client.post("/api/messages", json={
            "session_id": test_session_id,
            "content": "Recent-notes integration test message",
            "role": "user",
        })
        assert create_response.status_code == 200
        message_id = create_response.json()["message_id"]

        response = client.get("/api/messages/recent?limit=50")
        assert response.status_code == 200
        data = response.json()
        assert "results" in data
        ids = [r["message_id"] for r in data["results"]]
        assert message_id in ids

    def test_recent_respects_limit(self, client):
        response = client.get("/api/messages/recent?limit=3")
        assert response.status_code == 200
        assert len(response.json()["results"]) <= 3

    def test_recent_orders_most_recent_first(self, client, test_session_id):
        first_id = client.post("/api/messages", json={
            "session_id": test_session_id,
            "content": "Older of the two ordering-test messages",
            "role": "user",
        }).json()["message_id"]

        second_id = client.post("/api/messages", json={
            "session_id": test_session_id,
            "content": "Newer of the two ordering-test messages",
            "role": "user",
        }).json()["message_id"]

        response = client.get("/api/messages/recent?limit=50")
        ids = [r["message_id"] for r in response.json()["results"]]
        assert ids.index(second_id) < ids.index(first_id)


class TestIntegrationDeleteMessage:
    """Integration tests for DELETE /api/messages/{id}."""

    def test_delete_removes_message_and_cascades(self, client, test_session_id):
        import uuid
        from models import (
            SessionLocal, Classification, ClassificationTag,
            KBEdge, KBEdgeUpdateLog, KBSuggestionCache,
        )

        create_response = client.post(
            "/api/messages",
            json={
                "session_id": f"{test_session_id}_delete",
                "content": "Message to be deleted in cascade test",
                "role": "user",
            },
            params={"auto_embed": "false"},
        )
        assert create_response.status_code == 200
        message_id = create_response.json()["message_id"]
        msg_uuid = uuid.UUID(message_id)

        # kb_edge.source_id/target_id carry real FKs to messages(id), so the
        # counterpart needs to be an actual row, not a random UUID.
        other_response = client.post(
            "/api/messages",
            json={
                "session_id": f"{test_session_id}_delete",
                "content": "Edge counterpart message",
                "role": "user",
            },
            params={"auto_embed": "false"},
        )
        other_id = uuid.UUID(other_response.json()["message_id"])

        # Seed derived KB rows directly — this test only cares that delete
        # cascades correctly, not that the real classification/embedding
        # pipeline produced them.
        db = SessionLocal()
        try:
            classification = Classification(
                message_id=msg_uuid, intent="test_intent", confidence=90, summary="test"
            )
            db.add(classification)
            db.commit()
            db.refresh(classification)
            classification_id = classification.id

            db.add(ClassificationTag(classification_id=classification_id, tag="test-tag"))

            db.add(KBEdge(
                source_id=msg_uuid, target_id=other_id,
                semantic_weight=0.5, shared_tag_weight=0, conversation_weight=0,
                weight=0.5,
            ))
            db.add(KBEdge(
                source_id=other_id, target_id=msg_uuid,
                semantic_weight=0.5, shared_tag_weight=0, conversation_weight=0,
                weight=0.5,
            ))
            db.add(KBEdgeUpdateLog(message_id=msg_uuid))
            db.add(KBSuggestionCache(
                message_id=msg_uuid, input_hash=f"testhash{msg_uuid.hex}", suggestions=[],
            ))
            db.commit()
        finally:
            db.close()

        response = client.delete(f"/api/messages/{message_id}")
        assert response.status_code == 200
        data = response.json()
        assert data["deleted"] == message_id
        assert data["status"] == "success"

        db = SessionLocal()
        try:
            assert db.query(Classification).filter(
                Classification.message_id == msg_uuid).count() == 0
            assert db.query(ClassificationTag).filter(
                ClassificationTag.classification_id == classification_id).count() == 0
            assert db.query(KBEdge).filter(KBEdge.source_id == msg_uuid).count() == 0
            assert db.query(KBEdge).filter(KBEdge.target_id == msg_uuid).count() == 0
            assert db.query(KBEdgeUpdateLog).filter(
                KBEdgeUpdateLog.message_id == msg_uuid).count() == 0
            assert db.query(KBSuggestionCache).filter(
                KBSuggestionCache.message_id == msg_uuid).count() == 0
        finally:
            db.close()

        get_response = client.get(f"/api/messages/{message_id}")
        assert get_response.status_code == 404

        # Cleanup: the edge counterpart is only test fixture data, not the
        # subject under test — remove it so runs don't pile up in the DB.
        client.delete(f"/api/messages/{other_id}")

    def test_delete_nonexistent_returns_404(self, client):
        import uuid
        response = client.delete(f"/api/messages/{uuid.uuid4()}")
        assert response.status_code == 404

    def test_delete_invalid_id_returns_400(self, client):
        response = client.delete("/api/messages/not-a-uuid")
        assert response.status_code == 400

    def test_delete_twice_returns_404_second_time(self, client, test_session_id):
        create_response = client.post(
            "/api/messages",
            json={
                "session_id": f"{test_session_id}_delete_twice",
                "content": "Message deleted twice",
                "role": "user",
            },
            params={"auto_embed": "false"},
        )
        message_id = create_response.json()["message_id"]

        first = client.delete(f"/api/messages/{message_id}")
        assert first.status_code == 200

        second = client.delete(f"/api/messages/{message_id}")
        assert second.status_code == 404


class TestIntegrationConversationDetail:
    """Integration tests for GET /api/conversations/{id} message fields."""

    def test_edited_message_updated_at_differs_from_created_at(self, client, test_session_id):
        session_id = f"{test_session_id}_updated_at"
        create_response = client.post(
            "/api/messages",
            json={
                "session_id": session_id,
                "content": "Original content before edit",
                "role": "user",
            },
            params={"auto_embed": "false"},
        )
        assert create_response.status_code == 200
        message_id = create_response.json()["message_id"]

        edit_response = client.put(
            f"/api/messages/{message_id}",
            json={"content": "Edited content after edit"},
            params={"auto_classify": "false", "auto_embed": "false"},
        )
        assert edit_response.status_code == 200

        conv_response = client.get(f"/api/conversations/{session_id}")
        assert conv_response.status_code == 200
        conv_data = conv_response.json()
        message = next(m for m in conv_data["messages"] if m["id"] == message_id)

        assert message["updated_at"] is not None
        assert message["updated_at"] != message["created_at"]


if __name__ == "__main__":
    pytest.main([__file__, "-v", "-s"])
