"""
Message Repository Contract
"""

from abc import ABC, abstractmethod
from datetime import datetime
from typing import List, Optional
from uuid import UUID

from ..entities.message import Message
from ..value_objects.message_role import MessageRole


class MessageRepository(ABC):
    """
    Abstract repository for message persistence operations.
    
    Defines the contract for message data access operations.
    """

    @abstractmethod
    async def get_by_id(self, message_id: UUID) -> Optional[Message]:
        """
        Retrieve a message by its unique identifier.
        
        Args:
            message_id: UUID of the message
            
        Returns:
            Message entity or None if not found
        """
        pass

    @abstractmethod
    async def create(self, message: Message) -> Message:
        """
        Persist a new message.
        
        Args:
            message: Message entity to persist
            
        Returns:
            The persisted message with any generated fields populated
        """
        pass

    @abstractmethod
    async def update(self, message: Message) -> Message:
        """
        Update an existing message.
        
        Args:
            message: Message entity with updated data
            
        Returns:
            The updated message
            
        Raises:
            MessageNotFoundError: If message doesn't exist
        """
        pass

    @abstractmethod
    async def delete(self, message_id: UUID) -> bool:
        """
        Delete a message by ID.
        
        Args:
            message_id: UUID of message to delete
            
        Returns:
            True if message was deleted, False if not found
        """
        pass

    @abstractmethod
    async def get_conversation_messages(
        self, 
        conversation_id: UUID,
        limit: Optional[int] = None,
        offset: int = 0
    ) -> List[Message]:
        """
        Get all messages for a conversation.
        
        Args:
            conversation_id: UUID of the conversation
            limit: Maximum number of messages to return
            offset: Number of messages to skip
            
        Returns:
            List of messages ordered by creation time
        """
        pass

    @abstractmethod
    async def get_messages_by_session_id(
        self, 
        session_id: str,
        role: Optional[MessageRole] = None,
        limit: Optional[int] = None
    ) -> List[Message]:
        """
        Get messages for a session, optionally filtered by role.
        
        Args:
            session_id: Session identifier
            role: Optional role filter
            limit: Maximum number of messages to return
            
        Returns:
            List of messages ordered by creation time
        """
        pass

    @abstractmethod
    async def get_recent_user_messages(
        self, 
        limit: int = 50,
        since: Optional[datetime] = None
    ) -> List[Message]:
        """
        Get recent user messages for analysis.
        
        Args:
            limit: Maximum number of messages to return
            since: Only return messages created after this datetime
            
        Returns:
            List of recent user messages
        """
        pass

    @abstractmethod
    async def search_messages_by_content(
        self, 
        query: str,
        limit: int = 20,
        conversation_id: Optional[UUID] = None
    ) -> List[Message]:
        """
        Search messages by content using text search.
        
        Args:
            query: Search query string
            limit: Maximum number of results
            conversation_id: Optional conversation filter
            
        Returns:
            List of matching messages ordered by relevance
        """
        pass

    @abstractmethod
    async def get_unclassified_messages(
        self, 
        limit: int = 100,
        role: MessageRole = MessageRole.USER
    ) -> List[Message]:
        """
        Get messages that haven't been classified yet.
        
        Args:
            limit: Maximum number of messages to return
            role: Role filter (typically USER messages)
            
        Returns:
            List of unclassified messages
        """
        pass

    @abstractmethod
    async def get_messages_for_linking_analysis(
        self, 
        conversation_id: UUID,
        exclude_linked: bool = True
    ) -> List[Message]:
        """
        Get messages that need linking analysis.
        
        Args:
            conversation_id: Conversation to analyze
            exclude_linked: Skip messages that already have links
            
        Returns:
            List of messages suitable for linking analysis
        """
        pass

    @abstractmethod
    async def get_message_count_by_role(
        self, 
        conversation_id: UUID
    ) -> dict[str, int]:
        """
        Get message counts grouped by role for a conversation.
        
        Args:
            conversation_id: UUID of the conversation
            
        Returns:
            Dictionary mapping role names to counts
        """
        pass

    @abstractmethod
    async def get_messages_with_keywords(
        self, 
        keywords: List[str],
        limit: int = 50
    ) -> List[Message]:
        """
        Find messages containing specific keywords.
        
        Args:
            keywords: List of keywords to search for
            limit: Maximum number of results
            
        Returns:
            List of messages containing the keywords
        """
        pass

    @abstractmethod
    async def bulk_create(self, messages: List[Message]) -> List[Message]:
        """
        Create multiple messages in a single operation.
        
        Args:
            messages: List of message entities to persist
            
        Returns:
            List of persisted messages with generated fields populated
        """
        pass

    @abstractmethod
    async def get_message_stats(self) -> dict:
        """
        Get overall message statistics.
        
        Returns:
            Dictionary with stats like total_count, by_role, by_type, etc.
        """
        pass