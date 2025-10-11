"""
Media Integration Tests

Production-ready tests for media storage system using boto3 stubber
for S3 testing without requiring real AWS credentials.
"""

import pytest
import asyncio
import json
from datetime import datetime
from unittest.mock import Mock, AsyncMock, patch
from uuid import uuid4
from PIL import Image
import io

import boto3
from botocore.stub import Stubber
from moto import mock_s3

from ..infrastructure.services.production_storage_adapters import S3StorageAdapter, LocalStorageAdapter
from ..infrastructure.services.production_media_service import ProductionMediaService
from ..infrastructure.services.media_token_renderer import MediaTokenRenderer
from ..infrastructure.database.production_media_repository import ProductionMediaRepository
from ..application.use_cases.media_upload_usecase import MediaUploadUseCase, MediaUploadRequest
from ..core.media_settings import MediaStorageSettings
from ..domain.entities.media import Media
from ..domain.value_objects.visibility import Visibility


class TestMediaStorageAdapters:
    """Test storage adapters with mocked AWS services."""
    
    @pytest.fixture
    def s3_client(self):
        """Create S3 client with stubber."""
        client = boto3.client('s3', region_name='eu-central-1')
        return client
    
    @pytest.fixture
    def s3_stubber(self, s3_client):
        """Create boto3 stubber for S3 client."""
        stubber = Stubber(s3_client)
        return stubber
    
    @pytest.fixture
    def s3_adapter(self, s3_client):
        """Create S3 storage adapter with stubbed client."""
        return S3StorageAdapter(
            s3_client=s3_client,
            bucket="test-bucket",
            cdn_base_url="https://cdn.example.com"
        )
    
    @pytest.fixture
    def local_adapter(self, tmp_path):
        """Create local storage adapter with temp directory."""
        return LocalStorageAdapter(str(tmp_path))
    
    @pytest.fixture
    def sample_image_data(self):
        """Create sample image data for testing."""
        # Create a simple test image
        img = Image.new('RGB', (100, 100), color='red')
        buffer = io.BytesIO()
        img.save(buffer, format='JPEG')
        return buffer.getvalue()
    
    @pytest.mark.asyncio
    async def test_s3_put_bytes_success(self, s3_adapter, s3_stubber, sample_image_data):
        """Test successful S3 upload."""
        # Setup stub response
        expected_params = {
            'Bucket': 'test-bucket',
            'Key': 'original/ab/abcd1234...',
            'Body': sample_image_data,
            'ContentType': 'image/jpeg',
            'ACL': 'private'
        }
        
        response = {
            'ETag': '"d41d8cd98f00b204e9800998ecf8427e"'
        }
        
        s3_stubber.add_response('put_object', response)
        s3_stubber.activate()
        
        try:
            # Execute upload
            result = await s3_adapter.put_bytes(
                key='original/ab/abcd1234...',
                data=sample_image_data,
                content_type='image/jpeg',
                visibility='private'
            )
            
            # Verify result
            assert result.bucket == 'test-bucket'
            assert result.key == 'original/ab/abcd1234...'
            assert result.size_bytes == len(sample_image_data)
            assert result.content_type == 'image/jpeg'
            assert result.etag == 'd41d8cd98f00b204e9800998ecf8427e'
            
        finally:
            s3_stubber.deactivate()
    
    @pytest.mark.asyncio
    async def test_s3_put_bytes_public(self, s3_adapter, s3_stubber, sample_image_data):
        """Test S3 upload with public visibility."""
        response = {'ETag': '"test-etag"'}
        s3_stubber.add_response('put_object', response)
        s3_stubber.activate()
        
        try:
            result = await s3_adapter.put_bytes(
                key='original/xy/xyz789...',
                data=sample_image_data,
                content_type='image/jpeg',
                visibility='public'
            )
            
            assert result.bucket == 'test-bucket'
            assert result.key == 'original/xy/xyz789...'
            
        finally:
            s3_stubber.deactivate()
    
    @pytest.mark.asyncio
    async def test_s3_get_bytes_success(self, s3_adapter, s3_stubber, sample_image_data):
        """Test successful S3 download."""
        # Mock response
        response = {
            'Body': Mock()
        }
        response['Body'].read.return_value = sample_image_data
        
        s3_stubber.add_response('get_object', response, {
            'Bucket': 'test-bucket',
            'Key': 'original/ab/abcd1234...'
        })
        s3_stubber.activate()
        
        try:
            data = await s3_adapter.get_bytes('original/ab/abcd1234...')
            assert data == sample_image_data
            
        finally:
            s3_stubber.deactivate()
    
    @pytest.mark.asyncio
    async def test_s3_exists_true(self, s3_adapter, s3_stubber):
        """Test S3 object existence check - exists."""
        response = {
            'ContentLength': 1024,
            'LastModified': datetime.now()
        }
        
        s3_stubber.add_response('head_object', response, {
            'Bucket': 'test-bucket',
            'Key': 'original/ab/abcd1234...'
        })
        s3_stubber.activate()
        
        try:
            exists = await s3_adapter.exists('original/ab/abcd1234...')
            assert exists is True
            
        finally:
            s3_stubber.deactivate()
    
    @pytest.mark.asyncio
    async def test_s3_presign_url_private(self, s3_adapter, s3_stubber):
        """Test presigned URL generation for private objects."""
        expected_url = "https://test-bucket.s3.amazonaws.com/original/ab/abcd1234...?signature=..."
        
        # Mock the presigned URL generation
        with patch.object(s3_adapter.s3_client, 'generate_presigned_url', return_value=expected_url):
            url = await s3_adapter.presign_get_url(
                key='original/ab/abcd1234...',
                expires_in=900,
                visibility='private'
            )
            
            assert url == expected_url
    
    @pytest.mark.asyncio
    async def test_s3_presign_url_public_cdn(self, s3_adapter):
        """Test public URL generation with CDN."""
        url = await s3_adapter.presign_get_url(
            key='original/ab/abcd1234...',
            expires_in=900,
            visibility='public'
        )
        
        expected_url = "https://cdn.example.com/original/ab/abcd1234..."
        assert url == expected_url
    
    @pytest.mark.asyncio
    async def test_local_adapter_put_get_cycle(self, local_adapter, sample_image_data):
        """Test local storage put/get cycle."""
        # Upload
        result = await local_adapter.put_bytes(
            key='test/image.jpg',
            data=sample_image_data,
            content_type='image/jpeg'
        )
        
        assert result.bucket == 'local'
        assert result.key == 'test/image.jpg'
        assert result.size_bytes == len(sample_image_data)
        
        # Download
        retrieved_data = await local_adapter.get_bytes('test/image.jpg')
        assert retrieved_data == sample_image_data
        
        # Check existence
        exists = await local_adapter.exists('test/image.jpg')
        assert exists is True
        
        # Delete
        deleted = await local_adapter.delete('test/image.jpg')
        assert deleted is True
        
        # Verify deletion
        exists_after_delete = await local_adapter.exists('test/image.jpg')
        assert exists_after_delete is False


