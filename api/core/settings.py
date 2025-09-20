"""
Core Settings for Media Storage Integration

Pydantic v2 settings with media storage configuration and factory functions.
"""

import os
from typing import List, Optional, Union
from decouple import config

try:
    from pydantic_settings import BaseSettings
    from pydantic import Field, validator
except ImportError:
    # Fallback for older versions
    from pydantic import BaseSettings, Field, validator


class MediaSettings(BaseSettings):
    """Media storage configuration settings."""
    
    # Storage Backend Configuration
    storage_backend: str = Field(
        default=config("STORAGE_BACKEND", default="local"),
        description="Storage backend: 's3' or 'local'"
    )
    
    # S3/MinIO Configuration
    s3_endpoint_url: Optional[str] = Field(
        default=config("S3_ENDPOINT_URL", default=None),
        description="S3 endpoint URL (for MinIO, R2, etc.)"
    )
    s3_region: str = Field(
        default=config("S3_REGION", default="us-east-1"),
        description="S3 region"
    )
    s3_access_key: Optional[str] = Field(
        default=config("S3_ACCESS_KEY", default=None),
        description="S3 access key ID"
    )
    s3_secret_key: Optional[str] = Field(
        default=config("S3_SECRET_KEY", default=None),
        description="S3 secret access key"
    )
    s3_bucket: str = Field(
        default=config("S3_BUCKET", default="kb-media"),
        description="S3 bucket name"
    )
    
    # CDN Configuration
    cdn_base_url: Optional[str] = Field(
        default=config("CDN_BASE_URL", default=None),
        description="CDN base URL for public media"
    )
    
    # File Limits and Validation
    max_upload_mb: int = Field(
        default=config("MAX_UPLOAD_MB", default=200, cast=int),
        description="Maximum upload size in MB"
    )
    allowed_mimes: List[str] = Field(
        default_factory=lambda: config(
            "ALLOWED_MIMES",
            default="image/jpeg,image/png,image/webp,video/mp4,video/webm,video/quicktime,audio/mpeg,audio/wav,audio/flac,application/pdf",
            cast=lambda v: [mime.strip() for mime in v.split(",")]
        ),
        description="Allowed MIME types"
    )
    
    # URL and Security Settings
    presign_ttl_s: int = Field(
        default=config("PRESIGN_TTL_S", default=900, cast=int),
        description="Default presigned URL TTL in seconds"
    )
    default_owner_id: str = Field(
        default=config("DEFAULT_OWNER_ID", default="00000000-0000-0000-0000-000000000001"),
        description="Default owner UUID for uploads"
    )
    
    # Processing Options
    strip_exif: bool = Field(
        default=config("STRIP_EXIF", default=True, cast=bool),
        description="Strip GPS EXIF data from images"
    )
    enable_virus_scan: bool = Field(
        default=config("ENABLE_VIRUS_SCAN", default=False, cast=bool),
        description="Enable virus scanning for uploads"
    )
    
    # Local Storage Settings (for development)
    local_storage_path: str = Field(
        default=config("LOCAL_STORAGE_PATH", default="/tmp/media_storage"),
        description="Local storage directory path"
    )
    
    @validator('storage_backend')
    def validate_storage_backend(cls, v):
        """Validate storage backend choice."""
        if v not in ['s3', 'local']:
            raise ValueError("Storage backend must be 's3' or 'local'")
        return v
    
    @validator('max_upload_mb')
    def validate_max_upload_mb(cls, v):
        """Validate maximum upload size."""
        if v <= 0 or v > 1000:  # 1GB max
            raise ValueError("Max upload size must be between 1 and 1000 MB")
        return v
    
    @validator('presign_ttl_s')
    def validate_presign_ttl(cls, v):
        """Validate presigned URL TTL."""
        if v < 60 or v > 86400:  # 1 minute to 24 hours
            raise ValueError("Presign TTL must be between 60 and 86400 seconds")
        return v
    
    def is_s3_storage(self) -> bool:
        """Check if using S3 storage."""
        return self.storage_backend == "s3"
    
    def is_local_storage(self) -> bool:
        """Check if using local storage."""
        return self.storage_backend == "local"
    
    def get_s3_config(self) -> dict:
        """Get S3 configuration dictionary."""
        return {
            "endpoint_url": self.s3_endpoint_url,
            "region": self.s3_region,
            "access_key": self.s3_access_key,
            "secret_key": self.s3_secret_key,
            "use_ssl": True
        }
    
    def get_local_config(self) -> dict:
        """Get local storage configuration dictionary."""
        return {
            "base_path": self.local_storage_path
        }
    
    class Config:
        """Pydantic configuration."""
        env_file = ".env"
        env_prefix = "AGENTIC_"
        case_sensitive = False


