"""
Media Repository Contract

Abstract repository interface for media file persistence and retrieval operations.
"""

from abc import ABC, abstractmethod
from datetime import datetime
from typing import List, Optional, Dict, Any
from uuid import UUID

from ..entities.media import Media, MediaRendition
from ..value_objects.visibility import Visibility


class MediaRepository(ABC):
    """
    Abstract repository for media persistence operations.
    
    Defines the contract for media data access operations including
    content-addressed storage, alias management, and rendition handling.
    """

    # Core Media Operations
    
    @abstractmethod
    async def get_by_sha256(self, sha256: str) -> Optional[Media]:
        """
        Retrieve media by SHA256 hash.
        
        Args:
            sha256: SHA256 hash of the media file
            
        Returns:
            Media entity or None if not found
        """
        pass

    @abstractmethod
    async def save_media(self, media: Media) -> Media:
        """
        Persist a media entity.
        
        Args:
            media: Media entity to persist
            
        Returns:
            The persisted media with any generated fields populated
        """
        pass

    @abstractmethod
    async def update_media(self, media: Media) -> Media:
        """
        Update an existing media entity.
        
        Args:
            media: Media entity with updated data
            
        Returns:
            The updated media
            
        Raises:
            MediaNotFoundError: If media doesn't exist
        """
        pass

    @abstractmethod
    async def delete_media(self, sha256: str) -> bool:
        """
        Delete media by SHA256 hash.
        
        Args:
            sha256: SHA256 hash of media to delete
            
        Returns:
            True if media was deleted, False if not found
        """
        pass

    @abstractmethod
    async def exists_by_sha256(self, sha256: str) -> bool:
        """
        Check if media exists by SHA256 hash.
        
        Args:
            sha256: SHA256 hash to check
            
        Returns:
            True if media exists, False otherwise
        """
        pass

    # Rendition Operations
    
    @abstractmethod
    async def save_rendition(self, rendition: MediaRendition) -> MediaRendition:
        """
        Persist a media rendition.
        
        Args:
            rendition: MediaRendition entity to persist
            
        Returns:
            The persisted rendition
        """
        pass

    @abstractmethod
    async def get_renditions_by_media_sha256(self, media_sha256: str) -> List[MediaRendition]:
        """
        Get all renditions for a media file.
        
        Args:
            media_sha256: SHA256 hash of the media
            
        Returns:
            List of renditions for the media
        """
        pass

    @abstractmethod
    async def get_rendition_by_kind(
        self, 
        media_sha256: str, 
        kind: str
    ) -> Optional[MediaRendition]:
        """
        Get a specific rendition by media SHA256 and kind.
        
        Args:
            media_sha256: SHA256 hash of the media
            kind: Rendition kind (e.g., 'thumb_256', 'fit_1024')
            
        Returns:
            MediaRendition or None if not found
        """
        pass

    @abstractmethod
    async def delete_rendition(self, rendition_id: UUID) -> bool:
        """
        Delete a media rendition.
        
        Args:
            rendition_id: UUID of the rendition to delete
            
        Returns:
            True if rendition was deleted, False if not found
        """
        pass

    # Alias Operations
    
    @abstractmethod
    async def get_by_alias(self, alias: str) -> Optional[Media]:
        """
        Retrieve media by alias (case-insensitive).
        
        Args:
            alias: Media alias
            
        Returns:
            Media entity or None if not found
        """
        pass

    @abstractmethod
    async def upsert_alias(self, alias: str, media_sha256: str) -> None:
        """
        Create or update an alias for a media file.
        
        Args:
            alias: Alias name (case-insensitive)
            media_sha256: SHA256 hash of the media
            
        Raises:
            MediaNotFoundError: If media doesn't exist
        """
        pass

    @abstractmethod
    async def delete_alias(self, alias: str) -> bool:
        """
        Delete an alias.
        
        Args:
            alias: Alias to delete
            
        Returns:
            True if alias was deleted, False if not found
        """
        pass

    @abstractmethod
    async def get_aliases_for_media(self, media_sha256: str) -> List[str]:
        """
        Get all aliases for a media file.
        
        Args:
            media_sha256: SHA256 hash of the media
            
        Returns:
            List of aliases for the media
        """
        pass

    @abstractmethod
    async def alias_exists(self, alias: str) -> bool:
        """
        Check if an alias exists (case-insensitive).
        
        Args:
            alias: Alias to check
            
        Returns:
            True if alias exists, False otherwise
        """
        pass

    # Query Operations
    
    @abstractmethod
    async def get_media_by_owner(
        self, 
        owner_id: UUID,
        limit: Optional[int] = None,
        offset: int = 0
    ) -> List[Media]:
        """
        Get media files owned by a specific user.
        
        Args:
            owner_id: UUID of the owner
            limit: Maximum number of media to return
            offset: Number of media to skip
            
        Returns:
            List of media ordered by creation time (newest first)
        """
        pass

    @abstractmethod
    async def get_media_by_visibility(
        self, 
        visibility: Visibility,
        limit: Optional[int] = None,
        offset: int = 0
    ) -> List[Media]:
        """
        Get media files by visibility level.
        
        Args:
            visibility: Visibility level to filter by
            limit: Maximum number of media to return
            offset: Number of media to skip
            
        Returns:
            List of media ordered by creation time (newest first)
        """
        pass

    @abstractmethod
    async def get_media_by_mime_type(
        self, 
        mime_type: str,
        limit: Optional[int] = None,
        offset: int = 0
    ) -> List[Media]:
        """
        Get media files by MIME type.
        
        Args:
            mime_type: MIME type to filter by
            limit: Maximum number of media to return
            offset: Number of media to skip
            
        Returns:
            List of media ordered by creation time (newest first)
        """
        pass

    @abstractmethod
    async def search_media_by_ocr_text(
        self, 
        query: str,
        limit: int = 20,
        owner_id: Optional[UUID] = None
    ) -> List[Media]:
        """
        Search media by OCR text content.
        
        Args:
            query: Search query string
            limit: Maximum number of results
            owner_id: Optional owner filter
            
        Returns:
            List of matching media ordered by relevance
        """
        pass

    @abstractmethod
    async def get_recent_media(
        self, 
        limit: int = 50,
        since: Optional[datetime] = None,
        owner_id: Optional[UUID] = None
    ) -> List[Media]:
        """
        Get recent media files.
        
        Args:
            limit: Maximum number of media to return
            since: Only return media created after this datetime
            owner_id: Optional owner filter
            
        Returns:
            List of recent media ordered by creation time (newest first)
        """
        pass

    @abstractmethod
    async def get_media_without_renditions(
        self, 
        mime_type_prefix: str = "image/",
        limit: int = 100
    ) -> List[Media]:
        """
        Get media files that lack renditions.
        
        Args:
            mime_type_prefix: MIME type prefix to filter by
            limit: Maximum number of media to return
            
        Returns:
            List of media that need rendition processing
        """
        pass

    # Statistics and Analytics
    
    @abstractmethod
    async def get_media_stats(self) -> Dict[str, Any]:
        """
        Get overall media statistics.
        
        Returns:
            Dictionary with stats like total_count, by_mime_type, by_visibility, total_size_bytes, etc.
        """
        pass

    @abstractmethod
    async def get_storage_usage_by_owner(self, owner_id: UUID) -> Dict[str, Any]:
        """
        Get storage usage statistics for an owner.
        
        Args:
            owner_id: UUID of the owner
            
        Returns:
            Dictionary with usage stats like file_count, total_bytes, by_mime_type, etc.
        """
        pass

    @abstractmethod
    async def get_duplicate_candidates(self, limit: int = 100) -> List[Dict[str, Any]]:
        """
        Find potential duplicate media files based on metadata.
        
        Args:
            limit: Maximum number of candidate groups to return
            
        Returns:
            List of dictionaries with duplicate candidate information
        """
        pass

    # Batch Operations
    
    @abstractmethod
    async def bulk_create_media(self, media_list: List[Media]) -> List[Media]:
        """
        Create multiple media entities in a single operation.
        
        Args:
            media_list: List of media entities to persist
            
        Returns:
            List of persisted media with generated fields populated
        """
        pass

    @abstractmethod
    async def bulk_create_renditions(
        self, 
        renditions: List[MediaRendition]
    ) -> List[MediaRendition]:
        """
        Create multiple renditions in a single operation.
        
        Args:
            renditions: List of rendition entities to persist
            
        Returns:
            List of persisted renditions
        """
        pass

    @abstractmethod
    async def update_media_visibility_batch(
        self, 
        sha256_list: List[str], 
        visibility: Visibility
    ) -> int:
        """
        Update visibility for multiple media files.
        
        Args:
            sha256_list: List of SHA256 hashes to update
            visibility: New visibility level
            
        Returns:
            Number of media files updated
        """
        pass

    # Advanced Queries
    
    @abstractmethod
    async def find_media_with_embedding(
        self, 
        limit: int = 100,
        owner_id: Optional[UUID] = None
    ) -> List[Media]:
        """
        Find media files that have image embeddings.
        
        Args:
            limit: Maximum number of media to return
            owner_id: Optional owner filter
            
        Returns:
            List of media with embeddings
        """
        pass

    @abstractmethod
    async def find_similar_media_by_embedding(
        self, 
        embedding: List[float],
        threshold: float = 0.8,
        limit: int = 10,
        exclude_sha256: Optional[str] = None
    ) -> List[tuple[Media, float]]:
        """
        Find media files similar to the given embedding.
        
        Args:
            embedding: Image embedding vector
            threshold: Similarity threshold (0.0 to 1.0)
            limit: Maximum number of results
            exclude_sha256: SHA256 to exclude from results
            
        Returns:
            List of tuples (media, similarity_score) ordered by similarity
        """
        pass

    @abstractmethod
    async def get_media_size_distribution(self) -> Dict[str, int]:
        """
        Get distribution of media files by size ranges.
        
        Returns:
            Dictionary mapping size ranges to counts
        """
        pass