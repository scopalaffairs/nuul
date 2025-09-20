"""
Basic Tests for Media Functionality

Tests for media storage, upload, and processing features.
"""

import pytest
import asyncio
from unittest.mock import Mock, AsyncMock, patch
from uuid import uuid4
from io import BytesIO

# Domain layer tests
from api.domain.entities.media import Media, MediaRendition
from api.domain.value_objects.visibility import Visibility
from api.infrastructure.services.media_service import MediaService, guess_mime_type
from api.infrastructure.services.storage_adapters import LocalStorageAdapter
from api.application.use_cases.media_upload_usecase import MediaUploadUseCase, MediaUploadRequest


class TestVisibilityValueObject:
    """Test visibility value object."""
    
    def test_visibility_creation(self):
        """Test creating visibility values."""
        private = Visibility.PRIVATE
        org = Visibility.ORG
        public = Visibility.PUBLIC
        
        assert private.value == "private"
        assert org.value == "org"
        assert public.value == "public"
    
    def test_visibility_from_string(self):
        """Test creating visibility from string."""
        private = Visibility.from_string("private")
        org = Visibility.from_string("org")
        public = Visibility.from_string("public")
        
        assert private == Visibility.PRIVATE
        assert org == Visibility.ORG
        assert public == Visibility.PUBLIC
    
    def test_visibility_invalid_string(self):
        """Test invalid visibility string raises error."""
        with pytest.raises(ValueError):
            Visibility.from_string("invalid")
    
    def test_visibility_methods(self):
        """Test visibility helper methods."""
        private = Visibility.PRIVATE
        org = Visibility.ORG
        public = Visibility.PUBLIC
        
        assert private.is_private()
        assert not private.is_public()
        assert not private.is_org_visible()
        
        assert org.is_org_visible()
        assert not org.is_private()
        assert not org.is_public()
        
        assert public.is_public()
        assert not public.is_private()
        assert not public.is_org_visible()


class TestMediaEntity:
    """Test media domain entity."""
    
    def test_media_creation_valid(self):
        """Test creating valid media entity."""
        media = Media(
            sha256="a" * 64,
            mime="image/jpeg",
            size_bytes=1024,
            width=800,
            height=600,
            storage_bucket="test-bucket",
            storage_key_original="original/aa/aaaa...",
            created_at=None,  # Will be set by __post_init__
            owner_id=uuid4(),
            visibility=Visibility.PRIVATE
        )
        
        assert media.sha256 == "a" * 64
        assert media.mime == "image/jpeg"
        assert media.is_image()
        assert not media.is_video()
        assert not media.is_audio()
        assert media.aspect_ratio == 800 / 600
    
    def test_media_invalid_sha256(self):
        """Test invalid SHA256 raises error."""
        with pytest.raises(ValueError, match="SHA256 must be exactly 64 characters"):
            Media(
                sha256="invalid",  # Too short
                mime="image/jpeg",
                size_bytes=1024,
                width=None,
                height=None,
                storage_bucket="test-bucket",
                storage_key_original="original/test",
                created_at=None,
                owner_id=uuid4(),
                visibility=Visibility.PRIVATE
            )
    
    def test_media_invalid_mime(self):
        """Test invalid MIME type raises error."""
        with pytest.raises(ValueError, match="Invalid MIME type format"):
            Media(
                sha256="a" * 64,
                mime="invalid-mime",  # Invalid format
                size_bytes=1024,
                width=None,
                height=None,
                storage_bucket="test-bucket", 
                storage_key_original="original/test",
                created_at=None,
                owner_id=uuid4(),
                visibility=Visibility.PRIVATE
            )
    
    def test_media_negative_size(self):
        """Test negative file size raises error."""
        with pytest.raises(ValueError, match="File size cannot be negative"):
            Media(
                sha256="a" * 64,
                mime="image/jpeg",
                size_bytes=-1,  # Negative size
                width=None,
                height=None,
                storage_bucket="test-bucket",
                storage_key_original="original/test",
                created_at=None,
                owner_id=uuid4(),
                visibility=Visibility.PRIVATE
            )
    
    def test_media_rendition_management(self):
        """Test adding and retrieving renditions."""
        media = Media(
            sha256="a" * 64,
            mime="image/jpeg",
            size_bytes=1024,
            width=800,
            height=600,
            storage_bucket="test-bucket",
            storage_key_original="original/test",
            created_at=None,
            owner_id=uuid4(),
            visibility=Visibility.PRIVATE
        )
        
        # Add a rendition
        rendition = MediaRendition(
            id=uuid4(),
            media_sha256="a" * 64,
            kind="thumb_256",
            storage_bucket="test-bucket",
            storage_key="renditions/thumb_256/aa/aaaa...",
            width=256,
            height=192,
            size_bytes=64
        )
        
        media.add_rendition(rendition)
        
        assert media.has_rendition("thumb_256")
        assert not media.has_rendition("fit_1024")
        
        retrieved = media.get_rendition("thumb_256")
        assert retrieved is not None
        assert retrieved.kind == "thumb_256"
        assert retrieved.width == 256


