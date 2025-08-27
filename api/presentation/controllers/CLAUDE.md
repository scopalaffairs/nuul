# CLAUDE.md - Presentation Controllers

## 🎯 Controllers Overview

The `controllers/` directory contains **HTTP request handlers** that implement the presentation layer of the Clean Architecture. Controllers are responsible for handling HTTP-specific concerns, validating input, orchestrating use cases, and formatting responses while remaining thin and focused on HTTP protocol details.

### Controller Responsibilities

- **HTTP Request Handling**: Process incoming HTTP requests and extract data
- **Input Validation**: Validate request data and parameters
- **Use Case Orchestration**: Delegate business logic to application use cases
- **Response Formatting**: Convert domain results to appropriate HTTP responses
- **Error Handling**: Translate domain errors to HTTP status codes
- **Authentication/Authorization**: Handle security concerns (when implemented)
- **Content Negotiation**: Handle different response formats (JSON, etc.)

## 📁 Controllers Structure

```
controllers/
├── 💬 message_controller.py          # Message-related HTTP operations
├── 📋 conversation_controller.py     # Conversation HTTP operations
└── 📄 __init__.py                    # Controller exports
```

## 💬 Message Controller

### MessageController (`message_controller.py`)

**Purpose**: Handle HTTP requests related to message operations including creation, chat, and insight extraction

**Controller Implementation**:

