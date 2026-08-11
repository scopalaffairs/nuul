# Agentic API Tests

Comprehensive test suite for the simplified API architecture.

## Test Structure

```
tests/
├── conftest.py                       # markers + two id/timestamp fixtures
├── characterization/
│   └── test_contract.py              # OpenAPI/root/health frozen baseline
├── test_canvas_routes.py             # Canvas HTTP end-to-end (needs a DB)
├── test_canvas_membership.py         # copy-vs-reference seam (pure)
├── test_canvas_connections.py        # multigraph + validation (pure)
├── test_routes_integration.py        # health, message lifecycle, DELETE cascade
├── test_routes_unit.py               # route smoke tests
├── test_kb_manual_links.py           # wikilink -> kb_edge sync (needs a DB)
├── test_media.py                     # media domain entities + adapters
├── test_media_upload.py              # BROKEN — see "Known state" below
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

**The suite is not green, and the failures are pre-existing.** 169 pass,
2 fail, 15 error. Do not assume your change caused them:

- `characterization/test_contract.py` — 2 failures. Its `baseline_openapi.json`
  was captured 2026-06-28 and still contains the endpoints removed with the
  Cluster View while lacking every route added since (`/api/canvas`,
  `/api/lookup`, `/api/kb/galaxy`, …). A permanently-red guard.
- `test_media_upload.py` — 15 errors. Every test requests an `async_client`
  fixture that **does not exist anywhere in the repo**, and posts to
  `/api/media` where the route is `/api/media/upload`. This file has never run.

Both are tracked in `docs/superpowers/OPEN-FINDINGS.md` §1.

Also worth knowing: `test_canvas_routes.py` **skips itself** when no database is
reachable. Outside the compose network, a clean run can mean 22 canvas tests
never executed.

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

### Unit Tests (10 tests) ✅

- **Health Endpoints** (2 tests)
  - `/health` - System status and circuit breakers
  - `/` - API information and architecture

- **Message Routes** (2 tests)
  - `POST /api/messages` - Message creation
  - `POST /api/messages/chat` - AI conversation

- **Analytics Routes** (1 test, search only)
  - `GET /api/analytics/search` - Semantic search

- **Conversation Routes** (1 test)
  - `GET /api/conversations/{id}` - Conversation retrieval

- **Bulk Import** (1 test)
  - `POST /api/bulk-import/upload` - File upload

- **Error Handling** (2 tests)
  - 404 handling
  - Validation errors

- **CORS** (1 test)
  - CORS headers verification

### Integration Tests

Integration tests hit the actual database and test full request/response cycles:

- Message lifecycle (create → classify → retrieve)
- AI chat with conversation context
- Analytics search with real data
- Bulk import with file processing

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

To add tests to CI/CD:

```yaml
# Example GitHub Actions
- name: Run tests
  run: |
    docker-compose up -d
    docker-compose exec api python -m pytest tests/ -v --cov
```

## Test Results

Latest run: **10/10 unit tests passing** ✅

```
======================= 10 passed, 13 warnings in 10.52s =======================
```
