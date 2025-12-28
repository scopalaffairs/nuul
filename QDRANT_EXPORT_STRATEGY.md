# Qdrant Export Strategy

## 🏗️ Architecture Decision (Final)

```
┌─────────────────────────────────────────────────────────────┐
│                     ARCHITECTURE                             │
├─────────────────────────────────────────────────────────────┤
│                                                              │
│  pgvector (PostgreSQL)          Qdrant                      │
│  ═══════════════════              ═════                      │
│                                                              │
│  ✅ Source of Truth              ✅ Curated Semantic Space   │
│  ✅ ALL data (100%)              ✅ High-signal only         │
│  ✅ Background processing        ✅ UI search/exploration    │
│  ✅ Batch jobs                   ✅ Fast, quality results    │
│  ✅ Completeness                 ✅ Denkraum                 │
│                                                              │
│           │                              ▲                   │
│           │                              │                   │
│           └──────── ONE-WAY ─────────────┘                   │
│                   EXPORT ONLY                                │
│              (curated, manual/scheduled)                     │
│                                                              │
└─────────────────────────────────────────────────────────────┘

CRITICAL CONSTRAINTS:
✅ Qdrant NEVER reads directly from Postgres
✅ pgvector exports curated results to Qdrant
✅ NO bidirectional dependencies
✅ NO automatic mirroring of all messages
✅ NO live sync
```

## 📊 Collection Semantic Roles

### 1. `agentic_dynamic_knowledge` (Primary UI Search)

**Purpose**: General semantic search, exploration, content discovery

**Content**: High-signal user messages
- User messages only (no system noise)
- Minimum 50 characters
- Has classifications/tags OR substantial (>200 chars)
- Filtered out: greetings, acknowledgments, generic phrases

**Vector Type**: OpenAI Embeddings (1536 dim) from pgvector

**Use Cases**:
- UI search bar
- "Find similar" functionality
- Content exploration
- Semantic queries

**Export Frequency**: Weekly batch or on-demand

**Current Stats**: ~24k vectors (high quality, curated)

---

### 2. `production_knowledge_clusters` (Topic Navigation)

**Purpose**: Cluster-based navigation, topic exploration

**Content**: Cluster centers with metadata
- Pre-computed cluster centroids
- Top terms per cluster
- Representative messages
- Cluster labels/themes

**Vector Type**: Cluster center embeddings (TF-IDF or hybrid)

**Use Cases**:
- "Browse by topic" UI
- Cluster exploration
- Theme discovery
- Content organization overview

**Export Frequency**: After clustering analysis (weekly/monthly)

**Current Stats**: ~200 clusters

---

### 3. `knowledge_graph` (Cross-Domain Exploration)

**Purpose**: Concept relationships, domain bridging

**Content**: Graph nodes with embeddings
- Concepts extracted from messages
- Cross-domain connections
- Relationship metadata
- Importance scores

**Vector Type**: Sentence-Transformers (384 dim)

**Use Cases**:
- "Related concepts" suggestions
- Cross-domain discovery
- Knowledge graph visualization
- Relationship exploration

**Export Frequency**: After graph analysis (on-demand)

**Current Stats**: 0 (to be populated)

---

### 4. `conversation_memory` (Assistant Insights)

**Purpose**: Conversation context, assistant reflections

**Content**: Valuable assistant responses
- Insight-rich responses
- Pattern observations
- Summaries and analyses
- Reflections on connections

**Filter Criteria**:
- Assistant messages only
- Minimum 100 characters
- Contains keywords: insight, pattern, connection, analysis, summary

**Vector Type**: OpenAI Embeddings (1536 dim)

**Use Cases**:
- "What has the assistant learned?" queries
- Pattern discovery
- Insight retrieval
- Meta-conversation analysis

**Export Frequency**: Weekly batch

**Current Stats**: 0 (to be populated)

---

## 🔧 Export Service Implementation

### Core Components

```
api/infrastructure/export_services/
├── qdrant_export_service.py    # Main export logic
└── __init__.py                  # Public API

api/scripts/
└── export_to_qdrant.py         # CLI tool for manual exports

api/routes/analytics/
└── qdrant_export.py            # API endpoints for exports
```

### Semantic Filters

