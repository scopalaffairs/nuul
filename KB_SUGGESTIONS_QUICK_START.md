# KB Suggestions - Quick Start Guide

## 🤖 Feature 3: LLM Connection Suggestions

### What's New?

**LLM-powered connection suggestions** with:
- **Single bounded prompt** (~370 tokens per request)
- **SHA256 caching** (idempotent, cost-effective)
- **24h rate limiting** (max 1 LLM call per message per day)
- **Human-in-the-loop** (confirm/dismiss workflow)
- **Damped weights** (×0.85 for suggested edges)

**Cost**: ~$0.0001 per suggestion (gpt-4o-mini), <$1/month typical usage

---

## Quick Integration

### 1. Generate Suggestions for a Message

```bash
curl -X POST "http://localhost:8000/api/kb/{message_id}/suggest-links" \
  -H "Content-Type: application/json" \
  -d '{
    "force": false,
    "k_neighbors": 8,
    "max_suggestions": 5,
    "create_edges": true
  }'
```

**Response:**
```json
{
  "suggestions": [
    {
      "target_id": "uuid",
      "reason": "Both explore consciousness paradoxes",
      "confidence": 0.85
    }
  ],
  "cached": false,
  "tokens_used": 373,
  "response_time_ms": 2316,
  "edges_created": 2
}
```

### 2. View Pending Suggestions

```bash
curl "http://localhost:8000/api/kb/{message_id}/pending-suggestions"
```

**Response:**
```json
{
  "pending_suggestions": [
    {
      "edge_id": "uuid",
      "target_content": "preview...",
      "weight": 0.6375,  // Damped (0.75 × 0.85)
      "reason": "Complex relationships in creative projects",
      "confidence": 0.75
    }
  ],
  "count": 1
}
```

### 3. Confirm Suggestions (Batch)

```bash
curl -X POST "http://localhost:8000/api/kb/suggestions/confirm" \
  -H "Content-Type: application/json" \
  -d '{"edge_ids": ["uuid1", "uuid2"]}'
```

**Effects:**
- ✅ Marks `confirmed: true`
- ✅ Restores full weight (0.6375 → 0.75)
- ✅ Removes from pending list

### 4. Dismiss Suggestions (Batch)

```bash
curl -X POST "http://localhost:8000/api/kb/suggestions/dismiss" \
  -H "Content-Type: application/json" \
  -d '{"edge_ids": ["uuid3"]}'
```

---

## Frontend Integration

### Render Suggestion Review UI

```html
<div id="suggestion-review-{messageId}"></div>
```

```javascript
import { renderSuggestionReview } from './src/kb-suggestions.js';

// Render review interface with batch actions
await renderSuggestionReview('suggestion-review-{messageId}', messageId);
```

**UI Includes:**
- ✅ Checkboxes for batch selection
- ✅ Confidence badges
- ✅ Connection reasons
- ✅ Target message previews
- ✅ Batch confirm/dismiss buttons

### Generate Suggestions Button

```javascript
import { suggestLinks } from './src/kb-suggestions.js';

async function onGenerateSuggestions(messageId) {
  const btn = document.getElementById('generate-btn');
  btn.disabled = true;
  btn.textContent = 'Generating...';

  try {
    const result = await suggestLinks(messageId, {
      force: false,
      maxSuggestions: 5
    });

    if (result.rate_limited) {
      alert(result.message);
    } else if (result.cached) {
      console.log('Cache hit - no LLM cost!');
    } else {
      console.log(`Generated ${result.suggestions.length} suggestions (${result.tokens_used} tokens)`);
    }

    // Refresh UI
    await renderSuggestionReview('review-container', messageId);
  } finally {
    btn.disabled = false;
    btn.textContent = 'Generate Suggestions';
  }
}
```

### Show Suggestion Stats

```javascript
import { renderSuggestionStats } from './src/kb-suggestions.js';

await renderSuggestionStats('stats-container');
```

