# CLAUDE.md - Domain Repositories (Interfaces)

## 🎯 Repository Interfaces Overview

The `repositories/` directory contains **abstract repository interfaces** that define data access contracts for the domain layer. These interfaces follow the Repository Pattern and Dependency Inversion Principle, allowing the domain to remain independent of infrastructure concerns.

### Repository Pattern Benefits

- **Abstraction**: Domain logic depends on interfaces, not implementations
- **Testability**: Easy to mock repositories for unit testing
- **Flexibility**: Can swap database implementations without changing domain logic
- **Consistency**: Standardized data access patterns across the application
- **Clean Architecture**: Maintains proper layer separation

## 📁 Repository Structure

```
repositories/
├── 💬 message_repository.py          # Message data access interface
├── 📋 conversation_repository.py     # Conversation aggregate access interface
├── 🏷️ classification_repository.py  # Classification data access interface
└── 📄 __init__.py                    # Repository interface exports
```

## 💬 Message Repository Interface

### MessageRepository (`message_repository.py`)

**Purpose**: Define contract for message data persistence and retrieval operations

**Core Interface**:

```python
from abc import ABC, abstractmethod
from typing import List, Optional, UUID
from datetime import datetime

from domain.entities.message import Message
from domain.value_objects.message_role import MessageRole

class MessageRepository(ABC):
    """Abstract interface for message data access operations"""
    
    @abstractmethod
    async def save(self, message: Message) -> Message:
        """Persist a message entity"""
        pass
    
    @abstractmethod
    async def find_by_id(self, message_id: UUID) -> Optional[Message]:
        """Find message by unique identifier"""
        pass
    
    @abstractmethod
    async def find_by_conversation_id(
        self, 
        conversation_id: UUID,
        limit: Optional[int] = None,
        offset: Optional[int] = None
    ) -> List[Message]:
        """Find all messages in a conversation with pagination"""
        pass
    
    @abstractmethod
    async def find_by_role(
        self, 
        conversation_id: UUID, 
        role: MessageRole
    ) -> List[Message]:
        """Find messages by role within a conversation"""
        pass
    
    @abstractmethod
    async def find_recent(
        self, 
        conversation_id: UUID, 
        limit: int = 10
    ) -> List[Message]:
        """Find most recent messages in a conversation"""
        pass
    
    @abstractmethod
    async def update(self, message: Message) -> Message:
        """Update existing message"""
        pass
    
    @abstractmethod
    async def delete(self, message_id: UUID) -> bool:
        """Delete message by ID, returns success status"""
        pass
    
    @abstractmethod
    async def count_by_conversation_id(self, conversation_id: UUID) -> int:
        """Count messages in a conversation"""
        pass
    
    @abstractmethod
    async def search_content(
        self, 
        query: str, 
        conversation_id: Optional[UUID] = None,
        limit: int = 50
    ) -> List[Message]:
        """Search messages by content"""
        pass
```

**Advanced Query Methods**:

```python
class MessageRepository(ABC):
    # ... core methods above ...
    
    @abstractmethod
    async def find_by_date_range(
        self,
        conversation_id: UUID,
        start_date: datetime,
        end_date: datetime
    ) -> List[Message]:
        """Find messages within date range"""
        pass
    
    @abstractmethod
    async def find_with_metadata_key(
        self,
        conversation_id: UUID,
        metadata_key: str
    ) -> List[Message]:
        """Find messages containing specific metadata key"""
        pass
    
    @abstractmethod
    async def bulk_save(self, messages: List[Message]) -> List[Message]:
        """Efficiently save multiple messages"""
        pass
    
    @abstractmethod
    async def get_conversation_summary_stats(self, conversation_id: UUID) -> dict:
        """Get statistical summary of conversation messages"""
        pass
```

## 📋 Conversation Repository Interface

### ConversationRepository (`conversation_repository.py`)

**Purpose**: Define contract for conversation aggregate persistence and complex queries

**Core Interface**:

