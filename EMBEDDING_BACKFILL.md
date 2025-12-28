# pgvector Embedding Backfill

## 🎯 Purpose

Vervollständigung der pgvector Embeddings für **alle Messages** (user + assistant).

**Aktueller Stand**: 52% Coverage (17,968 / 34,254)
**Ziel**: ~100% Coverage

## 🏗️ Architektur

```
pgvector (PostgreSQL) = Source of Truth
├── ALL messages MÜSSEN Embeddings haben
├── Für Background-Jobs, Batch-Processing
└── Vollständigkeit ist kritisch

Qdrant = Curated Semantic Space
└── Nur high-signal Content (separate Export)
```

**Wichtig**: Dies ist ein reiner Background-Job - keine Änderungen an Suchpfaden!

## 📊 Aktueller Status

```bash
# Check current status
docker-compose exec api python scripts/backfill_embeddings.py --dry-run
```

**Output:**
```
Total Messages:      34,254
With Embeddings:     17,968 (52.45%)
Missing Embeddings:  16,286 (47.55%)
```

**Problem**: Fast die Hälfte der Messages haben keine Embeddings!

## 🚀 Backfill Script

### Features

✅ **All Messages**: User + Assistant (nicht nur user!)
✅ **Batch Processing**: 500-2000 messages per batch (konfigurierbar)
✅ **Rate Limiting**: Respektiert OpenAI API Limits (3000 RPM, 1M TPM)
✅ **Retry Logic**: Exponential backoff bei Fehlern
✅ **Progress Logging**: Live progress + ETA
✅ **Metadata Tracking**: Speichert Model, Dimension, Timestamp in `meta` JSONB
✅ **Resume-fähig**: Kann jederzeit gestoppt und neu gestartet werden

### Script Location

```
api/scripts/backfill_embeddings.py
```

### Metadata Storage

Das Script speichert Metadata in der `messages.meta` JSONB-Spalte:

```json
{
  "embedding_model": "text-embedding-ada-002",
  "embedding_dim": 1536,
  "embedding_source": "backfill_script",
  "backfill_timestamp": "2025-12-28T15:30:00Z"
}
```

Zusätzlich wird `embedded_at` Timestamp gesetzt.

## 📖 Usage Guide

### 1. Dry Run (Status Check)

```bash
# Check how many messages need embeddings
docker-compose exec api python scripts/backfill_embeddings.py --dry-run
```

**Output:**
```
🚀 pgvector Embedding Backfill
======================================================================
Model: text-embedding-ada-002
Dimension: 1536
Batch Size: 1000
Role Filter: ALL
Dry Run: YES
======================================================================

📊 Initial Status:
   Total Messages: 34,254
   With Embeddings: 17,968 (52.45%)
   Missing Embeddings: 16,286

✅ Dry run complete - no embeddings generated
```

### 2. Full Backfill (All Messages)

```bash
# Backfill ALL missing embeddings (user + assistant)
docker-compose exec api python scripts/backfill_embeddings.py --batch-size 1000

# Expected runtime for 16k messages: ~30-40 minutes
```

**Live Output:**
```
📦 Batch 1: Processing 1000 messages...
   ✅ Success: 998, ❌ Failed: 0, ⏭️  Skipped: 2
   Progress: 998/16,286 (6.1%)
   ⏱️  Rate: 25.43/s, ETA: 10.2m

📦 Batch 2: Processing 1000 messages...
   ✅ Success: 1000, ❌ Failed: 0, ⏭️  Skipped: 0
   Progress: 1,998/16,286 (12.3%)
   ⏱️  Rate: 26.12/s, ETA: 9.1m

...
```

### 3. Backfill Specific Role

```bash
# Only user messages
docker-compose exec api python scripts/backfill_embeddings.py --role user --batch-size 500

# Only assistant messages
docker-compose exec api python scripts/backfill_embeddings.py --role assistant --batch-size 500
```

### 4. Test with Small Batch

```bash
# Test with 100 messages first
docker-compose exec api python scripts/backfill_embeddings.py --limit 100 --batch-size 50
```

