"""
Characterization tests — what HTTP surface this API promises.

Re-scoped 2026-08-11. This file used to hold the whole OpenAPI document
byte-identical to a snapshot taken on 2026-06-28 for refactor/phase-0. Phase-0
ended; two intentional contract changes landed (the Cluster View removal, then
Canvas/Lookup/galaxy/timeline); and the guard sat red for six weeks. A test
that can never pass protects nothing, and a byte-identical schema snapshot
protects the wrong thing anyway — it fails on a reworded docstring or a Pydantic
field description, so the honest response becomes "regenerate it", which is not
review.

What is protected now is the SURFACE, in `api_surface.json`, in two tiers:

  supported   — a stability promise. These paths and methods are what the
                frontend, the documented API and saved workflows depend on.
                Losing one is a regression; the test names the path.

  maintenance — operator and one-off surface (migrations, manual re-embeds,
                export tooling, OCR re-runs). Recorded so "is this path known?"
                stays answerable, but not promised, so removing one is free.

Both directions are checked. Paths vanishing is a break; paths appearing that
are in neither tier is *also* a failure — that is the check that would have
caught Canvas and Lookup being published without anyone recording the decision,
which is precisely what happened.

Changing the surface is meant to cost one deliberate step:

    python tests/characterization/generate_surface.py
    git diff tests/characterization/api_surface.json    # review this

The diff is the review. If it contains a route you did not mean to publish,
the guard did its job.

Also pinned here, unchanged: `GET /` against baseline_root.json, and the
/health payload shape including the circuit-breaker registry.

Run: see docs/CLAUDE.md -> "Testing Strategy" for the Pi container recipe.
`docker compose exec api pytest` runs against the Pi's own checkout, not yours.
"""
import json
from pathlib import Path

from fastapi.testclient import TestClient

import main

BASE = Path(__file__).parent
# No context manager -> lifespan/startup background tasks are not triggered.
# / and the OpenAPI schema do not touch the database; /health does (SELECT 1).
client = TestClient(main.app)


_HTTP_METHODS = {"get", "post", "put", "patch", "delete", "head", "options"}


def _surface():
    return json.loads((BASE / "api_surface.json").read_text())


def test_every_supported_path_still_exists_with_the_same_methods():
    """The stability promise. A path disappearing, or losing a method, breaks a
    client — the frontend, a documented endpoint, or a saved workflow."""
    live = main.app.openapi()["paths"]
    missing, changed = [], []

    for path, methods in _surface()["supported"].items():
        if path not in live:
            missing.append(path)
            continue
        actual = sorted(m.upper() for m in live[path]
                        if m.lower() in _HTTP_METHODS)
        if actual != sorted(methods):
            changed.append(f"{path}: promised {sorted(methods)}, serving {actual}")

    assert not missing, (
        "supported endpoints have disappeared:\n  " + "\n  ".join(missing) +
        "\n\nIf the removal was intentional, regenerate the surface with "
        "tests/characterization/generate_surface.py and review the diff."
    )
    assert not changed, "supported endpoints changed methods:\n  " + "\n  ".join(changed)


def test_no_undeclared_path_is_exposed():
    """The other direction: a route that appears in neither tier has been
    published without anyone deciding it should be. This is the check that
    would have caught Canvas and Lookup arriving unnoticed."""
    surface = _surface()
    declared = set(surface["supported"]) | set(surface["maintenance"])
    live = set(main.app.openapi()["paths"])

    undeclared = sorted(live - declared)
    assert not undeclared, (
        "these paths are served but are in neither tier of api_surface.json:\n  "
        + "\n  ".join(undeclared) +
        "\n\nDecide whether each is a supported contract or operator surface, "
        "then regenerate with tests/characterization/generate_surface.py."
    )


def test_maintenance_paths_that_vanished_are_cleaned_up():
    """Operator endpoints are not promised, so removing one is fine — but the
    record should not keep listing it."""
    surface = _surface()
    live = set(main.app.openapi()["paths"])
    stale = sorted(set(surface["maintenance"]) - live)
    assert not stale, (
        "api_surface.json lists maintenance paths that no longer exist:\n  "
        + "\n  ".join(stale) + "\n\nRegenerate the surface file."
    )


def test_the_cluster_view_endpoints_stay_gone():
    """Removed 2026-07-28 with the Cluster View. Named explicitly because the
    old baseline pinned them for six weeks after they were deleted, and because
    re-adding one by accident is easier than it sounds — cluster *colouring*
    survived, so the surrounding code still exists."""
    live = set(main.app.openapi()["paths"])
    for gone in [
        "/api/analytics/run-analysis",
        "/api/analytics/top-themes",
        "/api/analytics/auto-update-hook",
        "/api/analytics/cluster-update",
        "/api/analytics/cluster-status",
        "/api/analytics/cluster-simple",
        "/api/analytics/cluster-health",
        "/api/analytics/cluster-info-simple/{cluster_id}",
        "/api/analytics/similar-messages/{message_id}",
    ]:
        assert gone not in live, f"{gone} came back; it was removed with the Cluster View"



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
