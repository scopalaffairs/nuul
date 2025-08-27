"""
Conversation Repository Contract
"""

from abc import ABC, abstractmethod
from typing import List, Optional
from uuid import UUID

from ..entities.conversation import Conversation


class ConversationRepository(ABC):
    """
    Abstract repository for conversation persistence operations.
    
    Defines the contract that infrastructure implementations must fulfill.
    """

    @abstractmethod
    async def get_by_id(self, conversation_id: UUID) -> Optional[Conversation]:
        """
        Retrieve a conversation by its unique identifier.
        
        Args:
            conversation_id: UUID of the conversation
            
        Returns:
            Conversation entity or None if not found
        """
        pass

    @abstractmethod
    async def get_by_session_id(self, session_id: str) -> Optional[Conversation]:
        """
        Retrieve a conversation by session identifier.
        
        Args:
            session_id: Session identifier string
            
        Returns:
            Conversation entity or None if not found
        """
        pass

    @abstractmethod
    async def create(self, conversation: Conversation) -> Conversation:
        """
        Persist a new conversation.
        
        Args:
            conversation: Conversation entity to persist
            
        Returns:
            The persisted conversation with any generated fields populated
            
        Raises:
            ConversationAlreadyExistsError: If conversation with same ID already exists
        """
        pass

    @abstractmethod
    async def update(self, conversation: Conversation) -> Conversation:
        """
        Update an existing conversation.
        
        Args:
            conversation: Conversation entity with updated data
            
        Returns:
            The updated conversation
            
        Raises:
            ConversationNotFoundError: If conversation doesn't exist
        """
        pass

    @abstractmethod
    async def delete(self, conversation_id: UUID) -> bool:
        """
        Delete a conversation by ID.
        
        Args:
            conversation_id: UUID of conversation to delete
            
        Returns:
            True if conversation was deleted, False if not found
        """
        pass

    @abstractmethod
    async def list_by_session_prefix(
        self, 
        session_prefix: str, 
        limit: int = 50, 
        offset: int = 0
    ) -> List[Conversation]:
        """
        List conversations with session IDs matching a prefix.
        
        Args:
            session_prefix: Prefix to match session IDs against
            limit: Maximum number of results to return
            offset: Number of results to skip
            
        Returns:
            List of matching conversations
        """
        pass

    @abstractmethod
    async def get_conversation_stats(self, session_id: str) -> dict:
        """
        Get statistics for a conversation.
        
        Args:
            session_id: Session identifier
            
        Returns:
            Dictionary with stats like message_count, first_message_date, etc.
        """
        pass

    @abstractmethod
    async def find_conversations_with_keywords(
        self, 
        keywords: List[str], 
        limit: int = 20
    ) -> List[Conversation]:
        """
        Find conversations containing messages with specific keywords.
        
        Args:
            keywords: List of keywords to search for
            limit: Maximum number of results
            
        Returns:
            List of conversations containing the keywords
        """
        pass

    @abstractmethod
    async def get_recent_conversations(
        self, 
        limit: int = 10, 
        days: int = 30
    ) -> List[Conversation]:
        """
        Get recently active conversations.
        
        Args:
            limit: Maximum number of conversations to return
            days: Consider conversations active within this many days
            
        Returns:
            List of recently active conversations, ordered by last activity
        """
        pass

    @abstractmethod
    async def exists_by_session_id(self, session_id: str) -> bool:
        """
        Check if a conversation exists with the given session ID.
        
        Args:
            session_id: Session identifier to check
            
        Returns:
            True if conversation exists, False otherwise
        """
        pass