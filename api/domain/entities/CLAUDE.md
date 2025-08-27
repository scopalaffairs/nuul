# CLAUDE.md - Domain Entities

## 🎯 Entities Overview

The `entities/` directory contains **core business objects** that represent the fundamental concepts of the Agentic Knowledge System domain. These entities encapsulate business rules, maintain consistency, and provide the foundation for all business operations.

### Domain-Driven Design Principles

- **Rich Domain Models**: Entities contain business logic, not just data
- **Invariant Protection**: Entities enforce their own business rules
- **Identity**: Each entity has a unique identifier that defines its identity
- **Encapsulation**: Internal state is protected and modified through methods
- **No Infrastructure Dependencies**: Pure domain logic with no external concerns

## 📁 Entity Structure

```
entities/
├── 💬 message.py              # Core message entity with content and metadata
├── 📋 conversation.py         # Conversation aggregate with messages
├── 🏷️ classification.py      # AI classification results and tags
└── 📄 __init__.py             # Entity exports
```

## 💬 Message Entity

### Message (`message.py`)

**Purpose**: Represents a single message in the knowledge system with content, metadata, and business rules

**Core Attributes**:
- `id: UUID` - Unique identifier
- `conversation_id: UUID` - Reference to parent conversation  
- `content: str` - Message content (validated)
- `role: MessageRole` - User or Assistant role
- `created_at: datetime` - Creation timestamp
- `metadata: Dict[str, Any]` - Flexible metadata storage

**Business Rules**:

```python
from domain.entities.message import Message
from domain.value_objects.message_role import MessageRole

class Message:
    def __init__(self, content: str, role: MessageRole, conversation_id: UUID):
        self._validate_content(content)
        self._id = uuid4()
        self._content = content.strip()
        self._role = role
        self._conversation_id = conversation_id
        self._created_at = datetime.utcnow()
        self._metadata = {}
    
    @property
    def id(self) -> UUID:
        return self._id
    
    @property 
    def content(self) -> str:
        return self._content
        
    def update_content(self, new_content: str) -> None:
        """Update message content with validation"""
        self._validate_content(new_content)
        self._content = new_content.strip()
        self._updated_at = datetime.utcnow()
    
    def add_metadata(self, key: str, value: Any) -> None:
        """Add metadata with key validation"""
        if not key or not isinstance(key, str):
            raise ValueError("Metadata key must be non-empty string")
        self._metadata[key] = value
    
    def _validate_content(self, content: str) -> None:
        """Enforce content business rules"""
        if not content or not content.strip():
            raise ValueError("Message content cannot be empty")
        if len(content) > 50000:  # 50KB limit
            raise ValueError("Message content exceeds maximum length")
        
    def is_user_message(self) -> bool:
        return self._role == MessageRole.USER
        
    def is_ai_message(self) -> bool:
        return self._role == MessageRole.ASSISTANT
```

**Domain Events**:
- `MessageCreated` - Fired when new message is created
- `MessageContentUpdated` - Fired when content is modified
- `MessageMetadataAdded` - Fired when metadata is added

## 📋 Conversation Entity (Aggregate Root)

### Conversation (`conversation.py`)

**Purpose**: Aggregate root that manages a collection of messages and maintains conversation-level business rules

**Core Attributes**:
- `id: UUID` - Unique identifier
- `session_id: str` - User-friendly session identifier
- `title: Optional[str]` - Conversation title (auto-generated or manual)
- `messages: List[Message]` - Collection of messages (aggregate)
- `created_at: datetime` - Creation timestamp
- `updated_at: datetime` - Last modification timestamp

**Aggregate Root Responsibilities**:

```python
from domain.entities.conversation import Conversation
from domain.entities.message import Message

class Conversation:
    def __init__(self, session_id: str, title: Optional[str] = None):
        self._validate_session_id(session_id)
        self._id = uuid4()
        self._session_id = session_id
        self._title = title
        self._messages: List[Message] = []
        self._created_at = datetime.utcnow()
        self._updated_at = datetime.utcnow()
    
    def add_message(self, content: str, role: MessageRole) -> Message:
        """Add new message to conversation"""
        message = Message(content, role, self._id)
        self._messages.append(message)
        self._updated_at = datetime.utcnow()
        
        # Auto-generate title from first user message
        if not self._title and role == MessageRole.USER and len(self._messages) == 1:
            self._title = self._generate_title_from_content(content)
            
        # Domain event
        DomainEvents.raise_event(MessageAddedToConversation(self._id, message.id))
        
        return message
    
    def remove_message(self, message_id: UUID) -> None:
        """Remove message from conversation"""
        message = self.find_message(message_id)
        if message:
            self._messages.remove(message)
            self._updated_at = datetime.utcnow()
            DomainEvents.raise_event(MessageRemovedFromConversation(self._id, message_id))
    
    def find_message(self, message_id: UUID) -> Optional[Message]:
        """Find message by ID within this conversation"""
        return next((msg for msg in self._messages if msg.id == message_id), None)
    
    def get_messages_by_role(self, role: MessageRole) -> List[Message]:
        """Get all messages by specific role"""
        return [msg for msg in self._messages if msg.role == role]
    
    def get_recent_messages(self, limit: int = 10) -> List[Message]:
        """Get most recent messages"""
        return sorted(self._messages, key=lambda m: m.created_at, reverse=True)[:limit]
    
    @property
    def message_count(self) -> int:
        return len(self._messages)
        
    @property
    def last_activity(self) -> datetime:
        if not self._messages:
            return self._created_at
        return max(msg.created_at for msg in self._messages)
    
    def _validate_session_id(self, session_id: str) -> None:
        """Enforce session ID business rules"""
        if not session_id or not session_id.strip():
            raise ValueError("Session ID cannot be empty")
        if len(session_id) > 255:
            raise ValueError("Session ID too long")
        if not session_id.replace('_', '').replace('-', '').isalnum():
            raise ValueError("Session ID contains invalid characters")
    
    def _generate_title_from_content(self, content: str) -> str:
        """Generate conversation title from first message"""
        # Truncate and clean for title
        title = content.strip()[:50]
        if len(content) > 50:
            title += "..."
        return title
```

