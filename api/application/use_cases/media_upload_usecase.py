"""
Media Upload Use Case

Application layer use case for media file upload and processing.
Orchestrates domain entities, services, and repository operations.
"""

from dataclasses import dataclass
from datetime import datetime
from typing import List, Optional
from uuid import UUID

from core.exceptions import ValidationError, MediaNotFoundError, RepositoryError
from domain.entities.media import Media, MediaRendition
from domain.repositories.media_repository import MediaRepository
from domain.value_objects.visibility import Visibility
from infrastructure.services.production_media_service import (
    ProductionMediaService, ProcessingResult
)


@dataclass
class MediaUploadRequest:
    """Request model for media upload use case."""
    file_data: bytes
    filename: str
    mime_type: str
    owner_id: UUID
    visibility: str
    alias: Optional[str] = None


@dataclass
class MediaBatchUploadRequest:
    """Request model for batch media upload use case."""
    upload_requests: List[MediaUploadRequest]


@dataclass
class MediaUploadResult:
    """Result model for media upload use case."""
    media: Media
    renditions_created: List[MediaRendition]
    processing_time_ms: int
    was_duplicate: bool = False


@dataclass
class MediaBatchUploadResult:
    """Result model for batch media upload use case."""
    successful_uploads: List[MediaUploadResult]
    failed_uploads: List[dict]
    total_files: int


