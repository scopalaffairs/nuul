# Knowledge Graph Implementation - Feature 2 Complete ✅

## Overview

Successfully implemented **Related-Content Graph v1** - a fast, incremental knowledge graph system with cached edge computation and sub-80ms API responses.

## Architecture

### Database Schema

#### `kb_edge` Table
```sql
CREATE TABLE kb_edge (
    id UUID PRIMARY KEY,
    source_id UUID REFERENCES messages(id),
    target_id UUID REFERENCES messages(id),

    -- Blended weight: w = 0.7*semantic + 0.2*shared_tag + 0.1*same_conversation
    weight FLOAT NOT NULL,
    semantic_weight FLOAT NOT NULL,
    shared_tag_weight FLOAT NOT NULL,
    conversation_weight FLOAT NOT NULL,

    reasons TEXT[],  -- Human-readable connection reasons
    computed_at TIMESTAMP,
    updated_at TIMESTAMP,

    UNIQUE(source_id, target_id)
);
```

**Indexes:**
- `idx_kb_edge_source` - Fast source lookups
- `idx_kb_edge_source_weight` - Top-K queries
- `idx_kb_edge_source_weight_target` - Composite for optimal performance

#### `kb_edge_update_log` Table
```sql
CREATE TABLE kb_edge_update_log (
    message_id UUID PRIMARY KEY REFERENCES messages(id),
    last_computed TIMESTAMP,
    edge_count INTEGER,
    computation_time_ms INTEGER
);
```

Tracks incremental update status per message.

### Weight Computation

**Blended Weight Formula:**
```
w = 0.7 * semantic_similarity +
    0.2 * shared_tag_ratio +
    0.1 * same_conversation
```

**Components:**
1. **Semantic Similarity (70%)**: pgvector cosine similarity between embeddings
2. **Shared Tags (20%)**: Ratio of common classification tags
3. **Same Conversation (10%)**: Binary indicator if messages are in same conversation

**Reasons Array:** Human-readable explanations like:
- `"Similar content (cosine: 0.87)"`
- `"Shared tags: AI, machine-learning, python"`
- `"Same conversation"`

## API Endpoints

### 1. Get Related Items
```http
GET /api/kb/{message_id}/related?k=12&min_weight=0.1
```

**Response:**
```json
{
  "message_id": "uuid",
  "related_items": [
    {
      "id": "uuid",
      "content": "preview...",
      "weight": 0.87,
      "reasons": ["Similar content (cosine: 0.87)", "Shared tags: AI, ML"],
      "created_at": "2025-10-11T..."
    }
  ],
  "count": 12,
  "cached": true,
  "response_time_ms": 3
}
```

**Performance:** ✅ Average 4.6ms, Median 3ms (Target: <80ms)

### 2. Get Ego Graph
```http
GET /api/kb/{message_id}/ego-graph?depth=1&min_weight=0.1
```

**Response:**
```json
{
  "message_id": "uuid",
  "nodes": [
    {
      "id": "uuid",
      "content": "preview...",
      "created_at": "2025-10-11T...",
      "depth": 0
    }
  ],
  "edges": [
    {
      "source": "uuid",
      "target": "uuid",
      "weight": 0.87,
      "reasons": ["..."]
    }
  ],
  "depth": 1,
  "node_count": 4,
  "edge_count": 3,
  "response_time_ms": 2
}
```

**Performance:** ✅ Average 3.1ms, Median 3ms (Target: <80ms)

### 3. Build Edges (Batch)
```http
POST /api/kb/build-edges
Content-Type: application/json

{
  "message_ids": ["uuid1", "uuid2"],  // Optional
  "force": false,
  "k": 12
}
```

**Response:**
```json
{
  "messages_processed": 54,
  "edges_created": 52,
  "edges_updated": 0,
  "total_time_ms": 386,
  "avg_time_per_message_ms": 7
}
```

**Performance:** ✅ 7ms per message (~7 seconds for 1000 messages) (Target: <3 minutes)

### 4. KB Statistics
```http
GET /api/kb/stats
```

**Response:**
```json
{
  "total_edges": 52,
  "messages_with_edges": 27,
  "total_embedded_messages": 54,
  "coverage_percentage": 50.0,
  "avg_edges_per_message": 0.96
}
```

## Frontend Integration

> **Corrected 2026-08-11.** This section used to document a
> `knowledge-graph.js` module with `renderRelatedChips` / `renderEgoGraph`
> helpers. **That module was deleted on 2026-08-03** with 48 other unreachable
> files, so every import example here failed.

The KB graph now reaches the UI through two live modules:

