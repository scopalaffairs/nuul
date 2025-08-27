# CLAUDE.md - Database Infrastructure

## 🎯 Database Infrastructure Overview

The `database/` directory contains **infrastructure implementations** for data persistence using PostgreSQL with SQLAlchemy. This layer implements the repository interfaces defined in the domain layer and handles all database-specific concerns.

### Infrastructure Responsibilities

- **Repository Implementation**: Concrete implementations of domain repository interfaces
- **Database Connection Management**: Engine, session factory, and connection pooling
- **ORM Mapping**: SQLAlchemy models and entity mapping
- **Transaction Handling**: Database transaction management and rollback
- **Query Optimization**: Efficient database queries and indexing
- **Migration Support**: Database schema evolution support

## 📁 Database Infrastructure Structure

```
database/
├── ⚙️ engine.py                      # Database engine and connection setup
├── 🔧 session.py                     # Session factory and transaction management
├── 📁 repositories/                  # Repository implementations
│   ├── 💬 message_repository.py      # SQL message repository implementation
│   ├── 📋 conversation_repository.py # SQL conversation repository implementation
│   ├── 🏷️ classification_repository.py # SQL classification repository implementation
│   └── 📄 __init__.py                # Repository implementation exports
└── 📄 __init__.py                    # Database infrastructure exports
```

## ⚙️ Database Engine Setup

### Engine Configuration (`engine.py`)

**Purpose**: Configure SQLAlchemy engine with optimal settings for production use

**Key Features**:

```python
import asyncio
from sqlalchemy.ext.asyncio import create_async_engine, AsyncEngine
from sqlalchemy.pool import QueuePool
import logging

def create_database_engine(database_url: str) -> AsyncEngine:
    """
    Create optimally configured database engine for production use.
    
    Features:
    - Connection pooling with configurable limits
    - Automatic reconnection handling
    - Query logging in development
    - Optimized pool settings for async operations
    """
    
    # Parse environment for pool configuration
    pool_size = int(os.getenv("DB_POOL_SIZE", "10"))
    max_overflow = int(os.getenv("DB_MAX_OVERFLOW", "20"))
    pool_timeout = int(os.getenv("DB_POOL_TIMEOUT", "30"))
    
    engine = create_async_engine(
        database_url,
        
        # Connection Pool Configuration
        poolclass=QueuePool,
        pool_size=pool_size,          # Base connections to maintain
        max_overflow=max_overflow,     # Additional connections when needed
        pool_timeout=pool_timeout,     # Seconds to wait for connection
        pool_recycle=3600,            # Recycle connections after 1 hour
        pool_pre_ping=True,           # Validate connections before use
        
        # Query and Logging
        echo=os.getenv("DB_ECHO", "false").lower() == "true",  # Log SQL in dev
        echo_pool=False,              # Don't log pool events
        
        # Connection Parameters
        connect_args={
            "server_settings": {
                "application_name": "agentic_knowledge_system",
                "jit": "off",  # Disable JIT compilation for predictable performance
            }
        }
    )
    
    return engine

async def verify_database_connection(engine: AsyncEngine) -> bool:
    """
    Verify database connectivity and basic functionality.
    Used for health checks and startup validation.
    """
    try:
        async with engine.begin() as connection:
            result = await connection.execute(text("SELECT 1"))
            return result.scalar() == 1
    except Exception as e:
        logging.error(f"Database connection verification failed: {e}")
        return False

async def close_database_engine(engine: AsyncEngine) -> None:
    """Gracefully close database engine and all connections."""
    await engine.dispose()
```

**Connection Pool Monitoring**:

```python
def get_engine_stats(engine: AsyncEngine) -> dict:
    """Get current engine and pool statistics for monitoring."""
    pool = engine.pool
    
    return {
        "pool_size": pool.size(),
        "checked_in_connections": pool.checkedin(),
        "checked_out_connections": pool.checkedout(),
        "overflow_connections": pool.overflow(),
        "invalid_connections": pool.invalidated(),
        "total_connections": pool.size() + pool.overflow()
    }
```

## 🔧 Session Management

### Session Factory (`session.py`)

**Purpose**: Manage database sessions and transactions with proper async patterns

**Session Factory Implementation**:

