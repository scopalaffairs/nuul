# CLAUDE.md - Use Cases (Application Layer)

## 🎯 Use Cases Overview

The `use_cases/` directory contains **application-specific business logic** that orchestrates operations between the domain layer and infrastructure. Each use case represents a single business operation that can be triggered from the presentation layer.

### Clean Architecture Principles

- **Single Responsibility**: Each use case handles one specific business operation
- **Dependency Inversion**: Use cases depend on repository interfaces, not implementations
- **Pure Business Logic**: No HTTP, database, or external service concerns
- **Testable**: Can be tested in isolation with mocked dependencies
- **Reusable**: Can be called from different presentation layers (HTTP, CLI, etc.)

## 📁 Use Cases Structure

```
use_cases/
├── 💬 create_message.py        # Create and validate new messages
├── 🤖 chat_with_ai.py          # Handle AI conversations with context
├── 📋 get_conversation.py      # Retrieve conversation with all related data
└── 📄 __init__.py              # Use case registry
```

## 💬 Message Use Cases

### CreateMessageUseCase (`create_message.py`)

**Purpose**: Handle message creation with validation and side effects

**Responsibilities**:
- Validate message data structure
- Create or find conversation
- Store message via repository
- Trigger background classification
- Return complete message data

**Dependencies**:
- `MessageRepository` (domain interface)
- `ConversationRepository` (domain interface)
- `BackgroundTaskService` (infrastructure)

**Usage Example**:

```python
from application.use_cases.create_message import CreateMessageUseCase
from presentation.dto.message_dto import CreateMessageRequest

# Dependency injection via container
use_case = container.create_message_use_case()

# Execute use case
request = CreateMessageRequest(
    session_id="user_123",
    content="Hello, AI!",
    role="user"
)

result = await use_case.execute(request)
# Returns: MessageResponse with ID, timestamps, conversation details
```

**Input Validation**:
- Content length limits
- Role validation (user/assistant)
- Session ID format
- Optional metadata validation

**Side Effects**:
- Creates conversation if doesn't exist
- Triggers background classification task
- Updates conversation metadata
- Logs operation for analytics

## 🤖 AI Conversation Use Cases

### ChatWithAIUseCase (`chat_with_ai.py`)

**Purpose**: Orchestrate AI conversations with memory and context

**Current Status**: 🚧 Placeholder Implementation (Phase 3)

**Planned Responsibilities**:
- Retrieve conversation context
- Call AI service for response generation
- Store both user message and AI response
- Extract insights and connections
- Update conversation state

**Planned Dependencies**:
- `MessageRepository`
- `ConversationRepository` 
- `AIResponseService` (to be implemented)
- `ContextService` (to be implemented)
- `InsightExtractionService` (to be implemented)

**Current Placeholder**:

```python
class PlaceholderChatUseCase:
    async def execute(self, request):
        return {
            "success": False,
            "user_message": {"id": "placeholder", "content": request.content, "created_at": "2024-01-01T00:00:00Z"},
            "ai_response": {"content": "Chat functionality will be implemented in Phase 3", "error": True},
            "conversation_id": "placeholder"
        }
```

**Migration Plan**:
1. Implement `AIResponseService` in infrastructure layer
2. Create domain service for context management
3. Build insight extraction pipeline
4. Replace placeholder with full implementation

## 📋 Conversation Retrieval Use Cases

### GetConversationUseCase (`get_conversation.py`)

**Purpose**: Retrieve complete conversation data with all related information

**Responsibilities**:
- Find conversation by ID or session_id
- Load all messages in chronological order
- Include classification data for each message
- Return structured conversation response
- Handle not found scenarios gracefully

**Dependencies**:
- `ConversationRepository`
- `MessageRepository`

**Usage Example**:

```python
from application.use_cases.get_conversation import GetConversationUseCase

use_case = container.get_conversation_use_case()

# Get by session ID
conversation = await use_case.execute("user_123")

# Response includes:
# - Conversation metadata
# - All messages with timestamps
# - Classification data and tags
# - Message count and summary
```

**Response Structure**:

```python
ConversationResponse(
    id: UUID,
    session_id: str,
    title: str,
    messages: List[MessageWithClassification],
    message_count: int,
    created_at: datetime,
    updated_at: datetime,
    metadata: Dict[str, Any]
)
```

**Error Handling**:
- Conversation not found → Returns None or raises NotFoundError
- Database errors → Logs and re-raises with context
- Invalid ID format → Validates and returns appropriate error

## 🏗️ Use Case Base Classes

### BaseUseCase (Planned)

**Purpose**: Common functionality for all use cases

**Planned Features**:
- Error logging and handling
- Performance metrics collection
- Input validation framework
- Transaction management helpers

```python
from abc import ABC, abstractmethod
from typing import TypeVar, Generic

TRequest = TypeVar('TRequest')
TResponse = TypeVar('TResponse')

class BaseUseCase(ABC, Generic[TRequest, TResponse]):
    @abstractmethod
    async def execute(self, request: TRequest) -> TResponse:
        pass
    
    def validate_request(self, request: TRequest) -> None:
        """Override for custom validation"""
        pass
    
    async def handle_error(self, error: Exception) -> None:
        """Common error handling logic"""
        pass
```