class MediaUploadUseCase:
    """
    Use case for media file upload and processing.
    
    Orchestrates the complete media upload workflow including:
    - File validation and processing
    - Content-addressed storage
    - Rendition generation
    - Database persistence
    - Alias management
    """

    def __init__(
        self,
        media_repository: MediaRepository,
        media_service: ProductionMediaService
    ):
        """
        Initialize media upload use case.
        
        Args:
            media_repository: Repository for media persistence
            media_service: Service for media processing and storage
        """
        self.media_repository = media_repository
        self.media_service = media_service

    async def execute(self, request: MediaUploadRequest) -> MediaUploadResult:
        """
        Execute single media upload.
        
        Args:
            request: Media upload request
            
        Returns:
            MediaUploadResult with processed media and metadata
            
        Raises:
            ValidationError: If request data is invalid
            ValueError: If file processing fails
            RepositoryError: If database operations fail
        """
        # Validate request
        self._validate_upload_request(request)
        
        # Process file through media service
        processing_result = await self.media_service.ingest_file(
            file_data=request.file_data,
            filename=request.filename,
            mime_type=request.mime_type,
            owner_id=request.owner_id,
            visibility=request.visibility
        )
        
        # Check if media already exists (content deduplication)
        existing_media = await self.media_repository.get_by_sha256(
            processing_result.media.sha256
        )
        
        was_duplicate = False
        
        if existing_media:
            # Media already exists, just handle alias if provided
            was_duplicate = True
            media = existing_media
            
            if request.alias:
                await self.media_repository.upsert_alias(
                    alias=request.alias,
                    media_sha256=media.sha256
                )
            
            renditions_created = []
        else:
            # New media, save to repository
            media = await self.media_repository.save_media(processing_result.media)
            
            # Save renditions
            renditions_created = []
            for rendition in processing_result.renditions_created:
                saved_rendition = await self.media_repository.save_rendition(rendition)
                renditions_created.append(saved_rendition)
            
            # Handle alias if provided
            if request.alias:
                await self.media_repository.upsert_alias(
                    alias=request.alias,
                    media_sha256=media.sha256
                )
        
        return MediaUploadResult(
            media=media,
            renditions_created=renditions_created,
            processing_time_ms=processing_result.processing_time_ms,
            was_duplicate=was_duplicate
        )

    async def execute_batch(self, request: MediaBatchUploadRequest) -> MediaBatchUploadResult:
        """
        Execute batch media upload.
        
        Args:
            request: Batch upload request
            
        Returns:
            MediaBatchUploadResult with all upload results
        """
        successful_uploads = []
        failed_uploads = []
        
        for i, upload_request in enumerate(request.upload_requests):
            try:
                result = await self.execute(upload_request)
                successful_uploads.append(result)
                
            except Exception as e:
                failed_uploads.append({
                    "index": i,
                    "filename": upload_request.filename,
                    "error": str(e),
                    "error_type": type(e).__name__
                })
        
        return MediaBatchUploadResult(
            successful_uploads=successful_uploads,
            failed_uploads=failed_uploads,
            total_files=len(request.upload_requests)
        )

    async def resolve_presigned_url(
        self,
        id_or_alias: str,
        kind: str = "fit_1024",
        ttl_seconds: int = 900
    ) -> str:
        """
        Resolve media ID or alias to a presigned URL.
        
        Args:
            id_or_alias: Media SHA256 hash or alias
            kind: Rendition kind ('original', 'fit_1024', 'thumb_256')
            ttl_seconds: URL expiration time in seconds
            
        Returns:
            Presigned URL for accessing the media
            
        Raises:
            MediaNotFoundError: If media is not found
            ValidationError: If parameters are invalid
        """
        # Validate inputs
        self._validate_url_request(id_or_alias, kind, ttl_seconds)
        
        # Try to resolve as SHA256 hash first
        media = None
        if len(id_or_alias) == 64 and all(c in '0123456789abcdef' for c in id_or_alias.lower()):
            media = await self.media_repository.get_by_sha256(id_or_alias)
        
        # If not found or not a valid SHA256, try as alias
        if not media:
            media = await self.media_repository.get_by_alias(id_or_alias)
        
        if not media:
            raise MediaNotFoundError(f"Media not found: {id_or_alias}")
        
        # Generate presigned URL through media service
        return await self.media_service.resolve_presigned_url(
            id_or_alias=media.sha256,  # Always use SHA256 for actual resolution
            kind=kind,
            ttl_seconds=ttl_seconds
        )

    async def get_media_info(self, id_or_alias: str) -> Media:
        """
        Get detailed media information.
        
        Args:
            id_or_alias: Media SHA256 hash or alias
            
        Returns:
            Media entity with full information
            
        Raises:
            MediaNotFoundError: If media is not found
        """
        # Try to resolve as SHA256 hash first
        media = None
        if len(id_or_alias) == 64 and all(c in '0123456789abcdef' for c in id_or_alias.lower()):
            media = await self.media_repository.get_by_sha256(id_or_alias)
        
        # If not found or not a valid SHA256, try as alias
        if not media:
            media = await self.media_repository.get_by_alias(id_or_alias)
        
        if not media:
            raise MediaNotFoundError(f"Media not found: {id_or_alias}")
        
        return media

    async def create_alias(self, media_sha256: str, alias: str) -> None:
        """
        Create an alias for existing media.
        
        Args:
            media_sha256: SHA256 hash of the media
            alias: Alias to create
            
        Raises:
            MediaNotFoundError: If media is not found
            ValidationError: If alias is invalid
        """
        # Validate alias format
        if not self._is_valid_alias(alias):
            raise ValidationError("Invalid alias format")
        
        # Check if media exists
        media = await self.media_repository.get_by_sha256(media_sha256)
        if not media:
            raise MediaNotFoundError(f"Media not found: {media_sha256}")
        
        # Create alias
        await self.media_repository.upsert_alias(alias, media_sha256)

    async def delete_alias(self, alias: str) -> bool:
        """
        Delete an alias.
        
        Args:
            alias: Alias to delete
            
        Returns:
            True if alias was deleted, False if not found
        """
        return await self.media_repository.delete_alias(alias)

    async def update_media_visibility(
        self,
        id_or_alias: str,
        visibility: str
    ) -> Media:
        """
        Update media visibility.
        
        Args:
            id_or_alias: Media identifier
            visibility: New visibility level
            
        Returns:
            Updated media entity
            
        Raises:
            MediaNotFoundError: If media is not found
            ValidationError: If visibility is invalid
        """
        # Validate visibility
        try:
            visibility_enum = Visibility.from_string(visibility)
        except ValueError as e:
            raise ValidationError(str(e))
        
        # Get media
        media = await self.get_media_info(id_or_alias)
        
        # Update visibility
        media.visibility = visibility_enum
        
        # Save changes
        updated_media = await self.media_repository.update_media(media)
        
        return updated_media

    async def search_media(
        self,
        query: Optional[str] = None,
        mime_type: Optional[str] = None,
        visibility: Optional[str] = None,
        owner_id: Optional[UUID] = None,
        limit: int = 20,
        offset: int = 0
    ) -> tuple[List[Media], int]:
        """
        Search media with various filters.
        
        Args:
            query: Text query for OCR content
            mime_type: MIME type filter
            visibility: Visibility filter
            owner_id: Owner filter
            limit: Maximum results
            offset: Results to skip
            
        Returns:
            Tuple of (media_list, total_count)
        """
        # This would need to be implemented in the repository
        # For now, return empty results
        return [], 0

    def _validate_upload_request(self, request: MediaUploadRequest) -> None:
        """Validate upload request parameters."""
        if not request.file_data:
            raise ValidationError("File data cannot be empty")
        
        if not request.filename or not request.filename.strip():
            raise ValidationError("Filename cannot be empty")
        
        if not request.mime_type:
            raise ValidationError("MIME type is required")
        
        if request.visibility not in ["private", "org", "public"]:
            raise ValidationError("Invalid visibility level")
        
        if request.alias and not self._is_valid_alias(request.alias):
            raise ValidationError("Invalid alias format")

    def _validate_url_request(
        self,
        id_or_alias: str,
        kind: str,
        ttl_seconds: int
    ) -> None:
        """Validate URL request parameters."""
        if not id_or_alias or not id_or_alias.strip():
            raise ValidationError("ID or alias is required")
        
        if kind not in ["original", "fit_1024", "thumb_256"]:
            raise ValidationError("Invalid rendition kind")
        
        if ttl_seconds < 60 or ttl_seconds > 3600:
            raise ValidationError("TTL must be between 60 and 3600 seconds")

    def _is_valid_alias(self, alias: str) -> bool:
        """Check if alias format is valid."""
        import re
        return bool(re.match(r'^[a-zA-Z0-9._-]+$', alias))


# Factory function for dependency injection

def create_media_upload_use_case(
    media_repository: MediaRepository,
    media_service: ProductionMediaService
) -> MediaUploadUseCase:
    """
    Factory function for creating MediaUploadUseCase.
    
    Args:
        media_repository: Media repository implementation
        media_service: Media service implementation
        
    Returns:
        Configured MediaUploadUseCase instance
    """
    return MediaUploadUseCase(
        media_repository=media_repository,
        media_service=media_service
    )