class TestMediaRendition:
    """Test media rendition entity."""
    
    def test_rendition_creation_valid(self):
        """Test creating valid rendition."""
        rendition = MediaRendition(
            id=uuid4(),
            media_sha256="a" * 64,
            kind="thumb_256",
            storage_bucket="test-bucket",
            storage_key="renditions/thumb_256/test",
            width=256,
            height=256,
            size_bytes=32768
        )
        
        assert rendition.kind == "thumb_256"
        assert rendition.is_thumbnail()
        assert not rendition.is_web_optimized()
        assert not rendition.is_original()
        assert rendition.aspect_ratio == 1.0
    
    def test_rendition_invalid_kind(self):
        """Test invalid rendition kind raises error."""
        with pytest.raises(ValueError, match="Invalid rendition kind"):
            MediaRendition(
                id=uuid4(),
                media_sha256="a" * 64,
                kind="invalid_kind",  # Invalid kind
                storage_bucket="test-bucket",
                storage_key="renditions/test",
                width=256,
                height=256
            )
    
    def test_rendition_negative_dimensions(self):
        """Test negative dimensions raise error."""
        with pytest.raises(ValueError, match="Width must be positive"):
            MediaRendition(
                id=uuid4(),
                media_sha256="a" * 64,
                kind="thumb_256",
                storage_bucket="test-bucket",
                storage_key="renditions/test",
                width=-1,  # Negative width
                height=256
            )


class TestStorageAdapters:
    """Test storage adapter functionality."""
    
    @pytest.mark.asyncio
    async def test_local_storage_adapter(self):
        """Test local storage adapter basic operations."""
        adapter = LocalStorageAdapter("/tmp/test_media")
        
        # Test data
        test_data = b"Hello, world!"
        bucket = "test-bucket"
        key = "test/file.txt"
        
        # Test put_bytes
        stored_obj = await adapter.put_bytes(bucket, key, test_data, content_type="text/plain")
        assert stored_obj.bucket == bucket
        assert stored_obj.key == key
        assert stored_obj.size_bytes == len(test_data)
        
        # Test exists
        exists = await adapter.exists(bucket, key)
        assert exists
        
        # Test get_bytes
        retrieved_data = await adapter.get_bytes(bucket, key)
        assert retrieved_data == test_data
        
        # Test get_object_info
        info = await adapter.get_object_info(bucket, key)
        assert info is not None
        assert info.size_bytes == len(test_data)
        
        # Test delete
        deleted = await adapter.delete(bucket, key)
        assert deleted
        
        # Verify deleted
        exists_after_delete = await adapter.exists(bucket, key)
        assert not exists_after_delete


class TestMimeTypeGuessing:
    """Test MIME type detection."""
    
    def test_guess_mime_from_filename(self):
        """Test MIME type guessing from filename."""
        assert guess_mime_type("image.jpg") == "image/jpeg"
        assert guess_mime_type("image.png") == "image/png"
        assert guess_mime_type("document.pdf") == "application/pdf"
        assert guess_mime_type("video.mp4") == "video/mp4"
    
    def test_guess_mime_with_magic_numbers(self):
        """Test MIME type guessing with file content."""
        # JPEG magic number
        jpeg_data = b'\xff\xd8\xff\xe0'
        assert guess_mime_type("unknown", jpeg_data) == "image/jpeg"
        
        # PNG magic number
        png_data = b'\x89PNG\r\n\x1a\n'
        assert guess_mime_type("unknown", png_data) == "image/png"
        
        # PDF magic number
        pdf_data = b'%PDF-1.4'
        assert guess_mime_type("unknown", pdf_data) == "application/pdf"
    
    def test_guess_mime_fallback(self):
        """Test MIME type fallback for unknown files."""
        unknown_data = b'unknown content'
        assert guess_mime_type("unknown", unknown_data) == "application/octet-stream"


