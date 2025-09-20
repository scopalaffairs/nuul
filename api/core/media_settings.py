"""
Production-Ready Media Storage Settings

AWS S3 focused configuration with proper environment variable handling.
"""

from typing import List, Optional
from pydantic_settings import BaseSettings, SettingsConfigDict
from pydantic import Field, field_validator
from decouple import config


class MediaStorageSettings(BaseSettings):
    """Media storage configuration for production AWS S3 deployment."""
    
    model_config = SettingsConfigDict(
        env_file=".env",
        env_prefix="",
        case_sensitive=True,
        extra="ignore"  # Ignore extra environment variables
    )
    
    # Storage Backend (S3 production, local development)
    storage_backend: str = Field(
        default="s3",
        description="Storage backend: 's3' or 'local'"
    )
    
    # AWS S3 Configuration
    s3_access_key: str = Field(
        description="AWS Access Key ID"
    )
    s3_secret_key: str = Field(
        description="AWS Secret Access Key"
    )
    s3_bucket: str = Field(
        default="akb-media-prod",
        description="S3 bucket name"
    )
    s3_region: str = Field(
        default="eu-central-1", 
        description="AWS region"
    )
    s3_endpoint_url: Optional[str] = Field(
        default=None,
        description="S3 endpoint URL (empty for AWS, set for MinIO/R2)"
    )
    
    # CDN Configuration (optional CloudFront)
    cdn_base_url: Optional[str] = Field(
        default=None,
        description="CDN base URL for public media (e.g., CloudFront)"
    )
    
    # File Upload Limits
    max_upload_mb: int = Field(
        default=200,
        description="Maximum upload size in MB"
    )
    allowed_mimes: str = Field(
        default="image/jpeg,image/png,image/webp,video/mp4,video/webm,video/quicktime,audio/mpeg,audio/wav,audio/flac,application/pdf",
        description="Comma-separated allowed MIME types"
    )
    
    # Security and Access
    presign_ttl_s: int = Field(
        default=900,
        description="Presigned URL TTL in seconds"
    )
    default_owner_id: str = Field(
        default="00000000-0000-0000-0000-000000000001",
        description="Default owner UUID for uploads"
    )
    strip_exif: bool = Field(
        default=True,
        description="Strip GPS EXIF data from images"
    )
    
    # Local Storage (development only)
    local_storage_path: str = Field(
        default="/tmp/media_storage",
        description="Local storage path for development"
    )
    
    # Security Settings
    virus_scanning_enabled: bool = Field(
        default=False,
        description="Enable virus scanning for uploaded files"
    )
    
    # Image Processing Settings
    image_quality: int = Field(
        default=85,
        description="Image quality for JPEG compression (1-100)"
    )
    
    @field_validator('storage_backend')
    @classmethod
    def validate_storage_backend(cls, v):
        """Validate storage backend choice."""
        if v not in ['s3', 'local']:
            raise ValueError("STORAGE_BACKEND must be 's3' or 'local'")
        return v
    
    @field_validator('max_upload_mb')
    @classmethod
    def validate_max_upload_mb(cls, v):
        """Validate maximum upload size."""
        if v <= 0 or v > 1000:
            raise ValueError("MAX_UPLOAD_MB must be between 1 and 1000")
        return v
    
    @field_validator('presign_ttl_s')
    @classmethod
    def validate_presign_ttl(cls, v):
        """Validate presigned URL TTL."""
        if v < 60 or v > 86400:  # 1 minute to 24 hours
            raise ValueError("PRESIGN_TTL_S must be between 60 and 86400 seconds")
        return v
    
    @field_validator('s3_access_key', 's3_secret_key')
    @classmethod
    def validate_aws_credentials(cls, v, info):
        """Validate AWS credentials are provided."""
        if not v or not v.strip():
            raise ValueError(f"{info.field_name.upper()} is required for S3 storage")
        return v.strip()
    
    @property
    def allowed_mimes_list(self) -> List[str]:
        """Get allowed MIME types as list."""
        return [mime.strip() for mime in self.allowed_mimes.split(',')]
    
    @property
    def max_upload_bytes(self) -> int:
        """Get maximum upload size in bytes."""
        return self.max_upload_mb * 1024 * 1024
    
    def get_s3_config(self) -> dict:
        """Get S3 configuration for boto3."""
        config = {
            'aws_access_key_id': self.s3_access_key,
            'aws_secret_access_key': self.s3_secret_key,
            'region_name': self.s3_region,
        }
        
        # Add endpoint URL if specified (for MinIO, R2, etc.)
        if self.s3_endpoint_url:
            config['endpoint_url'] = self.s3_endpoint_url
        
        return config
    
    def get_content_addressed_key(self, sha256: str, kind: str = "original") -> str:
        """
        Generate content-addressed storage key.
        
        Format:
        - original/{sha[:2]}/{sha}
        - renditions/{kind}/{sha[:2]}/{sha}
        """
        prefix = sha256[:2]
        
        if kind == "original":
            return f"original/{prefix}/{sha256}"
        else:
            return f"renditions/{kind}/{prefix}/{sha256}"
    
    def is_public_visibility(self, visibility: str) -> bool:
        """Check if visibility allows CDN caching."""
        return visibility == "public" and self.cdn_base_url is not None