```python
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker
from contextlib import asynccontextmanager
from typing import AsyncGenerator
import logging

class DatabaseSessionFactory:
    """Factory for creating and managing database sessions."""
    
    def __init__(self, engine: AsyncEngine):
        self._engine = engine
        self._session_factory = async_sessionmaker(
            bind=engine,
            class_=AsyncSession,
            expire_on_commit=False,  # Keep objects accessible after commit
            autoflush=True,         # Auto-flush before queries
            autocommit=False        # Manual transaction control
        )
    
    @asynccontextmanager
    async def create_session(self) -> AsyncGenerator[AsyncSession, None]:
        """
        Create a new database session with automatic cleanup.
        
        Usage:
            async with session_factory.create_session() as session:
                # Database operations
                result = await session.execute(query)
                await session.commit()
        """
        async with self._session_factory() as session:
            try:
                yield session
            except Exception as e:
                await session.rollback()
                logging.error(f"Database session error, rolling back: {e}")
                raise
            finally:
                await session.close()
    
    async def create_session_for_repository(self) -> AsyncSession:
        """
        Create session for repository pattern usage.
        Repository is responsible for session lifecycle management.
        """
        return self._session_factory()

def create_session_factory(engine: AsyncEngine) -> DatabaseSessionFactory:
    """Create configured session factory from engine."""
    return DatabaseSessionFactory(engine)
```

**Transaction Management Patterns**:

```python
class TransactionManager:
    """Helper for managing complex transactions across multiple operations."""
    
    def __init__(self, session_factory: DatabaseSessionFactory):
        self._session_factory = session_factory
    
    @asynccontextmanager
    async def transaction(self) -> AsyncGenerator[AsyncSession, None]:
        """
        Manage transaction with automatic rollback on errors.
        
        Usage:
            async with transaction_manager.transaction() as session:
                # Multiple database operations
                await repo1.save_with_session(entity1, session)
                await repo2.save_with_session(entity2, session)
                # Automatic commit on success, rollback on exception
        """
        async with self._session_factory.create_session() as session:
            async with session.begin():  # Start transaction
                try:
                    yield session
                    # Transaction commits automatically if no exception
                except Exception as e:
                    # Transaction rolls back automatically on exception
                    logging.error(f"Transaction failed, rolling back: {e}")
                    raise
```

## 💬 Repository Implementations

### SQLMessageRepository (`repositories/message_repository.py`)

**Purpose**: PostgreSQL implementation of the MessageRepository interface

**Core Implementation**:

