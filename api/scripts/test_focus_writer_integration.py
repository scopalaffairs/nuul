#!/usr/bin/env python3
"""
Integration Tests for Focus Writer Features

Tests:
1. Message CRUD (Create, Read, Update)
2. Media Upload & Render
3. Full round-trip workflows
"""

import base64
import io
import requests
from typing import Dict, Any

API_BASE = "http://localhost:8000"

# Simple 1x1 PNG for testing
TEST_PNG_BASE64 = "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNk+M9QDwADhgGAWjR9awAAAABJRU5ErkJggg=="


class TestRunner:
    def __init__(self):
        self.passed = 0
        self.failed = 0
        self.errors = []

    def test(self, name: str, fn):
        """Run a test and track results"""
        try:
            print(f"\n🧪 Testing: {name}")
            fn()
            print(f"✅ PASSED: {name}")
            self.passed += 1
        except AssertionError as e:
            print(f"❌ FAILED: {name}")
            print(f"   Error: {e}")
            self.failed += 1
            self.errors.append((name, str(e)))
        except Exception as e:
            print(f"💥 ERROR: {name}")
            print(f"   Exception: {e}")
            self.failed += 1
            self.errors.append((name, f"Exception: {e}"))

    def summary(self):
        """Print test summary"""
        print("\n" + "=" * 60)
        print(f"TEST SUMMARY")
        print("=" * 60)
        print(f"✅ Passed: {self.passed}")
        print(f"❌ Failed: {self.failed}")
        print(f"📊 Total:  {self.passed + self.failed}")

        if self.errors:
            print("\n" + "-" * 60)
            print("FAILURES:")
            print("-" * 60)
            for name, error in self.errors:
                print(f"\n{name}:")
                print(f"  {error}")

        print("\n" + "=" * 60)
        return self.failed == 0


def test_message_create():
    """Test: Create a new message"""
    response = requests.post(
        f"{API_BASE}/api/messages",
        json={
            "session_id": "test_focus_writer",
            "content": "# Test Note\n\nThis is a test note in **Markdown**.",
            "role": "user"
        }
    )

    assert response.status_code == 200, f"Expected 200, got {response.status_code}"
    data = response.json()
    assert "message_id" in data, "Response should contain message_id"
    assert data["success"] is True, "Success should be True"

    # Store message_id for later tests
    global TEST_MESSAGE_ID
    TEST_MESSAGE_ID = data["message_id"]
    print(f"   Created message: {TEST_MESSAGE_ID}")


def test_message_get():
    """Test: Get message by ID"""
    response = requests.get(f"{API_BASE}/api/messages/{TEST_MESSAGE_ID}")

    assert response.status_code == 200, f"Expected 200, got {response.status_code}"
    data = response.json()
    assert data["id"] == TEST_MESSAGE_ID, "Message ID should match"
    assert "# Test Note" in data["content"], "Content should match"
    print(f"   Retrieved message: {data['content'][:50]}...")


def test_message_update():
    """Test: Update message content"""
    new_content = "# Updated Note\n\nThis note was **updated** via PUT endpoint."

    response = requests.put(
        f"{API_BASE}/api/messages/{TEST_MESSAGE_ID}",
        json={"content": new_content}
    )

    assert response.status_code == 200, f"Expected 200, got {response.status_code}"
    data = response.json()
    assert data["success"] is True, "Update should succeed"
    assert data["updated"] is True, "Updated flag should be True"

    # Verify update
    response = requests.get(f"{API_BASE}/api/messages/{TEST_MESSAGE_ID}")
    data = response.json()
    assert data["content"] == new_content, "Content should be updated"
    print(f"   Updated content verified")


def test_media_upload():
    """Test: Upload a media file"""
    import tempfile
    import os

    # Decode test PNG and write to temp file
    png_data = base64.b64decode(TEST_PNG_BASE64)

    with tempfile.NamedTemporaryFile(mode='wb', suffix='.png', delete=False) as f:
        f.write(png_data)
        temp_path = f.name

    try:
        # Upload from file
        with open(temp_path, 'rb') as f:
            files = {"file": ("test.png", f, "image/png")}
            data = {"visibility": "private"}

            response = requests.post(
                f"{API_BASE}/api/media/upload",
                files=files,
                data=data
            )
    finally:
        os.unlink(temp_path)

    assert response.status_code == 200, f"Expected 200, got {response.status_code}"
    result = response.json()
    assert "media_id" in result, "Response should contain media_id"
    assert result["mime"] == "image/png", "MIME type should be image/png"
    assert result["size_bytes"] == 70, "File size should match"

    # Store for render test
    global TEST_MEDIA_ID
    TEST_MEDIA_ID = result["media_id"]
    print(f"   Uploaded media: {TEST_MEDIA_ID}")


