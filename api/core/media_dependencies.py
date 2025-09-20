"""
Media Dependencies

Production dependency injection functions for media functionality
integrated with existing database infrastructure.
"""

from typing import Optional
from functools import lru_cache

from application.use_cases.media_upload_usecase import MediaUploadUseCase
from infrastructure.services.production_media_service import ProductionMediaService
from infrastructure.database.production_media_repository import ProductionMediaRepository
from infrastructure.database.session import DatabaseSessionManager
from core.media_settings import get_environment_media_settings
from core.container import get_container


# Global instances for media components
_media_service: Optional[ProductionMediaService] = None
_media_repository: Optional[ProductionMediaRepository] = None
_media_upload_use_case: Optional[MediaUploadUseCase] = None
_session_manager: Optional[DatabaseSessionManager] = None


@lru_cache(maxsize=1)
def get_media_service() -> ProductionMediaService:
    """
    Get or create production media service instance.
    
    Returns:
        ProductionMediaService instance
    """
    global _media_service
    if _media_service is None:
        from infrastructure.services.production_storage_adapters import S3StorageAdapter, LocalStorageAdapter
        import boto3
        
        # Get environment-aware media settings
        settings = get_environment_media_settings()
        
        # Create storage adapter based on backend
        if settings.storage_backend == "s3":
            s3_client = boto3.client(
                's3',
                aws_access_key_id=settings.s3_access_key,
                aws_secret_access_key=settings.s3_secret_key,
                region_name=settings.s3_region
            )
            storage_adapter = S3StorageAdapter(
                s3_client=s3_client,
                bucket=settings.s3_bucket,
                cdn_base_url=settings.cdn_base_url
            )
        else:
            # Local storage for development
            storage_adapter = LocalStorageAdapter(settings.local_storage_path)
        
        _media_service = ProductionMediaService(
            storage_adapter=storage_adapter,
            settings=settings
        )
    return _media_service


@lru_cache(maxsize=1)
def get_session_manager() -> DatabaseSessionManager:
    """
    Get or create database session manager.
    
    Returns:
        DatabaseSessionManager instance
    """
    global _session_manager
    if _session_manager is None:
        # Use existing container's session factory
        container = get_container()
        session_factory = container.database_session_factory()
        _session_manager = DatabaseSessionManager(session_factory)
    return _session_manager


@lru_cache(maxsize=1)
def get_media_repository() -> ProductionMediaRepository:
    """
    Get or create production media repository instance.
    
    Returns:
        ProductionMediaRepository instance with proper session management
    """
    global _media_repository
    if _media_repository is None:
        session_manager = get_session_manager()
        _media_repository = ProductionMediaRepository(session_manager)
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
    _ = get_session_manager()
    _ = get_media_service()
    _ = get_media_repository()
    _ = get_media_upload_use_case()
    
    # Log successful configuration
    import logging
    logger = logging.getLogger(__name__)
    logger.info("✅ Media dependencies configured successfully")


def reset_media_dependencies():
    """
    Reset media dependencies (useful for testing).
    """
    global _media_service, _media_repository, _media_upload_use_case, _session_manager
    _media_service = None
    _media_repository = None
    _media_upload_use_case = None
    _session_manager = None
    
    # Clear LRU caches
    get_session_manager.cache_clear()
    get_media_service.cache_clear()
    get_media_repository.cache_clear()
    get_media_upload_use_case.cache_clear()