```python
from abc import ABC, abstractmethod
from typing import List, Optional, UUID, Dict, Any
from datetime import datetime

from domain.entities.conversation import Conversation

class ConversationRepository(ABC):
    """Abstract interface for conversation aggregate operations"""
    
    @abstractmethod
    async def save(self, conversation: Conversation) -> Conversation:
        """Persist conversation aggregate with all messages"""
        pass
    
    @abstractmethod
    async def find_by_id(self, conversation_id: UUID) -> Optional[Conversation]:
        """Find conversation by unique identifier with all messages"""
        pass
    
    @abstractmethod
    async def find_by_session_id(self, session_id: str) -> Optional[Conversation]:
        """Find conversation by user session identifier"""
        pass
    
    @abstractmethod
    async def find_all_by_session_pattern(self, session_pattern: str) -> List[Conversation]:
        """Find conversations matching session ID pattern"""
        pass
    
    @abstractmethod
    async def update(self, conversation: Conversation) -> Conversation:
        """Update existing conversation aggregate"""
        pass
    
    @abstractmethod
    async def delete(self, conversation_id: UUID) -> bool:
        """Delete conversation and all associated messages"""
        pass
    
    @abstractmethod
    async def exists_by_session_id(self, session_id: str) -> bool:
        """Check if conversation exists for session"""
        pass
```

**Advanced Aggregate Operations**:

```python
class ConversationRepository(ABC):
    # ... core methods above ...
    
    @abstractmethod
    async def find_recent_conversations(
        self, 
        limit: int = 20,
        include_empty: bool = False
    ) -> List[Conversation]:
        """Find recently active conversations"""
        pass
    
    @abstractmethod
    async def find_by_date_range(
        self,
        start_date: datetime,
        end_date: datetime
    ) -> List[Conversation]:
        """Find conversations within date range"""
        pass
    
    @abstractmethod
    async def get_conversation_stats(self) -> Dict[str, Any]:
        """Get overall conversation statistics"""
        pass
    
    @abstractmethod
    async def find_conversations_with_message_count(
        self,
        min_messages: int,
        max_messages: Optional[int] = None
    ) -> List[Conversation]:
        """Find conversations by message count range"""
        pass
    
    @abstractmethod
    async def archive_old_conversations(
        self,
        older_than_days: int
    ) -> int:
        """Archive conversations older than specified days"""
        pass
```

**Aggregate Loading Strategies**:

```python
class ConversationRepository(ABC):
    # ... other methods ...
    
    @abstractmethod
    async def find_by_id_with_recent_messages_only(
        self, 
        conversation_id: UUID,
        message_limit: int = 10
    ) -> Optional[Conversation]:
        """Load conversation with only recent messages for performance"""
        pass
    
    @abstractmethod
    async def find_by_id_summary_only(
        self, 
        conversation_id: UUID
    ) -> Optional[Conversation]:
        """Load conversation metadata without messages"""
        pass
```

## 🏷️ Classification Repository Interface

### ClassificationRepository (`classification_repository.py`)

**Purpose**: Define contract for AI classification data persistence and analysis queries

**Core Interface**:

```python
from abc import ABC, abstractmethod
from typing import List, Optional, UUID, Dict
from datetime import datetime

from domain.entities.classification import Classification

class ClassificationRepository(ABC):
    """Abstract interface for classification data operations"""
    
    @abstractmethod
    async def save(self, classification: Classification) -> Classification:
        """Persist classification entity"""
        pass
    
    @abstractmethod
    async def find_by_id(self, classification_id: UUID) -> Optional[Classification]:
        """Find classification by unique identifier"""
        pass
    
    @abstractmethod
    async def find_by_message_id(self, message_id: UUID) -> Optional[Classification]:
        """Find classification for specific message"""
        pass
    
    @abstractmethod
    async def find_by_conversation_id(self, conversation_id: UUID) -> List[Classification]:
        """Find all classifications in a conversation"""
        pass
    
    @abstractmethod
    async def update(self, classification: Classification) -> Classification:
        """Update existing classification"""
        pass
    
    @abstractmethod
    async def delete(self, classification_id: UUID) -> bool:
        """Delete classification"""
        pass
    
    @abstractmethod
    async def exists_for_message(self, message_id: UUID) -> bool:
        """Check if classification exists for message"""
        pass
```

**Analytics and Query Methods**:

