# CLAUDE.md - API Backend

## 🎯 Backend Overview

The **API backend** is a production-ready FastAPI application that powers the Agentic Knowledge System using **Clean Architecture** principles. It provides conversational AI, dynamic clustering, semantic search, and bulk import capabilities.

### Architecture Pattern

- **Clean Architecture**: Domain-driven design with clear layer separation
- **Dependency Injection**: IoC container for loose coupling and testability  
- **CQRS-like Pattern**: Use Cases orchestrate business logic
- **Async-First**: All database and AI operations are asynchronous
- **Error Resilience**: Comprehensive error handling with fallback strategies
- **Resource Adaptation**: CPU/GPU adaptive ML processing

## 🏗️ Clean Architecture Directory Structure

```
api/
├── 📁 presentation/            # HTTP Layer (Controllers, DTOs)
│   ├── 📁 controllers/         # Request handlers
│   │   ├── 💬 message_controller.py        # Message operations
│   │   └── 📋 conversation_controller.py   # Conversation operations
│   ├── 📁 dto/                 # Data Transfer Objects
│   │   └── 📝 message_dto.py              # Request/Response models
│   └── 📁 middleware/          # HTTP middleware
│       └── 🛡️ error_handler.py           # HTTP error handling
├── 📁 application/             # Use Cases (Business Logic)
│   └── 📁 use_cases/           # Application-specific business rules
│       ├── 💬 create_message.py           # Create message use case
│       ├── 🤖 chat_with_ai.py             # AI conversation use case
│       └── 📋 get_conversation.py         # Retrieve conversation
├── 📁 domain/                  # Core Business Logic
│   ├── 📁 entities/            # Core business objects
│   │   ├── 💬 message.py                  # Message entity
│   │   ├── 📋 conversation.py             # Conversation entity
│   │   └── 🏷️ classification.py          # Classification entity
│   ├── 📁 repositories/        # Repository interfaces
│   │   ├── 💬 message_repository.py       # Message repo interface
│   │   ├── 📋 conversation_repository.py  # Conversation repo interface
│   │   └── 🏷️ classification_repository.py # Classification repo interface
│   └── 📁 value_objects/       # Immutable value objects
│       ├── 👤 message_role.py             # User/Assistant roles
│       └── 📄 message_type.py             # Message type definitions
├── 📁 infrastructure/          # External Concerns
│   ├── 📁 database/            # Database implementations
│   │   ├── ⚙️ engine.py                  # Database connection
│   │   ├── 🔧 session.py                 # Session management
│   │   └── 📁 repositories/              # Repository implementations
│   │       ├── 💬 message_repository.py       # SQL message repo
│   │       ├── 📋 conversation_repository.py  # SQL conversation repo
│   │       └── 🏷️ classification_repository.py # SQL classification repo
│   ├── 📁 external_apis/       # External service clients
│   │   ├── 🤖 openai_client.py           # OpenAI API client
│   │   └── 🔍 qdrant_client.py           # Vector database client
│   └── 📁 messaging/           # Background processing
│       └── 📡 background_service.py      # Event bus & background tasks
├── 📁 core/                    # Cross-cutting Concerns
│   ├── 📦 container.py                    # Dependency injection container
│   └── ⚠️ exceptions.py                  # Custom exceptions
├── 📁 routes/                  # FastAPI Route Definitions
│   ├── 💬 messages.py                    # Message endpoints
│   ├── 📋 conversations.py               # Conversation endpoints
│   ├── 📦 bulk_import.py                 # Bulk import endpoints
│   └── 📁 analytics/                     # Analytics endpoints
│       ├── 📊 analytics.py                   # Search & clustering
│       ├── 🏷️ classifications.py            # Classification management
│       ├── 🌐 clusters.py                    # Cluster information
│       ├── 📈 status.py                      # System status
│       └── 🏷️ suggest_tags.py                # Tag suggestions
├── 📁 apps/                    # Legacy Applications (being refactored)
│   ├── 🧠 conversational_agent.py        # GPT-4 + Memory + RAG
│   ├── 🎯 dynamic_clustering.py          # Auto-updating clusters
│   ├── 🏷️ classifier.py                 # OpenAI classification
│   ├── ⚡ quick_analyzer_qdrant.py       # TF-IDF + Qdrant storage
│   ├── 🤖 ai_clustering.py              # AI-enhanced clustering
│   ├── 📄 chatgpt_parser.py             # Production ChatGPT import
│   └── 🔗 intelligent_linker.py         # Cross-domain connection discovery
├── 📁 middleware/              # Global Middleware (deprecated, moved to presentation)
├── 📁 scripts/                 # Development & Testing Utilities
│   ├── 🏥 init_db.py                    # Database initialization
│   ├── 🧪 test_api.py                   # Comprehensive API tests
│   └── 📦 batch_imports.py              # Bulk import examples
├── ⚙️ config.py                          # Environment configuration
├── 🗄️ models.py                          # Legacy SQLAlchemy models
├── 📝 schemas.py                         # Legacy Pydantic schemas
├── 🚀 main.py                            # FastAPI application entry
├── 📋 requirements.txt                   # Python dependencies
└── 🐳 Dockerfile                         # Container definition
```

