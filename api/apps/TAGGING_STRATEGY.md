# 🏷️ Tagging Best Practice Strategie

## 🎯 Problem-Analyse

### Aktueller Zustand
- **Generischer Prompt**: "Analysiere den folgenden Text und klassifiziere ihn"
- **Keine Kontext-Awareness**: Kurze und lange Texte werden gleich behandelt
- **Schlechte Results bei kurzen Texten**:
  - Beispiel: "nicht in den logs wohnen" → Tags: `["interpretationsschwierig", "unklar"]`
  - Problem: Zu defensiv, nicht hilfreich
- **Keine Re-Klassifizierung**: Bei Edits werden Tags nicht aktualisiert
- **Keine Cost-Optimierung**: Jeder Text wird einzeln klassifiziert

### User-Bedürfnisse
✅ **Präzise Tags** auch bei kurzen/kryptischen Texten
✅ **Automatische Updates** bei signifikanten Edits
✅ **Cost-Efficiency** ohne Qualitätsverlust
✅ **Human-in-the-Loop** für Feedback und Korrekturen

---

## 🚀 Best Practice Strategie

### 1. **Content-Aware Prompting** ⭐ GAME-CHANGER

Unterschiedliche Prompts basierend auf:

#### Short Text (<50 chars)
**Problem**: Zu wenig Kontext → defensive Tags
**Lösung**: Liberal interpretieren, implizite Bedeutung extrahieren

```python
# Vorher:
"nicht in den logs wohnen" → ["interpretationsschwierig", "unklar"]

# Nachher (Smart Classifier):
{
  "tags": ["debugging", "best-practice", "humor", "devops", "zitat"],
  "summary": "Entwickler-Weisheit: Nicht zu viel Zeit mit Log-Analyse verbringen",
  "reasoning": "Metaphorischer Rat für effiziente Fehlersuche"
}
```

**Prompt-Strategie**:
- Interpretiere Kontext und Metaphern
- Gib thematische statt defensive Tags
- Bei Zitaten: Thema, Stimmung, mögliche Quelle

#### Code Snippets
**Detection**: `def`, `function`, `class`, `import`, `const`
**Tags**: Sprache, Framework, Pattern, Zweck, Komplexität

#### Quotes
**Detection**: Starts/ends with `"`
**Tags**: Thema, Tonalität (humor/ernst/inspirierend), Kontext, Anwendung

#### Long Text (>500 chars)
**Strategie**: Hierarchische Tags (Hauptthema → Unterthemen)
**Tags**: Kernkonzepte, verwandte Themen für Vernetzung

---

### 2. **Re-Classification on Edit** 💰 COST-OPTIMIZED

**Wann re-klassifizieren?**

```python
✅ Re-classify if:
- Text size changed >50% (verdoppelt/halbiert)
- >30% der Wörter geändert
- Low confidence (<0.5) bei Original-Classification

❌ Skip if:
- Text-Änderung <20%
- Nur Formatierung geändert
- High confidence (>0.8) + minor change
- Gleicher Text (cached)
```

**Implementation**:
```python
from apps.smart_classifier import should_reclassify, classify_with_context

# On message edit:
if await should_reclassify(original_text, edited_text, original_classification):
    new_classification = await classify_with_context(edited_text)
    # Update database
else:
    # Keep existing classification, save API costs
    pass
```

---

### 3. **Caching-Strategie** 💾 PERFORMANCE

**1-Hour In-Memory Cache**:
```python
Cache-Key: MD5(text + context)
TTL: 1 hour
Storage: In-memory (production: Redis)
```

**Benefits**:
- Gleiche Texte innerhalb 1h: 0 API calls
- Bulk imports: Massive Einsparung bei Duplikaten
- Sofortige Response für cached content

**Example**:
```python
# First call: API call
result = await classify_with_context("Machine Learning Basics")
# → API call, costs ~$0.001

# Within 1h: Cache hit
result = await classify_with_context("Machine Learning Basics")
# → Cache, costs $0
```

---

### 4. **Batch Processing** 📦 BULK IMPORTS

**Strategie**:
```python
# Old way (inefficient):
for text in texts:
    await classify_text(text)  # 1000 texts = 1000 API calls

# New way (optimized):
results = await batch_classify(texts, batch_size=20)
# 1000 texts = ~50 API calls (cached duplicates)
```

**Benefits**:
- Parallele Requests innerhalb Batch
- Shared cache across batch
- ~20x faster, ~5x cheaper (with caching)

---

### 5. **Model Selection** 🤖 COST vs QUALITY