```python
from sqlalchemy import select, update, delete, func, and_, or_
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload
from typing import List, Optional, UUID
from datetime import datetime

from domain.repositories.message_repository import MessageRepository
from domain.entities.message import Message
from domain.value_objects.message_role import MessageRole
from infrastructure.database.models import MessageModel
from infrastructure.database.session import DatabaseSessionFactory

class SQLMessageRepository(MessageRepository):
    """PostgreSQL implementation of message repository."""
    
    def __init__(self, session_factory: DatabaseSessionFactory):
        self._session_factory = session_factory
    
    async def save(self, message: Message) -> Message:
        """Persist message entity to database."""
        async with self._session_factory.create_session() as session:
            db_message = self._map_entity_to_model(message)
            session.add(db_message)
            await session.commit()
            await session.refresh(db_message)
            
            return self._map_model_to_entity(db_message)
    
    async def find_by_id(self, message_id: UUID) -> Optional[Message]:
        """Find message by unique identifier."""
        async with self._session_factory.create_session() as session:
            query = select(MessageModel).where(MessageModel.id == message_id)
            result = await session.execute(query)
            db_message = result.scalar_one_or_none()
            
            return self._map_model_to_entity(db_message) if db_message else None
    
    async def find_by_conversation_id(
        self, 
        conversation_id: UUID,
        limit: Optional[int] = None,
        offset: Optional[int] = None
    ) -> List[Message]:
        """Find messages in conversation with pagination."""
        async with self._session_factory.create_session() as session:
            query = (
                select(MessageModel)
                .where(MessageModel.conversation_id == conversation_id)
                .order_by(MessageModel.created_at)
            )
            
            if offset:
                query = query.offset(offset)
            if limit:
                query = query.limit(limit)
            
            result = await session.execute(query)
            db_messages = result.scalars().all()
            
            return [self._map_model_to_entity(db_msg) for db_msg in db_messages]
    
    async def search_content(
        self, 
        query: str, 
        conversation_id: Optional[UUID] = None,
        limit: int = 50
    ) -> List[Message]:
        """Search messages by content using PostgreSQL full-text search."""
        async with self._session_factory.create_session() as session:
            # Use PostgreSQL's full-text search capabilities
            search_query = select(MessageModel).where(
                MessageModel.content.ilike(f"%{query}%")  # Basic LIKE search
                # TODO: Implement full-text search with tsvector for better performance
            )
            
            if conversation_id:
                search_query = search_query.where(
                    MessageModel.conversation_id == conversation_id
                )
            
            search_query = search_query.limit(limit).order_by(
                MessageModel.created_at.desc()
            )
            
            result = await session.execute(search_query)
            db_messages = result.scalars().all()
            
            return [self._map_model_to_entity(db_msg) for db_msg in db_messages]
    
    async def bulk_save(self, messages: List[Message]) -> List[Message]:
        """Efficiently save multiple messages in batch."""
        async with self._session_factory.create_session() as session:
            db_messages = [self._map_entity_to_model(msg) for msg in messages]
            
            session.add_all(db_messages)
            await session.commit()
            
            # Refresh all objects to get generated IDs and timestamps
            for db_msg in db_messages:
                await session.refresh(db_msg)
            
            return [self._map_model_to_entity(db_msg) for db_msg in db_messages]
    
    def _map_entity_to_model(self, entity: Message) -> MessageModel:
        """Map domain entity to SQLAlchemy model."""
        return MessageModel(
            id=entity.id,
            conversation_id=entity.conversation_id,
            content=entity.content,
            role=entity.role.value,
            created_at=entity.created_at,
            metadata_=entity.metadata  # Note: metadata_ to avoid Python keyword
        )
    
    def _map_model_to_entity(self, model: MessageModel) -> Message:
        """Map SQLAlchemy model to domain entity."""
        message = Message(
            content=model.content,
            role=MessageRole(model.role),
            conversation_id=model.conversation_id
        )
        
        # Set read-only fields from database
        message._id = model.id
        message._created_at = model.created_at
        message._metadata = model.metadata_ or {}
        
        return message
```

**Advanced Query Methods**:

```python
class SQLMessageRepository(MessageRepository):
    # ... core methods above ...
    
    async def get_conversation_summary_stats(self, conversation_id: UUID) -> dict:
        """Get statistical summary without loading individual messages."""
        async with self._session_factory.create_session() as session:
            # Single query to get all stats
            query = select(
                func.count(MessageModel.id).label('total_messages'),
                func.count(MessageModel.id).filter(
                    MessageModel.role == MessageRole.USER.value
                ).label('user_messages'),
                func.count(MessageModel.id).filter(
                    MessageModel.role == MessageRole.ASSISTANT.value
                ).label('ai_messages'),
                func.min(MessageModel.created_at).label('first_message_at'),
                func.max(MessageModel.created_at).label('last_message_at'),
                func.avg(func.length(MessageModel.content)).label('avg_message_length')
            ).where(MessageModel.conversation_id == conversation_id)
            
            result = await session.execute(query)
            row = result.first()
            
            return {
                'total_messages': row.total_messages or 0,
                'user_messages': row.user_messages or 0,
                'ai_messages': row.ai_messages or 0,
                'first_message_at': row.first_message_at,
                'last_message_at': row.last_message_at,
                'average_message_length': float(row.avg_message_length or 0)
            }
```

## 📋 Conversation Repository Implementation

### SQLConversationRepository (`repositories/conversation_repository.py`)

**Purpose**: PostgreSQL implementation handling conversation aggregates

**Aggregate Loading Strategies**:

