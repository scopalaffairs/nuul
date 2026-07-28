> **Historical (pre-2026-06):** this document describes the abandoned
> Clean-Architecture design. It is kept as a record. For the real
> architecture see api/CLAUDE.md and docs/CLAUDE.md ("Architecture in one
> paragraph").

# Backend Architecture - Hybrid Pragmatic Approach

## Philosophy

**Pragmatic over Purist**: This backend uses a **hybrid architecture** that combines Clean Architecture for core CRUD operations with a simpler structure for analytics and ML features.

### Why Hybrid?

- Clean Architecture for stable, testable CRUD (messages, conversations, media)
- Simple modules for fast-moving analytics/ML experiments (clustering, intelligence)
- Best of both worlds: Structure where it matters, speed where it counts

## Directory Structure

```
api/
├── presentation/          # HTTP Layer (Clean Architecture)
│   ├── controllers/       # Message, Conversation, Media endpoints
│   ├── dto/               # Request/Response models
│   └── middleware/        # Error handling, token rendering
│
├── application/           # Use Cases (Clean Architecture)
│   └── use_cases/         # CreateMessage, ChatWithAI, etc.
│
├── domain/                # Business Entities (Clean Architecture)
│   ├── entities/          # Message, Conversation, Media, Classification
│   ├── repositories/      # Repository interfaces
│   └── value_objects/     # MessageRole, MessageType, Visibility
│
├── infrastructure/        # External Services (Clean Architecture)
│   ├── database/          # PostgreSQL repositories, models
│   ├── external_apis/     # OpenAI, Qdrant clients
│   ├── services/          # Media service, storage adapters
│   ├── cache/             # Embedding cache
│   ├── ml/                # Resource detection, adaptive embeddings
│   ├── messaging/         # Background services
│   └── resilience.py      # Circuit breaker, retry logic
│
├── apps/                  # Business Logic Modules (Simple)
│   ├── conversational_agent.py       # GPT-4 + Memory + RAG
│   ├── dynamic_clustering.py         # Auto-updating clusters
│   ├── classifier.py                 # OpenAI text classification
│   ├── smart_classifier.py           # Enhanced classification
│   ├── centroid_classifier.py        # Centroid-based classification
│   ├── simple_fast_clustering.py     # pgvector K-means clustering
│   ├── chatgpt_parser.py             # Production ChatGPT import
│   ├── kb_edge_builder.py            # Knowledge graph edge builder
│   ├── hybrid_search.py              # Multi-modal search
│   ├── conversation_intelligence.py  # Conversation analysis
│   ├── message_intelligence.py       # Message-level insights
│   ├── insights_extractor.py         # Intelligence/analysis
│   ├── deep_connection_analyzer.py   # Layer-2 deep LLM edge analysis
│   ├── kb_suggestion_service.py      # KB-based content suggestions
│   ├── memory_prelude.py             # Session memory context building
│   └── quick_analyzer_qdrant.py      # (removed 2026-07) — was TF-IDF + Qdrant analysis
│
├── routes/                # FastAPI Routes (Simple)
│   ├── messages.py        # Message endpoints
│   ├── conversations.py   # Conversation endpoints
│   ├── bulk_import.py     # Bulk operations
│   ├── media.py           # Media upload, retrieval, presigned URLs
│   ├── wellness.py        # Wellness analytics
│   ├── memory.py          # Session memory management
│   ├── knowledge_graph.py # KG visualization data
│   ├── kb_suggestions.py  # KB content suggestions
│   ├── kb_hooks.py        # (removed 2026-07 — dead code, no callers)
│   ├── deep_analysis.py   # Deep edge analysis
│   └── analytics/         # Analytics endpoints
│       ├── analytics.py                    # Search, clustering
│       ├── clusters.py                     # Cluster info
│       ├── classifications.py              # Classification management
│       ├── tags.py                         # Tag operations
│       ├── stats.py                        # Statistics
│       ├── qdrant_export.py                # Vector DB export
│       ├── conversation_batch_management.py # Batch ops
│       ├── conversation_intelligence.py    # Conversation insights
│       └── message_intelligence.py         # Message insights
│
├── core/                  # Configuration & DI
│   ├── container.py       # Dependency injection
│   ├── settings.py        # Environment config
│   └── exceptions.py      # Custom exceptions
│
└── scripts/               # Admin & Testing
    ├── init_db.py         # Database initialization
    └── test_api.py        # API tests
```

## Architecture Decisions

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

Used for: **Clustering, Classification, Intelligence, Search, Knowledge Graph**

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

## Data Flow Examples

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
models.py (ORM models, root api/models.py — no repository layer;
           removed 2026-07)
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

### Example 3: Knowledge Graph Edge Lookup (Simple)

```python
GET /api/kb/{message_id}/related
    ↓
routes/knowledge_graph.py
    ↓
apps/kb_edge_builder.py (reads kb_edges table)
    ↓
PostgreSQL
```

## Key Components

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

**classifier.py / smart_classifier.py / centroid_classifier.py** - Classification:
- Intent detection
- Tag extraction
- Batch processing

**simple_fast_clustering.py** - pgvector K-means clustering:
- Adaptive cluster count: 2 clusters for ≤4 messages, up to 30 clusters (max_clusters=30) for >10k messages
- Quality grades: Poor / Fair / Good / Excellent based on `overall_quality` and `separation_ratio`
- Health monitoring and optimization recommendations

**hybrid_search.py** - Multi-modal search:
- Lexical (ts_rank_cd)
- Semantic (pgvector)
- RRF merge

**conversation_intelligence.py / message_intelligence.py / insights_extractor.py** - Analysis:
- Batch insights
- Pattern recognition
- Trend analysis

**chatgpt_parser.py** - Production ChatGPT import:
- Reads original timestamps from `create_time`
- Handles any size dataset with memory-efficient streaming

**kb_edge_builder.py** - Knowledge graph edge builder:
- Blended edge weights: 70% cosine similarity, 20% IDF-weighted tag overlap, 10% same-conversation bonus
- Pre-computes edges in `kb_edges` table for fast related-item lookup

**deep_connection_analyzer.py** - Layer-2 deep LLM edge analysis:
- On-demand analysis of edge meaning
- Adds `connection_type`, `deep_explanation`, `relationship_axis` fields to edges

**kb_suggestion_service.py** - KB-based content suggestions

**memory_prelude.py** - Session memory context building

**quick_analyzer_qdrant.py** - (removed 2026-07) - was TF-IDF + Qdrant analysis

## Knowledge Graph / KB Edge System

The knowledge graph is built in two layers:

### Layer 1: Batch-Computed Edges (`kb_edge_builder.py`)

- Computes edges between all message pairs using blended similarity weights
- **Weights**: 70% cosine similarity (pgvector), 20% IDF-weighted tag overlap, 10% same-conversation bonus
- Stores results in the `kb_edges` table
- Used for fast related-item lookup without any LLM calls
- Triggered incrementally via `POST /api/kb/build-edges`

### Layer 2: Deep LLM Analysis (`deep_connection_analyzer.py`)

- On-demand analysis of specific edges using an LLM
- Adds semantic fields to existing edges: `connection_type`, `deep_explanation`, `relationship_axis`
- Used when a user wants to understand _why_ two items are connected
- Does not replace Layer 1 — augments it

### KB Edges Table

```sql
kb_edges (
    source_id,          -- message UUID
    target_id,          -- message UUID
    weight,             -- blended similarity score
    connection_type,    -- populated by Layer 2 (nullable)
    deep_explanation,   -- populated by Layer 2 (nullable)
    relationship_axis   -- populated by Layer 2 (nullable)
)
```

## Clustering System

**Module**: `apps/simple_fast_clustering.py`

- Algorithm: pgvector K-means
- Adaptive cluster count:
  - ≤4 messages: 2 clusters (minimum)
  - >10,000 messages: 30 clusters (maximum, `max_clusters=30`)
  - In between: scales proportionally
- Quality grades based on `overall_quality` score and `separation_ratio`:
  - Poor (< 0.25)
  - Fair (0.25–0.5)
  - Good (0.5–0.75)
  - Excellent (≥ 0.75)

## Search System

**Module**: `apps/hybrid_search.py`

Supported `search_type` values:
- `hybrid` — lexical ts_rank_cd + semantic pgvector + RRF merge (recommended)
- `quick` — fast database text search with TF-IDF vectors
- `lexical` — full-text search only (ts_rank_cd)
- `qdrant` — Qdrant vector database search

## When to Use Which?

### Use Clean Architecture When:
- Stable, well-defined operations
- Need extensive testing
- Core business logic
- CRUD operations
- High reliability required

### Use Simple Modules When:
- Experimental features
- ML/Analytics prototypes
- Frequent algorithm changes
- Speed over structure
- Can refactor later

## Development Workflow

### Adding a New CRUD Feature

1. Create entity in `domain/entities/`
2. ~~Define repository interface in `domain/repositories/`~~ — repository
   layer removed 2026-07; persist via the ORM models in root `models.py`
3. ~~Implement repository in `infrastructure/database/repositories/`~~ —
   same: use `models.py` directly, there is no repository layer
4. Create use case in `application/use_cases/`
5. Add controller in `presentation/controllers/`
6. Register route in `main.py`

### Adding a New Analytics Feature

1. Create module in `apps/new_feature.py`
2. Add endpoint in `routes/analytics/`
3. Import and use directly
4. Iterate quickly
5. Migrate to Clean Arch if it becomes core

## Future Considerations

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

## Notes

- **middleware/** was removed (duplicate of presentation/middleware/)
- **Resilience patterns** added December 2024
- **Hybrid approach** formalized December 2024
- **KB Edge System** added: two-layer knowledge graph with batch-computed edges and on-demand LLM analysis
- **YAGNI principle**: Don't over-engineer, add structure when needed

---

**Remember**: Perfect architecture is the enemy of shipping. This hybrid approach lets us move fast while keeping critical parts solid.