class TestProductionMediaService:
    """Test production media service with mocked dependencies."""
    
    @pytest.fixture
    def mock_storage_adapter(self):
        """Create mock storage adapter."""
        adapter = AsyncMock()
        adapter.put_bytes.return_value = Mock(
            bucket='test-bucket',
            key='original/ab/abcd1234...',
            size_bytes=1024,
            last_modified=datetime.now(),
            etag='test-etag',
            content_type='image/jpeg'
        )
        return adapter
    
    @pytest.fixture
    def media_settings(self):
        """Create test media settings."""
        return MediaStorageSettings(
            storage_backend="s3",
            s3_bucket="test-bucket",
            s3_region="eu-central-1",
            max_file_size_mb=100,
            allowed_mime_types=["image/jpeg", "image/png", "image/gif"],
            virus_scanning_enabled=False  # Disable for testing
        )
    
    @pytest.fixture
    def media_service(self, mock_storage_adapter, media_settings):
        """Create production media service with mocked storage."""
        return ProductionMediaService(
            storage_adapter=mock_storage_adapter,
            settings=media_settings
        )
    
    @pytest.fixture
    def sample_jpeg_data(self):
        """Create sample JPEG data."""
        img = Image.new('RGB', (200, 150), color='blue')
        buffer = io.BytesIO()
        img.save(buffer, format='JPEG')
        return buffer.getvalue()
    
    @pytest.mark.asyncio
    async def test_ingest_file_success(self, media_service, sample_jpeg_data):
        """Test successful file ingestion."""
        result = await media_service.ingest_file(
            file_data=sample_jpeg_data,
            filename="test_image.jpg",
            mime_type="image/jpeg",
            owner_id=uuid4(),
            visibility="private"
        )
        
        # Verify result structure
        assert result.media is not None
        assert result.media.filename == "test_image.jpg"
        assert result.media.mime == "image/jpeg"
        assert result.media.size_bytes == len(sample_jpeg_data)
        assert result.media.width == 200
        assert result.media.height == 150
        assert result.media.visibility == Visibility.PRIVATE
        
        # Should have created renditions
        assert len(result.renditions_created) > 0
        
        # Check SHA256 generation
        assert len(result.media.sha256) == 64
        assert all(c in '0123456789abcdef' for c in result.media.sha256.lower())
    
    @pytest.mark.asyncio
    async def test_ingest_file_invalid_mime_type(self, media_service):
        """Test file ingestion with invalid MIME type."""
        with pytest.raises(ValueError, match="not allowed"):
            await media_service.ingest_file(
                file_data=b"fake data",
                filename="test.exe",
                mime_type="application/octet-stream",
                owner_id=uuid4(),
                visibility="private"
            )
    
    @pytest.mark.asyncio
    async def test_ingest_file_too_large(self, media_service):
        """Test file ingestion with oversized file."""
        # Create data larger than limit
        large_data = b"x" * (101 * 1024 * 1024)  # 101MB
        
        with pytest.raises(ValueError, match="exceeds maximum size"):
            await media_service.ingest_file(
                file_data=large_data,
                filename="huge_file.jpg",
                mime_type="image/jpeg",
                owner_id=uuid4(),
                visibility="private"
            )
    
    @pytest.mark.asyncio
    async def test_content_addressed_key_generation(self, media_service):
        """Test content-addressed key generation."""
        sha256 = "abcdef1234567890abcdef1234567890abcdef1234567890abcdef1234567890"
        
        # Test original key
        original_key = media_service._generate_content_addressed_key(sha256, "original")
        expected_original = "original/ab/abcdef1234567890abcdef1234567890abcdef1234567890abcdef1234567890"
        assert original_key == expected_original
        
        # Test rendition key
        rendition_key = media_service._generate_content_addressed_key(sha256, "thumb_256")
        expected_rendition = "renditions/thumb_256/ab/abcdef1234567890abcdef1234567890abcdef1234567890abcdef1234567890"
        assert rendition_key == expected_rendition
    
    @pytest.mark.asyncio
    async def test_resolve_presigned_url(self, media_service):
        """Test presigned URL resolution."""
        # Mock the storage adapter's presign method
        expected_url = "https://example.com/presigned-url"
        media_service.storage_adapter.presign_get_url.return_value = expected_url
        
        url = await media_service.resolve_presigned_url(
            id_or_alias="test-sha256",
            kind="fit_1024",
            ttl_seconds=600
        )
        
        assert url == expected_url
        
        # Verify the storage adapter was called correctly
        media_service.storage_adapter.presign_get_url.assert_called_once_with(
            key="renditions/fit_1024/te/test-sha256",
            expires_in=600,
            visibility="private"
        )