## 🧪 Testing Use Cases

### Unit Testing Strategy

**Test Structure**:
- Mock all repository dependencies
- Test business logic in isolation
- Verify proper error handling
- Check side effect triggering

**Example Test**:

```python
import pytest
from unittest.mock import AsyncMock
from application.use_cases.create_message import CreateMessageUseCase

@pytest.mark.asyncio
async def test_create_message_success():
    # Arrange
    mock_message_repo = AsyncMock()
    mock_conversation_repo = AsyncMock()
    mock_background_service = AsyncMock()
    
    use_case = CreateMessageUseCase(
        message_repository=mock_message_repo,
        conversation_repository=mock_conversation_repo,
        background_task_service=mock_background_service
    )
    
    request = CreateMessageRequest(
        session_id="test_123",
        content="Test message",
        role="user"
    )
    
    # Act
    result = await use_case.execute(request)
    
    # Assert
    assert result.success is True
    mock_message_repo.create.assert_called_once()
    mock_background_service.trigger_classification.assert_called_once()
```

### Integration Testing

**Test Strategy**:
- Use test database with real repositories
- Verify end-to-end use case execution
- Test with real dependency injection container
- Validate database state changes

```python
@pytest.mark.asyncio
async def test_create_message_integration():
    # Use test container with real database
    test_container = create_test_container()
    use_case = test_container.create_message_use_case()
    
    request = CreateMessageRequest(
        session_id="integration_test",
        content="Integration test message",
        role="user"
    )
    
    result = await use_case.execute(request)
    
    # Verify database state
    conversation = await test_container.conversation_repository().find_by_session_id("integration_test")
    assert conversation is not None
    assert len(conversation.messages) == 1
```

## 🔧 Dependency Injection Integration

### Container Configuration

Use cases are configured in the main dependency injection container:

```python
# In core/container.py
create_message_use_case = providers.Factory(
    "application.use_cases.create_message.CreateMessageUseCase",
    message_repository=message_repository,
    conversation_repository=conversation_repository
)

get_conversation_use_case = providers.Factory(
    "application.use_cases.get_conversation.GetConversationUseCase",
    conversation_repository=conversation_repository,
    message_repository=message_repository
)
```

### FastAPI Integration

Use cases are injected into FastAPI routes:

```python
from core.container import get_create_message_use_case

@router.post("/messages")
async def create_message(
    request: CreateMessageRequest,
    use_case: CreateMessageUseCase = Depends(get_create_message_use_case)
):
    return await use_case.execute(request)
```

## 🚀 Future Use Cases (Roadmap)

### Phase 2: Analytics Use Cases
- `RunAnalysisUseCase` - Trigger comprehensive analysis
- `UpdateClustersUseCase` - Smart clustering updates
- `ClassifyMessagesUseCase` - Bulk classification operations

### Phase 3: AI Enhancement Use Cases
- `GenerateInsightsUseCase` - Extract cross-domain insights
- `SuggestConnectionsUseCase` - AI-powered relationship discovery
- `GenerateKnowledgeDocumentUseCase` - Create structured knowledge exports

### Phase 4: Advanced Features
- `ProcessBulkImportUseCase` - Handle large file imports
- `OptimizePerformanceUseCase` - System optimization operations
- `ExportDataUseCase` - Data export with various formats

## 📊 Performance Considerations

### Optimization Strategies

- **Async Operations**: All use cases are async for better concurrency
- **Repository Batching**: Batch database operations where possible
- **Lazy Loading**: Load related data only when needed
- **Caching**: Cache frequently accessed data at service layer

### Monitoring

- **Execution Time**: Track use case performance metrics
- **Error Rates**: Monitor failure rates and types
- **Resource Usage**: Track memory and database connection usage
- **Business Metrics**: Count operations for analytics

## 🐛 Common Issues and Solutions

### Database Connection Issues

```python
# Problem: Use case hangs on database operations
# Solution: Ensure proper async session management

class CreateMessageUseCase:
    async def execute(self, request):
        async with self.message_repository.session() as session:
            # Proper session scope management
            result = await self.message_repository.create(message_data)
            await session.commit()
            return result
```

### Circular Dependencies

```python
# Problem: Use cases importing each other
# Solution: Use events or separate orchestration use case

# Bad
class UseCase1:
    def __init__(self, use_case_2):
        self.use_case_2 = use_case_2

# Good  
class OrchestrationUseCase:
    def __init__(self, use_case_1, use_case_2):
        self.use_case_1 = use_case_1
        self.use_case_2 = use_case_2
```

### Error Propagation

```python
# Ensure domain errors are properly propagated
class CreateMessageUseCase:
    async def execute(self, request):
        try:
            # Business operation
            return await self.message_repository.create(message)
        except DomainError as e:
            # Let domain errors bubble up
            raise
        except Exception as e:
            # Wrap infrastructure errors
            raise UseCaseError("Failed to create message", e)
```

---

**🎯 Development Guidelines**: Use cases should be pure business logic orchestrators. Keep them focused on a single responsibility, make them easily testable, and ensure they properly handle both success and failure scenarios. Always depend on abstractions, not concrete implementations.