### 5. Slower Rate (Safer for Rate Limits)

```bash
# Smaller batches, longer delay (safer)
docker-compose exec api python scripts/backfill_embeddings.py --batch-size 200 --delay 2.0
```

## ⚡ Performance & Rate Limits

### OpenAI API Limits

- **Requests per Minute (RPM)**: 3,000
- **Tokens per Minute (TPM)**: 1,000,000

### Script Configuration

**Conservative Settings** (default):
- Max RPM: 2,500 (leaves 500 headroom)
- Max TPM: 900,000 (leaves 100k headroom)
- Batch Size: 1,000 messages
- Delay: 1.0s between batches

**Expected Performance**:
- ~20-30 embeddings/second
- ~1,200-1,800 embeddings/minute
- **16,286 messages → ~30-40 minutes**

### Batch Size Recommendations

| Scenario | Batch Size | Delay | Expected Rate |
|----------|-----------|-------|---------------|
| **Fast** (risky) | 2000 | 0.5s | ~30-35/s |
| **Normal** (recommended) | 1000 | 1.0s | ~20-25/s |
| **Safe** (conservative) | 500 | 2.0s | ~15-20/s |
| **Testing** | 50-100 | 1.0s | Variable |

## 📊 Statistics & Monitoring

### During Backfill

```
📦 Batch 15: Processing 1000 messages...
   ✅ Success: 1000, ❌ Failed: 0, ⏭️  Skipped: 0
   Progress: 15,000/16,286 (92.1%)
   ⏱️  Rate: 25.43/s, ETA: 0.8m
```

### Final Summary

```
📊 BACKFILL SUMMARY
======================================================================
Total Messages:          34,254
Already Embedded:        17,968 (52.45%)
Needed Embedding:        16,286
✅ Successfully Embedded: 16,234
❌ Failed:               52
⏭️  Skipped:              0

⏱️  Duration:             638.45s
⚡ Rate:                 25.43 embeddings/sec

📈 Final Coverage:       99.85%
======================================================================
```

## 🛡️ Safety Features

### Retry Logic

- Exponential backoff: 2s → 4s → 8s
- Max 3 retries per batch
- Handles `RateLimitError` and `APIError`

### Rate Limiting

- Tracks requests per minute (RPM)
- Tracks tokens per minute (TPM)
- Auto-pauses when approaching limits
- Resets counters every 60s

### Error Handling

```python
# Automatically handles:
- RateLimitError → Wait and retry
- APIError → Exponential backoff
- Empty/null content → Skip message
- Database errors → Log and continue
- Network timeouts → Retry
```

### Resume Capability

Script can be stopped and restarted anytime:
- Only processes messages without embeddings
- No duplicate work
- Idempotent operation

## 🔍 Verification

### Check Final Coverage

```bash
# After backfill, verify coverage
docker-compose exec -T postgres psql -U agent -d agentic -c "
SELECT
    COUNT(*) as total,
    COUNT(embedding) as with_embeddings,
    COUNT(*) - COUNT(embedding) as missing,
    ROUND(COUNT(embedding)::numeric / COUNT(*)::numeric * 100, 2) as coverage_pct
FROM messages;
"
```

**Expected Output:**
```
 total | with_embeddings | missing | coverage_pct
-------+-----------------+---------+--------------
 34254 |           34202 |      52 |        99.85
```

### Check Metadata

```bash
# Verify metadata was stored
docker-compose exec -T postgres psql -U agent -d agentic -c "
SELECT
    meta->>'embedding_model' as model,
    meta->>'embedding_dim' as dim,
    meta->>'embedding_source' as source,
    COUNT(*) as count
FROM messages
WHERE embedding IS NOT NULL
GROUP BY meta->>'embedding_model', meta->>'embedding_dim', meta->>'embedding_source';
"
```

**Expected Output:**
```
         model          | dim  |     source      | count
------------------------+------+-----------------+-------
 text-embedding-ada-002 | 1536 | backfill_script | 16234
```

### Check Embedding Quality