**High-Signal Message Filter** (`SemanticFilter.is_high_signal_message`):
- ✅ User messages (role == "user")
- ✅ Substantial content (>50 chars)
- ✅ Has classification OR >200 chars
- ❌ Generic greetings (<100 chars)
- ❌ Acknowledgments ("ok", "thanks")

**Assistant Reflection Filter** (`SemanticFilter.is_assistant_reflection`):
- ✅ Assistant messages (role == "assistant")
- ✅ Substantial content (>100 chars)
- ✅ Contains insight keywords
- ❌ Simple responses
- ❌ Generic acknowledgments

### Export Operations

**1. High-Signal Messages** (`export_high_signal_messages`):
```python
# Export recent high-signal messages
stats = await service.export_high_signal_messages(
    collection="agentic_dynamic_knowledge",
    limit=1000,
    since=datetime.now() - timedelta(days=7)
)
```

**2. Assistant Reflections** (`export_assistant_reflections`):
```python
# Export valuable assistant insights
stats = await service.export_assistant_reflections(
    collection="conversation_memory",
    limit=500
)
```

**3. Cluster Centers** (`export_cluster_centers`):
```python
# Export pre-computed clusters
stats = await service.export_cluster_centers(
    collection="production_knowledge_clusters",
    cluster_data=clustering_results
)
```

**4. Knowledge Graph Nodes** (`export_knowledge_graph_nodes`):
```python
# Export graph nodes
stats = await service.export_knowledge_graph_nodes(
    collection="knowledge_graph",
    nodes=graph_nodes
)
```

## 🚀 Usage Guide

### CLI Tool (Recommended for Manual/Scheduled Exports)

```bash
# Export recent high-signal messages (last 7 days)
python api/scripts/export_to_qdrant.py --type messages --days 7

# Export all high-signal messages (full refresh)
python api/scripts/export_to_qdrant.py --type messages --all

# Export assistant reflections
python api/scripts/export_to_qdrant.py --type reflections --limit 500

# Full refresh of all collections
python api/scripts/export_to_qdrant.py --full-refresh

# Check collection status
python api/scripts/export_to_qdrant.py --status
```

### API Endpoints (For Programmatic Triggers)

```bash
# Trigger message export (sync)
curl -X POST http://localhost:8000/api/analytics/qdrant-export/trigger \
  -H "Content-Type: application/json" \
  -d '{"export_type": "messages", "days": 7, "limit": 1000}'

# Trigger in background
curl -X POST http://localhost:8000/api/analytics/qdrant-export/trigger \
  -H "Content-Type: application/json" \
  -d '{"export_type": "full_refresh", "background": true}'

# Check status
curl http://localhost:8000/api/analytics/qdrant-export/status

# Get collection info
curl http://localhost:8000/api/analytics/qdrant-export/collections/agentic_dynamic_knowledge
```

### Programmatic Usage

```python
from infrastructure.export_services import (
    QdrantExportService,
    export_latest_high_signal_messages,
    refresh_all_curated_exports
)

# Quick export of recent messages
stats = await export_latest_high_signal_messages(
    qdrant_client,
    db_session,
    days=7,
    limit=1000
)

# Full refresh
results = await refresh_all_curated_exports(
    qdrant_client,
    db_session
)
```

## 📅 Recommended Export Schedule

### Weekly Batch (Automated via Cron/Scheduler)

```bash
# Every Sunday at 2 AM - export week's high-signal messages
0 2 * * 0 cd /app && python scripts/export_to_qdrant.py --type messages --days 7 --limit 2000

# Every Sunday at 3 AM - export assistant reflections
0 3 * * 0 cd /app && python scripts/export_to_qdrant.py --type reflections --limit 500
```

### Monthly Refresh

```bash
# First day of month - full refresh
0 4 1 * * cd /app && python scripts/export_to_qdrant.py --full-refresh
```

### On-Demand Exports

- After clustering analysis → Export cluster centers
- After graph analysis → Export graph nodes
- User request → Export specific content
- Quality check → Full refresh

## 🎯 Quality Metrics

### Export Success Indicators

