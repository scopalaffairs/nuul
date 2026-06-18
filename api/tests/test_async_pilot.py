"""
Integration test for the async DB pilot (refactor/phase-1).

Exercises the full async path end-to-end: the asyncpg engine in
infrastructure/db_async.py, an AsyncSession via Depends(get_async_db), and
`await db.execute(...)` in routes/analytics/stats.py. Requires a reachable
database — run in-container:
    docker compose exec api python -m pytest tests/test_async_pilot.py

Note: the endpoint assertions share a single `with TestClient(...)` block so all
requests run on one event loop. The module-level async engine keeps a connection
pool bound to the loop it was first used on; using one portal/loop mirrors how
uvicorn serves in production (a single persistent loop).
"""
from fastapi.testclient import TestClient

import main


def test_async_engine_uses_asyncpg_driver():
    from infrastructure.db_async import async_engine

    assert async_engine.url.drivername == "postgresql+asyncpg"


def test_stats_endpoints_run_on_async_path():
    with TestClient(main.app) as client:
        # intent-distribution: a working async endpoint
        r1 = client.get("/api/analytics/stats/intent-distribution?limit=5")
        assert r1.status_code == 200
        b1 = r1.json()
        assert {"intents", "total_classifications", "generated_at"} <= set(b1)
        assert isinstance(b1["intents"], list)
        assert isinstance(b1["total_classifications"], int)
        for item in b1["intents"]:
            assert set(item) == {"intent", "count", "percentage"}

        # activity-timeline: guards the driver-portable interval fix (asyncpg
        # does not interpolate bind params inside SQL string literals the way
        # psycopg2 did).
        r2 = client.get("/api/analytics/stats/activity-timeline?days=30")
        assert r2.status_code == 200
        b2 = r2.json()
        assert {"timeline", "days", "generated_at"} <= set(b2)
        assert isinstance(b2["timeline"], list)

        # overview: guards the classification_tags JOIN fix (was a 500).
        r3 = client.get("/api/analytics/stats/overview")
        assert r3.status_code == 200
        b3 = r3.json()
        assert {"total_messages", "total_classifications", "unique_tags"} <= set(b3)
        assert isinstance(b3["total_messages"], int)

        # confidence-distribution: guards the subquery alias fix (was a 500).
        r4 = client.get("/api/analytics/stats/confidence-distribution")
        assert r4.status_code == 200
        b4 = r4.json()
        assert {"distribution", "total_classifications", "generated_at"} <= set(b4)
        assert isinstance(b4["distribution"], list)