class TestMediaService:
    """Test media service functionality."""
    
    @pytest.mark.asyncio
    async def test_media_service_initialization(self):
        """Test media service initializes correctly."""
        mock_adapter = Mock()
        
        service = MediaService(
            storage_adapter=mock_adapter,
            default_bucket="test-bucket",
            max_file_size_mb=10,
            allowed_mimes=["image/jpeg", "image/png"],
            strip_exif=True,
            enable_virus_scan=False
        )
        
        assert service.default_bucket == "test-bucket"
        assert service.max_file_size_bytes == 10 * 1024 * 1024
        assert "image/jpeg" in service.allowed_mimes
        assert service.strip_exif is True
    
    def test_media_service_validation(self):
        """Test media service file validation."""
        mock_adapter = Mock()
        service = MediaService(
            storage_adapter=mock_adapter,
            max_file_size_mb=1,  # 1MB limit
            allowed_mimes=["image/jpeg"]
        )
        
        # Test oversized file
        large_data = b"x" * (2 * 1024 * 1024)  # 2MB
        with pytest.raises(ValueError, match="File size exceeds maximum"):
            service._validate_file(large_data, "image/jpeg")
        
        # Test disallowed MIME type
        valid_data = b"small data"
        with pytest.raises(ValueError, match="MIME type .* not allowed"):
            service._validate_file(valid_data, "application/exe")


class TestMediaUploadUseCase:
    """Test media upload use case."""
    
    @pytest.mark.asyncio
    async def test_upload_use_case_validation(self):
        """Test upload use case request validation."""
        # Mock dependencies
        mock_repo = AsyncMock()
        mock_service = AsyncMock()
        
        use_case = MediaUploadUseCase(
            media_repository=mock_repo,
            media_service=mock_service
        )
        
        # Test empty file data
        with pytest.raises(ValueError, match="File data cannot be empty"):
            request = MediaUploadRequest(
                file_data=b"",  # Empty data
                filename="test.jpg",
                mime_type="image/jpeg",
                owner_id=uuid4(),
                visibility="private"
            )
            use_case._validate_upload_request(request)
        
        # Test empty filename
        with pytest.raises(ValueError, match="Filename cannot be empty"):
            request = MediaUploadRequest(
                file_data=b"test data",
                filename="",  # Empty filename
                mime_type="image/jpeg",
                owner_id=uuid4(),
                visibility="private"
            )
            use_case._validate_upload_request(request)
        
        # Test invalid visibility
        with pytest.raises(ValueError, match="Invalid visibility level"):
            request = MediaUploadRequest(
                file_data=b"test data",
                filename="test.jpg",
                mime_type="image/jpeg",
                owner_id=uuid4(),
                visibility="invalid"  # Invalid visibility
            )
            use_case._validate_upload_request(request)
    
    @pytest.mark.asyncio
    async def test_url_resolution_validation(self):
        """Test URL resolution parameter validation."""
        mock_repo = AsyncMock()
        mock_service = AsyncMock()
        
        use_case = MediaUploadUseCase(
            media_repository=mock_repo,
            media_service=mock_service
        )
        
        # Test empty ID
        with pytest.raises(ValueError, match="ID or alias is required"):
            use_case._validate_url_request("", "fit_1024", 900)
        
        # Test invalid kind
        with pytest.raises(ValueError, match="Invalid rendition kind"):
            use_case._validate_url_request("test_id", "invalid_kind", 900)
        
        # Test invalid TTL
        with pytest.raises(ValueError, match="TTL must be between"):
            use_case._validate_url_request("test_id", "fit_1024", 30)  # Too short


# Integration test helpers

def create_test_image_data() -> bytes:
    """Create test image data for testing."""
    # Create a simple 1x1 pixel JPEG
    from PIL import Image
    
    img = Image.new('RGB', (1, 1), color='red')
    buffer = BytesIO()
    img.save(buffer, format='JPEG')
    return buffer.getvalue()


def create_test_media_entity() -> Media:
    """Create a test media entity."""
    return Media(
        sha256="a" * 64,
        mime="image/jpeg",
        size_bytes=1024,
        width=800,
        height=600,
        storage_bucket="test-bucket",
        storage_key_original="original/aa/test",
        created_at=None,
        owner_id=uuid4(),
        visibility=Visibility.PRIVATE
    )


# Pytest fixtures

@pytest.fixture
def test_media():
    """Fixture providing test media entity."""
    return create_test_media_entity()


@pytest.fixture
def test_image_data():
    """Fixture providing test image data."""
    return create_test_image_data()


@pytest.fixture
def mock_storage_adapter():
    """Fixture providing mock storage adapter."""
    adapter = AsyncMock()
    adapter.put_bytes.return_value = Mock(
        bucket="test-bucket",
        key="test-key", 
        size_bytes=1024,
        last_modified=None
    )
    return adapter


@pytest.fixture
def mock_media_repository():
    """Fixture providing mock media repository."""
    repo = AsyncMock()
    repo.get_by_sha256.return_value = None  # No existing media
    repo.save_media.return_value = create_test_media_entity()
    return repo


# Run tests
if __name__ == "__main__":
    pytest.main([__file__, "-v"])