```python
class ClassificationRepository(ABC):
    # ... core methods above ...
    
    @abstractmethod
    async def find_by_intent(self, intent: str) -> List[Classification]:
        """Find all classifications with specific intent"""
        pass
    
    @abstractmethod
    async def find_by_confidence_range(
        self,
        min_confidence: float,
        max_confidence: float
    ) -> List[Classification]:
        """Find classifications within confidence range"""
        pass
    
    @abstractmethod
    async def find_low_confidence_classifications(
        self, 
        threshold: float = 0.5
    ) -> List[Classification]:
        """Find classifications that may need review"""
        pass
    
    @abstractmethod
    async def find_by_tags(self, tags: List[str]) -> List[Classification]:
        """Find classifications containing any of the specified tags"""
        pass
    
    @abstractmethod
    async def get_tag_frequency(self) -> Dict[str, int]:
        """Get frequency count of all tags"""
        pass
    
    @abstractmethod
    async def get_intent_distribution(self) -> Dict[str, int]:
        """Get distribution of intents across all classifications"""
        pass
    
    @abstractmethod
    async def get_average_confidence_by_intent(self) -> Dict[str, float]:
        """Get average confidence scores grouped by intent"""
        pass
```

**Bulk Operations**:

```python
class ClassificationRepository(ABC):
    # ... other methods ...
    
    @abstractmethod
    async def bulk_save(self, classifications: List[Classification]) -> List[Classification]:
        """Efficiently save multiple classifications"""
        pass
    
    @abstractmethod
    async def find_unclassified_messages(
        self,
        conversation_id: Optional[UUID] = None
    ) -> List[UUID]:
        """Find message IDs that lack classification"""
        pass
    
    @abstractmethod
    async def update_classifications_for_model_version(
        self,
        old_version: str,
        new_version: str
    ) -> int:
        """Update model version for classifications"""
        pass
```

## 🏗️ Repository Implementation Guidelines

### Implementation Contract

All repository implementations in the infrastructure layer must:

1. **Implement Full Interface**: All abstract methods must be implemented
2. **Handle Errors Gracefully**: Convert infrastructure errors to domain errors
3. **Maintain Transactional Integrity**: Use proper transaction boundaries
4. **Support Async Operations**: All methods should be truly async
5. **Validate Input**: Ensure input parameters are valid before processing

### Error Handling Pattern

```python
from domain.exceptions import EntityNotFoundError, RepositoryError

class SQLMessageRepository(MessageRepository):
    async def find_by_id(self, message_id: UUID) -> Optional[Message]:
        try:
            # Database operation
            result = await self._session.execute(query)
            if not result:
                return None
            return self._map_to_entity(result)
            
        except SQLAlchemyError as e:
            raise RepositoryError(f"Failed to find message {message_id}", e)
        except Exception as e:
            logger.error(f"Unexpected error finding message {message_id}: {e}")
            raise RepositoryError("Unexpected database error", e)
```

### Mapping Between Domain and Persistence

```python
class SQLMessageRepository(MessageRepository):
    def _map_to_entity(self, db_model: MessageModel) -> Message:
        """Map database model to domain entity"""
        message = Message(
            content=db_model.content,
            role=MessageRole(db_model.role),
            conversation_id=db_model.conversation_id
        )
        # Set ID and timestamps from database
        message._id = db_model.id
        message._created_at = db_model.created_at
        return message
    
    def _map_to_model(self, entity: Message) -> MessageModel:
        """Map domain entity to database model"""
        return MessageModel(
            id=entity.id,
            content=entity.content,
            role=entity.role.value,
            conversation_id=entity.conversation_id,
            created_at=entity.created_at
        )
```

## 🧪 Testing Repository Interfaces

### Mock Repository Pattern

```python
from typing import Dict
from unittest.mock import AsyncMock

class MockMessageRepository(MessageRepository):
    """In-memory mock implementation for testing"""
    
    def __init__(self):
        self._messages: Dict[UUID, Message] = {}
        self._id_counter = 0
    
    async def save(self, message: Message) -> Message:
        self._messages[message.id] = message
        return message
    
    async def find_by_id(self, message_id: UUID) -> Optional[Message]:
        return self._messages.get(message_id)
    
    async def find_by_conversation_id(
        self, 
        conversation_id: UUID,
        limit: Optional[int] = None,
        offset: Optional[int] = None
    ) -> List[Message]:
        messages = [
            msg for msg in self._messages.values() 
            if msg.conversation_id == conversation_id
        ]
        messages.sort(key=lambda m: m.created_at)
        
        if offset:
            messages = messages[offset:]
        if limit:
            messages = messages[:limit]
            
        return messages
```