```python
class SQLConversationRepository(ConversationRepository):
    """PostgreSQL implementation of conversation repository with aggregate support."""
    
    async def find_by_id(self, conversation_id: UUID) -> Optional[Conversation]:
        """Load full conversation aggregate with all messages."""
        async with self._session_factory.create_session() as session:
            # Use eager loading to fetch conversation with all messages in one query
            query = (
                select(ConversationModel)
                .options(selectinload(ConversationModel.messages))
                .where(ConversationModel.id == conversation_id)
            )
            
            result = await session.execute(query)
            db_conversation = result.unique().scalar_one_or_none()
            
            return self._map_model_to_aggregate(db_conversation) if db_conversation else None
    
    async def find_by_id_with_recent_messages_only(
        self, 
        conversation_id: UUID,
        message_limit: int = 10
    ) -> Optional[Conversation]:
        """Load conversation with only recent messages for performance."""
        async with self._session_factory.create_session() as session:
            # First get conversation
            conv_query = select(ConversationModel).where(
                ConversationModel.id == conversation_id
            )
            conv_result = await session.execute(conv_query)
            db_conversation = conv_result.scalar_one_or_none()
            
            if not db_conversation:
                return None
            
            # Then get recent messages separately
            msg_query = (
                select(MessageModel)
                .where(MessageModel.conversation_id == conversation_id)
                .order_by(MessageModel.created_at.desc())
                .limit(message_limit)
            )
            
            msg_result = await session.execute(msg_query)
            db_messages = msg_result.scalars().all()
            
            # Manually construct aggregate
            conversation = self._map_model_to_entity(db_conversation)
            conversation._messages = [
                self._map_message_model_to_entity(db_msg) 
                for db_msg in reversed(db_messages)  # Restore chronological order
            ]
            
            return conversation
    
    def _map_model_to_aggregate(self, model: ConversationModel) -> Conversation:
        """Map database model to full conversation aggregate."""
        conversation = Conversation(
            session_id=model.session_id,
            title=model.title
        )
        
        # Set database fields
        conversation._id = model.id
        conversation._created_at = model.created_at
        conversation._updated_at = model.updated_at
        
        # Load all messages into aggregate
        conversation._messages = [
            self._map_message_model_to_entity(db_msg)
            for db_msg in sorted(model.messages, key=lambda m: m.created_at)
        ]
        
        return conversation
```

## 🏷️ Classification Repository Implementation

### SQLClassificationRepository (`repositories/classification_repository.py`)

**Purpose**: PostgreSQL implementation for AI classification data

**Analytics Queries**:

```python
class SQLClassificationRepository(ClassificationRepository):
    """PostgreSQL implementation with analytics capabilities."""
    
    async def get_tag_frequency(self) -> Dict[str, int]:
        """Get frequency count of all tags using PostgreSQL array operations."""
        async with self._session_factory.create_session() as session:
            # PostgreSQL-specific query to unnest tag arrays and count frequency
            query = text("""
                SELECT tag, COUNT(*) as frequency
                FROM (
                    SELECT unnest(tags) as tag 
                    FROM classifications 
                    WHERE tags IS NOT NULL
                ) tag_list
                GROUP BY tag
                ORDER BY frequency DESC
            """)
            
            result = await session.execute(query)
            
            return {row.tag: row.frequency for row in result}
    
    async def get_intent_distribution(self) -> Dict[str, int]:
        """Get distribution of intents across all classifications."""
        async with self._session_factory.create_session() as session:
            query = (
                select(
                    ClassificationModel.intent,
                    func.count(ClassificationModel.id).label('count')
                )
                .group_by(ClassificationModel.intent)
                .order_by(func.count(ClassificationModel.id).desc())
            )
            
            result = await session.execute(query)
            
            return {row.intent: row.count for row in result}
    
    async def find_low_confidence_classifications(
        self, 
        threshold: float = 0.5
    ) -> List[Classification]:
        """Find classifications that may need review."""
        async with self._session_factory.create_session() as session:
            query = (
                select(ClassificationModel)
                .where(ClassificationModel.confidence < threshold)
                .order_by(ClassificationModel.confidence.asc())
            )
            
            result = await session.execute(query)
            db_classifications = result.scalars().all()
            
            return [
                self._map_model_to_entity(db_cls) 
                for db_cls in db_classifications
            ]
```

## 🔧 Database Models (SQLAlchemy)

### Model Definitions

