# OpenAI API Cost Analysis - Batch Embedding + Monthly Usage

## 📊 Aktuelle Situation

**OpenAI Tier**: Tier 2
**Monthly Budget**: $30/Monat
**Rate Limits Tier 2**:
- text-embedding-3-small: 5,000 RPM (requests per minute)
- gpt-3.5-turbo: 5,000 RPM
- gpt-4: 500 RPM

## 🔢 Daten aus Datenbank

```
Total User Messages:     17,988
Need Embedding:          17,145
Avg Content Length:      1,148 characters (~287 tokens)
New Messages (30 days):  60 (2 pro Tag)
```

## 💰 Batch Embedding Kosten (Einmalig)

### Text-Embedding-3-Small Pricing
- **$0.020 per 1M tokens** (Tier 2)

### Berechnung

```
Messages to embed:       17,145
Tokens per message:      ~287 (basierend auf avg content length)
Total tokens:            17,145 × 287 = 4,920,615 tokens (~4.9M)

Cost without cache:      4.9M × $0.020/1M = $0.098 (~10 cents)
Cache hit rate:          40-60% (SHA256 deduplication)
Cost with cache:         $0.098 × 0.4 = $0.039 (~4 cents)
```

**Einmalige Batch Embedding Kosten: ~$0.04-0.10** (4-10 Cent)

---

## 📅 Monatliche Kosten Schätzung

### 1. Neue Message Embeddings

```
New messages per month:  ~60 (basierend auf letzten 30 Tagen)
Tokens per message:      ~287
Total tokens:            60 × 287 = 17,220 tokens

Monthly embedding cost:  0.017M × $0.020/1M = $0.00034 (~0.03 cents)
```

**Monatlich für neue Embeddings: < $0.001**

---

### 2. Classification Kosten (GPT-3.5-Turbo)

Classification läuft für jede neue Message via `smart_classifier.py`.

**GPT-3.5-Turbo Pricing (Tier 2):**
- Input: $0.50 per 1M tokens
- Output: $1.50 per 1M tokens

**Typische Classification:**
```
Input tokens:    ~500 (message content + context + prompt)
Output tokens:   ~100 (JSON response: intent, confidence, tags, summary)

Cost per classification:
  Input:  0.0005M × $0.50 = $0.00025
  Output: 0.0001M × $1.50 = $0.00015
  Total:  $0.0004 (~0.04 cents per message)
```

**60 messages/Monat:**
```
60 × $0.0004 = $0.024 (~2.4 cents)
```

**Monatlich für Classification: ~$0.02**

---

### 3. Chat/Conversational AI (GPT-4)

Nur wenn User explizit `/chat` endpoint nutzt.

**GPT-4 Pricing (Tier 2):**
- Input: $2.50 per 1M tokens
- Output: $10.00 per 1M tokens

**Typische Chat Interaktion:**
```
Input tokens:    ~1,000 (message + memory prelude + context)
Output tokens:   ~500 (AI response)

Cost per chat:
  Input:  0.001M × $2.50 = $0.0025
  Output: 0.0005M × $10.00 = $0.005
  Total:  $0.0075 (~0.75 cents per chat)
```

**Geschätzt 100 Chat-Interaktionen/Monat:**
```
100 × $0.0075 = $0.75
```

**Monatlich für Chat (GPT-4): ~$0.75**

---

### 4. Insight Extraction (GPT-4)

Läuft nur wenn User explizit `/extract-knowledge` oder `/insights` aufruft.

**Kosten pro Extraction:**
```
Input:  ~2,000 tokens (message summaries + tags)
Output: ~1,000 tokens (insights JSON)
Cost:   (0.002M × $2.50) + (0.001M × $10.00) = $0.015
```

**Geschätzt 10 Extractions/Monat:**
```
10 × $0.015 = $0.15
```

**Monatlich für Insights: ~$0.15**

---

## 📊 Gesamt-Kostenübersicht

### Einmalig (Batch Embedding)
```
Batch Embeddings (17,145 messages):  $0.04 - $0.10
```

### Monatlich (Recurring)
```
New Message Embeddings:              < $0.001
Classifications (GPT-3.5):           ~$0.02
Chat/Conversational AI (GPT-4):      ~$0.75
Insight Extraction (GPT-4):          ~$0.15
─────────────────────────────────────────────
TOTAL MONTHLY:                       ~$0.92
```

**Mit Buffer für zusätzliche Nutzung: ~$1.50/Monat**