```python
from fastapi import APIRouter, Depends, HTTPException, BackgroundTasks
from fastapi.responses import JSONResponse
from typing import Optional
import logging
from datetime import datetime

from presentation.dto.message_dto import (
    CreateMessageRequest, CreateMessageResponse,
    ChatRequest, ChatResponse,
    ExtractInsightsRequest, ExtractInsightsResponse
)
from application.use_cases.create_message import CreateMessageUseCase
from application.use_cases.chat_with_ai import ChatWithAIUseCase
from application.use_cases.extract_insights import ExtractInsightsUseCase
from core.container import (
    get_create_message_use_case,
    get_chat_with_ai_use_case,
    get_extract_insights_use_case
)
from domain.exceptions import (
    ValidationError, EntityNotFoundError, 
    BusinessRuleViolationError
)
from presentation.middleware.error_handler import handle_domain_error

class MessageController:
    """HTTP controller for message operations."""
    
    def __init__(self):
        self.router = APIRouter(prefix="/messages", tags=["messages"])
        self._register_routes()
    
    def _register_routes(self):
        """Register all HTTP routes for this controller."""
        self.router.post("", response_model=CreateMessageResponse)(self.create_message)
        self.router.post("/chat", response_model=ChatResponse)(self.chat_with_ai)
        self.router.post("/extract-knowledge")(self.extract_knowledge)
        self.router.get("/insights/{session_id}")(self.get_session_insights)
    
    async def create_message(
        self,
        request: CreateMessageRequest,
        background_tasks: BackgroundTasks,
        use_case: CreateMessageUseCase = Depends(get_create_message_use_case)
    ) -> CreateMessageResponse:
        """
        Create a new message with automatic classification.
        
        HTTP POST /api/messages
        
        Features:
        - Validates request data
        - Creates message via use case
        - Triggers background classification
        - Returns created message details
        """
        
        try:
            # Validate request (additional HTTP-specific validation)
            self._validate_create_message_request(request)
            
            # Execute use case
            result = await use_case.execute(request)
            
            # Schedule background tasks
            if result.success:
                background_tasks.add_task(
                    self._trigger_background_classification,
                    result.message.id
                )
                
                background_tasks.add_task(
                    self._update_conversation_analytics,
                    result.conversation_id
                )
            
            # Convert to HTTP response
            return CreateMessageResponse(
                success=result.success,
                message=result.message,
                conversation_id=result.conversation_id,
                classification_scheduled=result.success
            )
            
        except ValidationError as e:
            logging.warning(f"Validation error in create_message: {e}")
            raise HTTPException(status_code=400, detail=str(e))
            
        except BusinessRuleViolationError as e:
            logging.warning(f"Business rule violation in create_message: {e}")
            raise HTTPException(status_code=422, detail=str(e))
            
        except Exception as e:
            logging.error(f"Unexpected error in create_message: {e}")
            raise HTTPException(status_code=500, detail="Internal server error")
    
    async def chat_with_ai(
        self,
        request: ChatRequest,
        background_tasks: BackgroundTasks,
        use_case: ChatWithAIUseCase = Depends(get_chat_with_ai_use_case)
    ) -> ChatResponse:
        """
        Handle conversational AI interaction with context and memory.
        
        HTTP POST /api/messages/chat
        
        Features:
        - Validates chat request
        - Manages conversation context
        - Generates AI response via use case
        - Handles streaming responses (future)
        - Updates conversation state
        """
        
        try:
            # Validate chat request
            self._validate_chat_request(request)
            
            # Execute chat use case
            result = await use_case.execute(request)
            
            # Schedule background tasks for successful chats
            if result.success:
                background_tasks.add_task(
                    self._extract_conversation_insights,
                    result.conversation_id
                )
                
                background_tasks.add_task(
                    self._update_clustering_if_needed,
                    result.user_message.id,
                    result.ai_response.get("message_id")
                )
            
            # Convert to HTTP response
            return ChatResponse(
                success=result.success,
                user_message=result.user_message,
                ai_response=result.ai_response,
                conversation_id=result.conversation_id,
                context_used=result.context_used,
                insights_extracted=result.insights_extracted
            )
            
        except ValidationError as e:
            logging.warning(f"Validation error in chat_with_ai: {e}")
            raise HTTPException(status_code=400, detail=str(e))
            
        except EntityNotFoundError as e:
            logging.warning(f"Entity not found in chat_with_ai: {e}")
            raise HTTPException(status_code=404, detail=str(e))
            
        except Exception as e:
            logging.error(f"Unexpected error in chat_with_ai: {e}")
            raise HTTPException(status_code=500, detail="Internal server error")
    
    async def extract_knowledge(
        self,
        session_id: str,
        format_type: str = "markdown",
        background_tasks: BackgroundTasks,
        use_case: ExtractInsightsUseCase = Depends(get_extract_insights_use_case)
    ) -> JSONResponse:
        """
        Extract structured knowledge documents from conversation.
        
        HTTP POST /api/messages/extract-knowledge
        
        Features:
        - Validates session and format parameters
        - Extracts insights via use case
        - Supports multiple output formats
        - Returns structured knowledge data
        """
        
        try:
            # Validate parameters
            if format_type not in ["markdown", "json"]:
                raise ValidationError("Format must be 'markdown' or 'json'")
            
            if not session_id or len(session_id.strip()) == 0:
                raise ValidationError("Session ID is required")
            
            # Create extraction request
            request = ExtractInsightsRequest(
                session_id=session_id.strip(),
                format_type=format_type
            )
            
            # Execute use case
            result = await use_case.execute(request)
            
            # Schedule background analytics update
            background_tasks.add_task(
                self._update_knowledge_extraction_stats,
                session_id,
                result.insights_count
            )
            
            # Return appropriate response based on format
            if format_type == "markdown":
                return JSONResponse(
                    content={
                        "knowledge_document": result.knowledge_document,
                        "format": "markdown",
                        "insights_count": result.insights_count,
                        "generated_at": result.generated_at.isoformat()
                    }
                )
            else:
                return JSONResponse(
                    content={
                        "structured_data": result.structured_data,
                        "format": "json",
                        "insights_count": result.insights_count,
                        "generated_at": result.generated_at.isoformat()
                    }
                )
                
        except ValidationError as e:
            logging.warning(f"Validation error in extract_knowledge: {e}")
            raise HTTPException(status_code=400, detail=str(e))
            
        except EntityNotFoundError as e:
            logging.warning(f"Session not found in extract_knowledge: {e}")
            raise HTTPException(status_code=404, detail="Session not found")
            
        except Exception as e:
            logging.error(f"Unexpected error in extract_knowledge: {e}")
            raise HTTPException(status_code=500, detail="Internal server error")
    
    async def get_session_insights(
        self,
        session_id: str,
        limit: int = 10,
        use_case: ExtractInsightsUseCase = Depends(get_extract_insights_use_case)
    ) -> JSONResponse:
        """
        Get AI-extracted insights for a specific session.
        
        HTTP GET /api/messages/insights/{session_id}
        
        Features:
        - Validates session_id parameter
        - Supports pagination via limit
        - Returns insights with metadata
        - Handles empty results gracefully
        """
        
        try:
            # Validate parameters
            if not session_id or len(session_id.strip()) == 0:
                raise ValidationError("Session ID is required")
            
            if limit <= 0 or limit > 100:
                raise ValidationError("Limit must be between 1 and 100")
            
            # Execute use case
            result = await use_case.get_session_insights(
                session_id=session_id.strip(),
                limit=limit
            )
            
            # Format response
            return JSONResponse(
                content={
                    "session_id": session_id,
                    "insights": result.insights,
                    "total_insights": len(result.insights),
                    "cross_domain_connections": result.cross_domain_connections,
                    "project_ideas": result.project_ideas,
                    "recurring_themes": result.recurring_themes,
                    "generated_at": result.generated_at.isoformat()
                }
            )
            
        except ValidationError as e:
            logging.warning(f"Validation error in get_session_insights: {e}")
            raise HTTPException(status_code=400, detail=str(e))
            
        except EntityNotFoundError as e:
            logging.warning(f"Session not found in get_session_insights: {e}")
            raise HTTPException(status_code=404, detail="Session not found")
            
        except Exception as e:
            logging.error(f"Unexpected error in get_session_insights: {e}")
            raise HTTPException(status_code=500, detail="Internal server error")
    
    # Private validation methods
    
    def _validate_create_message_request(self, request: CreateMessageRequest):
        """Perform HTTP-specific validation for create message requests."""
        
        if not request.content or len(request.content.strip()) == 0:
            raise ValidationError("Message content cannot be empty")
        
        if len(request.content) > 50000:  # 50KB limit
            raise ValidationError("Message content exceeds maximum length")
        
        if not request.session_id or len(request.session_id.strip()) == 0:
            raise ValidationError("Session ID is required")
        
        if len(request.session_id) > 255:
            raise ValidationError("Session ID too long")
        
        if request.role not in ["user", "assistant"]:
            raise ValidationError("Role must be 'user' or 'assistant'")
    
    def _validate_chat_request(self, request: ChatRequest):
        """Perform HTTP-specific validation for chat requests."""
        
        # Reuse message validation
        self._validate_create_message_request(request)
        
        # Additional chat-specific validation
        if request.context_limit and (request.context_limit < 1 or request.context_limit > 50):
            raise ValidationError("Context limit must be between 1 and 50")
        
        if request.max_tokens and (request.max_tokens < 1 or request.max_tokens > 4000):
            raise ValidationError("Max tokens must be between 1 and 4000")
        
        if request.temperature and (request.temperature < 0.0 or request.temperature > 2.0):
            raise ValidationError("Temperature must be between 0.0 and 2.0")
    
    # Background task methods
    
    async def _trigger_background_classification(self, message_id: str):
        """Trigger background classification for message."""
        try:
            # This would integrate with the background task service
            logging.info(f"Scheduling classification for message: {message_id}")
            # Implementation depends on background service setup
        except Exception as e:
            logging.error(f"Failed to schedule classification for {message_id}: {e}")
    
    async def _update_conversation_analytics(self, conversation_id: str):
        """Update analytics for conversation."""
        try:
            logging.info(f"Updating analytics for conversation: {conversation_id}")
            # Implementation depends on analytics service
        except Exception as e:
            logging.error(f"Failed to update analytics for {conversation_id}: {e}")
    
    async def _extract_conversation_insights(self, conversation_id: str):
        """Extract insights from conversation."""
        try:
            logging.info(f"Extracting insights for conversation: {conversation_id}")
            # Implementation depends on insight extraction service
        except Exception as e:
            logging.error(f"Failed to extract insights for {conversation_id}: {e}")
    
    async def _update_clustering_if_needed(self, user_message_id: str, ai_message_id: Optional[str]):
        """Update clustering with new messages if threshold reached."""
        try:
            logging.info(f"Checking clustering update for messages: {user_message_id}, {ai_message_id}")
            # Implementation depends on clustering service
        except Exception as e:
            logging.error(f"Failed to update clustering: {e}")
    
    async def _update_knowledge_extraction_stats(self, session_id: str, insights_count: int):
        """Update knowledge extraction statistics."""
        try:
            logging.info(f"Updating extraction stats for session {session_id}: {insights_count} insights")
            # Implementation depends on analytics service
        except Exception as e:
            logging.error(f"Failed to update extraction stats: {e}")
```

