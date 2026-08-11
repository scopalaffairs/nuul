# CLAUDE.md - Apps Directory

## apps/ — the procedural service layer

Plain Python modules holding ML / AI / business logic, called directly by
`routes/` controllers. No classes-as-ceremony, no DI — procedural functions.
This is intentional (the Clean-Architecture service layer was removed).

Modules (23): `ai_clustering`, `canvas_connections`, `canvas_membership`,
`centroid_classifier`, `chatgpt_parser`, `classifier`, `cluster_labeling`,
`cluster_lookup`, `conversation_intelligence`, `conversational_agent`,
`deep_connection_analyzer`, `dynamic_clustering`, `galaxy_graph`,
`hybrid_search`, `insights_extractor`, `kb_edge_builder`,
`kb_suggestion_service`, `llm_export_parser`, `media_ocr`, `memory_prelude`,
`message_intelligence`, `simple_fast_clustering`, `smart_classifier`.

**Two of those have zero importers** and are listed here only so they are not
mistaken for part of the system: `centroid_classifier` and
`insights_extractor`. Both are complete features that were never wired up.
Wire or delete — see `docs/superpowers/OPEN-FINDINGS.md` §6.

`canvas_membership` and `canvas_connections` are the Canvas domain rules. They
are the exception to "procedural functions": they use small strategy classes,
because the copy-vs-reference decision is deliberately deferred and the strategy
seam is what keeps deferring it cheap. Read their docstrings before changing
Canvas persistence.

(`quick_analyzer_qdrant` removed 2026-07 — zero importers, deleted with the
Cluster View.)

There is no `intelligent_linker.py` (old docs referenced it — it does not exist).

---

## Module Details

### `simple_fast_clustering.py` — Primary Clustering Engine

Runs pgvector K-means on message embeddings to produce topic clusters.

**Key parameters:**
- `max_clusters = 30` (increased from 8 for better granularity at scale)
- Adaptive cluster count based on message volume:
  - ≤4 messages → 2 clusters
  - ≤10 → 3, ≤20 → 4, ≤50 → 6, ≤500 → 12, ≤2000 → 20, ≤10k → 25, >10k → 30

**Quality metrics:** `overall_quality` score + `separation_ratio` → grade (Poor / Fair / Good / Excellent)

**Usage:**
```python
from apps.simple_fast_clustering import SimpleFastClustering

clusterer = SimpleFastClustering(max_clusters=30)
result = await clusterer.cluster_messages(db)
# Returns: {"clusters": [...], "quality": {...}, "grade": "Good"}
```

---

### `kb_edge_builder.py` — Knowledge Graph Edge Builder

Computes and stores pre-computed relationships (edges) between messages. Designed for incremental processing of new/updated messages only.

**Edge weight formula:**
```
w = 0.70 × semantic_cosine + 0.20 × idf_tag_overlap + 0.10 × same_conversation
```

**IDF tag weighting:** Rare tags (e.g. `berge`, `schnee`) contribute much more to overlap score than ubiquitous tags (e.g. `dream`, `reflexion`). Prevents "all dreams" retrieval problem where high-frequency tags dilute discriminative signal.

**Optimized parameters:** `K=15` neighbors, `min_weight=0.4` threshold
- Coverage: ~82% of messages
- Avg edge weight: 0.555 (+30% quality vs 0.1 threshold)
- Avg edges per message: 6.8

**Tables:** Reads `messages`, `classification_tags`, writes `kb_edges` + `kb_edge_update_log`

**Usage:**
```python
from apps.kb_edge_builder import KBEdgeBuilder, build_edges_batch

# Batch: process all unprocessed
await build_edges_batch()

# Force rebuild
await build_edges_batch(force=True)

# Specific messages
await build_edges_batch(message_ids=[uuid1, uuid2])
```

---

### `deep_connection_analyzer.py` — Layer 2 Edge Analysis

LLM-powered deep analysis of knowledge graph edges. Runs on-demand after Layer 1 edges exist.