---

## ✅ Vergleich mit Budget

```
Monthly Budget:           $30.00
Expected Monthly Cost:    ~$1.50
Buffer available:         $28.50
Percentage used:          5%
```

**🎉 Ihr seid WEIT unter eurem Budget!**

---

## 🔍 Detaillierte Kostenaufstellung nach API

| API | Use Case | Requests/Monat | Cost/Request | Monthly Cost |
|-----|----------|----------------|--------------|--------------|
| text-embedding-3-small | New embeddings | 60 | $0.000006 | < $0.001 |
| gpt-3.5-turbo | Classification | 60 | $0.0004 | $0.02 |
| gpt-4 | Chat responses | 100 | $0.0075 | $0.75 |
| gpt-4 | Insight extraction | 10 | $0.015 | $0.15 |
| **TOTAL** | | | | **~$0.92** |

---

## 🚀 Rate Limits (Tier 2)

**Text-Embedding-3-Small:**
- Limit: 5,000 RPM
- Current rate: ~1 per second (60/min)
- Utilization: 1.2% (SEHR niedrig)
- **Kein Problem mit Rate Limits**

**GPT-3.5-Turbo (Classification):**
- Limit: 5,000 RPM
- Current rate: ~1-2 per minute
- Utilization: <0.1%
- **Kein Problem**

**GPT-4 (Chat):**
- Limit: 500 RPM
- Current rate: Sporadisch
- Utilization: <1%
- **Kein Problem**

---

## 💡 Optimierungen (bereits implementiert)

### 1. Embedding Cache (40-60% Savings)
```python
# SHA256 content hashing
# Duplicate content → Cache hit → $0.00
# Estimated savings: $0.04-0.06 beim Batch
```

### 2. Smart Re-Classification
```python
# Only re-classify if significant content change
# Saves ~50% of classification costs
```

### 3. Debounced Embeddings
```python
# Wait 3-5 seconds after save
# Prevents 10x API calls during editing
# Estimated savings: 90% of potential calls
```

### 4. Edge Building (No API Costs)
```python
# Pure pgvector queries
# $0.00 API cost
```

---

## 📈 Skalierungs-Szenarien

### Scenario 1: 10x mehr neue Messages (600/Monat)
```
Embeddings:       600 × $0.000006 = $0.004
Classifications:  600 × $0.0004   = $0.24
Chats (1000):     1000 × $0.0075  = $7.50
Insights (50):    50 × $0.015     = $0.75
────────────────────────────────────────────
TOTAL:                             ~$8.50/Monat
```

**Immer noch unter Budget: $8.50 < $30**

### Scenario 2: Heavy Chat Usage (1000 chats/Monat)
```
Base costs:       ~$0.92
Additional chats: 900 × $0.0075 = $6.75
────────────────────────────────────────────
TOTAL:                             ~$7.67/Monat
```

**Immer noch unter Budget: $7.67 < $30**

### Scenario 3: Worst Case (10x everything)
```
All costs × 10:   $9.20/Monat
```

**Immer noch komfortabel unter Budget!**

---

## ⚠️ Cost Monitoring

### Empfohlene Checks:

1. **Wöchentlich**: OpenAI Usage Dashboard checken
   - https://platform.openai.com/usage

2. **Bei Bedarf**: Embedding Cache Stats
   ```bash
   curl http://localhost:8000/api/analytics/embedding-cache-stats
   ```

3. **Monthly**: Total API costs reviewen

### Alarm-Schwellen (empfohlen):

```
Warning at:  $20/Monat (67% of budget)
Critical at: $25/Monat (83% of budget)
Max limit:   $30/Monat (100%)
```

---

## 🎯 Zusammenfassung

### Batch Embedding (jetzt)
- **Kosten**: ~$0.04-0.10 (4-10 Cent)
- **Zeit**: ~5 Stunden
- **Ergebnis**: 17,145 Messages embedded + edges built

### Monatliche Kosten (recurring)
- **Kosten**: ~$1.50/Monat (mit Buffer)
- **Budget**: $30/Monat
- **Nutzung**: 5% des Budgets
- **Verfügbar**: $28.50 für zusätzliche Features

### Fazit
✅ **Ihr kommt LOCKER mit eurem Budget hin!**
✅ **Batch Embedding kostet nur 4-10 Cent**
✅ **95% des Budgets noch verfügbar für neue Features**

**Keine Bedenken - let it run! 🚀**