```bash
# Sample random embeddings
docker-compose exec -T postgres psql -U agent -d agentic -c "
SELECT
    id,
    role,
    LEFT(content, 50) as content_preview,
    embedded_at,
    meta->>'embedding_model' as model
FROM messages
WHERE embedding IS NOT NULL
ORDER BY RANDOM()
LIMIT 5;
"
```

## 🚨 Troubleshooting

### Issue: Rate Limit Errors

**Symptom:**
```
⏳ Rate limited, waiting 8s... (retry 3/3)
❌ Rate limit exceeded after 3 retries
```

**Solution:**
```bash
# Use smaller batch size and longer delay
docker-compose exec api python scripts/backfill_embeddings.py --batch-size 200 --delay 2.0
```

### Issue: API Errors

**Symptom:**
```
⚠️  API error, retrying in 4s... (Connection timeout)
```

**Solution:**
- Check internet connection
- Check OpenAI API status: https://status.openai.com
- Retry with smaller batches

### Issue: High Failure Rate

**Symptom:**
```
❌ Failed: 500
✅ Success: 500
```

**Solution:**
```bash
# Check error logs
docker-compose logs api | grep "Failed to update message"

# Check database connection
docker-compose exec postgres psql -U agent -d agentic -c "SELECT 1;"

# Retry failed messages (script will auto-detect)
docker-compose exec api python scripts/backfill_embeddings.py --batch-size 500
```

### Issue: Script Hangs

**Symptom:** No output for >5 minutes

**Solution:**
- Press Ctrl+C to stop
- Script is resume-safe, just restart
- Use smaller batch size next time

## 📅 Recommended Workflow

### Initial Backfill (Once)

```bash
# 1. Dry run to check status
docker-compose exec api python scripts/backfill_embeddings.py --dry-run

# 2. Test with small batch
docker-compose exec api python scripts/backfill_embeddings.py --limit 100 --batch-size 50

# 3. Full backfill
docker-compose exec api python scripts/backfill_embeddings.py --batch-size 1000

# 4. Verify coverage
docker-compose exec -T postgres psql -U agent -d agentic -c "
SELECT ROUND(COUNT(embedding)::numeric / COUNT(*)::numeric * 100, 2) as coverage_pct
FROM messages;"
```

### Ongoing Maintenance

**Option 1: Scheduled Cron** (Recommended)
```bash
# Every night at 2 AM - backfill any new messages without embeddings
0 2 * * * cd /app && python scripts/backfill_embeddings.py --batch-size 500
```

**Option 2: On-Demand**
```bash
# After bulk imports
docker-compose exec api python scripts/backfill_embeddings.py --batch-size 500
```

**Option 3: Application-Level** (Future)
- Auto-generate embeddings on message creation
- This script becomes fallback only

## 🎯 Success Criteria

### Target Metrics

- ✅ **Coverage**: ≥99% (some failures expected)
- ✅ **Rate**: ~20-30 embeddings/sec
- ✅ **Duration**: <60 minutes for 16k messages
- ✅ **Failures**: <1% of total
- ✅ **Metadata**: All backfilled messages have metadata

### Validation Checklist

```bash
# 1. Coverage check
□ Coverage ≥99%

# 2. Metadata check
□ All new embeddings have model metadata
□ All new embeddings have timestamp

# 3. Quality check
□ Random sample of embeddings are valid (1536 dim)
□ Content matches message content

# 4. Integration check
□ Existing search paths still work
□ No breaking changes
```

## 📝 Summary

**Script**: `api/scripts/backfill_embeddings.py`

**Purpose**: Vervollständigung pgvector Embeddings (ALL messages)

**Features**:
- Batch processing (500-2000)
- Rate limiting (safe for OpenAI)
- Retry logic (exponential backoff)
- Progress tracking (ETA, rate)
- Metadata storage (model, dim, timestamp)
- Resume-capable (idempotent)

**Expected Runtime**: 30-40 minutes für 16k messages

**Architecture**: Pure background job - keine Änderungen an Suchpfaden

**Next Steps**: Nach Backfill → Qdrant Export für high-signal Content