**Displays:**
- Total suggested
- Total confirmed
- Total pending
- Confirmation rate
- Cache stats
- Token usage

---

## API Reference

### POST `/api/kb/{message_id}/suggest-links`

**Body:**
```json
{
  "force": false,              // Bypass 24h rate limit
  "k_neighbors": 8,            // Top-K neighbors to consider
  "max_suggestions": 5,        // Max suggestions (1-10)
  "create_edges": true         // Auto-create suggested edges
}
```

**Response Fields:**
- `suggestions`: Array of {target_id, reason, confidence}
- `cached`: Boolean (true if cache hit)
- `cache_key`: SHA256 hash of input
- `rate_limited`: Boolean (true if blocked by 24h limit)
- `tokens_used`: Token count (if LLM called)
- `edges_created`: Number of edges created
- `edge_ids`: Created edge IDs

### GET `/api/kb/{message_id}/pending-suggestions`

Returns unconfirmed suggestions for a message.

### POST `/api/kb/suggestions/confirm`

**Body:** `{"edge_ids": ["uuid1", "uuid2"]}`

Batch confirm suggestions.

### POST `/api/kb/suggestions/dismiss`

**Body:** `{"edge_ids": ["uuid1", "uuid2"]}`

Batch dismiss suggestions.

### GET `/api/kb/suggestions/stats`

Get overall suggestion statistics.

---

## How It Works

### 1. Input Hashing

```javascript
// Input for SHA256 hash
{
  "content": message.content.substring(0, 500),
  "neighbors": top8Neighbors.map(n => ({id, content})),
  "tags": sortedTags,
  "prompt_version": "v1"
}

// SHA256 hash = cache key
hash("be4c0cec06a8e7379779c83f069037fd253739a359890de26fd0aac3241161e0")
```

**Idempotent**: Same input → Same hash → Cache hit

### 2. LLM Prompt

```
Analyze this message and suggest up to 5 connections:

SOURCE: [message]
Tags: [tags]
TOP RELATED: [top-8 neighbors already connected]

Suggest NEW connections that are:
- Insightful (cross-domain, metaphorical)
- Different from already-connected
- Based on conceptual similarity

Output JSON:
[
  {"target_id": "...", "reason": "...", "confidence": 0.85}
]
```

**Single call**, ~370 tokens, ~2.3 seconds

### 3. Weight Damping

```
Suggested edge weight = confidence × 0.85

Example:
- LLM confidence: 0.75
- Suggested weight: 0.75 × 0.85 = 0.6375
- After confirmation: 0.75 (full weight restored)
```

**Purpose**: Lower weight until human confirms

### 4. Rate Limiting

```sql
-- Check if allowed (24h since last suggestion)
SELECT can_suggest_for_message('message_id', false);

-- Override with force=true
SELECT can_suggest_for_message('message_id', true);  -- Always true
```

---

## Workflow Examples

### Basic Workflow

1. **Generate** suggestions for a message
2. **Review** pending suggestions in UI
3. **Select** good suggestions (checkboxes)
4. **Confirm** selected → Full weight restored
5. **Dismiss** bad suggestions → Hidden

### Batch Workflow

1. Import 100 new messages
2. Generate suggestions for each (100 LLM calls = ~$0.01)
3. Review all pending in dashboard
4. Bulk confirm/dismiss with batch actions

### Auto-Suggest Workflow

```javascript
// After creating a new message
async function onMessageCreated(messageId) {
  // Wait for embedding
  await waitForEmbedding(messageId);

  // Auto-generate suggestions (respects 24h limit)
  await suggestLinks(messageId, {
    force: false,
    maxSuggestions: 3
  });

  // Notify user of pending suggestions
  showNotification(`${count} new connection suggestions`);
}
```

---

## Cost Analysis

### Per Request

