# CLAUDE.md - API Routes Directory

## 🎯 Routes Overview

The `routes/` directory contains **FastAPI endpoint definitions** that expose the core business logic via HTTP APIs. Each route module handles a specific domain of functionality with proper validation, error handling, and documentation.

### Architecture Philosophy

- **Separation of Concerns**: Routes handle HTTP, apps handle business logic
- **Async-First**: All endpoints are asynchronous for scalability
- **Validation**: Pydantic schemas for request/response validation
- **Error Handling**: Consistent error responses across all endpoints
- **Documentation**: Auto-generated OpenAPI/Swagger docs

## 📁 Route Structure

```
routes/
├── 💬 messages.py              # Message creation, chat, insights
├── 📋 conversations.py         # Conversation retrieval & management
├── 📦 bulk_import.py           # File upload & batch processing
├── 📁 analytics/               # Analytics endpoints (modularized)
│   ├── 📊 analytics.py         # Search & clustering
│   ├── 🏷️ classifications.py  # Classification management
│   ├── 🌐 clusters.py          # Cluster information & management
│   ├── 📈 status.py            # System health & analytics status
│   ├── 🏷️ suggest_tags.py     # AI-powered tag suggestions
│   └── 📄 __init__.py          # Analytics route registry
└── 📄 __init__.py              # Main route registry & imports
```

## 💬 Messages Routes

**File**: `messages.py`  
**Purpose**: Handle message creation, conversational AI, and insight extraction

### Core Endpoints

#### `POST /api/messages`

**Purpose**: Create and classify user messages

```python
@router.post("", response_model=dict)
async def create_message(message: MessageCreate, background_tasks: BackgroundTasks):
    # Creates message, triggers classification, updates analytics
```

#### `POST /api/messages/chat` 🧠

**Purpose**: Conversational AI with memory and RAG

```python
@router.post("/chat", response_model=dict)
async def chat_with_ai(message: MessageCreate, background_tasks: BackgroundTasks):
    # Enhanced chat with AI responses, memory, and context
```

**Response Example**:

```json
{
  "success": true,
  "user_message": { "id": "...", "content": "...", "created_at": "..." },
  "ai_response": {
    "content": "Intelligent response based on context...",
    "context_used": {
      "recent_messages": 5,
      "relevant_memories": 2,
      "user_interests": ["ai", "programming"]
    },
    "insights_extracted": 3
  }
}
```

#### `POST /api/messages/extract-knowledge`

**Purpose**: Generate structured knowledge documents

```python
@router.post("/extract-knowledge")
async def extract_knowledge_from_conversation(
    session_id: str = Query(...),
    format_type: str = Query("markdown", regex="^(markdown|json)$")
):
    # Extracts insights and generates knowledge documents
```

#### `GET /api/messages/insights/{session_id}`

**Purpose**: Get AI-extracted insights for a session

```python
@router.get("/insights/{session_id}")
async def get_session_insights(session_id: str, limit: int = Query(10)):
    # Returns cross-domain connections, project ideas, recurring themes
```

### Key Features

- **GPT-Powered Insights**: Uses GPT-4 for intelligent insight extraction
- **Background Processing**: Classification and clustering happen asynchronously
- **Memory Integration**: Conversational AI with persistent memory
- **Knowledge Generation**: Markdown and JSON knowledge document export

### Usage Examples

```bash
# Send conversational message
curl -X POST http://localhost:8000/api/messages/chat \
  -H "Content-Type: application/json" \
  -d '{"session_id": "user_123", "content": "I want to build an AI app", "role": "user"}'

# Extract knowledge from session
curl -X POST "http://localhost:8000/api/messages/extract-knowledge?session_id=user_123&format_type=markdown"

# Get session insights
curl "http://localhost:8000/api/messages/insights/user_123?limit=10"
```

## 📋 Conversations Routes

**File**: `conversations.py`  
**Purpose**: Retrieve and manage conversation data

### Core Endpoints

#### `GET /api/conversations/{conversation_id}`

**Purpose**: Get complete conversation with classifications

```python
@router.get("/{conversation_id}", response_model=ConversationResponse)
async def get_conversation(conversation_id: str):
    # Supports both UUID and session_id lookup
    # Returns messages with classification data and tags
```

**Response Structure**:

