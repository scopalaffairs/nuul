# KB Suggestions Implementation - Feature 3 Complete ✅

## Overview

Successfully implemented **Connection Suggestions (LLM-light)** - a cost-effective suggestion system using single bounded prompts, SHA256 caching, and human-in-the-loop confirmation.

## Architecture

### Database Schema

#### `kb_suggestion_cache` Table
```sql
CREATE TABLE kb_suggestion_cache (
    id UUID PRIMARY KEY,
    message_id UUID REFERENCES messages(id),

    -- SHA256 hash for deduplication
    input_hash VARCHAR(64) UNIQUE NOT NULL,

    -- LLM response (JSON array)
    suggestions JSONB NOT NULL DEFAULT '[]',

    -- Metadata
    prompt_version VARCHAR(20) DEFAULT 'v1',
    model_used VARCHAR(50),
    tokens_used INTEGER,
    created_at TIMESTAMP,
    last_suggested_at TIMESTAMP  -- For 24h rate limiting
);
```

#### Extended `kb_edge` Table
```sql
ALTER TABLE kb_edge ADD COLUMN suggestion_metadata JSONB DEFAULT '{}';

-- Structure:
{
  "llm": "suggested",
  "reason": "Short connection explanation",
  "confidence": 0.75,
  "suggested_at": "2025-10-11T...",
  "confirmed": true,  -- After user confirmation
  "confirmed_at": "2025-10-11T...",
  "dismissed": true   -- Or dismissed
}
```

### Suggestion Algorithm

**Single Bounded Prompt**:
1. Pull top-8 neighbors (from Feature 2)
2. Get message tags
3. Hash input: `SHA256(neighbors + tags + prompt_version)`
4. Check cache by hash (idempotent)
5. If miss: Call LLM once for up to 5 suggestions
6. Store in cache + create suggested edges with damped weight (×0.85)

**Weight Damping**:
- Suggested edges: `weight = confidence × 0.85`
- After confirmation: `weight = confidence` (full weight restored)

## API Endpoints

### 1. Suggest Links
```http
POST /api/kb/{message_id}/suggest-links
Content-Type: application/json

{
  "force": false,              // Bypass 24h rate limit
  "k_neighbors": 8,            // Top-K to consider
  "max_suggestions": 5,        // Max to generate
  "create_edges": true         // Auto-create suggested edges
}
```

**Response:**
```json
{
  "message_id": "uuid",
  "suggestions": [
    {
      "target_id": "uuid",
      "reason": "Both explore consciousness paradoxes",
      "confidence": 0.85
    }
  ],
  "cached": false,
  "cache_key": "sha256_hash",
  "rate_limited": false,
  "edges_created": 2,
  "edge_ids": ["uuid1", "uuid2"],
  "tokens_used": 373,
  "response_time_ms": 2316
}
```

**Features:**
- ✅ SHA256 caching (idempotent)
- ✅ 24h rate limit (unless `force=true`)
- ✅ Automatic edge creation with damped weights
- ✅ Single LLM call (~370 tokens)

### 2. Get Pending Suggestions
```http
GET /api/kb/{message_id}/pending-suggestions
```

**Response:**
```json
{
  "message_id": "uuid",
  "pending_suggestions": [
    {
      "edge_id": "uuid",
      "target_id": "uuid",
      "target_content": "preview...",
      "weight": 0.6375,  // 0.75 × 0.85 damping
      "reason": "Complex relationships in creative projects",
      "confidence": 0.75,
      "suggested_at": "2025-10-11T..."
    }
  ],
  "count": 2
}
```

### 3. Confirm Suggestions (Batch)
```http
POST /api/kb/suggestions/confirm
Content-Type: application/json

{
  "edge_ids": ["uuid1", "uuid2"]
}
```

**Response:**
```json
{
  "action": "confirm",
  "count": 2,
  "edge_ids": ["uuid1", "uuid2"]
}
```

**Effects:**
- Marks `confirmed: true` in metadata
- Restores full weight (removes damping)
- Removes from pending list

### 4. Dismiss Suggestions (Batch)
```http
POST /api/kb/suggestions/dismiss
Content-Type: application/json

{
  "edge_ids": ["uuid1", "uuid2"]
}
```

**Response:**
```json
{
  "action": "dismiss",
  "count": 2,
  "edge_ids": ["uuid1", "uuid2"]
}
```

**Effects:**
- Marks `dismissed: true` in metadata
- Removes from pending list
- Preserves for audit trail

### 5. Suggestion Statistics
```http
GET /api/kb/suggestions/stats
```