class TestMediaTokenRenderer:
    """Test media token renderer."""
    
    @pytest.fixture
    def mock_media_repository(self):
        """Create mock media repository."""
        repo = AsyncMock()
        
        # Mock media entity
        mock_media = Mock()
        mock_media.sha256 = "abcdef1234567890abcdef1234567890abcdef1234567890abcdef1234567890"
        mock_media.filename = "test.jpg"
        mock_media.visibility = Visibility.PRIVATE
        
        repo.get_by_sha256.return_value = mock_media
        repo.get_by_alias.return_value = mock_media
        
        return repo
    
    @pytest.fixture
    def mock_media_service(self):
        """Create mock media service."""
        service = AsyncMock()
        service.resolve_presigned_url.return_value = "https://example.com/image.jpg?signature=..."
        return service
    
    @pytest.fixture
    def token_renderer(self, mock_media_repository, mock_media_service):
        """Create media token renderer with mocked dependencies."""
        return MediaTokenRenderer(
            media_repository=mock_media_repository,
            media_service=mock_media_service
        )
    
    @pytest.mark.asyncio
    async def test_render_simple_token(self, token_renderer):
        """Test rendering simple media token."""
        content = "Check this image: [img[test-alias]]"
        
        result = await token_renderer.render_content(content)
        
        assert result.tokens_processed == 1
        assert result.tokens_resolved == 1
        assert len(result.failed_tokens) == 0
        
        # Should contain HTML img tag
        assert '<img' in result.rendered_content
        assert 'src="https://example.com/image.jpg?signature=..."' in result.rendered_content
        assert 'alt="Media test-ali"' in result.rendered_content
        assert 'class="media-fit-1024"' in result.rendered_content
        assert 'loading="lazy"' in result.rendered_content
    
    @pytest.mark.asyncio
    async def test_render_complex_token(self, token_renderer):
        """Test rendering complex media token with all parameters."""
        content = "Image: [img[test-alias|thumb_256|Beautiful sunset|class=custom-img|title=Sunset]]"
        
        result = await token_renderer.render_content(content)
        
        assert result.tokens_processed == 1
        assert result.tokens_resolved == 1
        
        rendered = result.rendered_content
        assert 'alt="Beautiful sunset"' in rendered
        assert 'class="media-thumb-256 custom-img"' in rendered
        assert 'title="Sunset"' in rendered
    
    @pytest.mark.asyncio
    async def test_render_multiple_tokens(self, token_renderer):
        """Test rendering multiple tokens in content."""
        content = """
        First image: [img[image1|original]]
        Second image: [img[image2|thumb_256|Alt text]]
        """
        
        result = await token_renderer.render_content(content)
        
        assert result.tokens_processed == 2
        assert result.tokens_resolved == 2
        assert result.rendered_content.count('<img') == 2
    
    @pytest.mark.asyncio
    async def test_token_validation(self, token_renderer):
        """Test token syntax validation."""
        # Valid tokens
        valid_tokens = [
            "[img[test-hash]]",
            "[img[alias|thumb_256]]",
            "[img[hash|original|Alt text]]",
            "[img[alias|fit_1024|Alt|class=custom]]"
        ]
        
        for token in valid_tokens:
            is_valid, error = token_renderer.validate_token_syntax(token)
            assert is_valid, f"Token should be valid: {token}, error: {error}"
        
        # Invalid tokens
        invalid_tokens = [
            "[img[]]",  # Empty
            "[invalid[test]]",  # Wrong format
            "[img[test" + "x" * 500 + "]]",  # Too long
        ]
        
        for token in invalid_tokens:
            is_valid, error = token_renderer.validate_token_syntax(token)
            assert not is_valid, f"Token should be invalid: {token}"
            assert error is not None
    
    def test_extract_media_references(self, token_renderer):
        """Test extracting media references from content."""
        content = """
        Text with images:
        [img[image1]]
        [img[image2|thumb_256]]
        More text: [img[image3|original|Alt text]]
        """
        
        references = token_renderer.extract_media_references(content)
        
        assert len(references) == 3
        assert "image1" in references
        assert "image2" in references
        assert "image3" in references
    
    @pytest.mark.asyncio
    async def test_render_token_not_found(self, token_renderer, mock_media_repository):
        """Test rendering token when media is not found."""
        # Mock repository to return None (not found)
        mock_media_repository.get_by_sha256.return_value = None
        mock_media_repository.get_by_alias.return_value = None
        
        content = "Missing image: [img[nonexistent]]"
        
        result = await token_renderer.render_content(content)
        
        assert result.tokens_processed == 1
        assert result.tokens_resolved == 0
        assert len(result.failed_tokens) == 1
        assert "[img[nonexistent]]" in result.failed_tokens
        
        # Original content should be unchanged
        assert result.rendered_content == content
    
    def test_html_escaping(self, token_renderer):
        """Test HTML attribute escaping."""
        # Test escaping dangerous characters
        dangerous_value = '<script>alert("xss")</script>'
        escaped = token_renderer._escape_html_attribute(dangerous_value)
        
        assert '&lt;' in escaped
        assert '&gt;' in escaped
        assert 'script' in escaped  # But escaped
        assert '<script>' not in escaped  # Raw script tag removed
    
    def test_attribute_sanitization(self, token_renderer):
        """Test HTML attribute name sanitization."""
        # Valid attributes
        assert token_renderer._sanitize_attribute_name("title") == "title"
        assert token_renderer._sanitize_attribute_name("data-custom") == "datacustom"
        
        # Invalid/dangerous attributes
        assert token_renderer._sanitize_attribute_name("onclick") is None
        assert token_renderer._sanitize_attribute_name("javascript") is None
        assert token_renderer._sanitize_attribute_name("123invalid") is None