class ApplicationSettings(BaseSettings):
    """Extended application settings including media configuration."""
    
    # Database
    database_url: str = Field(
        default=config("DATABASE_URL", default="postgresql://agent:secret@postgres:5432/agentic"),
        description="Database connection URL"
    )
    
    # API Settings
    api_title: str = "Agentic Knowledge API"
    api_version: str = "1.0.0"
    api_description: str = "API for agentic knowledge management and analytics"
    
    # CORS Settings
    cors_origins: List[str] = Field(default_factory=lambda: ["*"])
    cors_allow_credentials: bool = True
    cors_allow_methods: List[str] = Field(default_factory=lambda: ["*"])
    cors_allow_headers: List[str] = Field(default_factory=lambda: ["*"])
    
    # Analytics Settings
    clustering_temp_dir: str = "/tmp"
    max_search_results: int = 50
    default_search_limit: int = 10
    
    # Background Tasks
    enable_auto_clustering: bool = True
    classification_timeout: int = 30  # seconds
    
    # File Paths
    knowledge_report_path: str = "knowledge_analysis_report.json"
    clustering_state_path: str = "/tmp/clustering_state.json"
    cluster_result_path: str = "/tmp/last_cluster_result.json"
    auto_update_log_path: str = "/tmp/auto_update_log.json"
    
    # Environment
    environment: str = Field(
        default=config("ENVIRONMENT", default="development"),
        description="Application environment"
    )
    debug: bool = Field(
        default=config("DEBUG", default=True, cast=bool),
        description="Debug mode"
    )
    
    # Media Settings (nested)
    media: MediaSettings = Field(default_factory=MediaSettings)
    
    class Config:
        """Pydantic configuration."""
        env_file = ".env"
        env_prefix = "AGENTIC_"
        case_sensitive = False


# Global settings instances
_media_settings: Optional[MediaSettings] = None
_app_settings: Optional[ApplicationSettings] = None


def get_media_settings() -> MediaSettings:
    """
    Get global media settings instance.
    
    Returns:
        MediaSettings instance
    """
    global _media_settings
    if _media_settings is None:
        _media_settings = MediaSettings()
    return _media_settings


def get_app_settings() -> ApplicationSettings:
    """
    Get global application settings instance.
    
    Returns:
        ApplicationSettings instance
    """
    global _app_settings
    if _app_settings is None:
        _app_settings = ApplicationSettings()
    return _app_settings


def configure_media_settings(**kwargs) -> None:
    """
    Configure global media settings.
    
    Args:
        **kwargs: Settings to override
    """
    global _media_settings
    _media_settings = MediaSettings(**kwargs)


# Storage adapter factory

def storage_adapter_factory():
    """
    Factory function to create appropriate storage adapter.
    
    Returns:
        Configured storage adapter instance
    """
    from ..infrastructure.services.storage_adapters import create_storage_adapter
    
    settings = get_media_settings()
    
    if settings.is_s3_storage():
        return create_storage_adapter("s3", **settings.get_s3_config())
    else:
        return create_storage_adapter("local", **settings.get_local_config())


def media_service_factory():
    """
    Factory function to create media service.
    
    Returns:
        Configured MediaService instance
    """
    from ..infrastructure.services.media_service import MediaService
    
    settings = get_media_settings()
    storage_adapter = storage_adapter_factory()
    
    return MediaService(
        storage_adapter=storage_adapter,
        default_bucket=settings.s3_bucket,
        max_file_size_mb=settings.max_upload_mb,
        allowed_mimes=settings.allowed_mimes,
        strip_exif=settings.strip_exif,
        enable_virus_scan=settings.enable_virus_scan
    )


def media_repository_factory():
    """
    Factory function to create media repository.
    
    Returns:
        Configured MediaRepository instance
    """
    from ..infrastructure.database.repositories.media_repository import SQLMediaRepository
    from ..infrastructure.database.session import get_session
    
    # This would need to be integrated with the existing session management
    # For now, return a placeholder
    session = get_session()  # This function needs to be implemented
    return SQLMediaRepository(session)


# Environment-specific configurations

class DevelopmentSettings(ApplicationSettings):
    """Development environment settings."""
    
    debug: bool = True
    environment: str = "development"
    
    # Override media settings for development
    media: MediaSettings = Field(
        default_factory=lambda: MediaSettings(
            storage_backend="local",
            local_storage_path="/tmp/agentic_media_dev",
            max_upload_mb=50,  # Smaller limit for dev
            enable_virus_scan=False,  # Disable for dev
            strip_exif=True
        )
    )


class ProductionSettings(ApplicationSettings):
    """Production environment settings."""
    
    debug: bool = False
    environment: str = "production"
    cors_origins: List[str] = Field(
        default_factory=lambda: [
            "https://your-frontend-domain.com",
            "https://api.your-domain.com",
        ]
    )
    
    # Production media settings require S3
    media: MediaSettings = Field(
        default_factory=lambda: MediaSettings(
            storage_backend="s3",
            max_upload_mb=200,
            enable_virus_scan=True,
            strip_exif=True
        )
    )


class TestSettings(ApplicationSettings):
    """Test environment settings."""
    
    database_url: str = "postgresql://agent:secret@postgres:5432/agentic_test"
    clustering_temp_dir: str = "/tmp/test"
    environment: str = "test"
    
    # Test media settings
    media: MediaSettings = Field(
        default_factory=lambda: MediaSettings(
            storage_backend="local",
            local_storage_path="/tmp/agentic_media_test",
            max_upload_mb=10,  # Small limit for tests
            enable_virus_scan=False,
            strip_exif=False  # Keep EXIF for testing
        )
    )


def get_environment_settings() -> ApplicationSettings:
    """
    Get settings based on environment.
    
    Returns:
        Environment-specific settings instance
    """
    env = config("ENVIRONMENT", default="development").lower()
    
    if env == "production":
        return ProductionSettings()
    elif env == "test":
        return TestSettings()
    else:
        return DevelopmentSettings()


def get_settings() -> ApplicationSettings:
    """
    Get application settings (alias for get_app_settings for compatibility).
    
    Returns:
        ApplicationSettings instance
    """
    return get_app_settings()