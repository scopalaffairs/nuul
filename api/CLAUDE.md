# CLAUDE.md - API Backend

## Backend Overview

A FastAPI backend: **fat route controllers calling procedural service modules
over a single synchronous SQLAlchemy engine.** This is deliberate — an earlier
Clean-Architecture layering (separate domain, application and presentation
layers) was judged over-engineered and intentionally removed. Do not
reintroduce those layers, a DI container, use-case objects, or repository
interfaces outside the media vertical.

## Directory structure (real)

```
api/
  main.py          # app factory + fail-fast router registry (_register_routers)
  models.py        # ONE synchronous SQLAlchemy engine; ORM models (no FKs, plain JSON)
  schemas.py       # Pydantic request/response models
  config.py        # env configuration
  routes/          # HTTP layer: one controller module per feature
    analytics/     #   analytics sub-routers
  apps/            # procedural service modules (ML / AI / business) = the service layer
  infrastructure/  # technical concerns: db engine + async runway, openai_gateway,
                   #   qdrant, cache, ml embedders, media services
  domain/          # ONLY the media vertical (entities / value_objects)
  core/            # exceptions  (container.py = legacy/gutted)
  middleware/ utils/ scripts/ alembic/
```

## Layering rule

`routes/` (controllers) → `apps/` (procedural services) and/or
`infrastructure/` (technical gateways). `domain/` is **media-only**; nothing
else imports it. No DI container, use-case objects, or repository interfaces are
expected outside the media vertical.

The DB engine is synchronous today; an incremental async runway exists
(`infrastructure/db_async.py`, first migrated module `routes/analytics/stats.py`).
Describe async as *migration in progress* — it is not the default and never was.

## Legacy DI container (`core/container.py`)

`core/container.py` still exists and is still imported (`main.py`,
`routes/analytics/qdrant_export.py`), but its
providers are gutted — it is a holdover from the removed Clean-Architecture
layering, not an active pattern to extend. Do not wire new code through it;
new routes call `apps/` service functions directly.

## Apps (`apps/`) — procedural service modules

### Conversational Agent (`apps/conversational_agent.py`)

**Purpose**: Intelligent AI responses with memory and retrieval-augmented generation

**Key Features**:

- GPT-4 powered conversational AI
- Conversation memory and context management
- RAG using Qdrant vector search
- User profiling and adaptation
- Cross-domain insight extraction

**Usage**:

```python
from apps.conversational_agent import get_ai_response

# Get intelligent response with memory
response = await get_ai_response(session_id, user_message)
# Returns: {"response": "...", "context_used": {...}, "insights_extracted": [...]}
```

### Dynamic Clustering (`apps/dynamic_clustering.py`)

**Purpose**: Auto-updating topic clusters that adapt to new content

**Key Features**:

- Intelligent update detection (only re-cluster when needed)
- Hybrid TF-IDF + AI clustering strategies
- Adaptive cluster count based on data size
- Real-time Qdrant integration

**Usage**:

```python
from apps.dynamic_clustering import auto_cluster_update

# Auto-update clustering if needed
result = await auto_cluster_update()
# Returns: {"updated": True/False, "reason": "...", "clusters": {...}}
```

### ChatGPT Parser (`apps/chatgpt_parser.py`)

**Purpose**: Production-grade ChatGPT conversation import

**Key Features**:

- Handles any size dataset (small/medium/large strategies)
- Memory-efficient streaming for massive files
- Connection pooling and batch processing
- Comprehensive error handling with partial success

**Usage**:

```python
from apps.chatgpt_parser import ProductionChatGPTParser

async with ProductionChatGPTParser() as parser:
    async for progress in parser.parse_conversations_production(file, session_id):
        print(f"Phase: {progress['phase']}, Progress: {progress.get('progress_percent', 0)}")
```

## 🛣️ API Routes

Route modules are plain FastAPI `APIRouter` controllers, registered by the
`_register_routers` fail-fast registry in `api/main.py` (see "Directory
structure" above). They call into `apps/` service functions; they do not call
use-cases or go through a container.

### Messages (`routes/messages.py`)

**Endpoints**:

- `POST /api/messages` - Create message with classification
- `POST /api/messages/chat` - Conversational AI with memory
- `POST /api/messages/extract-knowledge` - Generate knowledge documents
- `GET /api/messages/insights/{session_id}` - Extract session insights

**Key Features**:

- Classification processing (calls `apps/classifier.py` / `apps/smart_classifier.py`)
- GPT-powered insight extraction
- Knowledge document generation (Markdown/JSON)
- Background clustering triggers

### Analytics (`routes/analytics/analytics.py`)

**Endpoints**:

- `GET /api/analytics/search` - Multi-modal semantic search

Cluster endpoints (`GET /api/analytics/clusters`, `POST
/api/analytics/clusters/refresh`) live in the sibling module
`routes/analytics/clusters.py`; the refresh endpoint is the cache producer
feeding the graph view's node coloring. (2026-07: `run-analysis`,
`top-themes`, `auto-update-hook`, `cluster-update`, `cluster-status`,
`cluster-simple`, `cluster-health`, `cluster-info-simple/{id}`, and
`similar-messages/{id}` were removed with the Cluster View — see
`docs/superpowers/specs/2026-07-28-cluster-view-removal-design.md`.)

