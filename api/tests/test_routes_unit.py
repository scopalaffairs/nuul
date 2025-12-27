"""
Unit tests for API routes - Simplified Architecture

Tests core functionality without hitting the database.
Uses mocks for database and external services.
"""

import pytest
from datetime import datetime
from unittest.mock import Mock, patch, AsyncMock
from fastapi import FastAPI
from fastapi.testclient import TestClient


@pytest.fixture
def app():
    """Create test FastAPI app."""
    from main import app
    return app


@pytest.fixture
def client(app):
    """Create test client."""
    return TestClient(app)


class TestHealthEndpoints:
    """Test system health and info endpoints."""
    
    def test_health_endpoint(self, client):
        """Test /health returns system status."""
        response = client.get("/health")
        assert response.status_code == 200
        
        data = response.json()
        assert data["status"] in ["healthy", "degraded"]
        assert data["architecture"] == "Simplified Hybrid Architecture"
        assert "circuit_breakers" in data["resilience"]
    
    def test_root_endpoint(self, client):
        """Test / returns API information."""
        response = client.get("/")
        assert response.status_code == 200
        
        data = response.json()
        assert data["philosophy"] == "Pragmatic over Purist"
        assert "Infrastructure" in data["architecture"]["layers"]
        assert "Apps" in data["architecture"]["layers"]
        assert "Routes" in data["architecture"]["layers"]


class TestMessageRoutes:
    """Test message-related endpoints."""
    
    @patch('routes.messages.get_db')
    @patch('routes.messages.classify_text')
    def test_create_message(self, mock_classify, mock_db, client):
        """Test POST /api/messages creates message."""
        # Setup mocks
        mock_session = Mock()
        mock_db.return_value.__enter__.return_value = mock_session
        mock_classify.return_value = {
            "intent": "question",
            "confidence": 85,
            "summary": "Test message",
            "tags": ["test"]
        }

        # Make request
        response = client.post("/api/messages", json={
            "session_id": "test_session",
            "content": "Hello world",
            "role": "user"
        })

        assert response.status_code == 200
        data = response.json()
        # Updated to match actual API response format
        assert "content" in data or "message" in data
        if "content" in data:
            assert data["content"] == "Hello world"
        else:
            assert data["message"]["content"] == "Hello world"
    
    @patch('routes.messages.get_db')
    def test_chat_endpoint(self, mock_db, client):
        """Test POST /api/messages/chat for AI conversation."""
        # Setup mocks
        mock_session = Mock()
        mock_db.return_value.__enter__.return_value = mock_session

        with patch('routes.messages.get_ai_response') as mock_ai:
            mock_ai.return_value = {
                "response": "AI response here",
                "context_used": {"recent_messages": 5},
                "insights_extracted": []
            }

            response = client.post("/api/messages/chat", json={
                "session_id": "test_chat",
                "content": "Tell me a joke",
                "role": "user"
            })

            assert response.status_code == 200
            data = response.json()
            assert "ai_response" in data or "success" in data


class TestAnalyticsRoutes:
    """Test analytics endpoints."""
    
    @patch('routes.analytics.analytics.get_db')
    def test_search_endpoint(self, mock_db, client):
        """Test GET /api/analytics/search."""
        # Setup mock database
        mock_session = Mock()
        mock_db.return_value.__enter__.return_value = mock_session
        mock_session.execute.return_value.fetchall.return_value = []
        
        response = client.get("/api/analytics/search?query=test&limit=10")
        
        assert response.status_code == 200
        data = response.json()
        assert "query" in data
        assert data["query"] == "test"
        assert "results" in data
    
    @patch('routes.analytics.analytics.get_db')
    def test_top_themes(self, mock_db, client):
        """Test GET /api/analytics/top-themes."""
        mock_session = Mock()
        mock_db.return_value.__enter__.return_value = mock_session
        mock_session.execute.return_value.fetchall.return_value = [
            Mock(tag="python", count=10),
            Mock(tag="testing", count=5)
        ]
        
        response = client.get("/api/analytics/top-themes?limit=10")
        
        assert response.status_code == 200
        data = response.json()
        assert "themes" in data


class TestConversationRoutes:
    """Test conversation endpoints."""
    
    @patch('routes.conversations.get_db')
    def test_get_conversation(self, mock_db, client):
        """Test GET /api/conversations/{id}."""
        # Setup mock
        mock_session = Mock()
        mock_db.return_value.__enter__.return_value = mock_session
        
        mock_conversation = Mock()
        mock_conversation.id = "test-uuid"
        mock_conversation.session_id = "test_session"
        mock_conversation.title = "Test Conversation"
        mock_conversation.messages = []
        
        mock_session.query.return_value.filter.return_value.first.return_value = mock_conversation
        
        response = client.get("/api/conversations/test_session")
        
        assert response.status_code == 200
        data = response.json()
        assert data["session_id"] == "test_session"


class TestBulkImport:
    """Test bulk import endpoints."""
    
    def test_bulk_import_endpoint_exists(self, client):
        """Test bulk import endpoint is registered."""
        # Just verify the endpoint exists (returns 422 without file)
        response = client.post("/api/bulk-import/upload")
        assert response.status_code == 422  # Validation error (missing file)


class TestErrorHandling:
    """Test error handling."""
    
    def test_404_on_invalid_route(self, client):
        """Test 404 on non-existent route."""
        response = client.get("/api/nonexistent")
        assert response.status_code == 404
    
    @patch('routes.messages.get_db')
    def test_validation_error(self, mock_db, client):
        """Test 422 on invalid request data."""
        response = client.post("/api/messages", json={
            # Missing required fields
            "content": "Hello"
        })
        assert response.status_code == 422


class TestCORS:
    """Test CORS configuration."""
    
    def test_cors_headers(self, client):
        """Test CORS headers are present."""
        response = client.options("/health", headers={
            "Origin": "http://localhost:5173",
            "Access-Control-Request-Method": "GET"
        })
        
        # Should have CORS headers
        assert "access-control-allow-origin" in response.headers


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