## 📋 Conversation Controller

### ConversationController (`conversation_controller.py`)

**Purpose**: Handle HTTP requests for conversation retrieval and management operations

**Controller Implementation**:

```python
from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import JSONResponse
from typing import Optional, List
import logging
from uuid import UUID

from presentation.dto.conversation_dto import ConversationResponse
from application.use_cases.get_conversation import GetConversationUseCase
from core.container import get_get_conversation_use_case
from domain.exceptions import ValidationError, EntityNotFoundError

class ConversationController:
    """HTTP controller for conversation operations."""
    
    def __init__(self):
        self.router = APIRouter(prefix="/conversations", tags=["conversations"])
        self._register_routes()
    
    def _register_routes(self):
        """Register all HTTP routes for this controller."""
        self.router.get("/{conversation_id}", response_model=ConversationResponse)(
            self.get_conversation
        )
        self.router.get("/{conversation_id}/summary")(self.get_conversation_summary)
        self.router.get("/{conversation_id}/messages")(self.get_conversation_messages)
    
    async def get_conversation(
        self,
        conversation_id: str,
        include_classifications: bool = Query(True, description="Include message classifications"),
        message_limit: Optional[int] = Query(None, description="Limit number of messages returned"),
        use_case: GetConversationUseCase = Depends(get_get_conversation_use_case)
    ) -> ConversationResponse:
        """
        Retrieve complete conversation with messages and classifications.
        
        HTTP GET /api/conversations/{conversation_id}
        
        Features:
        - Supports UUID or session_id lookup
        - Optional classification data inclusion
        - Optional message pagination
        - Rich conversation metadata
        """
        
        try:
            # Validate conversation_id parameter
            self._validate_conversation_id(conversation_id)
            
            # Create use case request
            request = GetConversationRequest(
                conversation_id=conversation_id.strip(),
                include_classifications=include_classifications,
                message_limit=message_limit
            )
            
            # Execute use case
            result = await use_case.execute(request)
            
            if not result:
                raise EntityNotFoundError(f"Conversation not found: {conversation_id}")
            
            # Convert to HTTP response
            return ConversationResponse(
                id=str(result.conversation.id),
                session_id=result.conversation.session_id,
                title=result.conversation.title,
                messages=result.messages_with_classifications,
                message_count=result.total_message_count,
                created_at=result.conversation.created_at,
                updated_at=result.conversation.updated_at,
                metadata={
                    "classifications_included": include_classifications,
                    "messages_truncated": message_limit is not None and result.total_message_count > message_limit,
                    "last_activity": result.conversation.last_activity
                }
            )
            
        except ValidationError as e:
            logging.warning(f"Validation error in get_conversation: {e}")
            raise HTTPException(status_code=400, detail=str(e))
            
        except EntityNotFoundError as e:
            logging.warning(f"Conversation not found: {e}")
            raise HTTPException(status_code=404, detail=str(e))
            
        except Exception as e:
            logging.error(f"Unexpected error in get_conversation: {e}")
            raise HTTPException(status_code=500, detail="Internal server error")
    
    async def get_conversation_summary(
        self,
        conversation_id: str,
        use_case: GetConversationUseCase = Depends(get_get_conversation_use_case)
    ) -> JSONResponse:
        """
        Get conversation summary without loading all messages.
        
        HTTP GET /api/conversations/{conversation_id}/summary
        
        Features:
        - Lightweight conversation metadata
        - Message statistics
        - Performance optimized
        - No message content loading
        """
        
        try:
            # Validate conversation_id
            self._validate_conversation_id(conversation_id)
            
            # Execute summary use case
            result = await use_case.get_conversation_summary(conversation_id.strip())
            
            if not result:
                raise EntityNotFoundError(f"Conversation not found: {conversation_id}")
            
            # Return summary response
            return JSONResponse(
                content={
                    "id": str(result.conversation.id),
                    "session_id": result.conversation.session_id,
                    "title": result.conversation.title,
                    "created_at": result.conversation.created_at.isoformat(),
                    "updated_at": result.conversation.updated_at.isoformat(),
                    "last_activity": result.conversation.last_activity.isoformat(),
                    "statistics": {
                        "total_messages": result.statistics.total_messages,
                        "user_messages": result.statistics.user_messages,
                        "ai_messages": result.statistics.ai_messages,
                        "average_message_length": result.statistics.average_message_length,
                        "first_message_at": result.statistics.first_message_at.isoformat() if result.statistics.first_message_at else None,
                        "last_message_at": result.statistics.last_message_at.isoformat() if result.statistics.last_message_at else None
                    }
                }
            )
            
        except ValidationError as e:
            logging.warning(f"Validation error in get_conversation_summary: {e}")
            raise HTTPException(status_code=400, detail=str(e))
            
        except EntityNotFoundError as e:
            logging.warning(f"Conversation not found in summary: {e}")
            raise HTTPException(status_code=404, detail=str(e))
            
        except Exception as e:
            logging.error(f"Unexpected error in get_conversation_summary: {e}")
            raise HTTPException(status_code=500, detail="Internal server error")
    
    async def get_conversation_messages(
        self,
        conversation_id: str,
        limit: int = Query(50, description="Maximum messages to return"),
        offset: int = Query(0, description="Messages to skip"),
        role_filter: Optional[str] = Query(None, description="Filter by message role"),
        use_case: GetConversationUseCase = Depends(get_get_conversation_use_case)
    ) -> JSONResponse:
        """
        Get paginated conversation messages with filtering.
        
        HTTP GET /api/conversations/{conversation_id}/messages
        
        Features:
        - Pagination support (limit/offset)
        - Role-based filtering
        - Message classification data
        - Optimized for large conversations
        """
        
        try:
            # Validate parameters
            self._validate_conversation_id(conversation_id)
            self._validate_pagination_params(limit, offset)
            self._validate_role_filter(role_filter)
            
            # Create messages request
            request = GetConversationMessagesRequest(
                conversation_id=conversation_id.strip(),
                limit=limit,
                offset=offset,
                role_filter=role_filter
            )
            
            # Execute use case
            result = await use_case.get_conversation_messages(request)
            
            # Format response
            return JSONResponse(
                content={
                    "conversation_id": conversation_id,
                    "messages": [
                        {
                            "id": str(msg.id),
                            "content": msg.content,
                            "role": msg.role,
                            "created_at": msg.created_at.isoformat(),
                            "metadata": msg.metadata,
                            "classification": {
                                "intent": msg.classification.intent,
                                "confidence": msg.classification.confidence,
                                "tags": msg.classification.tags,
                                "summary": msg.classification.summary
                            } if msg.classification else None
                        }
                        for msg in result.messages
                    ],
                    "pagination": {
                        "limit": limit,
                        "offset": offset,
                        "total_messages": result.total_count,
                        "has_more": result.has_more,
                        "next_offset": offset + limit if result.has_more else None
                    },
                    "filters": {
                        "role_filter": role_filter
                    }
                }
            )
            
        except ValidationError as e:
            logging.warning(f"Validation error in get_conversation_messages: {e}")
            raise HTTPException(status_code=400, detail=str(e))
            
        except EntityNotFoundError as e:
            logging.warning(f"Conversation not found in messages: {e}")
            raise HTTPException(status_code=404, detail=str(e))
            
        except Exception as e:
            logging.error(f"Unexpected error in get_conversation_messages: {e}")
            raise HTTPException(status_code=500, detail="Internal server error")
    
    # Private validation methods
    
    def _validate_conversation_id(self, conversation_id: str):
        """Validate conversation ID parameter."""
        if not conversation_id or len(conversation_id.strip()) == 0:
            raise ValidationError("Conversation ID is required")
        
        if len(conversation_id) > 255:
            raise ValidationError("Conversation ID too long")
    
    def _validate_pagination_params(self, limit: int, offset: int):
        """Validate pagination parameters."""
        if limit <= 0 or limit > 1000:
            raise ValidationError("Limit must be between 1 and 1000")
        
        if offset < 0:
            raise ValidationError("Offset must be non-negative")
    
    def _validate_role_filter(self, role_filter: Optional[str]):
        """Validate role filter parameter."""
        if role_filter and role_filter not in ["user", "assistant"]:
            raise ValidationError("Role filter must be 'user' or 'assistant'")
```