Adds to each edge:
- `connection_type` — semantic, causal, metaphorical, etc.
- `deep_explanation` — human-readable relationship description
- `relationship_axis` — thematic axis of the connection
- `deep_analysis_weight` — LLM confidence score

---

### `hybrid_search.py` — Multi-Modal Search

Combines multiple search strategies with Reciprocal Rank Fusion (RRF):

| Type | Strategy |
|------|----------|
| `hybrid` | Lexical (ts_rank_cd) + Semantic (pgvector cosine) merged via RRF |
| `quick` | Fast database text search with TF-IDF |
| `lexical` | Full-text search only (ts_rank_cd) |
| `qdrant` | Qdrant vector similarity only |

**Usage:**
```python
from apps.hybrid_search import HybridSearch

searcher = HybridSearch()
results = await searcher.search(query="mountain dream", search_type="hybrid", limit=10)
```

---

### `chatgpt_parser.py` — ChatGPT Import

Production-grade import for ChatGPT JSON exports. Handles small/medium/large datasets with adaptive strategies.

**Key behavior:**
- Reads `conv_data["create_time"]` for `conversations.created_at` (Unix timestamp → datetime)
- Reads `msg["create_time"]` for `messages.created_at`; falls back to `now + timedelta(seconds=i)` for order preservation
- Stores `original_create_time` in `meta` (SQLAlchemy `JSON`) for both conversations and messages (auditability)
- Batch insert via `asyncpg.executemany` for performance

**Retroactive timestamp fix:** `api/scripts/fix_chatgpt_timestamps.py`
```bash
# Dry run (safe, shows what would change)
python api/scripts/fix_chatgpt_timestamps.py conversations.json

# Apply
python api/scripts/fix_chatgpt_timestamps.py conversations.json --execute
```

---

### `classifier.py` / `smart_classifier.py` — Classification

OpenAI-powered intent classification and tag extraction. Runs in background after message save.

**Output per message:**
```json
{
  "intent": "project_idea",
  "confidence": 0.85,
  "tags": ["ai", "startup", "mvp"],
  "summary": "User wants to build an AI application"
}
```

**`smart_classifier.py`** adds routing logic: chooses between GPT-4o, GPT-3.5, and centroid-based fallback based on content complexity and quota.

---

### `conversational_agent.py` — AI Conversation

GPT-4 powered chat with persistent memory and RAG.

**Features:**
- Retrieves relevant past messages via Qdrant semantic search
- Builds context window from conversation history + related knowledge
- Extracts cross-domain insights after each exchange
- User profiling and adaptation over time

**Usage:**
```python
from apps.conversational_agent import get_ai_response

response = await get_ai_response(session_id, user_message)
# Returns: {"response": "...", "context_used": {...}, "insights_extracted": [...]}
```

---

### `conversation_intelligence.py` / `message_intelligence.py`

Batch analysis pipelines for extracting higher-level insights.

- **conversation_intelligence**: Analyzes full conversations for patterns, themes, recurring topics
- **message_intelligence**: Per-message enrichment (emotion, topic density, key entities)

---

### `kb_suggestion_service.py`

Generates content suggestions based on KB edges. Given a message ID, returns topically related notes ranked by edge weight.

---

### `memory_prelude.py`

Builds a memory context string injected into AI conversation prompts. Pulls from recent session history + top KB-related items.

---

## Development Notes

### Where new business logic goes
New ML / AI / analytics business logic belongs here, as a plain procedural
module. `domain/` is media-vertical-only — nothing else should import it, and
there is no separate use-cases layer to route through.

### Running scripts directly
```bash
# Build KB edges for unprocessed messages
cd api && python -m apps.kb_edge_builder

# Force rebuild all edges
cd api && python -m apps.kb_edge_builder --force

# Fix ChatGPT timestamps (dry run)
python scripts/fix_chatgpt_timestamps.py /path/to/conversations.json
```
