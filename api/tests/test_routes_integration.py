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
    
    def test_top_themes(self, client):
        """Test top themes aggregation."""
        response = client.get("/api/analytics/top-themes?limit=10")
        
        assert response.status_code == 200
        data = response.json()
        assert "themes" in data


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


if __name__ == "__main__":
    pytest.main([__file__, "-v", "-s"])
