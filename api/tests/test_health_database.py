from unittest.mock import patch

from fastapi.testclient import TestClient
from main import app
from models import engine

client = TestClient(app)


def test_health_is_503_when_the_database_does_not_answer():
    """The Docker healthcheck is `curl -f /health`; an outage must not look healthy."""
    with patch.object(engine, "connect", side_effect=RuntimeError("database down")):
        resp = client.get("/health")

    assert resp.status_code == 503
    assert resp.json()["status"] == "unhealthy"
    assert resp.json()["database"] == "unreachable"


def test_health_is_200_when_the_database_answers():
    resp = client.get("/health")

    assert resp.status_code == 200
    assert resp.json()["status"] in {"healthy", "degraded"}
