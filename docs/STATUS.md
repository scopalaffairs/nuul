# System Status — Current State

> Last updated: 2026-02-25

This document captures the current operational state of the Agentic Knowledge System. It is meant to be kept up to date as the system evolves.

---

## Services

| Service | Status | Notes |
|---------|--------|-------|
| FastAPI (api) | ✅ Running | Port 8000, hot-reload via volume mount |
| Frontend (Vite) | ✅ Running | Port 5173, HMR enabled |
| PostgreSQL 15 + pgvector | ✅ Running | Port 5432, persistent volume at `./volumes/pgdata` |
| Qdrant | ✅ Running | Port 6333 HTTP, 6334 GRPC |
| pg_backup | ✅ Running | Auto-backup every 6h to `./volumes/backups/` |
| Adminer | ✅ Running | Port 8080 |

---

## Feature Status

### Focus Writer
| Feature | Status |
|---------|--------|
| Tiptap rich text editor | ✅ Working |
| Autosave (3s debounce) | ✅ Working |
| Manual save (Ctrl+S) | ✅ Working |
| New note (Ctrl+N) | ✅ Working |
| New Session button | ✅ Working — generates `focus_${Date.now()}` session |
| Drag & drop media | ✅ Working — uploads to /api/media/upload |
| Edit existing note | ✅ Working — PUT /api/messages/{id} |
| Context panel after save | ✅ Working — 1s delay, 3 parallel API calls |
| Semantic query truncation | ✅ Fixed — 200-char limit, headings stripped |

### Knowledge Graph / KB Edges
| Feature | Status |
|---------|--------|
| Layer 1: batch edge computation | ✅ Working — kb_edge_builder.py |
| IDF-weighted tag similarity | ✅ Active — rare tags weighted higher |
| Cosine similarity via pgvector | ✅ Active — 70% of edge weight |
| Same-conversation bonus | ✅ Active — 10% of edge weight |
| Layer 2: deep LLM edge analysis | ✅ Available — deep_connection_analyzer.py |
| /api/kb/{id}/related | ✅ Working |
| /api/kb/{id}/ego-graph | ✅ Working |

### Clustering
| Feature | Status |
|---------|--------|
| pgvector K-means | ✅ Working |
| Adaptive cluster count (up to 30) | ✅ Active — was 8, now 30 |
| Quality grades (Poor→Excellent) | ✅ Active |
| Cluster View removed 2026-07 | clusters survive as graph-node colors/labels |
| Auto-trigger after import | ✅ Working |

### Search
| Feature | Status |
|---------|--------|
| `hybrid` (lexical + semantic RRF) | ✅ Working |
| `quick` (database text search) | ✅ Working |
| `lexical` (ts_rank_cd only) | ✅ Working |
| `qdrant` (vector similarity) | ✅ Working |
| Frontend search_type whitelist | ✅ Fixed — was incorrectly allowing 'dynamic' |

### ChatGPT Import
| Feature | Status |
|---------|--------|
| Parse conversations from JSON | ✅ Working |
| Correct original timestamps | ✅ Fixed — reads `create_time` from JSON |
| Retroactive timestamp fix script | ✅ Available — `api/scripts/fix_chatgpt_timestamps.py` |
| Auto-classification after import | ✅ Working |
| Auto-clustering after import | ✅ Working |

### Classification
| Feature | Status |
|---------|--------|
| OpenAI background classification | ✅ Working |
| Tag extraction + storage | ✅ Working |
| Batch reclassification | ✅ Available via /api/bulk-import/classify-bulk |

### Media
| Feature | Status |
|---------|--------|
| Image upload | ✅ Working |
| Video/audio embed (Tiptap) | ✅ Working |
| PDF embed | ✅ Working |
| Presigned URLs | ✅ Working |

---

## Known Issues / Limitations

None currently tracked. File issues at the project level as they are discovered.

---

## Recent Improvements (Feb 2026)

### Bug Fixes
- `window.clusterExplorer` was null on page load → assigned after instantiation in dashboard.js
- Cluster router 404 → `clusters.py` re-registered in `main.py` (replacement `clustering.py` was never created)
- Frontend used `PATCH` for message updates → changed to `PUT` (matches backend)
- `search_type` frontend whitelist included non-existent `'dynamic'` → corrected to `['hybrid', 'quick', 'lexical', 'qdrant']`
- `sidebar-panel.js` used `.substring(-8)` (no-op) → fixed to `.slice(-8)` in 4 locations
- Analytics endpoint paths were `undefined/sessionId` → all 4 paths added to app-config.js

### Feature Improvements
- **Clustering**: max_clusters raised from 8 → 30, adaptive formula extended for large datasets
- **KB edges**: tag similarity now IDF-weighted — rare tags (e.g. `berge`) count more than ubiquitous ones (e.g. `dream`)
- **Context panel**: semantic query truncated to 200 chars with heading stripping — fixes "all dreams" retrieval when writing about mountains
- **Focus Writer**: "Neue Session" button added — allows creating separate sessions within a day
- **ChatGPT parser**: conversations now get correct original `created_at` from `create_time` field
- **Fix script**: `api/scripts/fix_chatgpt_timestamps.py` extended to correct `conversations.created_at` in addition to messages

---

## Architecture Notes

### Hybrid approach
- Clean Architecture (entities/repositories/use_cases) for stable CRUD: messages, conversations, media
- Simple modules in `apps/` for analytics/ML: clustering, search, classification, KB edges
- Migrate to Clean Arch only when a module's interface has stabilized

### Dual vector storage
- **pgvector** (PostgreSQL): primary for KB edges, clustering, hybrid search. Colocated with relational data, simpler ops.
- **Qdrant**: secondary, used for Qdrant-specific search queries and snapshots/exports

### Data flow for new message
```
POST /api/messages
  → store message (PostgreSQL)
  → background: classify (OpenAI) → store classification + tags
  → background: generate embedding (text-embedding-3-small) → store in pgvector
  → background: build KB edges (kb_edge_builder) → store in kb_edges
```

Clustering is not triggered per-message; rebuild the cache manually via
`POST /api/analytics/clusters/refresh` (palette: "Clustering neu berechnen").
