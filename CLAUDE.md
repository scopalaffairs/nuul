# CLAUDE.md - Agentic Knowledge System

## 🎯 Project Overview

**Agentic Knowledge System** is a production-ready, hybrid AI-human knowledge management platform that combines conversational AI, dynamic clustering, and knowledge graph visualization. It's designed for non-linear thinking and cross-domain connection discovery.

### Architecture Philosophy

- **Clean Architecture**: Domain-driven design with clear layer separation
- **Dependency Injection**: IoC container for loose coupling and testability
- **Minimalist Design**: Clean, functional UI inspired by midnight themes
- **Hybrid Intelligence**: AI-powered insights with human-in-the-loop approval
- **Non-linear Knowledge**: Discover surprising connections between concepts
- **Production-Ready**: Docker containerized with robust error handling

## 🏗️ System Architecture

### Clean Architecture Layers

```
┌─────────────────────────────────────────────────────────────┐
│                 PRESENTATION LAYER                          │
├─────────────────┬─────────────────┬─────────────────────────┤
│   Frontend      │   FastAPI       │   Knowledge Graph       │
│ (Vite + D3.js)  │  Controllers    │   Visualization         │
└─────────────────┴─────────────────┴─────────────────────────┘
                         │
┌─────────────────────────────────────────────────────────────┐
│                 APPLICATION LAYER                           │
├─────────────────┬─────────────────┬─────────────────────────┤
│   Use Cases     │   Dependency    │   Background            │
│  (Business      │   Injection     │   Services              │
│   Logic)        │   Container     │   (Event Bus)           │
└─────────────────┴─────────────────┴─────────────────────────┘
                         │
┌─────────────────────────────────────────────────────────────┐
│                  DOMAIN LAYER                               │
├─────────────────┬─────────────────┬─────────────────────────┤
│   Entities      │   Value         │   Repository            │
│  (Core Models)  │   Objects       │   Interfaces            │
└─────────────────┴─────────────────┴─────────────────────────┘
                         │
┌─────────────────────────────────────────────────────────────┐
│               INFRASTRUCTURE LAYER                          │
├─────────────────┬─────────────────┬─────────────────────────┤
│   PostgreSQL    │   Qdrant        │   External APIs         │
│   (Repositories)│   (Vectors)     │   (OpenAI)              │
└─────────────────┴─────────────────┴─────────────────────────┘
```

## 🚀 Key Features

### Core Functionality

- **Conversational AI with Memory**: GPT-4 powered with conversation context and RAG
- **Dynamic Clustering**: Auto-updating topic clusters based on new content
- **Semantic Search**: Multi-modal search across messages, tags, and clusters
- **Bulk Import**: Production-grade import for ChatGPT exports, Markdown, etc.
- **Knowledge Extraction**: Generate structured documents from conversations

### Advanced Features

- **Knowledge Graph Views**: Interactive visualization (Phase 1 ready to implement)
- **AI Connection Suggestions**: GPT discovers non-obvious relationships
- **Human-in-the-Loop**: Review and edit AI suggestions
- **Cross-Domain Insights**: Find connections between unrelated concepts
- **Real-time Analytics**: Live clustering and insight extraction

## 🛠️ Development Stack

### Backend (Python FastAPI)

```
FastAPI 0.104.1          # Modern async web framework
PostgreSQL + pgvector    # Primary database with vector support
Qdrant                   # Vector database for semantic search
SQLAlchemy 2.0          # Modern ORM with async support
Pydantic 2.x            # Data validation and serialization
Sentence Transformers   # Embedding models (CPU optimized)
OpenAI GPT-4            # Classification and conversational AI
```

### Frontend (Modern JavaScript + D3)

```
Vite 5.x                # Fast build tool with HMR
Vanilla JavaScript      # No framework overhead
D3.js 7.9.0             # Data visualization and graphs
Force-Graph 1.43.5      # Interactive graph visualization
Modern CSS3             # CSS Variables, Grid, Flexbox
Hot Module Reload       # Fast development iteration
Production Build        # Optimized static assets
```

### Infrastructure & Architecture

```
Docker Compose          # Multi-container orchestration
PostgreSQL 15 + pgvector # Vector-enabled database
Qdrant Vector DB        # Dedicated vector storage
Dependency Injector     # IoC container for clean architecture
Clean Architecture      # Domain-driven design layers
Event Bus               # Background task processing
Adminer                 # Database admin interface
Production-Ready        # Health checks, restart policies
```

## 📁 Project Structure

```
agentic-knowledge-system/
├── 📁 api/                     # FastAPI Backend (Clean Architecture)
│   ├── 📁 presentation/        # Controllers, DTOs, HTTP layer
│   ├── 📁 application/         # Use Cases (business logic)
│   ├── 📁 domain/              # Entities, value objects, interfaces
│   ├── 📁 infrastructure/      # Databases, external APIs, implementations
│   ├── 📁 core/                # Dependency injection container
│   ├── 📁 routes/              # API endpoint definitions
│   │   └── 📁 analytics/       # Analytics-specific routes
│   ├── 📁 apps/                # Legacy apps (being refactored)
│   ├── 📁 middleware/          # Error handling, CORS
│   ├── 📁 scripts/             # Utility scripts
│   └── 🐳 Dockerfile
├── 📁 agentic-ui/              # Vite Frontend + D3.js Visualization
│   ├── 📁 src/                 # Source code
│   │   ├── 📄 app.js           # Main application
│   │   ├── 📊 dashboard.js     # Analytics dashboard
│   │   ├── 🔍 cluster-explorer.js # Content exploration
│   │   ├── 🕸️ knowledge-graph-explorer.js # Graph visualization
│   │   ├── 🤖 ai-connection-service.js # AI connection suggestions
│   │   └── 📁 styles/          # CSS modules
│   ├── 🏠 index.html           # Main app entry
│   ├── 📦 package.json         # Dependencies (D3, Force-Graph)
│   └── ⚙️ vite.config.js
├── 📁 volumes/                 # Docker volumes
├── 🐳 docker-compose.yml       # Service orchestration
├── 📋 README.md                # Quick start guide
└── 🗺️ Roadmap.md               # Future development plan
```

