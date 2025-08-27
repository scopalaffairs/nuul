"""
SQLAlchemy Message Repository Implementation
"""

import logging
from datetime import datetime
from typing import List, Optional
from uuid import UUID

from sqlalchemy.orm import sessionmaker, Session
from sqlalchemy import text, and_, or_

from domain.entities.message import Message
from domain.repositories.message_repository import MessageRepository
from domain.value_objects.message_role import MessageRole
from domain.value_objects.message_type import MessageType
from infrastructure.database.session import DatabaseSessionManager
from models import Message as MessageModel, Conversation as ConversationModel


logger = logging.getLogger(__name__)


class SQLMessageRepository(MessageRepository):
    """
    SQLAlchemy implementation of the message repository.
    """
    
    def __init__(self, session_factory: sessionmaker):
        self._session_manager = DatabaseSessionManager(session_factory)
    
    async def get_by_id(self, message_id: UUID) -> Optional[Message]:
        """Retrieve a message by its unique identifier."""
        try:
            with self._session_manager.session_scope() as session:
                db_message = session.query(MessageModel).filter(
                    MessageModel.id == message_id
                ).first()
                
                if not db_message:
                    return None
                
                return self._to_domain_entity(db_message)
                
        except Exception as e:
            logger.error(f"Failed to get message by ID {message_id}: {e}")
            raise
    
    async def create(self, message: Message) -> Message:
        """Persist a new message."""
        try:
            with self._session_manager.session_scope() as session:
                db_message = MessageModel(
                    id=message.id,
                    conversation_id=message.conversation_id,
                    role=str(message.role),
                    content=message.content,
                    message_type=str(message.message_type),
                    created_at=message.created_at,
                    meta=message.meta
                )
                
                session.add(db_message)
                session.flush()  # Get the ID
                
                return self._to_domain_entity(db_message)
                
        except Exception as e:
            logger.error(f"Failed to create message: {e}")
            raise
    
    async def update(self, message: Message) -> Message:
        """Update an existing message."""
        try:
            with self._session_manager.session_scope() as session:
                db_message = session.query(MessageModel).filter(
                    MessageModel.id == message.id
                ).first()
                
                if not db_message:
                    from core.exceptions import MessageNotFoundError
                    raise MessageNotFoundError(str(message.id))
                
                # Update fields
                db_message.content = message.content
                db_message.message_type = str(message.message_type)
                db_message.meta = message.meta
                
                session.flush()
                
                return self._to_domain_entity(db_message)
                
        except Exception as e:
            logger.error(f"Failed to update message {message.id}: {e}")
            raise
    
    async def delete(self, message_id: UUID) -> bool:
        """Delete a message by ID."""
        try:
            with self._session_manager.session_scope() as session:
                result = session.query(MessageModel).filter(
                    MessageModel.id == message_id
                ).delete()
                
                return result > 0
                
        except Exception as e:
            logger.error(f"Failed to delete message {message_id}: {e}")
            raise
    
    async def get_conversation_messages(
        self, 
        conversation_id: UUID,
        limit: Optional[int] = None,
        offset: int = 0
    ) -> List[Message]:
        """Get all messages for a conversation."""
        try:
            with self._session_manager.session_scope() as session:
                query = session.query(MessageModel).filter(
                    MessageModel.conversation_id == conversation_id
                ).order_by(MessageModel.created_at.asc()).offset(offset)
                
                if limit is not None:
                    query = query.limit(limit)
                
                db_messages = query.all()
                
                return [self._to_domain_entity(db_msg) for db_msg in db_messages]
                
        except Exception as e:
            logger.error(f"Failed to get messages for conversation {conversation_id}: {e}")
            raise
    
    async def get_messages_by_session_id(
        self, 
        session_id: str,
        role: Optional[MessageRole] = None,
        limit: Optional[int] = None
    ) -> List[Message]:
        """Get messages for a session, optionally filtered by role."""
        try:
            with self._session_manager.session_scope() as session:
                query = session.query(MessageModel).join(ConversationModel).filter(
                    ConversationModel.session_id == session_id
                )
                
                if role is not None:
                    query = query.filter(MessageModel.role == str(role))
                
                query = query.order_by(MessageModel.created_at.asc())
                
                if limit is not None:
                    query = query.limit(limit)
                
                db_messages = query.all()
                
                return [self._to_domain_entity(db_msg) for db_msg in db_messages]
                
        except Exception as e:
            logger.error(f"Failed to get messages for session {session_id}: {e}")
            raise
    
    async def get_recent_user_messages(
        self, 
        limit: int = 50,
        since: Optional[datetime] = None
    ) -> List[Message]:
        """Get recent user messages for analysis."""
        try:
            with self._session_manager.session_scope() as session:
                query = session.query(MessageModel).filter(
                    MessageModel.role == "user"
                )
                
                if since is not None:
                    query = query.filter(MessageModel.created_at >= since)
                
                query = query.order_by(MessageModel.created_at.desc()).limit(limit)
                
                db_messages = query.all()
                
                return [self._to_domain_entity(db_msg) for db_msg in db_messages]
                
        except Exception as e:
            logger.error(f"Failed to get recent user messages: {e}")
            raise
    
    async def search_messages_by_content(
        self, 
        query: str,
        limit: int = 20,
        conversation_id: Optional[UUID] = None
    ) -> List[Message]:
        """Search messages by content using text search."""
        try:
            with self._session_manager.session_scope() as session:
                search_query = session.query(MessageModel).filter(
                    MessageModel.content.ilike(f"%{query}%")
                )
                
                if conversation_id is not None:
                    search_query = search_query.filter(
                        MessageModel.conversation_id == conversation_id
                    )
                
                search_query = search_query.order_by(
                    MessageModel.created_at.desc()
                ).limit(limit)
                
                db_messages = search_query.all()
                
                return [self._to_domain_entity(db_msg) for db_msg in db_messages]
                
        except Exception as e:
            logger.error(f"Failed to search messages with query '{query}': {e}")
            raise
    
    async def get_unclassified_messages(
        self, 
        limit: int = 100,
        role: MessageRole = MessageRole.USER
    ) -> List[Message]:
        """Get messages that haven't been classified yet."""
        try:
            with self._session_manager.session_scope() as session:
                # This would require a LEFT JOIN with classifications table
                # For now, return all messages of the specified role
                # TODO: Implement proper classification checking
                
                query = session.query(MessageModel).filter(
                    MessageModel.role == str(role)
                ).order_by(MessageModel.created_at.desc()).limit(limit)
                
                db_messages = query.all()
                
                return [self._to_domain_entity(db_msg) for db_msg in db_messages]
                
        except Exception as e:
            logger.error(f"Failed to get unclassified messages: {e}")
            raise
    
    async def get_messages_for_linking_analysis(
        self, 
        conversation_id: UUID,
        exclude_linked: bool = True
    ) -> List[Message]:
        """Get messages that need linking analysis."""
        try:
            with self._session_manager.session_scope() as session:
                query = session.query(MessageModel).filter(
                    MessageModel.conversation_id == conversation_id,
                    MessageModel.role == "user"  # Only analyze user messages
                ).order_by(MessageModel.created_at.asc())
                
                # TODO: Add proper linking table check if exclude_linked is True
                
                db_messages = query.all()
                
                return [self._to_domain_entity(db_msg) for db_msg in db_messages]
                
        except Exception as e:
            logger.error(f"Failed to get messages for linking analysis: {e}")
            raise
    
    async def get_message_count_by_role(
        self, 
        conversation_id: UUID
    ) -> dict[str, int]:
        """Get message counts grouped by role for a conversation."""
        try:
            with self._session_manager.session_scope() as session:
                result = session.execute(
                    text("""
                        SELECT role, COUNT(*) as count
                        FROM messages
                        WHERE conversation_id = :conv_id
                        GROUP BY role
                    """),
                    {"conv_id": conversation_id}
                ).fetchall()
                
                return {row.role: row.count for row in result}
                
        except Exception as e:
            logger.error(f"Failed to get message counts for conversation {conversation_id}: {e}")
            raise
    
    async def get_messages_with_keywords(
        self, 
        keywords: List[str],
        limit: int = 50
    ) -> List[Message]:
        """Find messages containing specific keywords."""
        try:
            with self._session_manager.session_scope() as session:
                # Build keyword search conditions
                conditions = []
                for keyword in keywords:
                    conditions.append(MessageModel.content.ilike(f"%{keyword}%"))
                
                query = session.query(MessageModel).filter(
                    or_(*conditions)
                ).order_by(MessageModel.created_at.desc()).limit(limit)
                
                db_messages = query.all()
                
                return [self._to_domain_entity(db_msg) for db_msg in db_messages]
                
        except Exception as e:
            logger.error(f"Failed to get messages with keywords {keywords}: {e}")
            raise
    
    async def bulk_create(self, messages: List[Message]) -> List[Message]:
        """Create multiple messages in a single operation."""
        try:
            with self._session_manager.session_scope() as session:
                db_messages = []
                
                for message in messages:
                    db_message = MessageModel(
                        id=message.id,
                        conversation_id=message.conversation_id,
                        role=str(message.role),
                        content=message.content,
                        message_type=str(message.message_type),
                        created_at=message.created_at,
                        meta=message.meta
                    )
                    db_messages.append(db_message)
                
                session.add_all(db_messages)
                session.flush()
                
                return [self._to_domain_entity(db_msg) for db_msg in db_messages]
                
        except Exception as e:
            logger.error(f"Failed to bulk create messages: {e}")
            raise
    
    async def get_message_stats(self) -> dict:
        """Get overall message statistics."""
        try:
            with self._session_manager.session_scope() as session:
                # Total count
                total_count = session.query(MessageModel).count()
                
                # Count by role
                role_counts = session.execute(
                    text("""
                        SELECT role, COUNT(*) as count
                        FROM messages
                        GROUP BY role
                    """)
                ).fetchall()
                
                # Count by type
                type_counts = session.execute(
                    text("""
                        SELECT message_type, COUNT(*) as count
                        FROM messages
                        GROUP BY message_type
                    """)
                ).fetchall()
                
                # Recent activity (last 24 hours)
                recent_count = session.execute(
                    text("""
                        SELECT COUNT(*) as count
                        FROM messages
                        WHERE created_at >= NOW() - INTERVAL '24 hours'
                    """)
                ).scalar()
                
                return {
                    "total_messages": total_count,
                    "by_role": {row.role: row.count for row in role_counts},
                    "by_type": {row.message_type: row.count for row in type_counts},
                    "recent_24h": recent_count or 0,
                    "generated_at": datetime.utcnow().isoformat()
                }
                
        except Exception as e:
            logger.error(f"Failed to get message stats: {e}")
            raise
    
    def _to_domain_entity(self, db_message: MessageModel) -> Message:
        """Convert SQLAlchemy model to domain entity."""
        return Message(
            id=db_message.id,
            conversation_id=db_message.conversation_id,
            role=MessageRole.from_string(db_message.role),
            content=db_message.content,
            message_type=MessageType.from_string(db_message.message_type),
            created_at=db_message.created_at,
            meta=db_message.meta or {}
        )