"""
Media Dependencies

Temporary dependency injection functions for media functionality
until full container integration is complete.
"""

from typing import Optional
from functools import lru_cache

from ..application.use_cases.media_upload_usecase import MediaUploadUseCase
from ..infrastructure.services.media_service import MediaService
from ..infrastructure.database.repositories.media_repository import SQLMediaRepository
from .settings import storage_adapter_factory, media_service_factory, get_media_settings


# Global instances (temporary until container integration)
_media_service: Optional[MediaService] = None
_media_repository: Optional[SQLMediaRepository] = None
_media_upload_use_case: Optional[MediaUploadUseCase] = None


@lru_cache(maxsize=1)
def get_media_service() -> MediaService:
    """
    Get or create media service instance.
    
    Returns:
        MediaService instance
    """
    global _media_service
    if _media_service is None:
        _media_service = media_service_factory()
    return _media_service


def get_media_repository() -> SQLMediaRepository:
    """
    Get or create media repository instance.
    
    Note: This is a temporary implementation.
    In production, this should use proper session management.
    
    Returns:
        SQLMediaRepository instance
    """
    global _media_repository
    if _media_repository is None:
        # For now, create a mock session
        # This needs to be integrated with the existing session management
        from sqlalchemy.ext.asyncio import AsyncSession
        from sqlalchemy import create_engine
        from sqlalchemy.ext.asyncio import async_sessionmaker
        
        # Temporary mock - in production this should use the container
        class MockSession:
            """Mock session for development."""
            async def execute(self, query):
                pass
            async def flush(self):
                pass
            def add(self, obj):
                pass
            def add_all(self, objs):
                pass
        
        mock_session = MockSession()
        _media_repository = SQLMediaRepository(mock_session)
    
    return _media_repository


@lru_cache(maxsize=1)
def get_media_upload_use_case() -> MediaUploadUseCase:
    """
    Get or create media upload use case instance.
    
    Returns:
        MediaUploadUseCase instance
    """
    global _media_upload_use_case
    if _media_upload_use_case is None:
        media_service = get_media_service()
        media_repository = get_media_repository()
        _media_upload_use_case = MediaUploadUseCase(
            media_repository=media_repository,
            media_service=media_service
        )
    return _media_upload_use_case


def configure_media_dependencies():
    """
    Configure media dependencies.
    
    This should be called during application startup.
    """
    # Initialize services to ensure they're configured properly
    _ = get_media_service()
    _ = get_media_repository()
    _ = get_media_upload_use_case()


def reset_media_dependencies():
    """
    Reset media dependencies (useful for testing).
    """
    global _media_service, _media_repository, _media_upload_use_case
    _media_service = None
    _media_repository = None
    _media_upload_use_case = None
    
    # Clear LRU caches
    get_media_service.cache_clear()
    get_media_upload_use_case.cache_clear()