```python
@dataclass
class ExportStats:
    collection: str
    exported_count: int      # Successfully exported
    skipped_count: int       # Filtered out (not high-signal)
    error_count: int         # Failed exports
    duration_seconds: float  # Export time
    timestamp: datetime      # When exported
```

**Healthy Export**:
- ✅ `exported_count` > 0
- ✅ `error_count` == 0
- ✅ `skipped_count / total` < 0.8 (not too aggressive filtering)
- ✅ `duration_seconds` < 60 (for 1k messages)

**Warning Signs**:
- ⚠️  `exported_count` == 0 (too aggressive filter?)
- ⚠️  `error_count` > 0 (connection issues?)
- ⚠️  `skipped_count` >> `exported_count` (filter too strict?)

### Collection Health Check

```bash
# Check all collection stats
python api/scripts/export_to_qdrant.py --status

# Expected output:
# agentic_dynamic_knowledge:  23,998 points ✅
# production_knowledge_clusters: 200 points ✅
# knowledge_graph: 0 points (empty, waiting for graph analysis)
# conversation_memory: 0 points (empty, waiting for export)
```

## 🛡️ Stability Guarantees

### What We DON'T Do (By Design)

❌ **No Automatic Mirroring**
- Every message in Postgres does NOT automatically go to Qdrant
- Only curated, high-signal content

❌ **No Live Sync**
- No triggers on message insert
- No real-time synchronization
- Batch exports only (manual/scheduled)

❌ **No Bidirectional Dependencies**
- Qdrant never writes back to Postgres
- Qdrant never reads directly from Postgres
- One-way flow: pgvector → Qdrant

❌ **No Re-Design of Existing Jobs**
- Clustering continues to use pgvector
- Classification continues to use pgvector
- Background jobs untouched

### What We DO (Guaranteed)

✅ **Curated Quality**
- Only high-signal content enters Qdrant
- Semantic filters ensure relevance
- Manual approval for export rules

✅ **Isolated Export**
- Export service is self-contained
- No changes to existing search paths
- UI search remains Qdrant-first

✅ **Clear Ownership**
- pgvector = Source of truth
- Qdrant = Derived, curated view
- No confusion about data authority

✅ **Stability First**
- No breaking changes
- Backwards compatible
- Incremental additions only

## 🔍 Monitoring & Debugging

### Check Export History

```python
# View recent exports
stats = await service.get_export_status()
print(stats)

# Output:
# {
#   "collections": {
#     "agentic_dynamic_knowledge": {
#       "points_count": 23998,
#       "status": "green"
#     },
#     ...
#   },
#   "architecture": "pgvector → Qdrant (one-way curated export)"
# }
```

### Debug Failed Exports

```bash
# Run with verbose logging
python scripts/export_to_qdrant.py --type messages --days 1 --verbose

# Check Qdrant logs
docker-compose logs qdrant | grep ERROR

# Check Postgres connection
docker-compose exec postgres psql -U agent -d agentic -c "SELECT COUNT(*) FROM messages WHERE embedding IS NOT NULL;"
```

### Verify Export Quality

```python
# Sample random exported points
points = await qdrant.search(
    collection_name="agentic_dynamic_knowledge",
    query_vector=[0.1] * 1536,  # Random vector
    limit=10
)

# Check payloads
for point in points:
    print(f"Content: {point.payload['content'][:100]}...")
    print(f"Tags: {point.payload.get('tags', [])}")
    print(f"Type: {point.payload['type']}")
    print("---")
```

## 📝 Summary

**Architecture**: pgvector (complete) → Qdrant (curated)

**Collections**:
1. `agentic_dynamic_knowledge` - UI search, high-signal messages
2. `production_knowledge_clusters` - Topic exploration, clusters
3. `knowledge_graph` - Cross-domain concepts (future)
4. `conversation_memory` - Assistant insights (future)

**Export Tools**:
- CLI: `scripts/export_to_qdrant.py`
- API: `/api/analytics/qdrant-export/*`
- Service: `QdrantExportService`

**Guarantees**:
- ✅ No automatic mirroring
- ✅ No live sync
- ✅ One-way flow only
- ✅ Curated, high-quality
- ✅ Stable, isolated

**Philosophy**: Qdrant is a **Denkraum** (thinking space) for exploration, not a mirror. pgvector is the **source of truth** for completeness.