### Repository Interface Testing

```python
import pytest
from domain.repositories.message_repository import MessageRepository

class TestMessageRepositoryContract:
    """Abstract test class to verify any MessageRepository implementation"""
    
    @pytest.fixture
    @abstractmethod
    def repository(self) -> MessageRepository:
        """Fixture must be implemented by concrete test classes"""
        pass
    
    @pytest.mark.asyncio
    async def test_save_and_find_message(self, repository):
        # Arrange
        message = Message("Test content", MessageRole.USER, uuid4())
        
        # Act
        saved_message = await repository.save(message)
        found_message = await repository.find_by_id(saved_message.id)
        
        # Assert
        assert found_message is not None
        assert found_message.content == message.content
        assert found_message.role == message.role
    
    @pytest.mark.asyncio
    async def test_find_nonexistent_message_returns_none(self, repository):
        # Act
        result = await repository.find_by_id(uuid4())
        
        # Assert
        assert result is None
```

## 🔧 Repository Factory Pattern

### Abstract Factory for Repository Creation

```python
from abc import ABC, abstractmethod

class RepositoryFactory(ABC):
    """Abstract factory for creating repository instances"""
    
    @abstractmethod
    def create_message_repository(self) -> MessageRepository:
        pass
    
    @abstractmethod
    def create_conversation_repository(self) -> ConversationRepository:
        pass
    
    @abstractmethod
    def create_classification_repository(self) -> ClassificationRepository:
        pass

class SQLRepositoryFactory(RepositoryFactory):
    """SQL implementation factory"""
    
    def __init__(self, session_factory):
        self._session_factory = session_factory
    
    def create_message_repository(self) -> MessageRepository:
        return SQLMessageRepository(self._session_factory)
    
    def create_conversation_repository(self) -> ConversationRepository:
        return SQLConversationRepository(self._session_factory)
    
    def create_classification_repository(self) -> ClassificationRepository:
        return SQLClassificationRepository(self._session_factory)
```

## 📊 Repository Performance Considerations

### Query Optimization Guidelines

1. **Pagination**: Always support limit/offset for large datasets
2. **Indexing**: Ensure frequently queried fields are indexed
3. **Lazy Loading**: Load related data only when needed
4. **Batch Operations**: Provide bulk save/update methods for performance
5. **Connection Pooling**: Use efficient connection management

### Example Optimized Queries

```python
class MessageRepository(ABC):
    @abstractmethod
    async def find_conversation_messages_with_classifications(
        self,
        conversation_id: UUID
    ) -> List[MessageWithClassification]:
        """Efficiently load messages with their classifications in one query"""
        # Implementation should use JOIN to avoid N+1 queries
        pass
    
    @abstractmethod
    async def get_message_statistics(self, conversation_id: UUID) -> MessageStats:
        """Get aggregate statistics without loading individual messages"""
        pass
```

## 🔍 Repository Query Patterns

### Specification Pattern (Advanced)

```python
from abc import ABC, abstractmethod

class MessageSpecification(ABC):
    """Specification pattern for complex message queries"""
    
    @abstractmethod
    def is_satisfied_by(self, message: Message) -> bool:
        pass
    
    @abstractmethod
    def to_sql_criteria(self) -> str:
        """Convert specification to SQL WHERE clause"""
        pass

class MessagesByRoleSpecification(MessageSpecification):
    def __init__(self, role: MessageRole):
        self.role = role
    
    def is_satisfied_by(self, message: Message) -> bool:
        return message.role == self.role
    
    def to_sql_criteria(self) -> str:
        return f"role = '{self.role.value}'"

class MessageRepository(ABC):
    @abstractmethod
    async def find_by_specification(
        self, 
        spec: MessageSpecification,
        limit: Optional[int] = None
    ) -> List[Message]:
        """Find messages matching specification"""
        pass
```

---

**🏗️ Architecture Note**: Repository interfaces define the contract between the domain and infrastructure layers. They should focus on domain concepts rather than database concerns, provide rich query capabilities for the domain's needs, and maintain consistency in naming and behavior patterns. Implementations should handle all infrastructure complexity while preserving the domain's purity.