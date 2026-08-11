"""
Characterization tests — pin the PUBLIC HTTP CONTRACT for refactor/phase-0.

!! THE TWO OpenAPI TESTS IN THIS FILE FAIL, AND HAVE SINCE 2026-07. !!
!! This is expected. It is not your change. Read on before "fixing" it. !!

These assert *current* behavior, not desired behavior. They were written to
hold the API still across refactor/phase-0, and they did that job. Phase-0 is
finished, and two INTENTIONAL contract changes have landed since the baseline
was captured on 2026-06-28:

  - the Cluster View removal (2026-07-28) deleted nine /api/analytics endpoints
    that baseline_openapi.json still contains
  - Canvas, Lookup, galaxy and the timeline feeds added routes the baseline has
    never seen: /api/canvas, /api/canvas/{canvas_id}, /api/lookup,
    /api/lookup/mark-saved, /api/kb/galaxy, /api/messages/date-histogram,
    /api/messages/by-date

So the failure is the baseline being stale, not the API being wrong. A guard
that can never go green protects nothing, and this one has been protecting
nothing for six weeks.

DECISION REQUIRED — deliberately left open during the 2026-08-11 truth pass,
because it is a call about what this file is *for*, not a bug to patch:

  (a) Delete the two OpenAPI tests. Their stated purpose (hold the contract
      still during Phase 0) has expired. Keep test_root_endpoint_unchanged and
      test_health_contract_shape_unchanged, which still pin something real and
      still pass.

  (b) Re-capture baseline_openapi.json and re-scope this docstring, turning it
      into a standing anti-drift guard. Then every intentional route change
      costs a deliberate baseline bump — which is the point, but it is friction
      somebody has to agree to carry.

Regenerating the baseline silently blesses whatever the API looks like today,
which is exactly why it was not done unilaterally.

Tracked in docs/superpowers/OPEN-FINDINGS.md §1a.

Baselines, checked in next to this file:
  - baseline_openapi.json : GET /openapi.json  (full OpenAPI schema, 100 paths)
  - baseline_root.json    : GET /              (static API metadata)

Run: see docs/CLAUDE.md -> "Testing Strategy" for the Pi container recipe.
`docker compose exec api pytest` runs against the Pi's own checkout, not yours.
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
        "OpenAPI schema drifted from the 2026-06-28 baseline. As of 2026-08-11 "
        "this is EXPECTED and pre-existing — see this module's docstring. The "
        "drift is real and intentional (Cluster View removed, Canvas/Lookup "
        "added); the baseline is what is stale."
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