**Business Rules**:
- Session ID must be unique and follow naming conventions
- Conversation must have at least one message to be meaningful
- Title auto-generates from first user message if not provided
- Messages maintain chronological order
- Conversation tracks last activity time

## 🏷️ Classification Entity

### Classification (`classification.py`)

**Purpose**: Represents AI-generated classification results for messages including intent, confidence, and tags

**Core Attributes**:
- `id: UUID` - Unique identifier
- `message_id: UUID` - Reference to classified message
- `intent: str` - Classified intent/category
- `confidence: float` - Classification confidence (0.0-1.0)
- `summary: str` - Brief summary of the message
- `tags: List[str]` - Extracted tags
- `classified_at: datetime` - Classification timestamp
- `model_version: str` - AI model used for classification

**Business Rules**:

```python
from domain.entities.classification import Classification

class Classification:
    def __init__(
        self, 
        message_id: UUID, 
        intent: str, 
        confidence: float,
        summary: str,
        tags: List[str],
        model_version: str = "gpt-4"
    ):
        self._validate_confidence(confidence)
        self._validate_intent(intent)
        self._validate_tags(tags)
        
        self._id = uuid4()
        self._message_id = message_id
        self._intent = intent.lower().strip()
        self._confidence = confidence
        self._summary = summary.strip()
        self._tags = [tag.lower().strip() for tag in tags]
        self._classified_at = datetime.utcnow()
        self._model_version = model_version
    
    def update_classification(self, intent: str, confidence: float, summary: str) -> None:
        """Update classification results"""
        self._validate_confidence(confidence)
        self._validate_intent(intent)
        
        self._intent = intent.lower().strip()
        self._confidence = confidence
        self._summary = summary.strip()
        self._classified_at = datetime.utcnow()  # Update timestamp
        
        DomainEvents.raise_event(ClassificationUpdated(self._id, self._message_id))
    
    def add_tags(self, new_tags: List[str]) -> None:
        """Add additional tags with deduplication"""
        validated_tags = self._validate_and_clean_tags(new_tags)
        for tag in validated_tags:
            if tag not in self._tags:
                self._tags.append(tag)
        
        DomainEvents.raise_event(ClassificationTagsUpdated(self._id, self._message_id))
    
    def remove_tag(self, tag: str) -> None:
        """Remove specific tag"""
        tag = tag.lower().strip()
        if tag in self._tags:
            self._tags.remove(tag)
            DomainEvents.raise_event(ClassificationTagsUpdated(self._id, self._message_id))
    
    def is_high_confidence(self) -> bool:
        """Check if classification has high confidence"""
        return self._confidence >= 0.8
    
    def is_low_confidence(self) -> bool:
        """Check if classification needs review"""
        return self._confidence < 0.5
        
    def has_tag(self, tag: str) -> bool:
        """Check if specific tag exists"""
        return tag.lower().strip() in self._tags
    
    def _validate_confidence(self, confidence: float) -> None:
        """Validate confidence score"""
        if not isinstance(confidence, (int, float)):
            raise ValueError("Confidence must be numeric")
        if not 0.0 <= confidence <= 1.0:
            raise ValueError("Confidence must be between 0.0 and 1.0")
    
    def _validate_intent(self, intent: str) -> None:
        """Validate intent format"""
        if not intent or not intent.strip():
            raise ValueError("Intent cannot be empty")
        if len(intent) > 100:
            raise ValueError("Intent too long")
    
    def _validate_tags(self, tags: List[str]) -> None:
        """Validate tag list"""
        if len(tags) > 20:
            raise ValueError("Too many tags (max 20)")
        for tag in tags:
            if not tag or not tag.strip():
                raise ValueError("Tags cannot be empty")
            if len(tag) > 50:
                raise ValueError(f"Tag too long: {tag}")
    
    def _validate_and_clean_tags(self, tags: List[str]) -> List[str]:
        """Clean and validate tags"""
        cleaned = [tag.lower().strip() for tag in tags if tag and tag.strip()]
        self._validate_tags(cleaned)
        return cleaned
```