| Scenario | Tokens | Cost (gpt-4o-mini) | Time |
|----------|--------|-------------------|------|
| **First call** | ~370 | ~$0.0001 | ~2.3s |
| **Cache hit** | 0 | $0 | <100ms |
| **Rate limited** | 0 | $0 | <10ms |

### Monthly Estimates

**Light Usage (100 messages/month):**
- New suggestions: 100 × $0.0001 = $0.01
- Cache hits: Free
- **Total: ~$0.01/month**

**Medium Usage (1000 messages/month):**
- New suggestions: 1000 × $0.0001 = $0.10
- Cache hits: Free
- **Total: ~$0.10/month**

**Heavy Usage (10,000 messages/month):**
- New suggestions: 10,000 × $0.0001 = $1.00
- Cache hits: Free
- **Total: ~$1.00/month**

---

## Troubleshooting

### No Suggestions Generated

**Check rate limit:**
```bash
curl "http://localhost:8000/api/kb/{id}/suggest-links" \
  -d '{"force": false}'
```

If rate limited, use `force=true`:
```bash
curl "http://localhost:8000/api/kb/{id}/suggest-links" \
  -d '{"force": true}'
```

### Cache Not Working

**Check cache key:**
```bash
curl "http://localhost:8000/api/kb/{id}/suggest-links"
# Note the cache_key in response

# Verify in database
docker-compose exec postgres psql -U agent -d agentic \
  -c "SELECT * FROM kb_suggestion_cache WHERE input_hash = 'hash';"
```

### Suggestions Not Appearing

**Check if edges were created:**
```bash
curl "http://localhost:8000/api/kb/{id}/pending-suggestions"
```

If empty, ensure `create_edges: true` in request.

### Confirmation Not Working

**Check metadata update:**
```bash
docker-compose exec postgres psql -U agent -d agentic \
  -c "SELECT suggestion_metadata FROM kb_edge WHERE id = 'edge_id';"
```

Should show `"confirmed": true` after confirmation.

---

## Testing

### Test Suite

```bash
# 1. Generate suggestions
MESSAGE_ID="your-message-uuid"
curl -X POST "http://localhost:8000/api/kb/${MESSAGE_ID}/suggest-links" \
  -H "Content-Type: application/json" \
  -d '{"force": true, "max_suggestions": 2}' | jq .

# 2. Check cache (should be rate limited)
curl -X POST "http://localhost:8000/api/kb/${MESSAGE_ID}/suggest-links" \
  -d '{"force": false}' | jq .

# 3. Get pending
curl "http://localhost:8000/api/kb/${MESSAGE_ID}/pending-suggestions" | jq .

# 4. Confirm first suggestion
EDGE_ID=$(curl -s "http://localhost:8000/api/kb/${MESSAGE_ID}/pending-suggestions" | jq -r '.pending_suggestions[0].edge_id')
curl -X POST "http://localhost:8000/api/kb/suggestions/confirm" \
  -d "{\"edge_ids\": [\"${EDGE_ID}\"]}" | jq .

# 5. Check stats
curl "http://localhost:8000/api/kb/suggestions/stats" | jq .
```

### Expected Results

```
✅ First call: Generated 2 suggestions, 373 tokens
✅ Second call: Rate limited (24h)
✅ Pending: 2 suggestions with damped weights
✅ Confirm: 1 suggestion confirmed, weight restored
✅ Stats: confirmation_rate = 50%
```

---

## Summary

✅ **Feature 3 Complete**: LLM Connection Suggestions
✅ **Cost**: <$1/month for typical usage
✅ **Performance**: 2-3s LLM call, <100ms cache hit
✅ **Rate Limit**: Max 1 call/message/24h (override with force)
✅ **Human-in-the-Loop**: Batch confirm/dismiss UI
✅ **Caching**: SHA256 idempotent deduplication

**Ready to use with minimal cost and maximum control!** 🚀

---

## API Docs

Full interactive API documentation:
👉 `http://localhost:8000/docs#/KB%20Suggestions%20-%20NEW`