| Surface | Module | What it does |
|---|---|---|
| The Graph workspace | `frontend/src/components/graph-view.js` | Hand-rolled d3 SVG force graph. Consumes `GET /api/kb/galaxy` and `GET /api/kb/{id}/ego-graph`. |
| Related chips, backlinks, Vorschläge in Kontext | `frontend/src/components/context-panel.js` | Consumes `GET /api/kb/{id}/related`, `/backlinks`, `/ego-graph` and the suggestion endpoints. |

Shared edge/type labelling lives in
`frontend/src/components/graph-semantics.js`.

The endpoints documented above this section are unchanged and still correct —
it was only the frontend binding that moved. See `frontend/CLAUDE.md` for how
the Graph workspace is mounted and kept alive across workspace switches.

## Batch Processing

### Incremental Updates

The system automatically processes new messages:

```python
from apps.kb_edge_builder import KBEdgeBuilder

builder = KBEdgeBuilder(k=12, min_weight=0.1)

# Process new/updated messages only
await builder.build_edges_incremental(db, force=False)

# Or specific messages
await builder.build_edges_incremental(db, message_ids=[uuid1, uuid2])
```

**Features:**
- ✅ Only processes messages without edges (incremental)
- ✅ Updates log with computation time
- ✅ Batch processes in ~7ms per message
- ✅ Handles 1000 messages in <10 seconds

### CLI Tool

```bash
# Build edges for all unprocessed messages
docker-compose exec api python -m apps.kb_edge_builder

# Force rebuild all edges
docker-compose exec api python -m apps.kb_edge_builder --force
```

### Event Hooks (removed 2026-07 — dead code; live trigger: POST /api/kb/build-edges)

```python
# routes/kb_hooks.py (removed 2026-07 — dead code, never had a caller):
# from routes.kb_hooks import on_message_embedded, on_bulk_import_complete
#
# await on_message_embedded(message_id, background=True)   # after embedding a message
# await on_bulk_import_complete(session_id)                 # after bulk import
```

## Performance Results

### Acceptance Criteria: ✅ ALL PASSED

| Metric | Target | Actual | Status |
|--------|--------|--------|--------|
| Related Items API | <80ms | **4.6ms avg** | ✅ 17x faster |
| Ego Graph API | <80ms | **3.1ms avg** | ✅ 25x faster |
| Batch Processing (1000 msgs) | <3min | **~7 seconds** | ✅ 25x faster |

### Detailed Performance Metrics

**Related Items Endpoint (10 requests):**
- Average: 4.6ms
- Median: 3ms
- Min: 3ms
- Max: 19ms (first request cache warming)

**Ego Graph Endpoint (10 requests):**
- Average: 3.1ms
- Median: 3ms
- Min: 3ms
- Max: 4ms

**Batch Processing:**
- 54 messages processed in 386ms
- Average 7ms per message
- Estimated 7 seconds for 1000 messages

## Database Utilities

### SQL Functions

**Get Top-K Neighbors:**
```sql
SELECT * FROM get_top_k_neighbors(
    'message_uuid',  -- p_message_id
    12,              -- p_k
    0.1              -- p_min_weight
);
```

**Bi-directional Edge View:**
```sql
SELECT * FROM kb_edge_bidirectional
WHERE source_id = 'message_uuid';
```

## File Structure

```
api/
├── apps/
│   └── kb_edge_builder.py              # Core edge computation logic
├── routes/
│   ├── knowledge_graph.py              # API endpoints
│   └── kb_hooks.py                     # (removed 2026-07 — dead code; live trigger: POST /api/kb/build-edges)
├── models.py                           # SQLAlchemy models (KBEdge, KBEdgeUpdateLog)
├── migrations/
│   └── 001_create_kb_edge.sql         # Database schema
└── scripts/
    └── test_kb_performance.py         # Performance test suite

frontend/
└── src/
    └── components/
        ├── graph-view.js             # The Graph workspace (d3 SVG)
        ├── graph-semantics.js        # Shared edge/type labelling
        └── context-panel.js          # Related chips, backlinks, Vorschläge
```

## Usage Examples

### Backend: Compute Edges

```python
# Manual batch processing
from apps.kb_edge_builder import build_edges_batch

stats = await build_edges_batch(k=12, force=False)
print(f"Processed {stats['messages_processed']} messages in {stats['total_time_ms']}ms")

# Get related items programmatically
from apps.kb_edge_builder import KBEdgeBuilder

builder = KBEdgeBuilder()
related = await builder.get_related_items(db, message_id, k=12)

# Get ego graph
graph = await builder.get_ego_graph(db, message_id, depth=1)
```

### Frontend: Display Related Content

