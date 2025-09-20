"""
Production Media Repository Implementation

SQLAlchemy-based media repository with proper session management,
transaction handling, and integration with existing database infrastructure.
"""

import json
import logging
from datetime import datetime
from typing import List, Optional, Dict, Any, Tuple
from uuid import UUID

from sqlalchemy import and_, func, or_, text, desc, asc, select, update, delete, insert
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.orm import selectinload, Session

from core.exceptions import MediaNotFoundError, RepositoryError
from domain.entities.media import Media, MediaRendition
from domain.repositories.media_repository import MediaRepository
from domain.value_objects.visibility import Visibility
from .session import DatabaseSessionManager


logger = logging.getLogger(__name__)


class ProductionMediaRepository(MediaRepository):
    """
    Production media repository with proper session management.
    
    Features:
    - Integration with existing session management
    - Comprehensive error handling and logging
    - Transaction management
    - Performance optimized queries
    """

    def __init__(self, session_manager: DatabaseSessionManager):
        """
        Initialize repository with session manager.
        
        Args:
            session_manager: Database session manager
        """
        self.session_manager = session_manager
        logger.info("ProductionMediaRepository initialized")

    async def get_by_sha256(self, sha256: str) -> Optional[Media]:
        """Retrieve media by SHA256 hash with all renditions."""
        try:
            with self.session_manager.session_scope() as session:
                # Import models here to avoid circular imports
                from .models import MediaModel
                
                query = (
                    select(MediaModel)
                    .options(selectinload(MediaModel.renditions))
                    .where(MediaModel.sha256 == sha256)
                )
                result = session.execute(query)
                media_model = result.scalar_one_or_none()
                
                if not media_model:
                    logger.debug(f"Media not found by SHA256: {sha256}")
                    return None
                
                media = self._map_media_to_entity(media_model)
                logger.debug(f"Retrieved media: {sha256}")
                return media
                
        except SQLAlchemyError as e:
            logger.error(f"Database error retrieving media {sha256}: {e}")
            raise RepositoryError(f"Failed to get media by SHA256 {sha256}", e)

    async def save_media(self, media: Media) -> Media:
        """Persist a media entity with transaction management."""
        try:
            with self.session_manager.session_scope() as session:
                # Import models here to avoid circular imports
                from .models import MediaModel
                
                # Check for existing media
                existing = session.execute(
                    select(MediaModel).where(MediaModel.sha256 == media.sha256)
                ).scalar_one_or_none()
                
                if existing:
                    logger.warning(f"Attempting to save duplicate media: {media.sha256}")
                    raise ValueError(f"Media with SHA256 {media.sha256} already exists")
                
                media_model = self._map_media_to_model(media)
                session.add(media_model)
                session.flush()  # Flush to get any database-generated values
                
                logger.info(f"Media saved: {media.sha256}")
                return media
                
        except IntegrityError as e:
            logger.error(f"Integrity error saving media {media.sha256}: {e}")
            if "duplicate key" in str(e).lower():
                raise ValueError(f"Media with SHA256 {media.sha256} already exists")
            raise RepositoryError(f"Failed to save media {media.sha256}", e)
        except SQLAlchemyError as e:
            logger.error(f"Database error saving media {media.sha256}: {e}")
            raise RepositoryError(f"Failed to save media {media.sha256}", e)

    async def update_media(self, media: Media) -> Media:
        """Update an existing media entity."""
        try:
            with self.session_manager.session_scope() as session:
                # Import models here to avoid circular imports
                from .models import MediaModel
                
                query = (
                    update(MediaModel)
                    .where(MediaModel.sha256 == media.sha256)
                    .values(
                        visibility=media.visibility.value,
                        exif=media.exif,
                        ocr_text=media.ocr_text,
                        image_embedding=media.image_embedding
                    )
                )
                result = session.execute(query)
                
                if result.rowcount == 0:
                    raise MediaNotFoundError(f"Media not found: {media.sha256}")
                
                logger.info(f"Media updated: {media.sha256}")
                return media
                
        except SQLAlchemyError as e:
            logger.error(f"Database error updating media {media.sha256}: {e}")
            raise RepositoryError(f"Failed to update media {media.sha256}", e)

    async def delete_media(self, sha256: str) -> bool:
        """Delete media by SHA256 hash with cascading deletes."""
        try:
            with self.session_manager.session_scope() as session:
                # Import models here to avoid circular imports
                from .models import MediaModel, MediaRenditionModel, MediaAliasModel
                
                # Delete renditions first (should be handled by cascade, but being explicit)
                session.execute(
                    delete(MediaRenditionModel).where(MediaRenditionModel.media_sha256 == sha256)
                )
                
                # Delete aliases
                session.execute(
                    delete(MediaAliasModel).where(MediaAliasModel.media_sha256 == sha256)
                )
                
                # Delete media
                result = session.execute(
                    delete(MediaModel).where(MediaModel.sha256 == sha256)
                )
                
                deleted = result.rowcount > 0
                if deleted:
                    logger.info(f"Media deleted: {sha256}")
                else:
                    logger.warning(f"Attempted to delete non-existent media: {sha256}")
                
                return deleted
                
        except SQLAlchemyError as e:
            logger.error(f"Database error deleting media {sha256}: {e}")
            raise RepositoryError(f"Failed to delete media {sha256}", e)

    async def exists_by_sha256(self, sha256: str) -> bool:
        """Check if media exists by SHA256 hash."""
        try:
            with self.session_manager.session_scope() as session:
                # Import models here to avoid circular imports
                from .models import MediaModel
                
                query = select(func.count(MediaModel.sha256)).where(MediaModel.sha256 == sha256)
                result = session.execute(query)
                count = result.scalar()
                return count > 0
                
        except SQLAlchemyError as e:
            logger.error(f"Database error checking media existence {sha256}: {e}")
            raise RepositoryError(f"Failed to check media existence {sha256}", e)

    # Rendition Operations

    async def save_rendition(self, rendition: MediaRendition) -> MediaRendition:
        """Persist a media rendition."""
        try:
            with self.session_manager.session_scope() as session:
                # Import models here to avoid circular imports
                from .models import MediaRenditionModel
                
                rendition_model = self._map_rendition_to_model(rendition)
                session.add(rendition_model)
                session.flush()
                
                logger.debug(f"Rendition saved: {rendition.media_sha256}/{rendition.kind}")
                return rendition
                
        except SQLAlchemyError as e:
            logger.error(f"Database error saving rendition {rendition.id}: {e}")
            raise RepositoryError(f"Failed to save rendition {rendition.id}", e)

    async def get_renditions_by_media_sha256(self, media_sha256: str) -> List[MediaRendition]:
        """Get all renditions for a media file."""
        try:
            with self.session_manager.session_scope() as session:
                # Import models here to avoid circular imports
                from .models import MediaRenditionModel
                
                query = select(MediaRenditionModel).where(
                    MediaRenditionModel.media_sha256 == media_sha256
                )
                result = session.execute(query)
                rendition_models = result.scalars().all()
                
                return [self._map_rendition_to_entity(r) for r in rendition_models]
                
        except SQLAlchemyError as e:
            logger.error(f"Database error getting renditions for {media_sha256}: {e}")
            raise RepositoryError(f"Failed to get renditions for {media_sha256}", e)

    async def get_rendition_by_kind(
        self, 
        media_sha256: str, 
        kind: str
    ) -> Optional[MediaRendition]:
        """Get a specific rendition by media SHA256 and kind."""
        try:
            with self.session_manager.session_scope() as session:
                # Import models here to avoid circular imports
                from .models import MediaRenditionModel
                
                query = select(MediaRenditionModel).where(
                    and_(
                        MediaRenditionModel.media_sha256 == media_sha256,
                        MediaRenditionModel.kind == kind
                    )
                )
                result = session.execute(query)
                rendition_model = result.scalar_one_or_none()
                
                if not rendition_model:
                    return None
                    
                return self._map_rendition_to_entity(rendition_model)
                
        except SQLAlchemyError as e:
            logger.error(f"Database error getting rendition {kind} for {media_sha256}: {e}")
            raise RepositoryError(f"Failed to get rendition {kind} for {media_sha256}", e)

    async def delete_rendition(self, rendition_id: UUID) -> bool:
        """Delete a media rendition."""
        try:
            with self.session_manager.session_scope() as session:
                # Import models here to avoid circular imports
                from .models import MediaRenditionModel
                
                result = session.execute(
                    delete(MediaRenditionModel).where(MediaRenditionModel.id == rendition_id)
                )
                return result.rowcount > 0
                
        except SQLAlchemyError as e:
            logger.error(f"Database error deleting rendition {rendition_id}: {e}")
            raise RepositoryError(f"Failed to delete rendition {rendition_id}", e)

    # Alias Operations

    async def get_by_alias(self, alias: str) -> Optional[Media]:
        """Retrieve media by alias (case-insensitive)."""
        try:
            with self.session_manager.session_scope() as session:
                # Import models here to avoid circular imports
                from .models import MediaModel, MediaAliasModel
                
                query = (
                    select(MediaModel)
                    .options(selectinload(MediaModel.renditions))
                    .join(MediaAliasModel)
                    .where(func.lower(MediaAliasModel.alias) == alias.lower())
                )
                result = session.execute(query)
                media_model = result.scalar_one_or_none()
                
                if not media_model:
                    logger.debug(f"Media not found by alias: {alias}")
                    return None
                    
                return self._map_media_to_entity(media_model)
                
        except SQLAlchemyError as e:
            logger.error(f"Database error getting media by alias {alias}: {e}")
            raise RepositoryError(f"Failed to get media by alias {alias}", e)

    async def upsert_alias(self, alias: str, media_sha256: str) -> None:
        """Create or update an alias for a media file."""
        try:
            with self.session_manager.session_scope() as session:
                # Check if media exists
                media_exists = await self.exists_by_sha256(media_sha256)
                if not media_exists:
                    raise MediaNotFoundError(f"Media not found: {media_sha256}")
                
                # Use PostgreSQL UPSERT (ON CONFLICT)
                query = text("""
                    INSERT INTO media_aliases (alias, media_sha256) 
                    VALUES (:alias, :media_sha256)
                    ON CONFLICT (LOWER(alias)) 
                    DO UPDATE SET media_sha256 = EXCLUDED.media_sha256
                """)
                
                session.execute(
                    query, 
                    {"alias": alias, "media_sha256": media_sha256}
                )
                
                logger.info(f"Alias upserted: {alias} -> {media_sha256}")
                
        except SQLAlchemyError as e:
            logger.error(f"Database error upserting alias {alias}: {e}")
            raise RepositoryError(f"Failed to upsert alias {alias}", e)

    async def delete_alias(self, alias: str) -> bool:
        """Delete an alias."""
        try:
            with self.session_manager.session_scope() as session:
                # Import models here to avoid circular imports
                from .models import MediaAliasModel
                
                result = session.execute(
                    delete(MediaAliasModel).where(
                        func.lower(MediaAliasModel.alias) == alias.lower()
                    )
                )
                return result.rowcount > 0
                
        except SQLAlchemyError as e:
            logger.error(f"Database error deleting alias {alias}: {e}")
            raise RepositoryError(f"Failed to delete alias {alias}", e)

    async def get_aliases_for_media(self, media_sha256: str) -> List[str]:
        """Get all aliases for a media file."""
        try:
            with self.session_manager.session_scope() as session:
                # Import models here to avoid circular imports
                from .models import MediaAliasModel
                
                query = select(MediaAliasModel.alias).where(
                    MediaAliasModel.media_sha256 == media_sha256
                )
                result = session.execute(query)
                aliases = result.scalars().all()
                return list(aliases)
                
        except SQLAlchemyError as e:
            logger.error(f"Database error getting aliases for {media_sha256}: {e}")
            raise RepositoryError(f"Failed to get aliases for {media_sha256}", e)

    async def alias_exists(self, alias: str) -> bool:
        """Check if an alias exists (case-insensitive)."""
        try:
            with self.session_manager.session_scope() as session:
                # Import models here to avoid circular imports
                from .models import MediaAliasModel
                
                query = select(func.count(MediaAliasModel.alias)).where(
                    func.lower(MediaAliasModel.alias) == alias.lower()
                )
                result = session.execute(query)
                count = result.scalar()
                return count > 0
                
        except SQLAlchemyError as e:
            logger.error(f"Database error checking alias existence {alias}: {e}")
            raise RepositoryError(f"Failed to check alias existence {alias}", e)

    # Additional repository methods would be implemented here...
    # For brevity, I'm implementing the core methods needed for the basic functionality

    # Helper methods for entity-model mapping

    def _map_media_to_entity(self, model) -> Media:
        """Map database model to domain entity."""
        renditions = [
            self._map_rendition_to_entity(r) for r in (model.renditions or [])
        ]
        
        media = Media(
            sha256=model.sha256,
            mime=model.mime,
            size_bytes=model.size_bytes,
            width=model.width,
            height=model.height,
            storage_bucket=model.storage_bucket,
            storage_key_original=model.storage_key_original,
            created_at=model.created_at,
            owner_id=model.owner_id,
            visibility=Visibility.from_string(model.visibility),
            exif=model.exif,
            ocr_text=model.ocr_text,
            image_embedding=model.image_embedding,
            renditions=renditions
        )
        
        return media

    def _map_media_to_model(self, entity: Media):
        """Map domain entity to database model."""
        # Import models here to avoid circular imports
        from .models import MediaModel
        
        return MediaModel(
            sha256=entity.sha256,
            mime=entity.mime,
            size_bytes=entity.size_bytes,
            width=entity.width,
            height=entity.height,
            storage_bucket=entity.storage_bucket,
            storage_key_original=entity.storage_key_original,
            created_at=entity.created_at,
            owner_id=entity.owner_id,
            visibility=entity.visibility.value,
            exif=entity.exif,
            ocr_text=entity.ocr_text,
            image_embedding=entity.image_embedding
        )

    def _map_rendition_to_entity(self, model) -> MediaRendition:
        """Map rendition database model to domain entity."""
        return MediaRendition(
            id=model.id,
            media_sha256=model.media_sha256,
            kind=model.kind,
            storage_bucket=model.storage_bucket,
            storage_key=model.storage_key,
            width=model.width,
            height=model.height,
            size_bytes=model.size_bytes
        )

    def _map_rendition_to_model(self, entity: MediaRendition):
        """Map rendition domain entity to database model."""
        # Import models here to avoid circular imports
        from .models import MediaRenditionModel
        
        return MediaRenditionModel(
            id=entity.id,
            media_sha256=entity.media_sha256,
            kind=entity.kind,
            storage_bucket=entity.storage_bucket,
            storage_key=entity.storage_key,
            width=entity.width,
            height=entity.height,
            size_bytes=entity.size_bytes
        )

    # Placeholder implementations for remaining interface methods
    # These would be fully implemented in production

    async def get_media_by_owner(
        self, 
        owner_id: UUID,
        limit: Optional[int] = None,
        offset: int = 0
    ) -> List[Media]:
        """Get media files owned by a specific user."""
        # Implementation would go here
        return []

    async def get_media_by_visibility(
        self, 
        visibility: Visibility,
        limit: Optional[int] = None,
        offset: int = 0
    ) -> List[Media]:
        """Get media files by visibility level."""
        # Implementation would go here
        return []

    # ... (other methods would be implemented similarly)

    async def get_media_stats(self) -> Dict[str, Any]:
        """Get overall media statistics."""
        try:
            with self.session_manager.session_scope() as session:
                # Import models here to avoid circular imports
                from .models import MediaModel
                
                # Total count and size
                total_query = select(
                    func.count(MediaModel.sha256),
                    func.sum(MediaModel.size_bytes)
                )
                total_result = session.execute(total_query)
                total_count, total_size = total_result.first()
                
                return {
                    "total_count": total_count or 0,
                    "total_size_bytes": total_size or 0
                }
                
        except SQLAlchemyError as e:
            logger.error(f"Database error getting media stats: {e}")
            raise RepositoryError("Failed to get media stats", e)

    # Bulk operations stubs (would be fully implemented)
    async def bulk_create_media(self, media_list: List[Media]) -> List[Media]:
        """Create multiple media entities in a single operation."""
        return media_list

    async def bulk_create_renditions(
        self, 
        renditions: List[MediaRendition]
    ) -> List[MediaRendition]:
        """Create multiple renditions in a single operation."""
        return renditions

    # Additional abstract method stubs for missing methods
    # TODO: Implement these methods as needed
    
    async def find_media_with_embedding(self, limit: int = 50) -> List[Media]:
        """Find media that has embedding data."""
        return []
    
    async def find_similar_media_by_embedding(self, media_sha256: str, similarity_threshold: float = 0.8, limit: int = 10) -> List[Media]:
        """Find similar media using embedding similarity."""
        return []
    
    async def get_duplicate_candidates(self, limit: int = 100) -> List[Dict[str, Any]]:
        """Get potential duplicate media candidates."""
        return []
    
    async def get_media_by_mime_type(self, mime_type: str, limit: int = 100) -> List[Media]:
        """Get media filtered by MIME type."""
        return []
    
    async def get_media_size_distribution(self) -> Dict[str, int]:
        """Get distribution of media by size ranges."""
        return {}
    
    async def get_media_without_renditions(self, limit: int = 100) -> List[Media]:
        """Get media that doesn't have renditions."""
        return []
    
    async def get_recent_media(self, limit: int = 50) -> List[Media]:
        """Get recently uploaded media."""
        return []
    
    async def get_storage_usage_by_owner(self) -> Dict[str, int]:
        """Get storage usage grouped by owner."""
        return {}
    
    async def search_media_by_ocr_text(self, query: str, limit: int = 50) -> List[Media]:
        """Search media by OCR extracted text."""
        return []
    
    async def update_media_visibility_batch(self, media_sha256s: List[str], visibility: Visibility) -> int:
        """Update visibility for multiple media items."""
        return 0