## 🎯 Entity Relationships

### Aggregate Design

```
Conversation (Aggregate Root)
├── Messages (Entity Collection)
│   ├── Message 1
│   ├── Message 2
│   └── Message N
└── Domain Events
    ├── MessageAdded
    ├── MessageRemoved
    └── ConversationUpdated

Classification (Separate Aggregate)
├── References Message by ID
├── Classification Data
└── Domain Events
    ├── ClassificationCreated
    └── ClassificationUpdated
```

### Cross-Aggregate References

- Classification → Message (by ID, not object reference)
- Message → Conversation (owned by aggregate root)
- No direct Message → Classification reference (use domain service)

## 🏗️ Domain Services

### MessageClassificationService (Planned)

**Purpose**: Coordinate between Message and Classification aggregates

```python
class MessageClassificationService:
    def __init__(
        self, 
        message_repository: MessageRepository,
        classification_repository: ClassificationRepository
    ):
        self._message_repo = message_repository
        self._classification_repo = classification_repository
    
    async def get_message_with_classification(self, message_id: UUID) -> MessageWithClassification:
        """Get message with its classification data"""
        message = await self._message_repo.find_by_id(message_id)
        classification = await self._classification_repo.find_by_message_id(message_id)
        
        return MessageWithClassification(message, classification)
    
    async def classify_message(self, message: Message, classification_data: ClassificationData) -> Classification:
        """Create classification for message"""
        classification = Classification(
            message_id=message.id,
            intent=classification_data.intent,
            confidence=classification_data.confidence,
            summary=classification_data.summary,
            tags=classification_data.tags
        )
        
        return await self._classification_repo.save(classification)
```

## 🧪 Testing Domain Entities

### Unit Testing Strategy

**Test Entity Business Rules**:

```python
import pytest
from domain.entities.message import Message
from domain.value_objects.message_role import MessageRole

def test_message_creation_valid():
    # Arrange
    content = "Hello, world!"
    role = MessageRole.USER
    conversation_id = uuid4()
    
    # Act
    message = Message(content, role, conversation_id)
    
    # Assert
    assert message.content == content
    assert message.role == role
    assert message.conversation_id == conversation_id
    assert message.id is not None

def test_message_empty_content_raises_error():
    # Arrange
    content = ""
    role = MessageRole.USER
    conversation_id = uuid4()
    
    # Act & Assert
    with pytest.raises(ValueError, match="Message content cannot be empty"):
        Message(content, role, conversation_id)

def test_message_content_too_long_raises_error():
    # Arrange
    content = "x" * 50001  # Exceeds limit
    role = MessageRole.USER
    conversation_id = uuid4()
    
    # Act & Assert
    with pytest.raises(ValueError, match="Message content exceeds maximum length"):
        Message(content, role, conversation_id)
```

**Test Aggregate Behavior**:

```python
def test_conversation_add_message():
    # Arrange
    conversation = Conversation("test_session")
    content = "Test message"
    
    # Act
    message = conversation.add_message(content, MessageRole.USER)
    
    # Assert
    assert len(conversation.messages) == 1
    assert message.content == content
    assert message.conversation_id == conversation.id

def test_conversation_auto_title_generation():
    # Arrange
    conversation = Conversation("test_session")
    content = "This is a test message for title generation"
    
    # Act
    conversation.add_message(content, MessageRole.USER)
    
    # Assert
    assert conversation.title == "This is a test message for title generation..."
```

## 📊 Performance Considerations

### Entity Loading Strategies

**Lazy Loading**: Load related entities only when needed
**Eager Loading**: Load full aggregates when all data is required
**Projection Loading**: Load only needed data for read operations

### Memory Management

```python
# Efficient aggregate loading
class Conversation:
    def load_recent_messages_only(self, limit: int = 10):
        """Load only recent messages to reduce memory"""
        # Repository handles efficient loading
        pass
    
    def get_message_count_without_loading(self) -> int:
        """Get count without loading all messages"""
        # Use repository count operation
        pass
```

## 🔧 Domain Events

### Event-Driven Architecture

```python
from domain.events import DomainEvents

class Message:
    def update_content(self, new_content: str):
        old_content = self._content
        self._content = new_content
        
        # Raise domain event
        DomainEvents.raise_event(
            MessageContentUpdated(
                message_id=self._id,
                old_content=old_content,
                new_content=new_content
            )
        )
```

### Event Handlers

Events are handled in the application layer to trigger side effects:
- Update search indices
- Trigger re-classification
- Update analytics
- Notify other systems

---

**🏗️ Architecture Note**: Domain entities represent the core business concepts and rules. They should be rich in behavior, protect their invariants, and remain independent of infrastructure concerns. Focus on expressing business rules clearly through methods and validation, and use domain events to communicate state changes to other parts of the system.