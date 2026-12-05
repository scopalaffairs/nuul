# Agentic API Tests

The backend test suite. `api/scripts/test_*.py` are NOT part of it — those are
manual smoke scripts that curl a running server.

## Test Structure

```
tests/
├── conftest.py                       # markers + two id/timestamp fixtures
├── characterization/
│   ├── test_contract.py              # supported-vs-maintenance HTTP surface
│   ├── api_surface.json              # the curated surface (regenerate, review diff)
│   └── generate_surface.py           # regenerator — not run by the suite
├── test_canvas_routes.py             # Canvas HTTP end-to-end (needs a DB)
├── test_canvas_membership.py         # copy-vs-reference seam (pure)
├── test_canvas_connections.py        # multigraph + validation (pure)
├── test_routes_integration.py        # health, message lifecycle, DELETE cascade
├── test_routes_unit.py               # route smoke tests
├── test_kb_manual_links.py           # wikilink -> kb_edge sync (needs a DB)
├── test_media.py                     # media domain entities + adapters
├── test_media_upload.py              # media upload over HTTP (needs a DB)
├── test_llm_export_parser.py         # ChatGPT/Claude export parsing (pure)
├── test_cluster_lookup.py            # cluster map/label cache
├── test_cluster_labeling.py          # label prompt/parse
├── test_galaxy_graph.py              # top-k-per-cluster + edge filtering
├── test_openai_gateway.py            # gateway registers no circuit breaker
├── test_router_registry.py           # fail-fast required/optional split
├── test_async_pilot.py               # asyncpg driver + stats.py endpoints
└── README.md                         # This file
```

## Known state (2026-08-11)

**Green: 207 passed, 0 failed, 0 skipped.** No known-failing tests, no
blanket-skipped suites. A red run is your change.

Two things worth knowing before you trust a result:

- `test_canvas_routes.py` and `test_media_upload.py` **skip themselves when no
  database is reachable**. Outside the compose network a "green" run can mean
  55 tests never executed. Check the skip count, not just the colour.
- `characterization/test_contract.py` guards the HTTP surface recorded in
  `api_surface.json`. When you intentionally add or remove a route it will
  fail, on purpose. Regenerate with
  `python tests/characterization/generate_surface.py` and **review the diff** —
  that review is the guard.


## Running Tests

### Quick Start

```bash
# Run all unit tests (fast, no database)
./scripts/run_tests.sh unit

# Run integration tests (requires database)
./scripts/run_tests.sh integration

# Run all tests
./scripts/run_tests.sh all
```

### Docker Container

**`docker-compose exec api python -m pytest` does not test your working tree.**
The stack runs on the Pi (`scopallab`), whose `api` container bind-mounts its own
checkout at `/opt/knowledge/agentic`. Running pytest there tests the Pi's code.

Sync to a scratch copy and run a throwaway container against it — this touches
neither your checkout nor the running stack:

```bash
rsync -a --delete --exclude '__pycache__' --exclude '*.pyc' \
  api/ scopallab:/tmp/agentic-ci/api/
ssh scopallab 'docker run --rm --network agentic_agentic-network \
  -e DATABASE_URL=postgresql://agent:secret@postgres:5432/agentic \
  -e OPENAI_API_KEY=sk-dummy-for-tests \
  -v /tmp/agentic-ci/api:/app -w /app agentic-api \
  python -m pytest tests/ -q'
```

Re-run the rsync after every `api/` edit. `OPENAI_API_KEY` must be set to
*something* or `test_openai_gateway.py` fails constructing a client.

### Test Markers

Tests are automatically marked based on their type:

```bash
# Run only unit tests
pytest -m unit

# Run only integration tests
pytest -m integration

# Run all API tests
pytest -m api

# Exclude slow tests
pytest -m "not slow"
```

## Test Coverage

207 tests. The areas worth knowing:

| Area | Files | Notes |
|---|---|---|
| Canvas | `test_canvas_{routes,membership,connections}.py` | Board CRUD end-to-end, the copy-vs-reference seam, the multigraph, and the assertion that a connection never becomes a `kb_edge`. |
| Media | `test_media_upload.py`, `test_media.py` | HTTP upload contract (shape, dedup, 400s, EXIF/GPS, storage round-trip, the frontend's pact) and the domain entities beneath it. |
| Knowledge graph | `test_kb_manual_links.py`, `test_galaxy_graph.py`, `test_cluster_{lookup,labeling}.py` | Wikilink sync, the galaxy feed, cluster caches. |
| Routes | `test_routes_{unit,integration}.py` | Health, message lifecycle, DELETE cascade, search. |
| Contract | `characterization/test_contract.py` | The supported HTTP surface, both directions. |
| Import | `test_llm_export_parser.py` | ChatGPT/Claude export parsing, pure. |
| Plumbing | `test_router_registry.py`, `test_openai_gateway.py`, `test_async_pilot.py` | Fail-fast router registry, no stray circuit breaker, the asyncpg pilot. |


## Writing New Tests

### Unit Test Example

```python
from unittest.mock import Mock, patch

class TestMyFeature:
    """Test my new feature."""
    
    @patch('routes.my_route.get_db')
    def test_my_endpoint(self, mock_db, client):
        """Test my endpoint does something."""
        # Setup mocks
        mock_session = Mock()
        mock_db.return_value.__enter__.return_value = mock_session
        
        # Make request
        response = client.get("/api/my-endpoint")
        
        # Assertions
        assert response.status_code == 200
        assert "expected_key" in response.json()
```

### Integration Test Example

```python
class TestMyFeatureIntegration:
    """Integration test for my feature."""
    
    def test_full_workflow(self, client, unique_session_id):
        """Test complete workflow with database."""
        # Create resource
        create_response = client.post("/api/resource", json={
            "session_id": unique_session_id,
            "data": "test"
        })
        
        assert create_response.status_code == 200
        
        # Retrieve resource
        get_response = client.get(f"/api/resource/{unique_session_id}")
        assert get_response.status_code == 200
```

## Test Configuration

### pytest.ini

Configuration file with:
- Test discovery patterns
- Output formatting
- Markers definition
- Coverage settings

### conftest.py

Shared fixtures — there are only two:
- `unique_session_id` - Unique ID for each test
- `test_timestamp` - Session timestamp

There is **no shared `client` fixture**; each test module builds its own
TestClient. There is also no opt-out for the ML background pipeline:
`conftest.py` sets `TESTING=true`, but no code reads that variable. Tests that
create messages should pass `auto_embed=false` / `auto_tag=false` explicitly,
or TestClient runs the real embedding pipeline in-process and can OOM-kill
pytest (exit 137).

## Continuous Integration

There is none. There is no `.github/` directory and no pipeline. The suite is
run by hand with the container recipe above.

Note that the `docker-compose exec api python -m pytest` form that a CI snippet
would reach for is exactly the form that does not test your working tree.