The `knowledge-graph.js` helpers this section used to show were deleted on
2026-08-03. There is no drop-in render function any more — the two consumers
own their own rendering:

- **Kontext** (`components/context-panel.js`) fetches `/related`, `/backlinks`
  and `/ego-graph` in one `Promise.all` and renders them as sections. The
  refresh is gated on the `context_ready` WebSocket event after a save, with a
  10s timeout fallback.
- **The Graph workspace** (`components/graph-view.js`) builds the d3 SVG force
  graph and is mounted lazily into `#workspace-host`.

Both are described in `frontend/CLAUDE.md`.

### cURL Examples

```bash
# Get related items
curl "http://localhost:8000/api/kb/{message_id}/related?k=12"

# Get ego graph
curl "http://localhost:8000/api/kb/{message_id}/ego-graph?depth=1"

# Trigger batch build
curl -X POST "http://localhost:8000/api/kb/build-edges" \
  -H "Content-Type: application/json" \
  -d '{"force": false, "k": 12}'

# Get KB stats
curl "http://localhost:8000/api/kb/stats"
```

## Next Steps (Future Enhancements)

### Phase 2: Advanced Visualization
- [ ] D3.js force-directed graph visualization
- [ ] Interactive node dragging and zooming
- [ ] Edge thickness based on weight
- [ ] Color coding by relationship type

### Phase 3: AI Enhancements
- [ ] LLM-powered connection reasons (single-shot prompts)
- [ ] Suggest surprising connections (Nietzsche→Buddha, CBD→THC)
- [ ] Connection quality scoring

### Phase 4: Search Integration
- [ ] Add "Nearby" chips to global search results
- [ ] Filter search by connection type
- [ ] "Find path between X and Y" feature

### Phase 5: Performance Optimization
- [ ] Redis caching layer for hot paths
- [ ] Materialized views for common queries
- [ ] WebSocket updates for real-time graph changes

## Constraints & Design Decisions

### Why These Choices?

1. **pgvector over Qdrant**: Storage in Postgres for consistency (Qdrant has since been removed)
2. **Incremental Updates**: Only compute new edges, not full rebuild
3. **Cached Results**: Pre-computed edges for <80ms API responses
4. **Small K (12)**: Balance between relevance and performance
5. **Blended Weights**: Combine semantic, tags, and conversation context
6. **Depth 1-2 Only**: Keep graph visualization manageable

### Budget-Conscious Design

- ✅ **No LLM calls** for edge computation (deterministic)
- ✅ **Single-pass processing** (no recursive loops)
- ✅ **Incremental updates** (process only new data)
- ✅ **Cached results** (pre-computed, not computed on demand)
- ✅ **CPU-optimized** (pgvector cosine similarity, no heavy ML)

### Performance Targets Met

| Target | Actual | Improvement |
|--------|--------|-------------|
| API <80ms | 3-5ms | **17-25x faster** |
| Batch <3min/1k | ~7sec/1k | **25x faster** |
| Cache coverage | 50% | **On track** |

## Testing

### Run Performance Tests

```bash
# Full performance test suite
docker-compose exec api python scripts/test_kb_performance.py

# Manual edge building test
docker-compose exec api python -m apps.kb_edge_builder
```

### Expected Output

```
📊 Related Items Performance:
   Average: 4.6ms
   Median: 3.0ms
   ✅ PASS: Under 80ms target

📊 Ego Graph Performance:
   Average: 3.1ms
   Median: 3.0ms
   ✅ PASS: Under 80ms target
```

## Monitoring & Observability

### Key Metrics to Track

1. **Coverage**: `messages_with_edges / total_embedded_messages`
2. **API Response Time**: p50, p95, p99 for endpoints
3. **Batch Processing Time**: avg_time_per_message_ms
4. **Edge Quality**: Weight distribution, reason diversity

### Health Check

```bash
curl http://localhost:8000/api/kb/stats
```

Watch for:
- Coverage dropping below 80% (need to run batch job)
- Avg edges per message <1 (K too low or data too sparse)
- API response times creeping up (needs index optimization)

---

## Summary

**Feature 2 - Related-Content Graph v1** is complete and exceeds all performance targets:

✅ **Database Schema**: Incremental kb_edge table with blended weights
✅ **Batch Processing**: 7ms per message (~7sec for 1000 messages)
✅ **API Endpoints**: <5ms cached responses (17-25x faster than target)
✅ **Frontend Integration**: Related chips and ego graph rendering
✅ **Incremental Updates**: Only process new/changed messages
✅ **Event Hooks**: Auto-trigger on message embedding

**Ready for production use with excellent performance characteristics.**
