"""
Characterization tests — pin the PUBLIC HTTP CONTRACT for refactor/phase-0.

These intentionally assert *current* behavior, not desired behavior. They must
stay green across every Phase 0 commit. A failure here means the refactor
changed observable behavior, which Phase 0 forbids.

Baselines were captured from the live pre-refactor server (main branch) and are
checked in next to this file:
  - baseline_openapi.json : GET /openapi.json  (full OpenAPI schema, 100 paths)
  - baseline_root.json    : GET /              (static API metadata)

Run (inside the api container, where all deps exist):
    docker compose exec api python -m pytest tests/characterization -p no:cacheprovider
"""
import json
from pathlib import Path

from fastapi.testclient import TestClient

import main

BASE = Path(__file__).parent
# No context manager -> lifespan/startup background tasks are not triggered.
# /, /health and the OpenAPI schema do not touch the database.
client = TestClient(main.app)


def _canon(obj) -> str:
    return json.dumps(obj, sort_keys=True, indent=2).strip()


def test_openapi_schema_byte_identical_to_baseline():
    """The entire OpenAPI contract (paths, methods, request/response models)
    must be byte-identical to the pre-refactor baseline."""
    baseline = (BASE / "baseline_openapi.json").read_text().strip()
    current = _canon(main.app.openapi())
    assert current == baseline, (
        "OpenAPI schema drifted from baseline — an endpoint or model contract "
        "changed. Phase 0 must not change functionality."
    )


def test_openapi_path_and_method_set_unchanged():
    """Order-insensitive guard: exactly the same paths and HTTP methods exist."""
    baseline = json.loads((BASE / "baseline_openapi.json").read_text())
    current = main.app.openapi()
    assert set(current["paths"]) == set(baseline["paths"])
    for path, ops in baseline["paths"].items():
        assert set(current["paths"][path]) == set(ops), f"methods changed for {path}"


def test_root_endpoint_unchanged():
    baseline = json.loads((BASE / "baseline_root.json").read_text())
    resp = client.get("/")
    assert resp.status_code == 200
    assert resp.json() == baseline


def test_health_contract_shape_unchanged():
    """/health structure and the circuit-breaker registry must not change.
    This is what catches an accidental new breaker being registered (e.g. from
    the OpenAI gateway) which would alter the /health payload."""
    resp = client.get("/health")
    assert resp.status_code == 200
    body = resp.json()
    assert set(body) == {
        "architecture", "components", "layers",
        "resilience", "status", "timestamp", "version",
    }
    assert body["version"] == "2.0.0"
    assert body["status"] in {"healthy", "degraded"}
    assert set(body["components"]) == {
        "database", "error_handling", "logging", "validation",
    }
    # Exactly the pre-refactor breaker(s) — no more, no fewer.
    assert set(body["resilience"]["circuit_breakers"]) == {"openai_classification"}