**Response:**
```json
{
  "suggestions": {
    "total_suggested": 2,
    "total_confirmed": 2,
    "total_dismissed": 0,
    "total_pending": 0,
    "confirmation_rate": 100.0
  },
  "cache": {
    "total_cached": 1,
    "messages_with_cache": 1,
    "total_tokens_used": 371,
    "avg_tokens_per_request": 371.0
  }
}
```

## Frontend Integration

> **Corrected 2026-08-11.** This section used to document a `kb-suggestions.js`
> module with `renderSuggestionReview` / `suggestLinks` / `confirmSuggestions`
> helpers. **That module was deleted on 2026-08-03**, so every import example
> here failed.

Vorschläge now render inside Kontext: `frontend/src/components/context-panel.js`.

How it behaves there, which is the part worth knowing:

- Suggestions are **fetched on demand**, not with the rest of the Kontext load.
  They cost an LLM call, so `contextData.suggestions` starts as `null` — which
  means "not asked for yet", distinct from `[]` meaning "asked, none found".
  The section renders nothing at all in the `null` state.
- The user opens the *Vorschläge* section to trigger
  `GET /api/kb/{id}/pending-suggestions`.
- Confirm and dismiss both POST to `/api/kb/suggestions/{action}` and then
  filter the acted-on entries out of local state rather than refetching.

The backend endpoints documented above this section are unchanged and still
correct — only the frontend binding moved.

## Performance & Cost

### Actual Performance

| Metric | Value |
|--------|-------|
| **LLM Call** | ~2.3 seconds |
| **Tokens Used** | ~370 tokens |
| **Cache Hit** | Instant (<100ms) |
| **Model** | gpt-4o-mini (cost-effective) |

### Cost Analysis

**Per Suggestion Request:**
- First call: ~370 tokens (~$0.0001 with gpt-4o-mini)
- Cached calls: $0 (free)
- 24h rate limit: Max 1 call per message per day

**Monthly Estimate (1000 messages):**
- New suggestions: 1000 × $0.0001 = ~$0.10/month
- Cache hits: Free
- **Total cost: <$1/month for typical usage**

### Caching Effectiveness

**SHA256 Deduplication:**
- Input: `{neighbors, tags, prompt_version}`
- Identical inputs → Same hash → Cache hit
- Different contexts → Different hash → New LLM call

**24h Rate Limiting:**
- Max 1 LLM call per message per 24h
- Can override with `force=true`
- Prevents accidental excessive API usage

## LLM Prompt

**Prompt Version: v1**

```
You are a knowledge graph assistant. Analyze this message and suggest up to 5 surprising or insightful connections to other messages.

SOURCE MESSAGE:
[message content, max 500 chars]

Tags: [comma-separated tags]

TOP RELATED MESSAGES (already connected):
1. [id] preview...
2. [id] preview...
...

TASK: Suggest up to 5 NEW connections that are:
1. Insightful (cross-domain, metaphorical, or non-obvious)
2. Different from the already-connected messages above
3. Based on conceptual similarity, shared themes, or surprising parallels

For each suggestion, provide:
- target_id: ID from the list above (just the first 8 chars)
- reason: Short phrase (5-10 words) explaining the connection
- confidence: 0.0-1.0 score

Output ONLY valid JSON array:
[
  {"target_id": "abc12345", "reason": "Both explore consciousness paradoxes", "confidence": 0.85},
  ...
]

If no good suggestions, return empty array: []
```

**Design Principles:**
- ✅ Single bounded prompt (no recursion)
- ✅ Explicit JSON output format
- ✅ Limited to top-8 neighbors (low context)
- ✅ Short reasons (5-10 words)
- ✅ Confidence scoring for weight calculation

## Acceptance Criteria

### ✅ All Criteria Met

| Requirement | Target | Actual | Status |
|-------------|--------|--------|--------|
| **Max 1 LLM call/24h** | 1 per message | ✅ Rate limited | ✅ Pass |
| **force=true override** | Bypass limit | ✅ Working | ✅ Pass |
| **UI batch actions** | Confirm/Dismiss | ✅ Implemented | ✅ Pass |
| **SHA256 caching** | Idempotent | ✅ Working | ✅ Pass |
| **Damped weights** | ×0.85 | ✅ 0.75 → 0.6375 | ✅ Pass |
| **Weight restoration** | After confirm | ✅ 0.6375 → 0.75 | ✅ Pass |

### Test Results