## 🏗️ Clean Architecture Components

### Dependency Injection Container (`core/container.py`)

**Purpose**: Centralized dependency management following IoC principles

**Key Features**:

- **Configuration Management**: Environment-aware settings
- **Database Infrastructure**: Engine and session factory providers  
- **External Services**: OpenAI and Qdrant client management
- **Repository Pattern**: Interface-based data access
- **Use Case Orchestration**: Business logic dependency injection
- **Background Services**: Event bus and task processing

**Usage**:

```python
from core.container import get_container, configure_container_from_env

# Configure from environment
configure_container_from_env()

# Get use case instance
container = get_container()
create_message_use_case = container.create_message_use_case()
```

### Use Cases (`application/use_cases/`)

**Purpose**: Application-specific business logic orchestration

**Key Use Cases**:

- **CreateMessageUseCase**: Handle message creation with validation
- **ChatWithAIUseCase**: Orchestrate AI conversations with context
- **GetConversationUseCase**: Retrieve conversation with all related data

**Benefits**:

- **Testable**: Pure business logic without external dependencies
- **Reusable**: Can be called from different presentation layers
- **Single Responsibility**: Each use case handles one business operation

### Domain Layer (`domain/`)

**Purpose**: Core business entities and rules

**Components**:

- **Entities**: Core business objects (Message, Conversation, Classification)
- **Value Objects**: Immutable data structures (MessageRole, MessageType)
- **Repository Interfaces**: Abstract data access contracts
- **Domain Services**: Business logic that doesn't fit in entities

### Infrastructure Layer (`infrastructure/`)

**Purpose**: External system implementations

**Key Components**:

- **Database Repositories**: SQL implementations of domain repositories
- **External API Clients**: OpenAI and Qdrant service wrappers
- **Background Services**: Event bus for async task processing

## 🧠 Legacy Applications (Being Refactored)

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

### Messages (`routes/messages.py`)

**Endpoints**:

- `POST /api/messages` - Create message with classification
- `POST /api/messages/chat` - Conversational AI with memory
- `POST /api/messages/extract-knowledge` - Generate knowledge documents
- `GET /api/messages/insights/{session_id}` - Extract session insights

**Key Features**:

- Async classification processing
- GPT-powered insight extraction
- Knowledge document generation (Markdown/JSON)
- Background clustering triggers

### Analytics (`routes/analytics.py`)

**Endpoints**:

- `GET /api/analytics/search` - Multi-modal semantic search
- `POST /api/analytics/cluster-update` - Trigger clustering
- `GET /api/analytics/clusters` - Get cluster information
- `POST /api/analytics/run-analysis` - Full system analysis

**Key Features**:

- Database + vector hybrid search
- Dynamic clustering with smart update detection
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
- JSONB metadata for flexibility
- Proper foreign key relationships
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
- Async database operations
- Query optimization for analytics

### AI/ML

- CPU-optimized models with fallbacks
- Batch processing for bulk operations
- Caching of embedding computations
- Memory-efficient streaming for large datasets

### API

- Async endpoints throughout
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
cd api && python -c "import apps.main_analyzer"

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