class TestMediaUploadUseCase:
    """Test media upload use case integration."""
    
    @pytest.fixture
    def mock_media_repository(self):
        """Create mock media repository."""
        repo = AsyncMock()
        repo.get_by_sha256.return_value = None  # No existing media
        repo.save_media.return_value = Mock()
        repo.save_rendition.return_value = Mock()
        repo.upsert_alias.return_value = None
        return repo
    
    @pytest.fixture
    def mock_media_service(self):
        """Create mock media service."""
        service = AsyncMock()
        
        # Mock processing result
        mock_media = Mock()
        mock_media.sha256 = "test-hash"
        mock_media.filename = "test.jpg"
        mock_media.mime = "image/jpeg"
        mock_media.size_bytes = 1024
        
        mock_result = Mock()
        mock_result.media = mock_media
        mock_result.renditions_created = [Mock(), Mock()]
        mock_result.processing_time_ms = 150
        
        service.ingest_file.return_value = mock_result
        
        return service
    
    @pytest.fixture
    def upload_use_case(self, mock_media_repository, mock_media_service):
        """Create media upload use case with mocked dependencies."""
        return MediaUploadUseCase(
            media_repository=mock_media_repository,
            media_service=mock_media_service
        )
    
    @pytest.mark.asyncio
    async def test_successful_upload(self, upload_use_case):
        """Test successful media upload workflow."""
        request = MediaUploadRequest(
            file_data=b"fake image data",
            filename="test.jpg",
            mime_type="image/jpeg",
            owner_id=uuid4(),
            visibility="private",
            alias="my-test-image"
        )
        
        result = await upload_use_case.execute(request)
        
        assert result.media is not None
        assert result.media.sha256 == "test-hash"
        assert len(result.renditions_created) == 2
        assert result.processing_time_ms == 150
        assert result.was_duplicate is False
    
    @pytest.mark.asyncio
    async def test_duplicate_upload(self, upload_use_case, mock_media_repository):
        """Test upload of duplicate media (content deduplication)."""
        # Mock existing media
        existing_media = Mock()
        existing_media.sha256 = "test-hash"
        mock_media_repository.get_by_sha256.return_value = existing_media
        
        request = MediaUploadRequest(
            file_data=b"fake image data",
            filename="duplicate.jpg",
            mime_type="image/jpeg",
            owner_id=uuid4(),
            visibility="private"
        )
        
        result = await upload_use_case.execute(request)
        
        assert result.was_duplicate is True
        assert result.media == existing_media
        assert len(result.renditions_created) == 0  # No new renditions created
    
    @pytest.mark.asyncio
    async def test_validation_errors(self, upload_use_case):
        """Test upload request validation."""
        # Empty file data
        with pytest.raises(ValueError, match="File data cannot be empty"):
            request = MediaUploadRequest(
                file_data=b"",
                filename="test.jpg",
                mime_type="image/jpeg",
                owner_id=uuid4(),
                visibility="private"
            )
            await upload_use_case.execute(request)
        
        # Invalid visibility
        with pytest.raises(ValueError, match="Invalid visibility"):
            request = MediaUploadRequest(
                file_data=b"data",
                filename="test.jpg",
                mime_type="image/jpeg",
                owner_id=uuid4(),
                visibility="invalid"
            )
            await upload_use_case.execute(request)


if __name__ == "__main__":
    # Run specific test
    pytest.main([__file__, "-v"])