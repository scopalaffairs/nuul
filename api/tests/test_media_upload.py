"""
Media Upload Tests — HTTP-level media coverage.

!! THIS FILE HAS NEVER RUN. It is skipped, not passing. !!

Every test here requests an `async_client` fixture that does not exist anywhere
in the repo — not in this file, not in conftest.py. Until 2026-08-11 that
produced 15 collection ERRORS on every backend run, which is worse than a skip:
a permanently-red suite trains everyone to stop reading it.

Skipping is not a fix. Three things are wrong and all three need deciding
together, which is why this was not repaired in passing:

  1. No `async_client` fixture exists. Adding one means choosing between
     httpx.AsyncClient against ASGI and the sync TestClient the rest of the
     suite uses (see test_canvas_routes.py).
  2. The tests POST to `/api/media`; the real route is `POST /api/media/upload`
     (routes/media.py, mounted at the /api/media prefix).
  3. They assert 201; the route returns 200.

So this is a rewrite, not a repair. Consequence to be aware of meanwhile:
**media has no HTTP-level test coverage at all.** Domain-level coverage exists
in test_media.py (entities, storage adapters, MIME guessing) and is real.

Tracked in docs/superpowers/OPEN-FINDINGS.md §1b.
"""

import pytest
from pathlib import Path
from io import BytesIO
from PIL import Image
import hashlib

pytestmark = pytest.mark.skip(
    reason=(
        "Never-run suite: requires an 'async_client' fixture that does not exist, "
        "and targets /api/media with a 201 where the route is /api/media/upload "
        "returning 200. Needs a rewrite, not a fixture. See OPEN-FINDINGS.md §1b."
    )
)

# Test fixtures directory
FIXTURES_DIR = Path(__file__).parent / "fixtures" / "media"


@pytest.fixture
def test_image_small():
    """Create small test JPEG image"""
    img = Image.new('RGB', (800, 600), color='blue')
    buffer = BytesIO()
    img.save(buffer, format='JPEG')
    buffer.seek(0)
    return buffer.getvalue()


@pytest.fixture
def test_image_large():
    """Create large test JPEG image"""
    img = Image.new('RGB', (4000, 3000), color='red')
    buffer = BytesIO()
    img.save(buffer, format='JPEG')
    buffer.seek(0)
    return buffer.getvalue()


@pytest.fixture
def test_image_png_alpha():
    """Create PNG with transparency"""
    img = Image.new('RGBA', (800, 600), color=(100, 100, 200, 128))
    buffer = BytesIO()
    img.save(buffer, format='PNG')
    buffer.seek(0)
    return buffer.getvalue()


@pytest.mark.asyncio
class TestMediaUpload:
    """Test media upload endpoints"""

    async def test_upload_valid_jpeg(self, async_client, test_image_small):
        """BE-M-001: Valid JPEG upload"""
        response = await async_client.post(
            "/api/media",
            files={"file": ("test.jpg", test_image_small, "image/jpeg")},
            data={"visibility": "private"}
        )

        assert response.status_code == 201
        data = response.json()

        # Verify response structure
        assert "id" in data  # SHA256
        assert data["mime"] == "image/jpeg"
        assert data["size_bytes"] > 0
        assert "urls" in data
        assert "original" in data["urls"]

        # Verify SHA256 is correct
        expected_sha256 = hashlib.sha256(test_image_small).hexdigest()
        assert data["id"] == expected_sha256

    async def test_upload_valid_png(self, async_client, test_image_png_alpha):
        """BE-M-002: Valid PNG with transparency"""
        response = await async_client.post(
            "/api/media",
            files={"file": ("test.png", test_image_png_alpha, "image/png")},
            data={"visibility": "private"}
        )

        assert response.status_code == 201
        data = response.json()

        assert data["mime"] == "image/png"
        assert "width" in data
        assert "height" in data
        assert data["renditions_created"] >= 1  # Thumbnail created

    async def test_upload_oversized_file(self, async_client):
        """BE-M-005: Oversized file rejection (>200MB)"""
        # Create fake 210MB file
        large_data = b"0" * (210 * 1024 * 1024)

        response = await async_client.post(
            "/api/media",
            files={"file": ("huge.jpg", large_data, "image/jpeg")},
            data={"visibility": "private"}
        )

        assert response.status_code == 400
        assert "exceeds maximum" in response.json()["detail"].lower()

    async def test_upload_wrong_mime_type(self, async_client):
        """BE-M-006: Wrong MIME type rejection"""
        response = await async_client.post(
            "/api/media",
            files={"file": ("malware.exe", b"MZ\x90\x00", "application/octet-stream")},
            data={"visibility": "private"}
        )

        assert response.status_code == 400
        detail = response.json()["detail"].lower()
        assert "not allowed" in detail or "unsupported" in detail

    async def test_upload_with_alias(self, async_client, test_image_small):
        """Upload with custom alias"""
        response = await async_client.post(
            "/api/media",
            files={"file": ("test.jpg", test_image_small, "image/jpeg")},
            data={"visibility": "private", "alias": "my-test-image"}
        )

        assert response.status_code == 201
        data = response.json()
        assert data["alias"] == "my-test-image"

    async def test_upload_duplicate_file(self, async_client, test_image_small):
        """BE-M-011: Duplicate file upload (deduplication)"""
        # First upload
        response1 = await async_client.post(
            "/api/media",
            files={"file": ("test.jpg", test_image_small, "image/jpeg")},
            data={"visibility": "private"}
        )

        assert response1.status_code == 201
        sha256_1 = response1.json()["id"]

        # Second upload (same file)
        response2 = await async_client.post(
            "/api/media",
            files={"file": ("test.jpg", test_image_small, "image/jpeg")},
            data={"visibility": "private", "alias": "second-upload"}
        )

        assert response2.status_code == 201
        sha256_2 = response2.json()["id"]

        # Should have same SHA256 (deduplication)
        assert sha256_1 == sha256_2

    async def test_upload_creates_renditions(self, async_client, test_image_large):
        """BE-M-012: Thumbnail and fit renditions created"""
        response = await async_client.post(
            "/api/media",
            files={"file": ("large.jpg", test_image_large, "image/jpeg")},
            data={"visibility": "private"}
        )

        assert response.status_code == 201
        data = response.json()

        # Should create thumb_256 and fit_1024
        assert data["renditions_created"] >= 2

        # Check URLs for renditions
        urls = data["urls"]
        assert "original" in urls
        assert "thumb_256" in urls or "fit_1024" in urls


