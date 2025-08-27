"""
Classification Repository Contract
"""

from abc import ABC, abstractmethod
from typing import List, Optional
from uuid import UUID

from ..entities.classification import Classification


class ClassificationRepository(ABC):
    """
    Abstract repository for classification persistence operations.
    
    Defines the contract for classification data access operations.
    """

    @abstractmethod
    async def get_by_id(self, classification_id: UUID) -> Optional[Classification]:
        """
        Retrieve a classification by its unique identifier.
        
        Args:
            classification_id: UUID of the classification
            
        Returns:
            Classification entity or None if not found
        """
        pass

    @abstractmethod
    async def get_by_message_id(self, message_id: UUID) -> Optional[Classification]:
        """
        Retrieve classification for a specific message.
        
        Args:
            message_id: UUID of the message
            
        Returns:
            Classification entity or None if not found
        """
        pass

    @abstractmethod
    async def create(self, classification: Classification) -> Classification:
        """
        Persist a new classification.
        
        Args:
            classification: Classification entity to persist
            
        Returns:
            The persisted classification with any generated fields populated
        """
        pass

    @abstractmethod
    async def update(self, classification: Classification) -> Classification:
        """
        Update an existing classification.
        
        Args:
            classification: Classification entity with updated data
            
        Returns:
            The updated classification
            
        Raises:
            ClassificationNotFoundError: If classification doesn't exist
        """
        pass

    @abstractmethod
    async def delete(self, classification_id: UUID) -> bool:
        """
        Delete a classification by ID.
        
        Args:
            classification_id: UUID of classification to delete
            
        Returns:
            True if classification was deleted, False if not found
        """
        pass

    @abstractmethod
    async def get_classifications_by_session_id(
        self, 
        session_id: str,
        limit: Optional[int] = None
    ) -> List[Classification]:
        """
        Get all classifications for messages in a session.
        
        Args:
            session_id: Session identifier
            limit: Maximum number of classifications to return
            
        Returns:
            List of classifications ordered by creation time
        """
        pass

    @abstractmethod
    async def get_classifications_by_intent(
        self, 
        intent: str,
        limit: int = 50
    ) -> List[Classification]:
        """
        Get classifications with a specific intent.
        
        Args:
            intent: Intent to filter by
            limit: Maximum number of results
            
        Returns:
            List of matching classifications
        """
        pass

    @abstractmethod
    async def get_high_confidence_classifications(
        self, 
        min_confidence: int = 80,
        limit: int = 100
    ) -> List[Classification]:
        """
        Get classifications with high confidence scores.
        
        Args:
            min_confidence: Minimum confidence threshold
            limit: Maximum number of results
            
        Returns:
            List of high-confidence classifications
        """
        pass

    @abstractmethod
    async def get_low_confidence_classifications(
        self, 
        max_confidence: int = 50,
        limit: int = 100
    ) -> List[Classification]:
        """
        Get classifications with low confidence scores for review.
        
        Args:
            max_confidence: Maximum confidence threshold
            limit: Maximum number of results
            
        Returns:
            List of low-confidence classifications
        """
        pass

    @abstractmethod
    async def get_all_tags(self) -> List[str]:
        """
        Get all unique tags across all classifications.
        
        Returns:
            List of unique tag strings
        """
        pass

    @abstractmethod
    async def get_tag_frequency(self) -> dict[str, int]:
        """
        Get frequency count for all tags.
        
        Returns:
            Dictionary mapping tags to their usage count
        """
        pass

    @abstractmethod
    async def get_classifications_with_tag(
        self, 
        tag: str,
        limit: int = 50
    ) -> List[Classification]:
        """
        Get classifications that include a specific tag.
        
        Args:
            tag: Tag to search for
            limit: Maximum number of results
            
        Returns:
            List of classifications containing the tag
        """
        pass

    @abstractmethod
    async def bulk_create(self, classifications: List[Classification]) -> List[Classification]:
        """
        Create multiple classifications in a single operation.
        
        Args:
            classifications: List of classification entities to persist
            
        Returns:
            List of persisted classifications
        """
        pass

    @abstractmethod
    async def get_classification_stats(self) -> dict:
        """
        Get overall classification statistics.
        
        Returns:
            Dictionary with stats like total_count, confidence_distribution, 
            top_intents, tag_count, etc.
        """
        pass

    @abstractmethod
    async def search_classifications(
        self, 
        query: str,
        search_summary: bool = True,
        search_tags: bool = True,
        limit: int = 20
    ) -> List[Classification]:
        """
        Search classifications by content.
        
        Args:
            query: Search query string
            search_summary: Include summary field in search
            search_tags: Include tags in search
            limit: Maximum number of results
            
        Returns:
            List of matching classifications
        """
        pass