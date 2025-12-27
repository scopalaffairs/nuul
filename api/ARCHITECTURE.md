# Backend Architecture - Hybrid Pragmatic Approach

## 🎯 Philosophy

**Pragmatic over Purist**: This backend uses a **hybrid architecture** that combines Clean Architecture for core CRUD operations with a simpler structure for analytics and ML features.

### Why Hybrid?

- ✅ **Clean Architecture** for stable, testable CRUD (messages, conversations, media)
- ✅ **Simple modules** for fast-moving analytics/ML experiments (clustering, intelligence)
- ✅ **Best of both worlds**: Structure where it matters, speed where it counts

## 📁 Directory Structure

```
api/
├── 📁 presentation/          # HTTP Layer (Clean Architecture)
│   ├── controllers/          # Message, Conversation, Media endpoints
│   ├── dto/                  # Request/Response models
│   └── middleware/           # Error handling, token rendering
│
├── 📁 application/            # Use Cases (Clean Architecture)
│   └── use_cases/            # CreateMessage, ChatWithAI, etc.
│
├── 📁 domain/                 # Business Entities (Clean Architecture)
│   ├── entities/             # Message, Conversation, Media, Classification
│   ├── repositories/         # Repository interfaces
│   └── value_objects/        # MessageRole, MessageType, Visibility
│
├── 📁 infrastructure/         # External Services (Clean Architecture)
│   ├── database/             # PostgreSQL repositories, models
│   ├── external_apis/        # OpenAI, Qdrant clients
│   ├── services/             # Media service, storage adapters
│   ├── cache/                # Embedding cache
│   ├── ml/                   # Resource detection, adaptive embeddings
│   ├── messaging/            # Background services
│   └── resilience.py         # Circuit breaker, retry logic
│
├── 📁 apps/                   # Business Logic Modules (Simple)
│   ├── classifier.py         # OpenAI text classification
│   ├── clustering.py         # Dynamic clustering algorithms
│   ├── intelligence.py       # Conversation & message intelligence
│   ├── search.py             # Hybrid search (lexical + semantic)
│   ├── chatgpt_parser.py     # ChatGPT export parser
│   └── ...                   # Other analytics modules
│
├── 📁 routes/                 # FastAPI Routes (Simple)
│   ├── messages.py           # Legacy message endpoints
│   ├── conversations.py      # Legacy conversation endpoints
│   ├── bulk_import.py        # Bulk operations
│   └── analytics/            # Analytics endpoints
│       ├── analytics.py      # Search, clustering
│       ├── clusters.py       # Cluster info
│       ├── tags.py           # Tag operations
│       └── stats.py          # Statistics
│
├── 📁 core/                   # Configuration & DI
│   ├── container.py          # Dependency injection
│   ├── settings.py           # Environment config
│   └── exceptions.py         # Custom exceptions
│
└── 📁 scripts/                # Admin & Testing
    ├── init_db.py            # Database initialization
    └── test_api.py           # API tests
```

## 🏗️ Architecture Decisions

### Clean Architecture Stack (for CRUD)

Used for: **Messages, Conversations, Media**

```
User Request
    ↓
presentation/controllers/         # HTTP handling
    ↓
application/use_cases/            # Business logic orchestration
    ↓
domain/entities/                  # Core business objects
    ↓
infrastructure/database/          # Data persistence
```

**Why Clean Arch here?**
- Stable, well-defined operations
- Need for testing and reliability
- Clear separation of concerns
- Swappable infrastructure (if needed)

### Simple Module Stack (for Analytics/ML)

Used for: **Clustering, Classification, Intelligence, Search**

```
User Request
    ↓
routes/analytics/                 # FastAPI endpoint
    ↓
apps/clustering.py                # Business logic
    ↓
Direct DB/API calls              # Quick implementation
```

**Why Simple here?**
- Fast iteration on ML experiments
- Frequent algorithm changes
- Less boilerplate = faster dev
- Can migrate to Clean Arch later if stabilized

## 🔄 Data Flow Examples

### Example 1: Create Message (Clean Architecture)

```python
POST /api/v2/messages
    ↓
presentation/controllers/message_controller.py
    ↓
application/use_cases/create_message.py
    ↓
domain/entities/message.py
    ↓
infrastructure/database/repositories/message_repository.py
    ↓
PostgreSQL
```

### Example 2: Clustering (Simple)

```python
POST /api/analytics/cluster-update
    ↓
routes/analytics/analytics.py
    ↓
apps/simple_fast_clustering.py
    ↓
PostgreSQL (direct query)
```

## 🛠️ Key Components

### Infrastructure Layer

**resilience.py** - Production resilience patterns:
- Circuit breaker for external APIs
- Retry logic with exponential backoff
- Network health monitoring

```python
from infrastructure.resilience import (
    retry_with_backoff,
    get_circuit_breaker,
    CircuitBreakerOpenError
)

@retry_with_backoff(max_retries=3)
async def call_openai():
    return await circuit_breaker.call_async(make_request)
```

**database/** - PostgreSQL + pgvector:
- SQLAlchemy models
- Repository pattern
- Connection pooling
- Vector similarity search

**external_apis/** - Third-party integrations:
- OpenAI client (GPT, embeddings)
- Qdrant client (vector search)

### Apps Layer (Analytics)

**classifier.py** - OpenAI classification:
- Intent detection
- Tag extraction
- Batch processing

**simple_fast_clustering.py** - pgvector clustering:
- K-means clustering
- Quality metrics
- Health monitoring

**hybrid_search.py** - Multi-modal search:
- Lexical (ts_rank_cd)
- Semantic (pgvector)
- RRF merge

**conversation_intelligence.py** - Analysis:
- Batch insights
- Pattern recognition
- Trend analysis

## 📊 When to Use Which?

### Use Clean Architecture When:
- ✅ Stable, well-defined operations
- ✅ Need extensive testing
- ✅ Core business logic
- ✅ CRUD operations
- ✅ High reliability required

### Use Simple Modules When:
- ✅ Experimental features
- ✅ ML/Analytics prototypes
- ✅ Frequent algorithm changes
- ✅ Speed over structure
- ✅ Can refactor later

## 🚀 Development Workflow

### Adding a New CRUD Feature

1. Create entity in `domain/entities/`
2. Define repository interface in `domain/repositories/`
3. Implement repository in `infrastructure/database/repositories/`
4. Create use case in `application/use_cases/`
5. Add controller in `presentation/controllers/`
6. Register route in `main.py`

### Adding a New Analytics Feature

1. Create module in `apps/new_feature.py`
2. Add endpoint in `routes/analytics/`
3. Import and use directly
4. Iterate quickly
5. Migrate to Clean Arch if it becomes core

## 🎯 Future Considerations

### If Project Grows:
- Migrate stable analytics features to Clean Architecture
- Extract `apps/` into domain services
- Add more comprehensive testing
- Implement event-driven architecture

### If Project Stays Small:
- Keep the hybrid approach
- Focus on feature velocity
- Clean Architecture for core, simple for experiments
- Document decisions in this file

## 📝 Notes

- **middleware/** was removed (duplicate of presentation/middleware/)
- **Resilience patterns** added December 2024
- **Hybrid approach** formalized December 2024
- **YAGNI principle**: Don't over-engineer, add structure when needed

---

**Remember**: Perfect architecture is the enemy of shipping. This hybrid approach lets us move fast while keeping critical parts solid.
