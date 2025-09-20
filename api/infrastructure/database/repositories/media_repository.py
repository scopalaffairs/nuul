"""
SQL Media Repository Implementation

Concrete implementation of MediaRepository using SQLAlchemy.
"""

import json
from datetime import datetime
from typing import List, Optional, Dict, Any, Tuple
from uuid import UUID

from sqlalchemy import and_, func, or_, text, desc, asc
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload
from sqlalchemy.sql import select, update, delete, insert

from ....core.exceptions import MediaNotFoundError, RepositoryError
from ....domain.entities.media import Media, MediaRendition
from ....domain.repositories.media_repository import MediaRepository
from ....domain.value_objects.visibility import Visibility
from ...database.models import MediaModel, MediaRenditionModel, MediaAliasModel


class SQLMediaRepository(MediaRepository):
    """
    SQL implementation of MediaRepository using SQLAlchemy.
    
    Provides persistent storage for media entities with full CRUD operations,
    alias management, rendition handling, and advanced query capabilities.
    """

    def __init__(self, session: AsyncSession):
        """
        Initialize repository with database session.
        
        Args:
            session: SQLAlchemy async session
        """
        self._session = session

    # Core Media Operations

    async def get_by_sha256(self, sha256: str) -> Optional[Media]:
        """Retrieve media by SHA256 hash with all renditions."""
        try:
            query = (
                select(MediaModel)
                .options(selectinload(MediaModel.renditions))
                .where(MediaModel.sha256 == sha256)
            )
            result = await self._session.execute(query)
            media_model = result.scalar_one_or_none()
            
            if not media_model:
                return None
                
            return self._map_media_to_entity(media_model)
            
        except SQLAlchemyError as e:
            raise RepositoryError(f"Failed to get media by SHA256 {sha256}", e)

    async def save_media(self, media: Media) -> Media:
        """Persist a media entity."""
        try:
            media_model = self._map_media_to_model(media)
            self._session.add(media_model)
            
            # Save renditions
            for rendition in media.renditions:
                rendition_model = self._map_rendition_to_model(rendition)
                self._session.add(rendition_model)
            
            await self._session.flush()
            return media
            
        except IntegrityError as e:
            if "duplicate key" in str(e).lower():
                raise ValueError(f"Media with SHA256 {media.sha256} already exists")
            raise RepositoryError(f"Failed to save media {media.sha256}", e)
        except SQLAlchemyError as e:
            raise RepositoryError(f"Failed to save media {media.sha256}", e)

    async def update_media(self, media: Media) -> Media:
        """Update an existing media entity."""
        try:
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
            result = await self._session.execute(query)
            
            if result.rowcount == 0:
                raise MediaNotFoundError(f"Media not found: {media.sha256}")
                
            return media
            
        except SQLAlchemyError as e:
            raise RepositoryError(f"Failed to update media {media.sha256}", e)

    async def delete_media(self, sha256: str) -> bool:
        """Delete media by SHA256 hash."""
        try:
            # Delete renditions first (cascade should handle this, but being explicit)
            await self._session.execute(
                delete(MediaRenditionModel).where(MediaRenditionModel.media_sha256 == sha256)
            )
            
            # Delete aliases
            await self._session.execute(
                delete(MediaAliasModel).where(MediaAliasModel.media_sha256 == sha256)
            )
            
            # Delete media
            result = await self._session.execute(
                delete(MediaModel).where(MediaModel.sha256 == sha256)
            )
            
            return result.rowcount > 0
            
        except SQLAlchemyError as e:
            raise RepositoryError(f"Failed to delete media {sha256}", e)

    async def exists_by_sha256(self, sha256: str) -> bool:
        """Check if media exists by SHA256 hash."""
        try:
            query = select(func.count(MediaModel.sha256)).where(MediaModel.sha256 == sha256)
            result = await self._session.execute(query)
            count = result.scalar()
            return count > 0
            
        except SQLAlchemyError as e:
            raise RepositoryError(f"Failed to check media existence {sha256}", e)

    # Rendition Operations

    async def save_rendition(self, rendition: MediaRendition) -> MediaRendition:
        """Persist a media rendition."""
        try:
            rendition_model = self._map_rendition_to_model(rendition)
            self._session.add(rendition_model)
            await self._session.flush()
            return rendition
            
        except SQLAlchemyError as e:
            raise RepositoryError(f"Failed to save rendition {rendition.id}", e)

    async def get_renditions_by_media_sha256(self, media_sha256: str) -> List[MediaRendition]:
        """Get all renditions for a media file."""
        try:
            query = select(MediaRenditionModel).where(
                MediaRenditionModel.media_sha256 == media_sha256
            )
            result = await self._session.execute(query)
            rendition_models = result.scalars().all()
            
            return [self._map_rendition_to_entity(r) for r in rendition_models]
            
        except SQLAlchemyError as e:
            raise RepositoryError(f"Failed to get renditions for {media_sha256}", e)

    async def get_rendition_by_kind(
        self, 
        media_sha256: str, 
        kind: str
    ) -> Optional[MediaRendition]:
        """Get a specific rendition by media SHA256 and kind."""
        try:
            query = select(MediaRenditionModel).where(
                and_(
                    MediaRenditionModel.media_sha256 == media_sha256,
                    MediaRenditionModel.kind == kind
                )
            )
            result = await self._session.execute(query)
            rendition_model = result.scalar_one_or_none()
            
            if not rendition_model:
                return None
                
            return self._map_rendition_to_entity(rendition_model)
            
        except SQLAlchemyError as e:
            raise RepositoryError(f"Failed to get rendition {kind} for {media_sha256}", e)

    async def delete_rendition(self, rendition_id: UUID) -> bool:
        """Delete a media rendition."""
        try:
            result = await self._session.execute(
                delete(MediaRenditionModel).where(MediaRenditionModel.id == rendition_id)
            )
            return result.rowcount > 0
            
        except SQLAlchemyError as e:
            raise RepositoryError(f"Failed to delete rendition {rendition_id}", e)

    # Alias Operations

    async def get_by_alias(self, alias: str) -> Optional[Media]:
        """Retrieve media by alias (case-insensitive)."""
        try:
            query = (
                select(MediaModel)
                .options(selectinload(MediaModel.renditions))
                .join(MediaAliasModel)
                .where(func.lower(MediaAliasModel.alias) == alias.lower())
            )
            result = await self._session.execute(query)
            media_model = result.scalar_one_or_none()
            
            if not media_model:
                return None
                
            return self._map_media_to_entity(media_model)
            
        except SQLAlchemyError as e:
            raise RepositoryError(f"Failed to get media by alias {alias}", e)

    async def upsert_alias(self, alias: str, media_sha256: str) -> None:
        """Create or update an alias for a media file."""
        try:
            # Check if media exists
            media_exists = await self.exists_by_sha256(media_sha256)
            if not media_exists:
                raise MediaNotFoundError(f"Media not found: {media_sha256}")
            
            # Use ON CONFLICT DO UPDATE for PostgreSQL
            query = text("""
                INSERT INTO media_aliases (alias, media_sha256) 
                VALUES (:alias, :media_sha256)
                ON CONFLICT (LOWER(alias)) 
                DO UPDATE SET media_sha256 = EXCLUDED.media_sha256
            """)
            
            await self._session.execute(
                query, 
                {"alias": alias, "media_sha256": media_sha256}
            )
            
        except SQLAlchemyError as e:
            raise RepositoryError(f"Failed to upsert alias {alias}", e)

    async def delete_alias(self, alias: str) -> bool:
        """Delete an alias."""
        try:
            result = await self._session.execute(
                delete(MediaAliasModel).where(
                    func.lower(MediaAliasModel.alias) == alias.lower()
                )
            )
            return result.rowcount > 0
            
        except SQLAlchemyError as e:
            raise RepositoryError(f"Failed to delete alias {alias}", e)

    async def get_aliases_for_media(self, media_sha256: str) -> List[str]:
        """Get all aliases for a media file."""
        try:
            query = select(MediaAliasModel.alias).where(
                MediaAliasModel.media_sha256 == media_sha256
            )
            result = await self._session.execute(query)
            aliases = result.scalars().all()
            return list(aliases)
            
        except SQLAlchemyError as e:
            raise RepositoryError(f"Failed to get aliases for {media_sha256}", e)

    async def alias_exists(self, alias: str) -> bool:
        """Check if an alias exists (case-insensitive)."""
        try:
            query = select(func.count(MediaAliasModel.alias)).where(
                func.lower(MediaAliasModel.alias) == alias.lower()
            )
            result = await self._session.execute(query)
            count = result.scalar()
            return count > 0
            
        except SQLAlchemyError as e:
            raise RepositoryError(f"Failed to check alias existence {alias}", e)

    # Query Operations

    async def get_media_by_owner(
        self, 
        owner_id: UUID,
        limit: Optional[int] = None,
        offset: int = 0
    ) -> List[Media]:
        """Get media files owned by a specific user."""
        try:
            query = (
                select(MediaModel)
                .options(selectinload(MediaModel.renditions))
                .where(MediaModel.owner_id == owner_id)
                .order_by(desc(MediaModel.created_at))
                .offset(offset)
            )
            
            if limit:
                query = query.limit(limit)
                
            result = await self._session.execute(query)
            media_models = result.scalars().all()
            
            return [self._map_media_to_entity(m) for m in media_models]
            
        except SQLAlchemyError as e:
            raise RepositoryError(f"Failed to get media by owner {owner_id}", e)

    async def get_media_by_visibility(
        self, 
        visibility: Visibility,
        limit: Optional[int] = None,
        offset: int = 0
    ) -> List[Media]:
        """Get media files by visibility level."""
        try:
            query = (
                select(MediaModel)
                .options(selectinload(MediaModel.renditions))
                .where(MediaModel.visibility == visibility.value)
                .order_by(desc(MediaModel.created_at))
                .offset(offset)
            )
            
            if limit:
                query = query.limit(limit)
                
            result = await self._session.execute(query)
            media_models = result.scalars().all()
            
            return [self._map_media_to_entity(m) for m in media_models]
            
        except SQLAlchemyError as e:
            raise RepositoryError(f"Failed to get media by visibility {visibility}", e)

    async def get_media_by_mime_type(
        self, 
        mime_type: str,
        limit: Optional[int] = None,
        offset: int = 0
    ) -> List[Media]:
        """Get media files by MIME type."""
        try:
            query = (
                select(MediaModel)
                .options(selectinload(MediaModel.renditions))
                .where(MediaModel.mime == mime_type)
                .order_by(desc(MediaModel.created_at))
                .offset(offset)
            )
            
            if limit:
                query = query.limit(limit)
                
            result = await self._session.execute(query)
            media_models = result.scalars().all()
            
            return [self._map_media_to_entity(m) for m in media_models]
            
        except SQLAlchemyError as e:
            raise RepositoryError(f"Failed to get media by MIME type {mime_type}", e)

    async def search_media_by_ocr_text(
        self, 
        query: str,
        limit: int = 20,
        owner_id: Optional[UUID] = None
    ) -> List[Media]:
        """Search media by OCR text content."""
        try:
            conditions = [MediaModel.ocr_text.ilike(f"%{query}%")]
            
            if owner_id:
                conditions.append(MediaModel.owner_id == owner_id)
            
            query_stmt = (
                select(MediaModel)
                .options(selectinload(MediaModel.renditions))
                .where(and_(*conditions))
                .order_by(desc(MediaModel.created_at))
                .limit(limit)
            )
            
            result = await self._session.execute(query_stmt)
            media_models = result.scalars().all()
            
            return [self._map_media_to_entity(m) for m in media_models]
            
        except SQLAlchemyError as e:
            raise RepositoryError(f"Failed to search media by OCR text", e)

    async def get_recent_media(
        self, 
        limit: int = 50,
        since: Optional[datetime] = None,
        owner_id: Optional[UUID] = None
    ) -> List[Media]:
        """Get recent media files."""
        try:
            conditions = []
            
            if since:
                conditions.append(MediaModel.created_at >= since)
            if owner_id:
                conditions.append(MediaModel.owner_id == owner_id)
            
            query = (
                select(MediaModel)
                .options(selectinload(MediaModel.renditions))
                .where(and_(*conditions) if conditions else True)
                .order_by(desc(MediaModel.created_at))
                .limit(limit)
            )
            
            result = await self._session.execute(query)
            media_models = result.scalars().all()
            
            return [self._map_media_to_entity(m) for m in media_models]
            
        except SQLAlchemyError as e:
            raise RepositoryError(f"Failed to get recent media", e)

    async def get_media_without_renditions(
        self, 
        mime_type_prefix: str = "image/",
        limit: int = 100
    ) -> List[Media]:
        """Get media files that lack renditions."""
        try:
            # Find media with MIME type prefix that don't have renditions
            subquery = (
                select(MediaRenditionModel.media_sha256)
                .where(MediaRenditionModel.media_sha256 == MediaModel.sha256)
            )
            
            query = (
                select(MediaModel)
                .where(
                    and_(
                        MediaModel.mime.like(f"{mime_type_prefix}%"),
                        ~subquery.exists()
                    )
                )
                .order_by(desc(MediaModel.created_at))
                .limit(limit)
            )
            
            result = await self._session.execute(query)
            media_models = result.scalars().all()
            
            return [self._map_media_to_entity(m) for m in media_models]
            
        except SQLAlchemyError as e:
            raise RepositoryError(f"Failed to get media without renditions", e)

    # Statistics and Analytics

    async def get_media_stats(self) -> Dict[str, Any]:
        """Get overall media statistics."""
        try:
            # Total count and size
            total_query = select(
                func.count(MediaModel.sha256),
                func.sum(MediaModel.size_bytes)
            )
            total_result = await self._session.execute(total_query)
            total_count, total_size = total_result.first()
            
            # By MIME type
            mime_query = select(
                MediaModel.mime,
                func.count(MediaModel.sha256),
                func.sum(MediaModel.size_bytes)
            ).group_by(MediaModel.mime)
            mime_result = await self._session.execute(mime_query)
            by_mime_type = {
                mime: {"count": count, "size_bytes": size or 0}
                for mime, count, size in mime_result
            }
            
            # By visibility
            visibility_query = select(
                MediaModel.visibility,
                func.count(MediaModel.sha256)
            ).group_by(MediaModel.visibility)
            visibility_result = await self._session.execute(visibility_query)
            by_visibility = {
                visibility: count
                for visibility, count in visibility_result
            }
            
            return {
                "total_count": total_count or 0,
                "total_size_bytes": total_size or 0,
                "by_mime_type": by_mime_type,
                "by_visibility": by_visibility
            }
            
        except SQLAlchemyError as e:
            raise RepositoryError("Failed to get media stats", e)

    async def get_storage_usage_by_owner(self, owner_id: UUID) -> Dict[str, Any]:
        """Get storage usage statistics for an owner."""
        try:
            query = select(
                func.count(MediaModel.sha256),
                func.sum(MediaModel.size_bytes),
                MediaModel.mime,
                func.count(MediaModel.sha256)
            ).where(
                MediaModel.owner_id == owner_id
            ).group_by(MediaModel.mime)
            
            result = await self._session.execute(query)
            
            file_count = 0
            total_bytes = 0
            by_mime_type = {}
            
            for row in result:
                count, size, mime, _ = row
                file_count += count
                total_bytes += size or 0
                by_mime_type[mime] = {"count": count, "size_bytes": size or 0}
            
            return {
                "file_count": file_count,
                "total_bytes": total_bytes,
                "by_mime_type": by_mime_type
            }
            
        except SQLAlchemyError as e:
            raise RepositoryError(f"Failed to get storage usage for {owner_id}", e)

    async def get_duplicate_candidates(self, limit: int = 100) -> List[Dict[str, Any]]:
        """Find potential duplicate media files based on metadata."""
        try:
            # Find files with same size and MIME type (potential duplicates)
            query = select(
                MediaModel.size_bytes,
                MediaModel.mime,
                func.count(MediaModel.sha256).label('count'),
                func.array_agg(MediaModel.sha256).label('sha256_list')
            ).group_by(
                MediaModel.size_bytes, 
                MediaModel.mime
            ).having(
                func.count(MediaModel.sha256) > 1
            ).limit(limit)
            
            result = await self._session.execute(query)
            
            candidates = []
            for row in result:
                size_bytes, mime, count, sha256_list = row
                candidates.append({
                    "size_bytes": size_bytes,
                    "mime": mime,
                    "duplicate_count": count,
                    "sha256_list": sha256_list
                })
            
            return candidates
            
        except SQLAlchemyError as e:
            raise RepositoryError("Failed to get duplicate candidates", e)

    # Batch Operations

    async def bulk_create_media(self, media_list: List[Media]) -> List[Media]:
        """Create multiple media entities in a single operation."""
        try:
            media_models = [self._map_media_to_model(media) for media in media_list]
            self._session.add_all(media_models)
            await self._session.flush()
            return media_list
            
        except SQLAlchemyError as e:
            raise RepositoryError("Failed to bulk create media", e)

    async def bulk_create_renditions(
        self, 
        renditions: List[MediaRendition]
    ) -> List[MediaRendition]:
        """Create multiple renditions in a single operation."""
        try:
            rendition_models = [self._map_rendition_to_model(r) for r in renditions]
            self._session.add_all(rendition_models)
            await self._session.flush()
            return renditions
            
        except SQLAlchemyError as e:
            raise RepositoryError("Failed to bulk create renditions", e)

    async def update_media_visibility_batch(
        self, 
        sha256_list: List[str], 
        visibility: Visibility
    ) -> int:
        """Update visibility for multiple media files."""
        try:
            result = await self._session.execute(
                update(MediaModel)
                .where(MediaModel.sha256.in_(sha256_list))
                .values(visibility=visibility.value)
            )
            return result.rowcount
            
        except SQLAlchemyError as e:
            raise RepositoryError("Failed to update media visibility batch", e)

    # Advanced Queries (stub implementations for future enhancement)

    async def find_media_with_embedding(
        self, 
        limit: int = 100,
        owner_id: Optional[UUID] = None
    ) -> List[Media]:
        """Find media files that have image embeddings."""
        try:
            conditions = [MediaModel.image_embedding.isnot(None)]
            
            if owner_id:
                conditions.append(MediaModel.owner_id == owner_id)
            
            query = (
                select(MediaModel)
                .options(selectinload(MediaModel.renditions))
                .where(and_(*conditions))
                .order_by(desc(MediaModel.created_at))
                .limit(limit)
            )
            
            result = await self._session.execute(query)
            media_models = result.scalars().all()
            
            return [self._map_media_to_entity(m) for m in media_models]
            
        except SQLAlchemyError as e:
            raise RepositoryError("Failed to find media with embeddings", e)

    async def find_similar_media_by_embedding(
        self, 
        embedding: List[float],
        threshold: float = 0.8,
        limit: int = 10,
        exclude_sha256: Optional[str] = None
    ) -> List[Tuple[Media, float]]:
        """Find media files similar to the given embedding."""
        # This would require pgvector extension for efficient similarity search
        # For now, return empty list as placeholder
        return []

    async def get_media_size_distribution(self) -> Dict[str, int]:
        """Get distribution of media files by size ranges."""
        try:
            # Define size ranges in bytes
            ranges = [
                (0, 1024 * 1024),  # < 1MB
                (1024 * 1024, 10 * 1024 * 1024),  # 1MB - 10MB
                (10 * 1024 * 1024, 100 * 1024 * 1024),  # 10MB - 100MB
                (100 * 1024 * 1024, float('inf'))  # > 100MB
            ]
            
            distribution = {}
            
            for min_size, max_size in ranges:
                if max_size == float('inf'):
                    label = f"> {min_size // (1024*1024)}MB"
                    query = select(func.count(MediaModel.sha256)).where(
                        MediaModel.size_bytes >= min_size
                    )
                else:
                    label = f"{min_size // (1024*1024)}-{max_size // (1024*1024)}MB"
                    query = select(func.count(MediaModel.sha256)).where(
                        and_(
                            MediaModel.size_bytes >= min_size,
                            MediaModel.size_bytes < max_size
                        )
                    )
                
                result = await self._session.execute(query)
                count = result.scalar()
                distribution[label] = count or 0
            
            return distribution
            
        except SQLAlchemyError as e:
            raise RepositoryError("Failed to get size distribution", e)

    # Private mapping methods

    def _map_media_to_entity(self, model: MediaModel) -> Media:
        """Map database model to domain entity."""
        renditions = [
            self._map_rendition_to_entity(r) for r in model.renditions
        ] if model.renditions else []
        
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

    def _map_media_to_model(self, entity: Media) -> MediaModel:
        """Map domain entity to database model."""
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

    def _map_rendition_to_entity(self, model: MediaRenditionModel) -> MediaRendition:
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

    def _map_rendition_to_model(self, entity: MediaRendition) -> MediaRenditionModel:
        """Map rendition domain entity to database model."""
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