## 🏗️ Controller Base Classes and Patterns

### Base Controller Pattern

```python
from abc import ABC
from fastapi import HTTPException
import logging
from typing import Dict, Any

class BaseController(ABC):
    """Base controller with common functionality."""
    
    def __init__(self):
        self.logger = logging.getLogger(self.__class__.__name__)
    
    def _handle_domain_error(self, error: Exception, context: Dict[str, Any] = None):
        """Convert domain errors to appropriate HTTP responses."""
        
        if isinstance(error, ValidationError):
            self.logger.warning(f"Validation error: {error}")
            raise HTTPException(status_code=400, detail=str(error))
        
        elif isinstance(error, EntityNotFoundError):
            self.logger.warning(f"Entity not found: {error}")
            raise HTTPException(status_code=404, detail=str(error))
        
        elif isinstance(error, BusinessRuleViolationError):
            self.logger.warning(f"Business rule violation: {error}")
            raise HTTPException(status_code=422, detail=str(error))
        
        elif isinstance(error, AuthenticationError):
            self.logger.warning(f"Authentication error: {error}")
            raise HTTPException(status_code=401, detail="Authentication required")
        
        elif isinstance(error, AuthorizationError):
            self.logger.warning(f"Authorization error: {error}")
            raise HTTPException(status_code=403, detail="Access denied")
        
        else:
            # Log unexpected errors with context
            error_context = f" Context: {context}" if context else ""
            self.logger.error(f"Unexpected error: {error}{error_context}")
            raise HTTPException(status_code=500, detail="Internal server error")
    
    def _validate_uuid_param(self, param_value: str, param_name: str) -> UUID:
        """Validate and convert UUID parameter."""
        try:
            return UUID(param_value)
        except ValueError:
            # If not UUID, assume it's a string identifier (like session_id)
            if not param_value or len(param_value.strip()) == 0:
                raise ValidationError(f"{param_name} cannot be empty")
            return param_value.strip()
    
    def _create_paginated_response(
        self, 
        items: List[Any], 
        total_count: int,
        limit: int, 
        offset: int
    ) -> Dict[str, Any]:
        """Create standardized paginated response."""
        return {
            "items": items,
            "pagination": {
                "total_count": total_count,
                "limit": limit,
                "offset": offset,
                "has_more": offset + limit < total_count,
                "next_offset": offset + limit if offset + limit < total_count else None,
                "page": (offset // limit) + 1 if limit > 0 else 1,
                "total_pages": (total_count + limit - 1) // limit if limit > 0 else 1
            }
        }
```

