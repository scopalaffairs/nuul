# Agentic Knowledge System

A personal knowledge management system built around a Tiptap-based writing interface, semantic search, and an automatically maintained knowledge graph. Notes are embedded, classified, clustered, and linked — without manual tagging.

---

## Quick Start

### Prerequisites

- Docker & Docker Compose
- OpenAI API key
- 4 GB+ RAM

### 1. Configure environment

```bash
cp .env.example .env
# Edit .env and set OPENAI_API_KEY
```

### 2. Start services

```bash
docker-compose up -d

# Follow logs
docker-compose logs -f api
docker-compose logs -f frontend
```

The database initializes automatically from `tables.sql` on first run.

### 3. Access

| Service       | URL                              |
|---------------|----------------------------------|
| Frontend      | http://localhost:5173            |
| API docs      | http://localhost:8000/docs       |
| DB admin      | http://localhost:8080 (Adminer)  |
| Qdrant UI     | http://localhost:6333/dashboard  |

---

## Services

| Service     | Description                                        | Port(s)          |
|-------------|----------------------------------------------------|------------------|
| `api`       | FastAPI backend                                    | 8000             |
| `frontend`  | Vite dev server                                    | 5173             |
| `postgres`  | PostgreSQL 15 + pgvector                           | 5432             |
| `qdrant`    | Qdrant vector database                             | 6333 (HTTP), 6334 (GRPC) |
| `adminer`   | Database admin UI                                  | 8080             |
| `pg_backup` | Automated PostgreSQL backup every 6 hours          | —                |

---

## Features

### Focus Writer

Tiptap-based markdown editor with:

- Autosave on change + `Ctrl+S` manual save
- `Ctrl+N` — new session
- `Ctrl+K` — command palette / link insert
- "Neue Session" button (file-circle-plus icon) — starts a fresh session in localStorage without leaving the page
- Drag-and-drop support for images, video, audio, and PDF files (stored in `media_storage` volume)
- Dark mode

### Context Panel

After each save, the panel surfaces semantically related notes. The query is derived from the first 200 characters of the current note with headings stripped — this prevents overly broad retrieval (the "all dreams" problem). Sources used per query:

- `GET /api/kb/{id}/related` — pre-computed KB edges
- `GET /api/analytics/search` — semantic/hybrid search
- `GET /api/kb/{id}/ego-graph` — local graph neighborhood

### Knowledge Graph

Edges between KB entries are computed with blended weights and cached in a `kb_edges` table:

- 70% cosine similarity (pgvector)
- 20% IDF-weighted tag overlap
- 10% same-conversation bonus

### Clustering

Clustering runs as a batch job that feeds the graph view's node colors, not a standalone view. Trigger a rebuild via the palette command "Clustering neu berechnen" or `curl -X POST http://localhost:8000/api/analytics/clusters/refresh`.

### Classification

After every message save, a background task calls OpenAI to extract intent and tags. Results are stored and used for search ranking and graph weighting.

### Semantic Embeddings

Embeddings are generated with `text-embedding-3-small` (or a local model if configured). Automatic backfill runs for any messages missing embeddings.

### Search

Multi-modal search via `GET /api/analytics/search`:

| `search_type` | Description                          |
|---------------|--------------------------------------|
| `hybrid`      | pgvector + lexical, merged ranking   |
| `quick`       | Fast approximate vector search       |
| `lexical`     | Full-text search only                |
| `qdrant`      | Qdrant-backed vector search          |

### ChatGPT Import

Bulk import from a ChatGPT JSON export:

```bash
POST /api/bulk-import/chatgpt-production
```

Timestamps are read from the `create_time` field in the export. If you imported conversations before this fix was applied, use the retroactive fix script (see Scripts section below).

---

## API Reference

```bash
# Create a message
POST /api/messages

# AI conversation turn
POST /api/messages/chat

# Get a conversation
GET /api/conversations/{id}

# Semantic search
GET /api/analytics/search?query=...&limit=5&search_type=hybrid

# Get cluster info (feeds graph node colors)
GET /api/analytics/clusters

# System health
GET /api/analytics/status

# ChatGPT bulk import
POST /api/bulk-import/chatgpt-production

# Related messages via KB edges
GET /api/kb/{message_id}/related

# Ego-graph subgraph
GET /api/kb/{message_id}/ego-graph
```

---

## Scripts

### Fix ChatGPT import timestamps

`api/scripts/fix_chatgpt_timestamps.py`

Retroactively corrects `created_at` timestamps for previously imported ChatGPT conversations by reading the original `create_time` values from a JSON export.

```bash
# Dry run — shows what would change
python api/scripts/fix_chatgpt_timestamps.py conversations.json

# Apply changes
python api/scripts/fix_chatgpt_timestamps.py conversations.json --execute
```

---

## Architecture

```
┌──────────────────┐     ┌───────────────────┐     ┌──────────────────┐
│  Frontend        │◄───►│  FastAPI (Python)  │◄───►│  PostgreSQL 15   │
│  Vite + Vanilla  │     │  SQLAlchemy +      │     │  + pgvector      │
│  JavaScript      │     │  asyncpg           │     └──────────────────┘
└──────────────────┘     └───────────────────┘
                                  │
                    ┌─────────────┴─────────────┐
                    ▼                           ▼
          ┌──────────────────┐       ┌──────────────────┐
          │  Qdrant          │       │  OpenAI API       │
          │  (vector search) │       │  GPT-4o + embeds  │
          └──────────────────┘       └──────────────────┘
```

- **Backend**: FastAPI, SQLAlchemy, asyncpg — Clean Architecture for CRUD, simple modules for analytics and ML
- **Frontend**: Vite + Vanilla JavaScript (no framework)
- **Primary vector store**: PostgreSQL + pgvector (`text-embedding-3-small`)
- **Secondary vector store**: Qdrant (parallel, used for Qdrant-specific queries)
- **AI**: OpenAI GPT-4o for chat, `text-embedding-3-small` for embeddings

---

## Troubleshooting

```bash
# Restart all services
docker-compose restart

# Rebuild the API container
docker-compose build api && docker-compose up -d api

# Check container status
docker-compose ps

# Connect to the database
docker-compose exec postgres psql -U agent -d agentic

# Inspect tables
\dt
SELECT COUNT(*) FROM messages;
SELECT COUNT(*) FROM kb_edges;
```
