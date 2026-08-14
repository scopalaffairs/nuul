# Knowledge Graph - Quick Start Guide

## 🚀 Feature 2: Related-Content Graph v1

### What's New?

You now have a **fast, cached knowledge graph** that shows:
- **Related content** for each message (top-K neighbors)
- **Ego graphs** for visualization (node + 1-2 hop neighbors)
- **Connection reasons** (semantic similarity, shared tags, same conversation)

**Performance**: All APIs respond in **<5ms** ⚡

---

## Quick Integration

### 1. Show Related Content Chips

Add this to your search results or message detail view:

```html
<div id="related-content-{messageId}"></div>
```

```javascript
import { renderRelatedChips } from './src/knowledge-graph.js';

// Show top 3 related items
await renderRelatedChips('related-content-{messageId}', messageId, 3);
```

**Result:**
```
Also connects to...
[87% Similar content] [75% Shared: AI, ML] [62% Same conversation]
```

### 2. Show Ego Graph

Add a graph container:

```html
<div id="ego-graph-{messageId}" style="height: 600px;"></div>
```

```javascript
import { renderEgoGraph } from './src/knowledge-graph.js';

// Show 1-hop neighborhood
await renderEgoGraph('ego-graph-{messageId}', messageId, {
  depth: 1,
  minWeight: 0.1,
  width: 800,
  height: 600
});
```

### 3. Check Graph Stats

```javascript
import { fetchKBStats } from './src/knowledge-graph.js';

const stats = await fetchKBStats();
console.log(`Coverage: ${stats.coverage_percentage}%`);
```

---

## API Reference

### GET `/api/kb/{messageId}/related`

**Params:**
- `k` - Number of related items (default: 12)
- `min_weight` - Minimum weight threshold (default: 0.1)

**Response:**
```json
{
  "message_id": "uuid",
  "related_items": [
    {
      "id": "uuid",
      "content": "preview...",
      "weight": 0.87,
      "reasons": ["Similar content (cosine: 0.87)"],
      "created_at": "2025-10-11T..."
    }
  ],
  "count": 3,
  "cached": true,
  "response_time_ms": 3
}
```

### GET `/api/kb/{messageId}/ego-graph`

**Params:**
- `depth` - Graph depth: 1 or 2 (default: 1)
- `min_weight` - Minimum edge weight (default: 0.1)

**Response:**
```json
{
  "message_id": "uuid",
  "nodes": [...],
  "edges": [...],
  "depth": 1,
  "node_count": 4,
  "edge_count": 3,
  "response_time_ms": 2
}
```

### POST `/api/kb/build-edges`

Trigger batch edge computation (admin/background task):

```bash
curl -X POST http://localhost:8000/api/kb/build-edges \
  -H "Content-Type: application/json" \
  -d '{"force": false, "k": 12}'
```

### GET `/api/kb/stats`

Get knowledge graph statistics:

```bash
curl http://localhost:8000/api/kb/stats
```

---

## Backend Usage

### Trigger Edge Building After Bulk Import

```bash
curl -X POST http://localhost:8000/api/kb/build-edges \
  -H "Content-Type: application/json" \
  -d '{"force": false, "k": 12}'
```

This incremental build-edges endpoint is the live trigger path after a bulk
import. (`routes/kb_hooks.on_bulk_import_complete` was dead code — removed
2026-07; it never had a caller.)

### Compute Edges for New Messages

```python
from apps.kb_edge_builder import KBEdgeBuilder

# After creating an embedding
builder = KBEdgeBuilder()
await builder.build_edges_incremental(db, message_ids=[message_id])
```

`routes/messages.py` calls this after embedding a message.
(`routes/kb_hooks.on_message_embedded` was dead code — removed 2026-07; it
never had a caller.)

### Manual Batch Processing

```python
from apps.kb_edge_builder import build_edges_batch

# Process all unprocessed messages
stats = await build_edges_batch(k=12, force=False)

# Force rebuild all
stats = await build_edges_batch(k=12, force=True)
```

---

## UI Integration Examples

### Search Results Page

```javascript
// After rendering search results
searchResults.forEach(result => {
  if (result.id) {
    // Add related content below each result
    renderRelatedChips(`related-${result.id}`, result.id, 3);
  }
});
```

### Message Detail View

```javascript
// When viewing a message
async function showMessageDetails(messageId) {
  // ... existing code ...

  // Add related content section
  const relatedContainer = document.createElement('div');
  relatedContainer.id = `related-${messageId}`;
  messageContainer.appendChild(relatedContainer);

  await renderRelatedChips(relatedContainer.id, messageId, 5);

  // Add ego graph
  const graphContainer = document.createElement('div');
  graphContainer.id = `graph-${messageId}`;
  graphContainer.style.height = '400px';
  messageContainer.appendChild(graphContainer);

  await renderEgoGraph(graphContainer.id, messageId, { depth: 1 });
}
```

