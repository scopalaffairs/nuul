# Agentic API Tests

Comprehensive test suite for the simplified API architecture.

## Test Structure

```
tests/
├── conftest.py                   # Shared pytest fixtures and configuration
├── test_routes_unit.py           # Unit tests (mocked, fast)
├── test_routes_integration.py    # Integration tests (database)
└── README.md                     # This file
```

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

```bash
# Run tests inside Docker
docker-compose exec api python -m pytest tests/ -v

# Run only unit tests
docker-compose exec api python -m pytest tests/test_routes_unit.py -v

# Run with coverage
docker-compose exec api python -m pytest tests/ -v --cov=routes --cov=apps
```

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

### Unit Tests (11 tests) ✅

- **Health Endpoints** (2 tests)
  - `/health` - System status and circuit breakers
  - `/` - API information and architecture

- **Message Routes** (2 tests)
  - `POST /api/messages` - Message creation
  - `POST /api/messages/chat` - AI conversation

- **Analytics Routes** (2 tests)
  - `GET /api/analytics/search` - Semantic search
  - `GET /api/analytics/top-themes` - Theme aggregation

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

Shared fixtures:
- `client` - FastAPI TestClient
- `unique_session_id` - Unique ID for each test
- `test_timestamp` - Session timestamp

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

Latest run: **11/11 unit tests passing** ✅

```
======================= 11 passed, 13 warnings in 10.52s =======================
```