**Key Features**:

- Database + vector hybrid search
- Fallback strategies for reliability
- Real-time analytics status

### Bulk Import (`routes/bulk_import.py`)

**Endpoints**:

- `POST /api/bulk-import/upload` - Multi-file upload
- `POST /api/bulk-import/folder` - ZIP folder import
- `POST /api/bulk-import/chatgpt-production` - Advanced ChatGPT import
- `GET /api/bulk-import/status/{job_id}` - Job monitoring

**Key Features**:

- Supports Markdown, JSON, TXT files
- Background job processing with progress tracking
- Automatic classification and clustering
- Error handling with partial success

## 🗄️ Database Layer

### Models (`models.py`)

**Tables**:

```sql
conversations       # Session-based conversation containers
messages            # Individual messages with metadata
classifications     # AI-generated intent and confidence
classification_tags # Extracted tags (separate table for flexibility)
```

**Key Design Decisions**:

- UUID primary keys for scalability
- Plain `JSON` columns for metadata (not the binary Postgres variant; no FK
  constraints — see "Directory structure" above)
- Optimized indexes for common queries

### Database Operations

```python
# Connection management
from models import get_db, engine

# ORM usage (recommended)
with get_db() as db:
    messages = db.query(Message).filter(...).all()

# Raw SQL for analytics (when needed)
with engine.connect() as conn:
    result = conn.execute(text("SELECT ..."))
```

## 🔧 Configuration

### Environment Variables

```bash
# Required
OPENAI_API_KEY=sk-...                    # OpenAI API access
DATABASE_URL=postgresql://...            # Database connection

# Optional
QDRANT_URL=http://qdrant:6333           # Vector database
ENVIRONMENT=development                  # Environment mode
CORS_ORIGINS=*                          # CORS configuration
```

### Configuration Management

```python
from config import get_settings

settings = get_settings()
print(settings.database_url)            # Environment-aware config
```

## 🧪 Testing & Development

### Test Suite (`scripts/test_api.py`)

Comprehensive test suite covering:

- Health checks and basic connectivity
- Message creation and classification
- Conversation retrieval with classifications
- Analytics and clustering functionality
- Search capabilities across different modes

**Usage**:

```bash
# Run full test suite
python api/scripts/test_api.py

# Expected output: 6/6 tests passed ✅
```

### Database Management (`scripts/init_db.py`)

**Commands**:

```bash
# Initialize database with tables
python scripts/init_db.py init

# Health check all services
python scripts/init_db.py health
```

### Development Workflow

1. **Code Changes**: Edit Python files (auto-reload enabled)
2. **Database Changes**: Update `models.py` and run migration
3. **API Testing**: Use `/docs` endpoint for interactive testing
4. **Integration Testing**: Run `test_api.py` suite

## 🚨 Error Handling

### Global Error Handler (`middleware/error_handlers.py`)

- **Database Errors**: Graceful handling with user-friendly messages
- **API Errors**: Consistent JSON error responses
- **Validation Errors**: Detailed field-level error information
- **Unhandled Exceptions**: Logged with context for debugging

### Error Response Format

```json
{
  "error": "User-friendly error message",
  "status_code": 500,
  "timestamp": "2024-01-01T12:00:00Z",
  "request_id": "uuid-for-tracing"
}
```

## ⚡ Performance Optimizations

### Database

- Connection pooling via SQLAlchemy
- Optimized indexes on common query patterns
- Synchronous engine today; async migration in progress (`infrastructure/db_async.py`)
- Query optimization for analytics

### AI/ML

- CPU-optimized models with fallbacks
- Batch processing for bulk operations
- Caching of embedding computations
- Memory-efficient streaming for large datasets

### API

- Async route handlers where migrated (`Depends(get_async_db)`); most routes
  still call the synchronous engine
- Background task processing
- Request/response compression
- Connection keep-alive

## 🐛 Debugging Tips

### Common Issues

```bash
# Database connection issues
docker-compose logs postgres
docker-compose exec postgres psql -U agent -d agentic

# Python import issues
cd api && python -c "import apps.classifier"

# OpenAI API issues
echo $OPENAI_API_KEY | cut -c1-10  # Check key prefix

# Memory issues
docker stats  # Monitor container resources
```

### Debug Mode

```python
# Enable debug logging
import logging
logging.basicConfig(level=logging.DEBUG)

# FastAPI debug mode
uvicorn main:app --reload --log-level debug
```

---

**🔧 Development Notes**: The API is designed for production use with comprehensive error handling, resource adaptation, and monitoring. Use the test suite regularly during development to ensure stability.
