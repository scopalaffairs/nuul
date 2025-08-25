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
├── 📊 analytics.py             # Search, clustering, analytics
├── 📦 bulk_import.py           # File upload & batch processing
└── 📄 __init__.py              # Route registry & imports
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

## 📊 Analytics Routes

**File**: `analytics.py`  
**Purpose**: Search, clustering, analytics, and system monitoring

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

**Purpose**: Get analyti
