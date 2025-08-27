"""
SQLAlchemy Conversation Repository Implementation
"""

import logging
from datetime import datetime, timedelta
from typing import List, Optional
from uuid import UUID

from sqlalchemy.orm import sessionmaker, Session
from sqlalchemy import text, and_

from domain.entities.conversation import Conversation
from domain.entities.message import Message
from domain.repositories.conversation_repository import ConversationRepository
from core.exceptions import ConversationAlreadyExistsError
from infrastructure.database.session import DatabaseSessionManager
from models import Conversation as ConversationModel, Message as MessageModel


logger = logging.getLogger(__name__)


class SQLConversationRepository(ConversationRepository):
    """
    SQLAlchemy implementation of the conversation repository.
    
    Bridges between domain entities and SQLAlchemy models.
    """
    
    def __init__(self, session_factory: sessionmaker):
        self._session_manager = DatabaseSessionManager(session_factory)
    
    async def get_by_id(self, conversation_id: UUID) -> Optional[Conversation]:
        """Retrieve a conversation by its unique identifier."""
        try:
            with self._session_manager.session_scope() as session:
                db_conversation = session.query(ConversationModel).filter(
                    ConversationModel.id == conversation_id
                ).first()
                
                if not db_conversation:
                    return None
                
                return await self._to_domain_entity(db_conversation, session)
                
        except Exception as e:
            logger.error(f"Failed to get conversation by ID {conversation_id}: {e}")
            raise
    
    async def get_by_session_id(self, session_id: str) -> Optional[Conversation]:
        """Retrieve a conversation by session identifier."""
        try:
            with self._session_manager.session_scope() as session:
                db_conversation = session.query(ConversationModel).filter(
                    ConversationModel.session_id == session_id
                ).first()
                
                if not db_conversation:
                    return None
                
                return await self._to_domain_entity(db_conversation, session)
                
        except Exception as e:
            logger.error(f"Failed to get conversation by session_id {session_id}: {e}")
            raise
    
    async def create(self, conversation: Conversation) -> Conversation:
        """Persist a new conversation."""
        try:
            with self._session_manager.session_scope() as session:
                # Check if conversation with same session_id already exists
                existing = session.query(ConversationModel).filter(
                    ConversationModel.session_id == conversation.session_id
                ).first()
                
                if existing:
                    raise ConversationAlreadyExistsError(conversation.session_id)
                
                # Convert domain entity to SQLAlchemy model
                db_conversation = ConversationModel(
                    id=conversation.id,
                    session_id=conversation.session_id,
                    title=conversation.title,
                    created_at=conversation.created_at,
                    updated_at=conversation.updated_at,
                    meta=conversation.meta
                )
                
                session.add(db_conversation)
                session.flush()  # Get the ID
                
                # Convert back to domain entity
                return await self._to_domain_entity(db_conversation, session)
                
        except ConversationAlreadyExistsError:
            raise
        except Exception as e:
            logger.error(f"Failed to create conversation: {e}")
            raise
    
    async def update(self, conversation: Conversation) -> Conversation:
        """Update an existing conversation."""
        try:
            with self._session_manager.session_scope() as session:
                db_conversation = session.query(ConversationModel).filter(
                    ConversationModel.id == conversation.id
                ).first()
                
                if not db_conversation:
                    from core.exceptions import ConversationNotFoundError
                    raise ConversationNotFoundError(str(conversation.id), "id")
                
                # Update fields
                db_conversation.title = conversation.title
                db_conversation.updated_at = conversation.updated_at
                db_conversation.meta = conversation.meta
                
                session.flush()
                
                return await self._to_domain_entity(db_conversation, session)
                
        except Exception as e:
            logger.error(f"Failed to update conversation {conversation.id}: {e}")
            raise
    
    async def delete(self, conversation_id: UUID) -> bool:
        """Delete a conversation by ID."""
        try:
            with self._session_manager.session_scope() as session:
                result = session.query(ConversationModel).filter(
                    ConversationModel.id == conversation_id
                ).delete()
                
                return result > 0
                
        except Exception as e:
            logger.error(f"Failed to delete conversation {conversation_id}: {e}")
            raise
    
    async def list_by_session_prefix(
        self, 
        session_prefix: str, 
        limit: int = 50, 
        offset: int = 0
    ) -> List[Conversation]:
        """List conversations with session IDs matching a prefix."""
        try:
            with self._session_manager.session_scope() as session:
                query = session.query(ConversationModel).filter(
                    ConversationModel.session_id.like(f"{session_prefix}%")
                ).order_by(ConversationModel.updated_at.desc()).offset(offset).limit(limit)
                
                db_conversations = query.all()
                
                conversations = []
                for db_conv in db_conversations:
                    domain_conv = await self._to_domain_entity(db_conv, session)
                    conversations.append(domain_conv)
                
                return conversations
                
        except Exception as e:
            logger.error(f"Failed to list conversations with prefix {session_prefix}: {e}")
            raise
    
    async def get_conversation_stats(self, session_id: str) -> dict:
        """Get statistics for a conversation."""
        try:
            with self._session_manager.session_scope() as session:
                # Get conversation
                db_conversation = session.query(ConversationModel).filter(
                    ConversationModel.session_id == session_id
                ).first()
                
                if not db_conversation:
                    from core.exceptions import ConversationNotFoundError
                    raise ConversationNotFoundError(session_id, "session_id")
                
                # Get message counts
                message_counts = session.execute(
                    text("""
                        SELECT role, COUNT(*) as count
                        FROM messages
                        WHERE conversation_id = :conv_id
                        GROUP BY role
                    """),
                    {"conv_id": db_conversation.id}
                ).fetchall()
                
                # Get last message timestamp
                last_message = session.execute(
                    text("""
                        SELECT MAX(created_at) as last_message_at
                        FROM messages
                        WHERE conversation_id = :conv_id
                    """),
                    {"conv_id": db_conversation.id}
                ).fetchone()
                
                role_counts = {row.role: row.count for row in message_counts}
                
                return {
                    "conversation_id": str(db_conversation.id),
                    "session_id": db_conversation.session_id,
                    "title": db_conversation.title,
                    "created_at": db_conversation.created_at.isoformat(),
                    "updated_at": db_conversation.updated_at.isoformat(),
                    "last_message_at": last_message.last_message_at.isoformat() if last_message.last_message_at else None,
                    "message_counts": role_counts,
                    "total_messages": sum(role_counts.values()),
                    "meta": db_conversation.meta
                }
                
        except Exception as e:
            logger.error(f"Failed to get conversation stats for {session_id}: {e}")
            raise
    
    async def find_conversations_with_keywords(
        self, 
        keywords: List[str], 
        limit: int = 20
    ) -> List[Conversation]:
        """Find conversations containing messages with specific keywords."""
        try:
            with self._session_manager.session_scope() as session:
                # Build keyword search conditions
                keyword_conditions = []
                for keyword in keywords:
                    keyword_conditions.append(MessageModel.content.ilike(f"%{keyword}%"))
                
                # Query conversations with matching messages
                query = session.query(ConversationModel).join(MessageModel).filter(
                    *keyword_conditions
                ).distinct().order_by(ConversationModel.updated_at.desc()).limit(limit)
                
                db_conversations = query.all()
                
                conversations = []
                for db_conv in db_conversations:
                    domain_conv = await self._to_domain_entity(db_conv, session)
                    conversations.append(domain_conv)
                
                return conversations
                
        except Exception as e:
            logger.error(f"Failed to find conversations with keywords {keywords}: {e}")
            raise
    
    async def get_recent_conversations(
        self, 
        limit: int = 10, 
        days: int = 30
    ) -> List[Conversation]:
        """Get recently active conversations."""
        try:
            with self._session_manager.session_scope() as session:
                cutoff_date = datetime.utcnow() - timedelta(days=days)
                
                query = session.query(ConversationModel).filter(
                    ConversationModel.updated_at >= cutoff_date
                ).order_by(ConversationModel.updated_at.desc()).limit(limit)
                
                db_conversations = query.all()
                
                conversations = []
                for db_conv in db_conversations:
                    domain_conv = await self._to_domain_entity(db_conv, session)
                    conversations.append(domain_conv)
                
                return conversations
                
        except Exception as e:
            logger.error(f"Failed to get recent conversations: {e}")
            raise
    
    async def exists_by_session_id(self, session_id: str) -> bool:
        """Check if a conversation exists with the given session ID."""
        try:
            with self._session_manager.session_scope() as session:
                exists = session.query(ConversationModel).filter(
                    ConversationModel.session_id == session_id
                ).count() > 0
                
                return exists
                
        except Exception as e:
            logger.error(f"Failed to check existence for session_id {session_id}: {e}")
            raise
    
    async def _to_domain_entity(self, db_conversation: ConversationModel, session: Session) -> Conversation:
        """Convert SQLAlchemy model to domain entity."""
        # Get messages for this conversation
        db_messages = session.query(MessageModel).filter(
            MessageModel.conversation_id == db_conversation.id
        ).order_by(MessageModel.created_at.asc()).all()
        
        # Convert messages to domain entities
        messages = []
        for db_msg in db_messages:
            # For now, we'll create lightweight message entities
            # In a full implementation, we'd have a separate message repository
            from domain.value_objects.message_role import MessageRole
            from domain.value_objects.message_type import MessageType
            
            message = Message(
                id=db_msg.id,
                conversation_id=db_msg.conversation_id,
                role=MessageRole.from_string(db_msg.role),
                content=db_msg.content,
                message_type=MessageType.from_string(db_msg.message_type),
                created_at=db_msg.created_at,
                meta=db_msg.meta or {}
            )
            messages.append(message)
        
        # Create domain entity
        return Conversation(
            id=db_conversation.id,
            session_id=db_conversation.session_id,
            title=db_conversation.title,
            created_at=db_conversation.created_at,
            updated_at=db_conversation.updated_at,
            meta=db_conversation.meta or {},
            messages=messages
        )