```json
{
  "id": "uuid",
  "session_id": "session_123",
  "title": "Conversation Title",
  "messages": [
    {
      "id": "msg_uuid",
      "role": "user",
      "content": "User message...",
      "classification": {
        "intent": "project_idea",
        "confidence": 85,
        "summary": "User wants to build an AI application",
        "tags": ["ai", "development", "startup"]
      }
    }
  ],
  "message_count": 15
}
```

### Key Features

- **Flexible Lookup**: Find conversations by UUID or session_id
- **Rich Metadata**: Includes classification data and extracted tags
- **Complete History**: Full conversation context with timestamps

### Usage Example

```bash
# Get conversation by session ID
curl http://localhost:8000/api/conversations/user_123

# Get conversation by UUID
curl http://localhost:8000/api/conversations/550e8400-e29b-41d4-a716-446655440000
```

## 📊 Analytics Routes Module

**Directory**: `analytics/`  
**Purpose**: Modularized analytics endpoints for search, clustering, system monitoring, and AI-powered features

### Core Endpoints

#### `GET /api/analytics/search` 🔍

**Purpose**: Multi-modal semantic search across knowledge base

```python
@router.get("/search", response_model=SearchResponse)
async def semantic_search(
    query: str = Query(...),
    limit: int = Query(10, ge=1, le=50),
    search_type: str = Query("quick", regex="^(quick|dynamic)$")
):
    # Hybrid database + vector search with fallback strategies
```

**Search Types**:

- **Quick**: Database text search with TF-IDF vectors
- **Dynamic**: Includes cluster-aware search with semantic similarity

#### `POST /api/analytics/cluster-update`

**Purpose**: Trigger intelligent clustering updates

```python
@router.post("/cluster-update", response_model=ClusterUpdateResponse)
async def trigger_cluster_update(
    background_tasks: BackgroundTasks,
    force: bool = Query(False)
):
    # Smart clustering that only updates when needed
```

#### `GET /api/analytics/clusters`

**Purpose**: Get current cluster information

```python
@router.get("/clusters")
async def get_current_clusters():
    # Returns cluster structure, tags, and metadata
```

#### `POST /api/analytics/run-analysis`

**Purpose**: Trigger comprehensive knowledge analysis

```python
@router.post("/run-analysis")
async def run_knowledge_analysis(background_tasks: BackgroundTasks):
    # Full system analysis using dynamic clustering
```

#### `GET /api/analytics/status`

**Purpose**: Get analytics system health status

```python
@router.get("/status", response_model=AnalyticsStatus)
async def get_analytics_status():
    # Database stats, clustering status, system health
```

### Key Features

- **Hybrid Search**: Combines database queries with vector similarity
- **Smart Clustering**: Only updates when significant new content exists
- **Fallback Strategies**: Graceful degradation when advanced features unavailable
- **Real-time Status**: Live monitoring of analytics components

### Usage Examples

```bash
# Search knowledge base
curl "http://localhost:8000/api/analytics/search?query=machine%20learning&limit=5&search_type=dynamic"

# Trigger clustering update
curl -X POST "http://localhost:8000/api/analytics/cluster-update?force=true"

# Get system status
curl http://localhost:8000/api/analytics/status

# Get current clusters
curl http://localhost:8000/api/analytics/clusters
```

### Classification Management (`analytics/classifications.py`)

**Purpose**: Manage AI classifications and tag suggestions

**Endpoints**:

- `GET /api/analytics/classifications/{message_id}` - Get classification for specific message
- `POST /api/analytics/classifications/batch` - Bulk classification operations
- `PUT /api/analytics/classifications/{id}` - Update classification data
- `DELETE /api/analytics/classifications/{id}` - Remove classification

### Cluster Management (`analytics/clusters.py`)

**Purpose**: Advanced cluster information and management

**Endpoints**:

- `GET /api/analytics/clusters/details` - Detailed cluster information
- `POST /api/analytics/clusters/merge` - Merge similar clusters
- `POST /api/analytics/clusters/split` - Split large clusters
- `GET /api/analytics/clusters/{cluster_id}/messages` - Get all messages in cluster

### System Status (`analytics/status.py`)

**Purpose**: Comprehensive system health monitoring

**Endpoints**:

- `GET /api/analytics/status/health` - Overall system health check
- `GET /api/analytics/status/database` - Database connection and stats
- `GET /api/analytics/status/qdrant` - Vector database status
- `GET /api/analytics/status/openai` - OpenAI API connectivity

### Tag Suggestions (`analytics/suggest_tags.py`)

**Purpose**: AI-powered tag suggestions and management

**Endpoints**:

- `GET /api/analytics/suggest-tags/{message_id}` - Get AI tag suggestions for message
- `POST /api/analytics/suggest-tags/batch` - Bulk tag suggestions
- `POST /api/analytics/suggest-tags/approve` - Approve suggested tags
- `GET /api/analytics/suggest-tags/popular` - Get most popular tags

### Usage Examples

```bash
# Get detailed cluster information
curl http://localhost:8000/api/analytics/clusters/details

# Get system health status
curl http://localhost:8000/api/analytics/status/health

# Get AI tag suggestions for a message
curl http://localhost:8000/api/analytics/suggest-tags/msg-uuid-123

# Bulk classification operation
curl -X POST http://localhost:8000/api/analytics/classifications/batch \
  -H "Content-Type: application/json" \
  -d '{"message_ids": ["id1", "id2"], "force_reclassify": true}'
```

## 📦 Bulk Import Routes

**File**: `bulk_import.py`  
**Purpose**: Production-grade file upload and batch processing system

### Core Endpoints

#### `POST /api/bulk-import/upload`

**Purpose**: Multi-file upload with background processing

```python
@router.post("/upload", response_model=BulkImportResponse)
async def bulk_upload_files(
    files: List[UploadFile] = File(...),
    auto_tag: bool = Form(True),
    cluster: bool = Form(True)
):
    # Supports Markdown, JSON, TXT files with auto-classification
```

#### `POST /api/bulk-import/folder`

**Purpose**: Upload entire folder structure as ZIP

```python
@router.post("/folder")
async def bulk_upload_folder(
    folder_zip: UploadFile = File(...),
    file_filter: str = Form("*")  # Glob pattern filtering
):
    # Extract and process entire folder structures
```

#### `POST /api/bulk-import/chatgpt-production`

**Purpose**: Advanced ChatGPT conversation import

```python
@router.post("/chatgpt-production")
async def import_chatgpt_production(
    file: UploadFile = File(...),
    enable_clustering: bool = Form(True),
    auto_classify: bool = Form(True)
):
    # Production-grade ChatGPT import with adaptive processing
```

#### `GET /api/bulk-import/status/{job_id}`

**Purpose**: Monitor bulk import job progress

```python
@router.get("/status/{job_id}", response_model=BulkImportStatus)
async def get_import_status(job_id: str):
    # Real-time progress tracking with error details
```

#### `POST /api/bulk-import/classify-bulk/{session_prefix}`

**Purpose**: Bulk classification for imported data

```python
@router.post("/classify-bulk/{session_prefix}")
async def classify_bulk_session(
    session_prefix: str,
    limit: int = Query(100),
    force: bool = Query(False)
):
    # Classify unclassified messages matching session prefix
```

### Supported File Formats

- **Markdown**: `.md`, `.txt` files processed as single messages
- **ChatGPT JSON**: Various ChatGPT export formats
- **ZIP Archives**: Bulk folder uploads with filtering

### Processing Features

- **Background Jobs**: Async processing with progress tracking
- **Auto-classification**: Optional AI tagging of imported content
- **Auto-clustering**: Trigger clustering updates after import
- **Error Resilience**: Partial success handling, detailed error logs
- **Memory Efficiency**: Streaming processing for large files

### Usage Examples

```bash
# Upload single file
curl -X POST http://localhost:8000/api/bulk-import/upload \
  -F "files=@notes.md" -F "auto_tag=true" -F "cluster=true"

# Upload folder as ZIP
curl -X POST http://localhost:8000/api/bulk-import/folder \
  -F "folder_zip=@knowledge.zip" -F "file_filter=*.md"

# Advanced ChatGPT import
curl -X POST http://localhost:8000/api/bulk-import/chatgpt-production \
  -F "file=@conversations.json" -F "auto_classify=true"

# Check job status
curl http://localhost:8000/api/bulk-import/status/job-uuid-123

# Bulk classify imported data
curl -X POST http://localhost:8000/api/bulk-import
```