| Model | Cost/1K tokens | Speed | Quality | Use Case |
|-------|----------------|-------|---------|----------|
| gpt-3.5-turbo | $0.0015 | Fast | Good | Standard notes |
| gpt-4 | $0.03 | Slower | Excellent | Complex/important notes |
| gpt-4-turbo | $0.01 | Medium | Excellent | Best balance |

**Recommendation**:
```python
# Default: gpt-3.5-turbo (95% of cases)
await classify_with_context(text, model="gpt-3.5-turbo")

# Important notes (user-triggered): gpt-4
await classify_with_context(text, model="gpt-4")
```

---

### 6. **Human-in-the-Loop** 👤 CONTINUOUS IMPROVEMENT

**Feedback-Loop**:
```
User edits/rejects tags → Store feedback → Improve prompts
```

**Implementation** (Future):
```python
# User corrects tags
await store_tag_feedback(
    message_id=msg_id,
    ai_tags=["interpretationsschwierig"],
    user_tags=["debugging", "best-practice", "humor"],
    user_rating="bad"
)

# Use feedback to:
# 1. Fine-tune prompts
# 2. Train custom classifier
# 3. Build user-specific preferences
```

---

## 📊 Cost Analysis

### Current System (Legacy)
```
1000 notes/month:
- No caching
- No batching
- gpt-3.5-turbo
= 1000 API calls × $0.0015 = $1.50/month
```

### Optimized System (Smart Classifier)
```
1000 notes/month:
- 40% cache hits (bulk imports, edits)
- 20% skip re-classification (minor edits)
- Batching for imports

= 400 API calls × $0.0015 = $0.60/month
= 60% cost reduction
```

### With Selective gpt-4
```
900 notes (gpt-3.5) + 100 important (gpt-4):
= (900 × 0.4 × $0.0015) + (100 × 0.4 × $0.03)
= $0.54 + $1.20 = $1.74/month
= Better quality, similar cost to legacy all-3.5
```

---

## 🛠️ Implementation Roadmap

### Phase 1: Smart Prompts ✅ (Implemented)
- [x] Content-length-aware prompts
- [x] Short text optimization
- [x] Code/quote detection
- [x] File: `apps/smart_classifier.py`

### Phase 2: Integration (Next)
- [ ] Add `reclassify_on_edit` flag to message update endpoint
- [ ] Integrate `should_reclassify()` logic
- [ ] Add caching layer (Redis in production)
- [ ] Update routes to use `classify_with_context()`

### Phase 3: Batch Processing
- [ ] Bulk import integration
- [ ] Parallel batch processing
- [ ] Progress tracking for large batches

### Phase 4: Human-in-the-Loop
- [ ] Tag editing UI
- [ ] Feedback storage
- [ ] Prompt improvement based on feedback

---

## 🎯 Quick Win: Test Your Example

```python
from apps.smart_classifier import classify_with_context

# Your problematic example:
result = await classify_with_context("nicht in den logs wohnen")

# Expected result:
{
  "intent": "entwickler_weisheit",
  "confidence": 0.85,
  "summary": "Metaphorischer Rat für effiziente Fehlersuche",
  "tags": ["debugging", "best-practice", "humor", "devops", "zitat"],
  "reasoning": "Warnung vor zu viel Zeit in Log-Analyse",
  "from_cache": False,
  "model_used": "gpt-3.5-turbo",
  "text_length": 26,
  "prompt_type": "short_text"
}
```

---

## 📈 Success Metrics

**Quality Metrics**:
- Tag Relevance Score (user feedback)
- Confidence Distribution (aim for >0.7 average)
- "Unklar/Interpretationsschwierig" Tag Rate (<5%)

**Cost Metrics**:
- API calls per note (aim for <0.6 with caching)
- Monthly API costs
- Cache hit rate (aim for >40%)

**Performance Metrics**:
- Average classification time
- Re-classification rate on edits
- Batch processing throughput

---

## 🎓 Best Practices Summary

1. ✅ **Use content-aware prompts** - Different strategies for different content types
2. ✅ **Cache aggressively** - 1h TTL for identical texts
3. ✅ **Batch when possible** - Imports, bulk operations
4. ✅ **Re-classify smartly** - Only on significant edits
5. ✅ **Start with gpt-3.5** - Upgrade to gpt-4 only when needed
6. ✅ **Monitor costs** - Track API usage and optimize
7. ✅ **Collect feedback** - Improve prompts based on user corrections

---

## 🚀 Next Steps

1. **Test smart_classifier.py** with your examples
2. **Integrate into message routes** (add reclassify_on_edit)
3. **Add Redis caching** (production)
4. **Monitor results** and iterate on prompts
5. **Build tag editing UI** for human feedback

**Bottom Line**: Smart prompting + caching + selective re-classification = Better tags at lower cost! 🎯
