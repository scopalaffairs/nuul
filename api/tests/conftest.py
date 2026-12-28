"""
Pytest configuration and shared fixtures

This file is automatically loaded by pytest and provides
shared fixtures and configuration for all tests.
"""

import pytest
import os
import uuid
from datetime import datetime


# Set test environment
os.environ["TESTING"] = "true"


@pytest.fixture(scope="session")
def test_timestamp():
    """Unique timestamp for test session."""
    return datetime.utcnow().timestamp()


@pytest.fixture(scope="function")
def unique_session_id(test_timestamp):
    """Generate unique session ID for each test."""
    import random
    return f"test_{test_timestamp}_{random.randint(1000, 9999)}"


class Notes:
    def __init__(self, client):
        self.client = client
        self.session_id = f"test_notes_{uuid.uuid4().hex}"
        self._created = []

    def create(self, content, **fields):
        response = self.client.post(
            "/api/messages",
            json={"session_id": self.session_id, "content": content, **fields},
            params={"auto_embed": "false"},
        )
        assert response.status_code == 200, response.text
        note = response.json()
        self._created.append(note["message_id"])
        return note

    def correct(self, note, content):
        response = self.client.put(
            f"/api/messages/{note['message_id']}",
            json={"content": content, "base_revision_id": note["revision_id"]},
            params={"auto_embed": "false"},
        )
        assert response.status_code == 200, response.text
        return response.json()["revision_id"]

    def delete(self, note):
        self.client.delete(f"/api/messages/{note['message_id']}", params={"force": "true"})

    def cleanup(self):
        for message_id in self._created:
            self.client.delete(f"/api/messages/{message_id}", params={"force": "true"})


@pytest.fixture(scope="module")
def client():
    from fastapi.testclient import TestClient
    from main import app
    return TestClient(app)


@pytest.fixture
def notes(client):
    created = Notes(client)
    yield created
    created.cleanup()


@pytest.fixture(autouse=True)
def no_query_embedding(monkeypatch):
    """Search must not call OpenAI from tests; words alone answer. test_note_search covers the rest."""
    from apps import note_search

    def offline(_query):
        raise RuntimeError("no embeddings in tests")

    monkeypatch.setattr(note_search, "_embed", offline)


# Pytest markers
def pytest_configure(config):
    """Configure pytest with custom markers."""
    config.addinivalue_line(
        "markers", "unit: Unit tests that don't require database"
    )
    config.addinivalue_line(
        "markers", "integration: Integration tests that require database"
    )
    config.addinivalue_line(
        "markers", "slow: Tests that take more than 1 second"
    )
    config.addinivalue_line(
        "markers", "api: API endpoint tests"
    )


# Test collection hooks
def pytest_collection_modifyitems(config, items):
    """Auto-mark tests based on file location."""
    for item in items:
        # Auto-mark integration tests
        if "integration" in item.nodeid:
            item.add_marker(pytest.mark.integration)
        
        # Auto-mark unit tests
        if "unit" in item.nodeid:
            item.add_marker(pytest.mark.unit)
        
        # Auto-mark all route tests as api tests
        if "test_routes" in item.nodeid:
            item.add_marker(pytest.mark.api)
