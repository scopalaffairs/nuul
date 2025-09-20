"""
Pytest Configuration

Shared fixtures and configuration for media integration tests.
"""

import pytest
import asyncio
import tempfile
import shutil
from pathlib import Path
from unittest.mock import AsyncMock, Mock
from uuid import uuid4

import boto3
from moto import mock_s3
from PIL import Image
import io

from ..core.media_settings import MediaStorageSettings
from ..infrastructure.database.session import DatabaseSessionManager
from ..infrastructure.services.production_storage_adapters import S3StorageAdapter, LocalStorageAdapter
from ..infrastructure.services.production_media_service import ProductionMediaService
from ..infrastructure.database.production_media_repository import ProductionMediaRepository
from ..domain.entities.media import Media
from ..domain.value_objects.visibility import Visibility


@pytest.fixture(scope="session")
def event_loop():
    """Create an instance of the default event loop for the test session."""
    loop = asyncio.get_event_loop_policy().new_event_loop()
    yield loop
    loop.close()


@pytest.fixture
def temp_directory():
    """Create temporary directory for testing."""
    temp_dir = tempfile.mkdtemp()
    yield Path(temp_dir)
    shutil.rmtree(temp_dir)


@pytest.fixture
def test_media_settings():
    """Create test media settings."""
    return MediaStorageSettings(
        storage_backend="local",
        local_storage_path="/tmp/test_media",
        s3_bucket="test-bucket",
        s3_region="us-east-1",
        max_file_size_mb=50,
        allowed_mime_types=[
            "image/jpeg", "image/png", "image/gif", "image/webp",
            "application/pdf", "text/plain"
        ],
        virus_scanning_enabled=False,
        enable_image_renditions=True,
        image_quality=85
    )


@pytest.fixture
def sample_images():
    """Create sample images for testing."""
    images = {}
    
    # JPEG image
    jpeg_img = Image.new('RGB', (800, 600), color='red')
    jpeg_buffer = io.BytesIO()
    jpeg_img.save(jpeg_buffer, format='JPEG', quality=90)
    images['jpeg'] = {
        'data': jpeg_buffer.getvalue(),
        'filename': 'test.jpg',
        'mime_type': 'image/jpeg',
        'width': 800,
        'height': 600
    }
    
    # PNG image
    png_img = Image.new('RGBA', (400, 300), color='blue')
    png_buffer = io.BytesIO()
    png_img.save(png_buffer, format='PNG')
    images['png'] = {
        'data': png_buffer.getvalue(),
        'filename': 'test.png',
        'mime_type': 'image/png',
        'width': 400,
        'height': 300
    }
    
    # Small thumbnail
    thumb_img = Image.new('RGB', (100, 100), color='green')
    thumb_buffer = io.BytesIO()
    thumb_img.save(thumb_buffer, format='JPEG')
    images['thumbnail'] = {
        'data': thumb_buffer.getvalue(),
        'filename': 'thumb.jpg',
        'mime_type': 'image/jpeg',
        'width': 100,
        'height': 100
    }
    
    return images


@pytest.fixture
def mock_session_manager():
    """Create mock database session manager."""
    manager = Mock(spec=DatabaseSessionManager)
    
    # Mock session context manager
    mock_session = AsyncMock()
    mock_session.__aenter__ = AsyncMock(return_value=mock_session)
    mock_session.__aexit__ = AsyncMock(return_value=None)
    
    manager.session_scope.return_value = mock_session
    
    return manager


@pytest.fixture
def mock_media_repository(mock_session_manager):
    """Create mock media repository."""
    repo = Mock(spec=ProductionMediaRepository)
    repo.session_manager = mock_session_manager
    
    # Mock repository methods
    repo.get_by_sha256 = AsyncMock(return_value=None)
    repo.get_by_alias = AsyncMock(return_value=None)
    repo.save_media = AsyncMock()
    repo.save_rendition = AsyncMock()
    repo.upsert_alias = AsyncMock()
    repo.delete_alias = AsyncMock(return_value=True)
    repo.update_media = AsyncMock()
    
    return repo


@pytest.fixture
def local_storage_adapter(temp_directory):
    """Create local storage adapter with temp directory."""
    return LocalStorageAdapter(str(temp_directory))


@pytest.fixture
def mock_s3_storage_adapter():
    """Create mock S3 storage adapter."""
    adapter = AsyncMock(spec=S3StorageAdapter)
    
    # Mock successful responses
    adapter.put_bytes.return_value = Mock(
        bucket='test-bucket',
        key='test-key',
        size_bytes=1024,
        last_modified=Mock(),
        etag='test-etag',
        content_type='image/jpeg'
    )
    
    adapter.get_bytes.return_value = b"fake image data"
    adapter.exists.return_value = True
    adapter.delete.return_value = True
    adapter.presign_get_url.return_value = "https://example.com/presigned-url"
    adapter.get_object_info.return_value = Mock(
        bucket='test-bucket',
        key='test-key',
        size_bytes=1024,
        last_modified=Mock(),
        etag='test-etag',
        content_type='image/jpeg'
    )
    
    return adapter