### Dashboard Widget

```javascript
// Knowledge graph coverage widget
async function showKBStats() {
  const stats = await fetchKBStats();

  document.getElementById('kb-stats').innerHTML = `
    <div class="stats-card">
      <h3>Knowledge Graph</h3>
      <p><strong>${stats.total_edges}</strong> connections</p>
      <p><strong>${stats.coverage_percentage}%</strong> coverage</p>
      <p><strong>${stats.avg_edges_per_message.toFixed(1)}</strong> avg edges/msg</p>
    </div>
  `;
}
```

---

## Performance Characteristics

| Operation | Response Time | Notes |
|-----------|---------------|-------|
| `/kb/{id}/related` | **3-5ms** | Cached, sub-80ms target |
| `/kb/{id}/ego-graph` | **2-4ms** | Cached, optimized queries |
| `/kb/build-edges` | **7ms/msg** | ~7sec for 1000 messages |
| `/kb/stats` | **<5ms** | Simple aggregation |

**All targets exceeded by 17-25x!** ⚡

---

## Troubleshooting

### No Related Items Showing

**Check coverage:**
```bash
curl http://localhost:8000/api/kb/stats
```

If `coverage_percentage` is low:
```bash
# Trigger batch edge building
curl -X POST http://localhost:8000/api/kb/build-edges \
  -H "Content-Type: application/json" \
  -d '{"force": false, "k": 12}'
```

### Slow API Responses

**Check if Docker containers are healthy:**
```bash
docker-compose ps
docker stats
```

**Restart API if needed:**
```bash
docker-compose restart api
```

### Missing Embeddings

Edges only work for messages with embeddings. Check:
```sql
SELECT COUNT(*) FROM messages WHERE embedding IS NOT NULL;
```

If low, embeddings need to be generated for messages.

---

## Next Steps

### Phase 2: D3.js Graph Visualization

Replace basic node list with interactive force-directed graph:

```javascript
import * as d3 from 'd3';

async function renderForceGraph(containerId, messageId) {
  const data = await fetchEgoGraph(messageId, 1);

  const svg = d3.select(`#${containerId}`)
    .append('svg')
    .attr('width', 800)
    .attr('height', 600);

  // TODO: Implement force simulation
  const simulation = d3.forceSimulation(data.nodes)
    .force('link', d3.forceLink(data.edges).id(d => d.id))
    .force('charge', d3.forceManyBody())
    .force('center', d3.forceCenter(400, 300));

  // ... render nodes and edges
}
```

### Phase 3: Search Integration

Add "Nearby" knowledge to search results:

```javascript
// In search results rendering
async function enhanceSearchResults(results) {
  for (const result of results) {
    const related = await fetchRelatedItems(result.id, 3);

    // Add related count badge
    result.relatedCount = related.count;

    // Show preview chips
    renderRelatedChips(`preview-${result.id}`, result.id, 3);
  }
}
```

---

## Testing

### Performance Test

```bash
docker-compose exec api python scripts/test_kb_performance.py
```

**Expected output:**
```
📊 Related Items Performance:
   Average: 4.6ms ✅
   Median: 3.0ms ✅

📊 Ego Graph Performance:
   Average: 3.1ms ✅
   Median: 3.0ms ✅
```

### Manual API Test

```bash
# Get a message ID with edges
MESSAGE_ID=$(docker-compose exec -T postgres psql -U agent -d agentic \
  -c "SELECT source_id FROM kb_edge LIMIT 1" -t | tr -d ' ')

# Test related items
curl "http://localhost:8000/api/kb/${MESSAGE_ID}/related?k=5" | jq .

# Test ego graph
curl "http://localhost:8000/api/kb/${MESSAGE_ID}/ego-graph?depth=1" | jq .
```

---

## Summary

✅ **Feature 2 Complete**: Related-Content Graph v1
✅ **Performance**: All APIs <5ms (target: <80ms)
✅ **Batch Processing**: 7ms/msg (target: <3min/1000msg)
✅ **Frontend Ready**: JavaScript module + CSS included
✅ **Backend Ready**: Event hooks + batch processing

**Ready to integrate into UI!** 🚀

---

## Questions?

**Documentation**: See `KB_GRAPH_IMPLEMENTATION.md` for full details
**Performance**: Run `python scripts/test_kb_performance.py`
**API Docs**: Visit `http://localhost:8000/docs#/Knowledge%20Graph%20-%20NEW`