## 🧪 Testing Controllers

### Controller Unit Testing

```python
import pytest
from fastapi.testclient import TestClient
from unittest.mock import AsyncMock, Mock

from presentation.controllers.message_controller import MessageController
from application.use_cases.create_message import CreateMessageUseCase

@pytest.fixture
def mock_create_message_use_case():
    """Mock use case for testing."""
    mock_use_case = AsyncMock(spec=CreateMessageUseCase)
    return mock_use_case

@pytest.fixture
def message_controller(mock_create_message_use_case):
    """Message controller with mocked dependencies."""
    controller = MessageController()
    # Override dependency
    controller.router.dependency_overrides[get_create_message_use_case] = lambda: mock_create_message_use_case
    return controller

@pytest.fixture
def client(message_controller):
    """Test client with message controller."""
    from fastapi import FastAPI
    app = FastAPI()
    app.include_router(message_controller.router)
    return TestClient(app)

def test_create_message_success(client, mock_create_message_use_case):
    """Test successful message creation."""
    # Arrange
    mock_use_case_result = Mock()
    mock_use_case_result.success = True
    mock_use_case_result.message = Mock()
    mock_use_case_result.message.id = "test-message-id"
    mock_use_case_result.conversation_id = "test-conversation-id"
    
    mock_create_message_use_case.execute.return_value = mock_use_case_result
    
    request_data = {
        "session_id": "test-session",
        "content": "Hello, world!",
        "role": "user"
    }
    
    # Act
    response = client.post("/messages", json=request_data)
    
    # Assert
    assert response.status_code == 200
    response_data = response.json()
    assert response_data["success"] is True
    assert response_data["conversation_id"] == "test-conversation-id"
    mock_create_message_use_case.execute.assert_called_once()

def test_create_message_validation_error(client):
    """Test validation error handling."""
    # Arrange
    request_data = {
        "session_id": "",  # Invalid empty session_id
        "content": "Hello, world!",
        "role": "user"
    }
    
    # Act
    response = client.post("/messages", json=request_data)
    
    # Assert
    assert response.status_code == 400
    assert "Session ID is required" in response.json()["detail"]

def test_create_message_content_too_long(client):
    """Test content length validation."""
    # Arrange
    request_data = {
        "session_id": "test-session",
        "content": "x" * 50001,  # Exceeds limit
        "role": "user"
    }
    
    # Act
    response = client.post("/messages", json=request_data)
    
    # Assert
    assert response.status_code == 400
    assert "exceeds maximum length" in response.json()["detail"]
```