def test_media_render():
    """Test: Render uploaded media"""
    response = requests.get(f"{API_BASE}/api/media/render/{TEST_MEDIA_ID}")

    assert response.status_code == 200, f"Expected 200, got {response.status_code}"
    assert response.headers["Content-Type"] == "image/png", "Should return PNG"
    assert len(response.content) == 70, "Content size should match uploaded file"

    # Verify it's actually a valid PNG
    assert response.content[:8] == b'\x89PNG\r\n\x1a\n', "Should be valid PNG signature"
    print(f"   Rendered media successfully ({len(response.content)} bytes)")


def test_media_info():
    """Test: Get media metadata"""
    response = requests.get(f"{API_BASE}/api/media/info/{TEST_MEDIA_ID}")

    assert response.status_code == 200, f"Expected 200, got {response.status_code}"
    data = response.json()
    assert data["sha256"] == TEST_MEDIA_ID, "SHA256 should match"
    assert data["mime"] == "image/png", "MIME should match"
    assert data["width"] == 1, "Width should be 1"
    assert data["height"] == 1, "Height should be 1"
    print(f"   Media metadata: {data['width']}x{data['height']}, {data['size_bytes']} bytes")


def test_roundtrip_markdown_with_image():
    """Test: Full roundtrip - Create note with image, update, retrieve"""
    import tempfile
    import os

    # 1. Upload image
    png_data = base64.b64decode(TEST_PNG_BASE64)

    with tempfile.NamedTemporaryFile(mode='wb', suffix='.png', delete=False) as f:
        f.write(png_data)
        temp_path = f.name

    try:
        with open(temp_path, 'rb') as f:
            files = {"file": ("inline.png", f, "image/png")}
            upload_response = requests.post(
                f"{API_BASE}/api/media/upload",
                files=files,
                data={"visibility": "private"}
            )
    finally:
        os.unlink(temp_path)

    assert upload_response.status_code == 200, f"Upload failed: {upload_response.status_code}"
    media_id = upload_response.json()["media_id"]

    # 2. Create note with image reference
    markdown_content = f"""# My Note with Image

This is a note that includes an image:

![Test Image](/api/media/render/{media_id})

The image should be rendered inline.
"""

    create_response = requests.post(
        f"{API_BASE}/api/messages",
        json={
            "session_id": "test_roundtrip",
            "content": markdown_content,
            "role": "user"
        }
    )
    note_id = create_response.json()["message_id"]

    # 3. Retrieve and verify
    get_response = requests.get(f"{API_BASE}/api/messages/{note_id}")
    retrieved_content = get_response.json()["content"]
    assert media_id in retrieved_content, "Media ID should be in content"
    assert "![Test Image]" in retrieved_content, "Image markdown should be preserved"

    # 4. Update the note
    updated_content = markdown_content + "\n\n## Update\n\nAdded more content."
    update_response = requests.put(
        f"{API_BASE}/api/messages/{note_id}",
        json={"content": updated_content}
    )
    assert update_response.json()["success"] is True

    # 5. Verify update
    final_response = requests.get(f"{API_BASE}/api/messages/{note_id}")
    final_content = final_response.json()["content"]
    assert "## Update" in final_content, "Update should be preserved"
    assert media_id in final_content, "Media reference should still be there"

    print(f"   Full roundtrip completed successfully")


def main():
    """Run all tests"""
    print("=" * 60)
    print("FOCUS WRITER INTEGRATION TESTS")
    print("=" * 60)
    print(f"API Base: {API_BASE}")

    runner = TestRunner()

    # Message CRUD tests
    runner.test("Message Create", test_message_create)
    runner.test("Message Get", test_message_get)
    runner.test("Message Update", test_message_update)

    # Media tests
    runner.test("Media Upload", test_media_upload)
    runner.test("Media Render", test_media_render)
    runner.test("Media Info", test_media_info)

    # Integration tests
    runner.test("Full Roundtrip: Markdown + Image", test_roundtrip_markdown_with_image)

    # Summary
    success = runner.summary()
    return 0 if success else 1


if __name__ == "__main__":
    import sys
    sys.exit(main())