## 🎮 Quick Start Commands

### Development

```bash
# Start all services
docker-compose up -d

# View logs
docker-compose logs -f api
docker-compose logs -f agentic-ui

# Database admin
open http://localhost:8080

# Frontend
open http://localhost:5173

# API docs
open http://localhost:8000/docs
```

### API Testing

```bash
# Health check
curl http://localhost:8000/health

# Send message
curl -X POST http://localhost:8000/api/messages/chat \
  -H "Content-Type: application/json" \
  -d '{"session_id": "test", "content": "Hello AI!", "role": "user"}'

# Semantic search
curl "http://localhost:8000/api/analytics/search?query=AI&limit=5"

# Trigger clustering
curl -X POST http://localhost:8000/api/analytics/cluster-update
```

### Bulk Import Examples

```bash
# Single file
curl -X POST http://localhost:8000/api/bulk-import/upload \
  -F "files=@notes.md" -F "auto_tag=true"

# ChatGPT conversations
curl -X POST http://localhost:8000/api/bulk-import/upload \
  -F "files=@conversations.json" -F "cluster=true"

# Entire folder as ZIP
curl -X POST http://localhost:8000/api/bulk-import/folder \
  -F "folder_zip=@knowledge.zip" -F "file_filter=*.md"
```

## 🧠 AI & ML Components

### Conversational Agent (`apps/conversational_agent.py`)

- GPT-4 powered responses with conversation memory
- RAG (Retrieval Augmented Generation) using Qdrant
- Context window management and user profiling
- Cross-domain insight extraction

### Dynamic Clustering (`apps/dynamic_clustering.py`)

- Auto-updating clusters based on new messages
- Hybrid TF-IDF + semantic clustering
- Intelligent cluster naming and optimization
- Real-time cluster health monitoring

### Classification System (`apps/classifier.py`)

- OpenAI GPT-3.5/GPT-4 for intent classification
- Tag extraction and confidence scoring
- Batch processing for bulk imports
- Error handling and fallback strategies

### Analytics Engine (`apps/main_analyzer.py`)

- Adaptive analysis (quick TF-IDF vs premium semantic)
- CPU-optimized embedding models
- Fallback strategies for resource constraints
- Performance monitoring and optimization

## 🔮 Roadmap Highlights

### Phase 1: Knowledge Graph Views (Next)

- Interactive 2D/3D graph visualization
- Message-centric exploration views
- AI connection suggestion interface
- Human approval workflow for connections

### Phase 2: Advanced AI Features

- Cross-domain connection discovery
- Metaphorical relationship detection
- Project idea extraction and tracking
- Personal insight generation

### Phase 3: Collaboration & Sharing

- Multi-user support
- Knowledge graph sharing
- Collaborative insight development
- Export/import between instances

## 🐛 Debugging & Development

### Common Issues

```bash
# Container not starting
docker-compose logs api
docker-compose restart

# Database connection issues
docker-compose exec postgres psql -U agent -d agentic

# Frontend build issues
cd agentic-ui && npm run dev

# Python dependency issues
cd api && pip install -r requirements.txt
```

### Development Tools

- **API Documentation**: http://localhost:8000/docs
- **Database Admin**: http://localhost:8080
- **Qdrant Dashboard**: http://localhost:6333/dashboard
- **Hot Reload**: Both frontend and backend support live reload
- **Debug Scripts**: `api/scripts/` contains testing utilities

## 📊 Monitoring & Analytics

### Key Metrics

- Message processing rate
- Classification accuracy
- Clustering quality score
- Search relevance metrics
- Memory usage and performance

### Health Checks

```bash
# System health
python api/scripts/init_db.py health

# Full API test suite
python api/scripts/test_api.py

# Database integrity
docker-compose exec postgres pg_isready
```

## 🤝 Contributing

1. **Fork & Clone**: Standard GitHub workflow
2. **Environment**: Copy `.env.example` to `.env`
3. **Development**: Use `docker-compose up -d` for full stack
4. **Testing**: Run test suite with `python api/scripts/test_api.py`
5. **Pull Request**: Include tests and documentation updates

## 🔒 Security Considerations

- OpenAI API key management via environment variables
- CORS configuration for production deployments
- Input validation and sanitization
- SQL injection protection via SQLAlchemy
- Rate limiting on API endpoints
- File upload validation and virus scanning

---

**💡 Pro Tip**: Use VS Code with the Claude extension for intelligent code completion and project assistance. This CLAUDE.md provides context for optimal AI-assisted development!