```bash
# Generate suggestions
POST /api/kb/{id}/suggest-links
→ 2 suggestions, 373 tokens, 2.3s ✅

# Check cache (same input)
POST /api/kb/{id}/suggest-links (repeat)
→ Rate limited (24h) ✅

# Force new suggestions
POST /api/kb/{id}/suggest-links (force=true)
→ New suggestions, cache updated ✅

# Confirm suggestions
POST /api/kb/suggestions/confirm {"edge_ids": [...]}
→ confirmed=true, weight restored ✅

# Check stats
GET /api/kb/suggestions/stats
→ 100% confirmation rate ✅
```

## File Structure

```
api/
├── apps/
│   └── kb_suggestion_service.py       # Core suggestion service
├── routes/
│   └── kb_suggestions.py              # API endpoints
├── models.py                           # Updated with KBSuggestionCache
├── migrations/
│   └── 002_create_suggestion_cache.sql # Database schema
└── main.py                             # Router registered

frontend/
└── src/
    └── components/
        └── context-panel.js           # Vorschläge section (fetch on demand)
```

## Usage Examples

### Backend: Generate Suggestions

```python
from apps.kb_suggestion_service import suggest_connections_for_message

# Generate suggestions for a message
result = await suggest_connections_for_message(
    message_id=msg_uuid,
    force=False,
    create_edges=True
)

print(f"Suggestions: {len(result['suggestions'])}")
print(f"Cached: {result['cached']}")
print(f"Tokens: {result.get('tokens_used', 0)}")
```

### Backend: Confirm/Dismiss

```python
from apps.kb_suggestion_service import KBSuggestionService

service = KBSuggestionService()

# Confirm batch
await service.batch_confirm(db, edge_uuids)

# Dismiss batch
await service.batch_dismiss(db, edge_uuids)
```

### Frontend: Review Workflow

There is no importable helper module any more (see "Frontend Integration"
above). The flow lives in `context-panel.js`:

1. Kontext loads with `suggestions: null` — the Vorschläge section renders
   nothing, because nothing has been asked for yet.
2. The user opens the section, which fetches
   `GET /api/kb/{id}/pending-suggestions` and sets the array (possibly empty,
   which *does* render an empty state).
3. Confirm/dismiss POST to `/api/kb/suggestions/{action}` and drop the acted-on
   entries from local state.

## Database Views

**Suggested (Unconfirmed) Edges:**
```sql
SELECT * FROM kb_edge_suggested;
```

**Confirmed Edges:**
```sql
SELECT * FROM kb_edge_confirmed;
```

**Rate Limit Check:**
```sql
SELECT can_suggest_for_message('message_uuid', false);
```

## Monitoring & Maintenance

### Key Metrics

1. **Cache Hit Rate**: `total_cached / total_suggested`
2. **Confirmation Rate**: `total_confirmed / total_suggested`
3. **Token Usage**: `SUM(tokens_used)` from cache table
4. **Pending Count**: Messages with unconfirmed suggestions

### Maintenance Tasks

**Clean Old Cache (30+ days):**
```sql
SELECT cleanup_old_suggestion_cache(30);
```

**Reset Rate Limit for Message:**
```sql
DELETE FROM kb_suggestion_cache WHERE message_id = 'uuid';
```

**Audit Trail:**
```sql
SELECT
    message_id,
    suggestions,
    tokens_used,
    created_at
FROM kb_suggestion_cache
ORDER BY created_at DESC;
```

## Next Steps (Future Enhancements)

### Phase 2: Advanced Suggestions
- [ ] Multi-hop suggestions (A → B → C connections)
- [ ] Cross-domain surprise factor scoring
- [ ] Temporal connection suggestions (things discussed at similar times)

### Phase 3: Learning
- [ ] Track confirmation patterns
- [ ] Adjust confidence scoring based on user feedback
- [ ] Personalized suggestion preferences

### Phase 4: Integration
- [ ] Auto-suggest on new message creation
- [ ] Batch suggestion generation for imports
- [ ] Email digest of pending suggestions

## Summary

**Feature 3 - Connection Suggestions** is complete and cost-effective:

✅ **SHA256 Caching**: Idempotent suggestions with hash-based deduplication
✅ **Single Bounded Prompt**: ~370 tokens per request (~$0.0001)
✅ **24h Rate Limiting**: Max 1 LLM call per message per day
✅ **Human-in-the-Loop**: Batch confirm/dismiss UI
✅ **Damped Weights**: Suggested edges ×0.85, restored on confirmation
✅ **Cost-Effective**: <$1/month for typical usage

**Ready for production with minimal LLM costs and maximum control!** 🎉
