# 🚀 Agentic Knowledge System - Quick Start

## Prerequisites

- Docker & Docker Compose
- OpenAI API Key
- 4GB+ RAM (for ML models)

## 1. Setup Environment

```bash
# Clone/setup your project
cd your-project-directory

# Create environment file
cp .env.example .env
# Edit .env and add your OPENAI_API_KEY
```

## 2. Start Services

```bash
# Start all services
docker-compose up -d

# View logs
docker-compose logs -f api
docker-compose logs -f agentic-ui
```

## 3. Initialize Database

```bash
# The database will auto-initialize with tables.sql
# Check if it's running
docker-compose exec postgres psql -U agent -d agentic -c "\dt"
```

## 4. Access the System

- **Frontend**: http://localhost:5173
- **API Docs**: http://localhost:8000/docs
- **Database Admin**: http://localhost:8080 (adminer)
- **Qdrant UI**: http://localhost:6333/dashboard

## 5. Test the System

### Basic Functionality Test

1. Open http://localhost:5173
2. Send a message: "I want to build a machine learning app"
3. Watch for classification results
4. Check API health: http://localhost:8000/health

### API Testing

```bash
# Test message creation
curl -X POST http://localhost:8000/api/messages \
  -H "Content-Type: application/json" \
  -d '{
    "session_id": "test_session_1",
    "content": "I have an idea for a startup",
    "role": "user"
  }'

# Check analytics status
curl http://localhost:8000/api/analytics/status

# Trigger clustering
curl -X POST http://localhost:8000/api/analytics/cluster-update
```

## 6. Run Analytics

```bash
# Trigger full analysis
curl -X POST http://localhost:8000/api/analytics/run-analysis

# Search knowledge base
curl "http://localhost:8000/api/analytics/search?query=startup&limit=5"

# Get cluster information
curl http://localhost:8000/api/analytics/clusters
```

## Troubleshooting

### Container Issues

```bash
# Restart services
docker-compose restart

# Rebuild API container
docker-compose build api
docker-compose up -d api

# Check container status
docker-compose ps
```

### Database Issues

```bash
# Connect to database
docker-compose exec postgres psql -U agent -d agentic

# Check tables
\dt

# View data
SELECT COUNT(*) FROM messages;
SELECT COUNT(*) FROM classifications;
```

### Memory Issues

```bash
# If ML models fail to load, increase Docker memory
# Or use quick analysis mode only:
curl -X POST http://localhost:8000/api/analytics/run-analysis \
  -H "Content-Type: application/json" \
  -d '{"mode": "quick"}'
```

## Development Workflow

1. **Frontend Changes**: Auto-reload at http://localhost:5173
2. **Backend Changes**: Auto-reload with volume mount
3. **Database Changes**: Apply via migrations or SQL scripts
4. **ML Model Updates**: Restart API container

## Production Deployment

1. Change `ENVIRONMENT=production` in .env
2. Update CORS origins for your domain
3. Use proper secrets management
4. Set up SSL/TLS
5. Configure backup for PostgreSQL volumes
6. Monitor resource usage (especially memory for ML models)

## Key Features

- ✅ **Real-time Classification**: Messages auto-classified with OpenAI
- ✅ **Dynamic Clustering**: Auto-groups related content
- ✅ **Semantic Search**: Vector-based knowledge retrieval
- ✅ **Multiple Analysis Modes**: TF-IDF, semantic embeddings, hybrid
- ✅ **Background Processing**: Non-blocking ML operations
- ✅ **Hot Reloading**: Fast development iteration

## Architecture Overview

```
┌─────────────────┐    ┌──────────────────┐    ┌─────────────────┐
│   Frontend      │◄──►│   FastAPI API    │◄──►│   PostgreSQL    │
│   (Vite/JS)     │    │   (Python)       │    │   (pgvector)    │
└─────────────────┘    └──────────────────┘    └─────────────────┘
                                │
                                ▼
                       ┌──────────────────┐    ┌─────────────────┐
                       │   Background     │◄──►│    Qdrant       │
                       │   ML Pipeline    │    │  (Vectors)      │
                       └──────────────────┘    └─────────────────┘
                                │
                                ▼
                       ┌──────────────────┐
                       │   OpenAI API     │
                       │ (Classification) │
                       └──────────────────┘
```

Your system is now ready for intelligent knowledge management! 🧠✨