# Global settings instance
_media_settings: Optional[MediaStorageSettings] = None


def get_media_settings() -> MediaStorageSettings:
    """Get or create global media settings instance."""
    global _media_settings
    if _media_settings is None:
        _media_settings = MediaStorageSettings()
    return _media_settings


def configure_media_settings(**overrides) -> None:
    """Configure media settings with overrides (useful for testing)."""
    global _media_settings
    _media_settings = MediaStorageSettings(**overrides)


# Development settings override
class DevelopmentMediaSettings(MediaStorageSettings):
    """Development-specific media settings."""
    
    storage_backend: str = "local"
    max_upload_mb: int = 50  # Smaller limit for dev
    strip_exif: bool = False  # Keep EXIF for testing
    local_storage_path: str = "/tmp/agentic_media_dev"
    virus_scanning_enabled: bool = False  # Disable virus scanning in dev
    
    # Override required S3 fields to be optional in development
    s3_access_key: str = Field(
        default="dev-placeholder",
        description="AWS Access Key ID (not required in development)"
    )
    s3_secret_key: str = Field(
        default="dev-placeholder", 
        description="AWS Secret Access Key (not required in development)"
    )


# Test settings override  
class TestMediaSettings(MediaStorageSettings):
    """Test-specific media settings."""
    
    storage_backend: str = "local"
    max_upload_mb: int = 10  # Small limit for tests
    presign_ttl_s: int = 300  # Shorter TTL for tests
    local_storage_path: str = "/tmp/agentic_media_test"
    strip_exif: bool = False  # Keep EXIF for test validation
    virus_scanning_enabled: bool = False  # Disable virus scanning in tests
    
    # Override required S3 fields to be optional in testing
    s3_access_key: str = Field(
        default="test-placeholder",
        description="AWS Access Key ID (not required in testing)"
    )
    s3_secret_key: str = Field(
        default="test-placeholder",
        description="AWS Secret Access Key (not required in testing)" 
    )


def get_environment_media_settings() -> MediaStorageSettings:
    """Get media settings based on environment."""
    import os
    env = config('ENVIRONMENT', default='development').lower()
    
    if env == 'test':
        return TestMediaSettings()
    elif env == 'development':
        return DevelopmentMediaSettings()
    else:
        # Production - create settings with environment variables
        return MediaStorageSettings(
            storage_backend=os.getenv('STORAGE_BACKEND', 's3'),
            s3_access_key=os.getenv('S3_ACCESS_KEY'),
            s3_secret_key=os.getenv('S3_SECRET_KEY'),
            s3_bucket=os.getenv('S3_BUCKET', 'akb-media-prod'),
            s3_region=os.getenv('S3_REGION', 'eu-central-1'),
            s3_endpoint_url=os.getenv('S3_ENDPOINT_URL'),
            cdn_base_url=os.getenv('CDN_BASE_URL'),
            max_upload_mb=int(os.getenv('MAX_UPLOAD_MB', '200')),
            presign_ttl_s=int(os.getenv('PRESIGN_TTL_S', '900')),
            default_owner_id=os.getenv('DEFAULT_OWNER_ID', '00000000-0000-0000-0000-000000000001'),
            local_storage_path=os.getenv('LOCAL_STORAGE_PATH', '/tmp/media_storage'),
            strip_exif=os.getenv('STRIP_EXIF', 'true').lower() == 'true',
            virus_scanning_enabled=os.getenv('VIRUS_SCANNING_ENABLED', 'false').lower() == 'true'
        )


# Factory functions for storage components

def create_s3_client():
    """Create configured S3 client."""
    import boto3
    from botocore.config import Config
    
    settings = get_media_settings()
    
    # Configure boto3 with retry and timeout settings
    config = Config(
        region_name=settings.s3_region,
        retries={
            'max_attempts': 3,
            'mode': 'adaptive'
        },
        max_pool_connections=50,
        read_timeout=60,
        connect_timeout=10
    )
    
    s3_config = settings.get_s3_config()
    s3_config['config'] = config
    
    return boto3.client('s3', **s3_config)


def create_storage_adapter():
    """Create appropriate storage adapter based on settings."""
    from infrastructure.services.storage_adapters import S3StorageAdapter, LocalStorageAdapter
    
    settings = get_media_settings()
    
    if settings.storage_backend == 's3':
        return S3StorageAdapter(
            s3_client=create_s3_client(),
            bucket=settings.s3_bucket,
            cdn_base_url=settings.cdn_base_url
        )
    else:
        return LocalStorageAdapter(
            base_path=settings.local_storage_path
        )


def create_media_service():
    """Create configured media service."""
    from infrastructure.services.media_service import MediaService
    
    settings = get_media_settings()
    storage_adapter = create_storage_adapter()
    
    return MediaService(
        storage_adapter=storage_adapter,
        default_bucket=settings.s3_bucket,
        max_file_size_mb=settings.max_upload_mb,
        allowed_mimes=settings.allowed_mimes_list,
        strip_exif=settings.strip_exif,
        enable_virus_scan=True  # Enable in production
    )