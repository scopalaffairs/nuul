# Optimierungsplan - TiddlyWiki Format & OpenAI Calls

## Problem 1: TiddlyWiki Format in Bestandsdaten

### Diagnostik-Ergebnisse:
- **Total**: 34,218 messages
- **TiddlyWiki Images**: 119 messages (`[img[path]]`)
- **TiddlyWiki Links**: 123 messages (`[[link]]`)
- **Impact**: < 1% der Daten, aber wichtig für User

### Lösung: Smart Conversion (KEIN Legacy Hack!)

**Ansatz**: Transparente Konvertierung beim Load/Save

```
┌─────────────────────────────────────────────────┐
│ DATABASE                                        │
│ - Speichert Format "as-is" (TiddlyWiki/MD)    │
│ - Neues Feld: content_format ENUM             │
└─────────────────────────────────────────────────┘
                    ↓                    ↑
              GET /{id}              PUT /{id}
                    ↓                    ↑
┌─────────────────────────────────────────────────┐
│ CONVERTER SERVICE                               │
│ - Detect Format (TiddlyWiki vs Markdown)      │
│ - Convert TO Markdown (für Editor)            │
│ - Preserve Original (bis first edit)          │
└─────────────────────────────────────────────────┘
                    ↓                    ↑
┌─────────────────────────────────────────────────┐
│ FRONTEND (Focus Writer)                        │
│ - Empfängt immer Markdown                     │
│ - Sendet immer Markdown                       │
│ - User sieht keinen Unterschied                │
└─────────────────────────────────────────────────┘
```

**Implementation Details**:

1. **Neues DB Feld** (optional, für Diagnostik):
   ```sql
   ALTER TABLE messages ADD COLUMN content_format VARCHAR(20) DEFAULT 'unknown';
   -- 'tiddlywiki', 'markdown', 'unknown'
   ```

2. **Converter Utility** (`apps/format_converter.py`):
   ```python
   def detect_format(content: str) -> str:
       if '[img[' in content or ('[[' in content and ']]' in content):
           return 'tiddlywiki'
       return 'markdown'

   def tiddlywiki_to_markdown(content: str) -> str:
       # [img[path]] -> ![](path)
       # [img[title|path]] -> ![title](path)
       # [[link]] -> [link](link)
       # [[text|link]] -> [text](link)
   ```

3. **In GET endpoint**:
   ```python
   @router.get("/{message_id}")
   async def get_message(...):
       message = db.query(Message).filter(...).first()

       # Convert to Markdown if needed
       content = message.content
       if detect_format(content) == 'tiddlywiki':
           content = tiddlywiki_to_markdown(content)

       return {"content": content, ...}
   ```

4. **In PUT endpoint**:
   ```python
   @router.put("/{message_id}")
   async def update_message(...):
       # Frontend sendet immer Markdown
       message.content = content  # Store as Markdown
       message.content_format = 'markdown'  # Mark as converted
   ```

**Vorteile**:
- ✅ Kein Breaking Change
- ✅ Schrittweise Migration (beim ersten Edit)
- ✅ Keine "legacy endpoints"
- ✅ Transparente Konvertierung
- ✅ Original bleibt bis zum Edit erhalten

**Diagnostik-Linie**:
```bash
# Tracking: Wie viele wurden konvertiert?
SELECT
  content_format,
  COUNT(*)
FROM messages
GROUP BY content_format;
```

---

## Problem 2: OpenAI API Calls Optimierung

### Diagnostik-Ergebnisse:

**Aktuell bei jedem CREATE**:
1. ✅ `process_classification()` - OpenAI GPT-3.5/4 call ($$)
2. ✅ `run_pgvector_clustering()` - Full re-clustering (CPU intensive)
3. ✅ Embedding generation (OpenAI text-embedding, $$)

**Aktuell bei UPDATE**:
- ❌ NICHTS! (Gut!)

### Problem:
- Focus Writer autosave alle 3 Sekunden
- Jeder autosave = neuer CREATE (wenn noch nicht gespeichert)
- Oder UPDATE (wenn schon existiert)
- Bei CREATE: Expensive OpenAI calls!

### Lösung: Smart Background Processing

**Strategie**: Unterscheide User Intent

```
┌─────────────────────────────────────────────────┐
│ USER ACTION                    │ PROCESSING    │
├────────────────────────────────┼───────────────┤
│ Autosave (3s)                 │ DB ONLY       │
│ Manual Save (Ctrl+S)          │ DB ONLY       │
│ Close/Leave Editor            │ FULL PROCESS  │
│ Explicit "Analyze" Button     │ FULL PROCESS  │
└─────────────────────────────────────────────────┘
```

**Implementation Options**:

### Option A: Lazy Processing (Recommended)
```python
# Bei CREATE/UPDATE: NUR Datenbank
@router.post("")
async def create_message(...):
    db_message = Message(...)
    db.add(db_message)
    db.commit()

    # NO background tasks!
    return {"message_id": ..., "processed": False}

# Neuer Endpoint: Trigger Processing on Demand
@router.post("/{message_id}/process")
async def process_message(message_id: str, background_tasks: BackgroundTasks):
    # NOW do the expensive stuff
    background_tasks.add_task(process_classification, message_id, content)
    # Clustering: separate endpoint

    return {"processing": True}
```

**Frontend Trigger**:
- Bei Autosave: Kein /process call
- Bei "Close Note" (Neue Notiz button): Call /process
- Bei explizitem "Analyze" button: Call /process