### Integration Testing

```python
import pytest
from httpx import AsyncClient
from fastapi import FastAPI

@pytest.mark.asyncio
async def test_message_controller_integration():
    """Integration test with real database and use cases."""
    # This would use TestContainer or similar for real database
    async with AsyncClient(app=app, base_url="http://test") as ac:
        response = await ac.post("/api/messages", json={
            "session_id": "integration-test",
            "content": "Integration test message",
            "role": "user"
        })
        
        assert response.status_code == 200
        data = response.json()
        assert data["success"] is True
        
        # Verify message was actually created
        conversation_response = await ac.get(f"/api/conversations/{data['conversation_id']}")
        assert conversation_response.status_code == 200
        
        conversation_data = conversation_response.json()
        assert len(conversation_data["messages"]) == 1
        assert conversation_data["messages"][0]["content"] == "Integration test message"
```

## 📊 Controller Monitoring and Metrics

### Request Metrics Collection

```python
import time
from fastapi import Request, Response
from typing import Callable
import logging

async def metrics_middleware(request: Request, call_next: Callable) -> Response:
    """Collect metrics for controller requests."""
    
    start_time = time.time()
    
    # Process request
    response = await call_next(request)
    
    # Calculate metrics
    process_time = time.time() - start_time
    
    # Log request metrics
    logging.info(
        f"Request: {request.method} {request.url.path} "
        f"Status: {response.status_code} "
        f"Duration: {process_time:.3f}s"
    )
    
    # Add headers for monitoring
    response.headers["X-Process-Time"] = str(process_time)
    
    return response

# Usage in main application
app.middleware("http")(metrics_middleware)
```

---

**🎮 Controller Guidelines**: Controllers should be thin layers that focus on HTTP concerns. Keep business logic in use cases, validate input appropriately, handle errors gracefully, and provide clear, consistent API responses. Controllers are the entry points to your application, so make them robust and well-documented.