@pytest.fixture
def production_media_service(mock_s3_storage_adapter, test_media_settings):
    """Create production media service with mocked storage."""
    return ProductionMediaService(
        storage_adapter=mock_s3_storage_adapter,
        settings=test_media_settings
    )


@pytest.fixture
def sample_media_entity():
    """Create sample media entity for testing."""
    return Media(
        sha256="abcdef1234567890abcdef1234567890abcdef1234567890abcdef1234567890",
        filename="test_image.jpg",
        mime="image/jpeg",
        size_bytes=102400,
        width=800,
        height=600,
        owner_id=uuid4(),
        visibility=Visibility.PRIVATE
    )


@pytest.fixture
def sample_media_tokens():
    """Sample media tokens for testing token renderer."""
    return {
        'simple': '[img[test-hash]]',
        'with_rendition': '[img[test-hash|thumb_256]]',
        'with_alt': '[img[test-hash|fit_1024|Beautiful image]]',
        'complex': '[img[test-alias|original|Alt text|class=custom-img|title=Test]]',
        'invalid_empty': '[img[]]',
        'invalid_format': '[invalid[test]]',
        'multiple': '''
            First: [img[image1]]
            Second: [img[image2|thumb_256]]
            Third: [img[image3|original|Description]]
        '''
    }


# AWS/S3 mocking fixtures

@pytest.fixture
def aws_credentials():
    """Mock AWS credentials for moto."""
    import os
    os.environ['AWS_ACCESS_KEY_ID'] = 'testing'
    os.environ['AWS_SECRET_ACCESS_KEY'] = 'testing'
    os.environ['AWS_SECURITY_TOKEN'] = 'testing'
    os.environ['AWS_SESSION_TOKEN'] = 'testing'
    os.environ['AWS_DEFAULT_REGION'] = 'us-east-1'


@pytest.fixture
def s3_client(aws_credentials):
    """Create S3 client for testing."""
    with mock_s3():
        yield boto3.client('s3', region_name='us-east-1')


@pytest.fixture
def s3_bucket(s3_client):
    """Create test S3 bucket."""
    bucket_name = 'test-media-bucket'
    s3_client.create_bucket(Bucket=bucket_name)
    yield bucket_name


@pytest.fixture
def real_s3_adapter(s3_client, s3_bucket):
    """Create real S3 adapter with mocked AWS."""
    return S3StorageAdapter(
        s3_client=s3_client,
        bucket=s3_bucket,
        cdn_base_url="https://cdn.example.com"
    )


# Database fixtures (would be used with real test database)

@pytest.fixture
def test_database_url():
    """Test database URL."""
    return "postgresql://test:test@localhost:5432/test_agentic_media"


# Performance testing utilities

@pytest.fixture
def performance_timer():
    """Simple performance timer for tests."""
    import time
    
    class Timer:
        def __init__(self):
            self.start_time = None
            self.end_time = None
        
        def start(self):
            self.start_time = time.time()
        
        def stop(self):
            self.end_time = time.time()
        
        @property
        def elapsed_ms(self):
            if self.start_time and self.end_time:
                return (self.end_time - self.start_time) * 1000
            return None
    
    return Timer()


# Test data factories

@pytest.fixture
def create_test_file():
    """Factory for creating test files."""
    def _create_file(file_type='image', size_kb=10):
        if file_type == 'image':
            img = Image.new('RGB', (100, 100), color='red')
            buffer = io.BytesIO()
            img.save(buffer, format='JPEG')
            return buffer.getvalue()
        elif file_type == 'text':
            return b"Test file content" * (size_kb * 64)  # Approximate KB
        elif file_type == 'binary':
            return b'\x00\x01\x02\x03' * (size_kb * 256)  # Approximate KB
        else:
            raise ValueError(f"Unknown file type: {file_type}")
    
    return _create_file


# Cleanup utilities

@pytest.fixture(autouse=True)
def cleanup_test_files(temp_directory):
    """Automatically cleanup test files after each test."""
    yield
    # Cleanup is handled by temp_directory fixture


# Error injection for testing

@pytest.fixture
def inject_errors():
    """Utility for injecting errors in tests."""
    class ErrorInjector:
        def __init__(self):
            self.should_fail = False
            self.error_type = Exception
            self.error_message = "Injected test error"
        
        def set_error(self, error_type=Exception, message="Test error"):
            self.should_fail = True
            self.error_type = error_type
            self.error_message = message
        
        def clear_error(self):
            self.should_fail = False
        
        def maybe_raise(self):
            if self.should_fail:
                raise self.error_type(self.error_message)
    
    return ErrorInjector()