### Option B: Smart Debouncing
```python
# Cache last processed content hash
@router.post("")
async def create_message(...):
    content_hash = hashlib.sha256(content.encode()).hexdigest()

    # Check if already processed recently
    last_processed = redis.get(f"processed:{message_id}")
    if last_processed == content_hash:
        return {"processed": "cached"}

    # Only if significant change
    background_tasks.add_task(process_classification, ...)
    redis.set(f"processed:{message_id}", content_hash, ex=3600)
```

### Option C: Scheduled Batch Processing
```python
# Cron job: Process unprocessed messages
@router.post("/batch-process")
async def batch_process_messages():
    # Find messages without classification
    unprocessed = db.query(Message).filter(
        Message.id.notin_(
            db.query(Classification.message_id)
        )
    ).limit(100).all()

    # Batch process
    for msg in unprocessed:
        process_classification(str(msg.id), msg.content)
```

### Option D: Change Detection (Simple & Effective)
```python
@router.put("/{message_id}")
async def update_message(...):
    old_content = message.content
    message.content = new_content

    # Calculate content diff
    import difflib
    similarity = difflib.SequenceMatcher(None, old_content, new_content).ratio()

    # Only reprocess if significant change (< 80% similar)
    if similarity < 0.8:
        background_tasks.add_task(process_classification, ...)

    db.commit()
```

### Recommended: **Hybrid Approach**

```python
class ProcessingConfig:
    # Don't process if updated < 5 minutes ago
    MIN_TIME_BETWEEN_PROCESS = 300  # seconds

    # Don't process if change < 20%
    MIN_CONTENT_CHANGE = 0.2  # 20% different

    # Batch process limit
    BATCH_SIZE = 50

@router.post("")
async def create_message(..., trigger_processing: bool = False):
    # Save to DB always
    db_message = Message(...)
    db.add(db_message)
    db.commit()

    # Processing decision
    should_process = (
        trigger_processing  # Explicit request
        or is_first_message_in_session(db_message)  # First in conversation
    )

    if should_process:
        background_tasks.add_task(process_classification, ...)

    return {
        "message_id": str(db_message.id),
        "processing_scheduled": should_process
    }

@router.put("/{message_id}")
async def update_message(..., trigger_processing: bool = False):
    old_content = message.content
    message.content = new_content

    # Check if should reprocess
    should_process = (
        trigger_processing  # Explicit
        or is_significant_change(old_content, new_content)  # 20%+ change
        or was_long_time_since_last_process(message)  # > 5min
    )

    if should_process:
        background_tasks.add_task(process_classification, ...)

    db.commit()
```

**Frontend Changes**:
```javascript
// Focus Writer: Autosave
async handleSave(content, plainText) {
    // Regular save: NO processing trigger
    const response = await fetch(`${API_BASE}/api/messages`, {
        method: 'POST',
        body: JSON.stringify({
            session_id: this.getSessionId(),
            content: content,
            role: 'user',
            trigger_processing: false  // ← KEY!
        })
    });
}

// Explicit "Analyze" button or Close editor
async finalizeNote(noteId) {
    await fetch(`${API_BASE}/api/messages/${noteId}/process`, {
        method: 'POST'
    });
}
```

### Clustering Optimization:

**Aktuell**: Full re-clustering bei JEDEM CREATE (sehr teuer!)

**Lösung**: Smart Clustering Triggers

```python
# Don't cluster on every message
@router.post("")
async def create_message(...):
    # NO clustering by default
    pass

# Separate clustering endpoint
@router.post("/analytics/cluster-trigger")
async def trigger_clustering(
    threshold: int = 100,  # Only if 100+ new messages
    force: bool = False
):
    if force:
        run_clustering()
    else:
        new_messages = count_messages_since_last_cluster()
        if new_messages >= threshold:
            run_clustering()
```

**Triggers**:
- ✅ Manual via dashboard
- ✅ Scheduled (cron: hourly/daily)
- ✅ Threshold (after 100 new messages)
- ❌ NOT on every message create

---

## Cost Comparison:

### Before Optimization:
```
10 autosaves/minute × 60 min × 8h work day = 4,800 saves/day

OpenAI Calls:
- Classification: 4,800 × $0.002 = $9.60/day
- Embeddings: 4,800 × $0.0001 = $0.48/day
- Total: ~$10/day = $300/month

Clustering:
- CPU intensive, slows down API
```

### After Optimization (Lazy + Threshold):
```
Actual "finalize" actions: ~20/day

OpenAI Calls:
- Classification: 20 × $0.002 = $0.04/day
- Embeddings: 20 × $0.0001 = $0.002/day
- Total: ~$0.04/day = $1.20/month

Clustering:
- Once daily via cron: minimal impact
```

**Savings**: 99% reduction in API costs! 🎉

---

## Implementation Priority:

1. **Phase 1**: Clustering optimization (easy, big impact)
   - Remove clustering from message create
   - Add threshold-based trigger
   - Add manual trigger endpoint

2. **Phase 2**: Processing on-demand (medium effort)
   - Add `trigger_processing` parameter
   - Add `/process` endpoint
   - Frontend: Only trigger on "finalize"

3. **Phase 3**: TiddlyWiki converter (low priority)
   - Add format detection
   - Add converter utility
   - Transparent conversion on GET
   - Mark as converted on PUT

4. **Phase 4**: Smart change detection (polish)
   - Content diff calculation
   - Time-based throttling
   - Batch processing for old messages