@pytest.mark.asyncio
class TestMediaRetrieval:
    """Test media retrieval endpoints"""

    async def test_get_presigned_url(self, async_client, test_image_small):
        """BE-M-009: Presigned URL generation"""
        # First upload
        upload_response = await async_client.post(
            "/api/media",
            files={"file": ("test.jpg", test_image_small, "image/jpeg")},
            data={"visibility": "private"}
        )

        sha256 = upload_response.json()["id"]

        # Get presigned URL
        url_response = await async_client.get(f"/api/media/{sha256}/url")

        assert url_response.status_code == 200
        data = url_response.json()

        assert "url" in data
        assert data["expires_in"] == 900  # Default TTL
        assert data["kind"] == "fit_1024"  # Default kind

    async def test_get_media_info(self, async_client, test_image_small):
        """Get media metadata without URLs"""
        # Upload
        upload_response = await async_client.post(
            "/api/media",
            files={"file": ("test.jpg", test_image_small, "image/jpeg")},
            data={"visibility": "private"}
        )

        sha256 = upload_response.json()["id"]

        # Get info
        info_response = await async_client.get(f"/api/media/{sha256}/info")

        assert info_response.status_code == 200
        data = info_response.json()

        assert data["id"] == sha256
        assert data["mime"] == "image/jpeg"
        assert "width" in data
        assert "height" in data
        assert "renditions" in data

    async def test_redirect_to_media(self, async_client, test_image_small):
        """Test HTTP redirect to presigned URL"""
        # Upload
        upload_response = await async_client.post(
            "/api/media",
            files={"file": ("test.jpg", test_image_small, "image/jpeg")},
            data={"visibility": "private"}
        )

        sha256 = upload_response.json()["id"]

        # Get redirect
        redirect_response = await async_client.get(
            f"/api/media/{sha256}/redirect",
            follow_redirects=False
        )

        assert redirect_response.status_code == 302
        assert "location" in redirect_response.headers


@pytest.mark.asyncio
class TestMediaHealth:
    """Test media health endpoint"""

    async def test_media_health_check(self, async_client):
        """BE-M-013: /health/media endpoint"""
        response = await async_client.get("/api/media/health")

        assert response.status_code in [200, 503]  # Healthy or degraded
        data = response.json()

        # Verify response structure
        assert "status" in data
        assert "storage_backend" in data
        assert "limits" in data
        assert "configuration" in data

        # Check limits
        limits = data["limits"]
        assert "max_upload_mb" in limits
        assert "allowed_mimes" in limits
        assert "presign_ttl_seconds" in limits


@pytest.mark.asyncio
class TestMediaValidation:
    """Test input validation"""

    async def test_invalid_visibility(self, async_client, test_image_small):
        """Invalid visibility value"""
        response = await async_client.post(
            "/api/media",
            files={"file": ("test.jpg", test_image_small, "image/jpeg")},
            data={"visibility": "invalid"}
        )

        assert response.status_code == 400

    async def test_invalid_alias_format(self, async_client, test_image_small):
        """Invalid alias format (special characters)"""
        response = await async_client.post(
            "/api/media",
            files={"file": ("test.jpg", test_image_small, "image/jpeg")},
            data={"visibility": "private", "alias": "invalid alias with spaces!@#"}
        )

        assert response.status_code == 400
        assert "invalid alias" in response.json()["detail"].lower()

    async def test_empty_file(self, async_client):
        """Empty file upload"""
        response = await async_client.post(
            "/api/media",
            files={"file": ("empty.jpg", b"", "image/jpeg")},
            data={"visibility": "private"}
        )

        assert response.status_code == 400


@pytest.mark.asyncio
class TestBatchUpload:
    """Test batch upload functionality"""

    async def test_batch_upload(self, async_client, test_image_small, test_image_png_alpha):
        """Upload multiple files"""
        response = await async_client.post(
            "/api/media/batch",
            files=[
                ("files", ("test1.jpg", test_image_small, "image/jpeg")),
                ("files", ("test2.png", test_image_png_alpha, "image/png"))
            ],
            data={"visibility": "private", "alias_strategy": "filename"}
        )

        assert response.status_code == 200
        data = response.json()

        assert data["total_files"] == 2
        assert data["successful_uploads"] >= 1
        assert len(data["results"]) == 2