```python
from sqlalchemy import Column, String, DateTime, Text, Float, UUID, ForeignKey, ARRAY
from sqlalchemy.ext.declarative import declarative_base
from sqlalchemy.orm import relationship
from sqlalchemy.dialects.postgresql import UUID as PostgresUUID, JSONB
import uuid
from datetime import datetime

Base = declarative_base()

class ConversationModel(Base):
    """SQLAlchemy model for conversations."""
    __tablename__ = 'conversations'
    
    id = Column(PostgresUUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    session_id = Column(String(255), unique=True, nullable=False, index=True)
    title = Column(String(500), nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)
    
    # Relationships
    messages = relationship("MessageModel", back_populates="conversation", 
                          cascade="all, delete-orphan", lazy="select")

class MessageModel(Base):
    """SQLAlchemy model for messages."""
    __tablename__ = 'messages'
    
    id = Column(PostgresUUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    conversation_id = Column(PostgresUUID(as_uuid=True), 
                           ForeignKey('conversations.id', ondelete='CASCADE'),
                           nullable=False, index=True)
    content = Column(Text, nullable=False)
    role = Column(String(20), nullable=False, index=True)  # 'user' or 'assistant'
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False, index=True)
    metadata_ = Column(JSONB, nullable=True)  # Flexible metadata storage
    
    # Relationships
    conversation = relationship("ConversationModel", back_populates="messages")
    classification = relationship("ClassificationModel", back_populates="message", 
                                uselist=False, cascade="all, delete-orphan")

class ClassificationModel(Base):
    """SQLAlchemy model for AI classifications."""
    __tablename__ = 'classifications'
    
    id = Column(PostgresUUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    message_id = Column(PostgresUUID(as_uuid=True), 
                       ForeignKey('messages.id', ondelete='CASCADE'),
                       nullable=False, unique=True, index=True)
    intent = Column(String(100), nullable=False, index=True)
    confidence = Column(Float, nullable=False, index=True)
    summary = Column(Text, nullable=False)
    tags = Column(ARRAY(String(50)), nullable=True, index=True)  # PostgreSQL array
    model_version = Column(String(50), nullable=False, default='gpt-4')
    classified_at = Column(DateTime, default=datetime.utcnow, nullable=False)
    
    # Relationships
    message = relationship("MessageModel", back_populates="classification")
```

## 📊 Performance Optimizations

### Database Indexing Strategy

```sql
-- Essential indexes for query performance
CREATE INDEX CONCURRENTLY idx_messages_conversation_created 
    ON messages(conversation_id, created_at);

CREATE INDEX CONCURRENTLY idx_messages_role 
    ON messages(role);

CREATE INDEX CONCURRENTLY idx_messages_content_search 
    ON messages USING gin(to_tsvector('english', content));

CREATE INDEX CONCURRENTLY idx_classifications_intent 
    ON classifications(intent);

CREATE INDEX CONCURRENTLY idx_classifications_confidence 
    ON classifications(confidence);

CREATE INDEX CONCURRENTLY idx_classifications_tags 
    ON classifications USING gin(tags);

-- Partial indexes for common queries
CREATE INDEX CONCURRENTLY idx_low_confidence_classifications 
    ON classifications(confidence) WHERE confidence < 0.5;
```

### Connection Pool Optimization

```python
# Optimal pool settings for different environments
DEVELOPMENT_POOL_CONFIG = {
    "pool_size": 5,
    "max_overflow": 10,
    "pool_timeout": 30,
    "pool_recycle": 3600
}

PRODUCTION_POOL_CONFIG = {
    "pool_size": 20,
    "max_overflow": 40,
    "pool_timeout": 30,
    "pool_recycle": 1800,  # More frequent recycling in production
    "pool_pre_ping": True
}
```

## 🧪 Database Testing

### Repository Integration Tests

```python
import pytest
from sqlalchemy.ext.asyncio import create_async_engine, AsyncSession
from sqlalchemy.orm import sessionmaker

@pytest.fixture
async def test_database():
    """Create test database for integration tests."""
    engine = create_async_engine("postgresql+asyncpg://test:test@localhost/test_agentic")
    
    # Create all tables
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    
    yield engine
    
    # Clean up
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.drop_all)
    
    await engine.dispose()

@pytest.mark.asyncio
async def test_message_repository_integration(test_database):
    """Test message repository with real database."""
    session_factory = DatabaseSessionFactory(test_database)
    repository = SQLMessageRepository(session_factory)
    
    # Test full repository workflow
    message = Message("Test content", MessageRole.USER, uuid4())
    
    saved_message = await repository.save(message)
    found_message = await repository.find_by_id(saved_message.id)
    
    assert found_message.content == message.content
    assert found_message.role == message.role
```

---

**🗄️ Infrastructure Note**: The database layer handles all persistence concerns while implementing the clean contracts defined by the domain repositories. Focus on efficient queries, proper transaction management, and maintaining the abstraction that allows the domain layer to remain pure and testable. Use database-specific features (like PostgreSQL arrays and JSONB) where they provide significant benefits, but encapsulate them behind the repository interfaces.