#!/usr/bin/env python3
"""
TiddlyWiki Image Migration Script

Analyzes TiddlyWiki image references in the database and:
1. Identifies all referenced images
2. Checks which ones exist in external_media mount
3. Uploads existing images to media storage via API
4. Reports missing images for manual resolution

Usage:
    python -m scripts.tiddlywiki_image_migration --analyze
    python -m scripts.tiddlywiki_image_migration --upload
"""

import re
import os
import requests
from pathlib import Path
from typing import Set, Dict, List
from sqlalchemy import create_engine, text
from config import get_settings
from concurrent.futures import ThreadPoolExecutor, as_completed

settings = get_settings()


def extract_image_references() -> Set[str]:
    """Extract all unique image references from TiddlyWiki messages."""
    engine = create_engine(settings.database_url)

    with engine.connect() as conn:
        result = conn.execute(text("""
            SELECT content
            FROM messages
            WHERE content LIKE '%[img[%'
        """))

        image_refs = set()
        for row in result:
            content = row[0]
            # Extract [img[filename]] patterns
            matches = re.findall(r'\[img\[([^\]]+)\]\]', content)
            image_refs.update(matches)

        return image_refs


def check_existing_images(image_refs: Set[str], external_media_path: str = "/app/external_media") -> Dict[str, List[str]]:
    """Check which images exist in external_media mount."""
    external_path = Path(external_media_path)

    existing = []
    missing = []

    for img_ref in image_refs:
        img_path = external_path / img_ref
        if img_path.exists() and img_path.is_file():
            existing.append(img_ref)
        else:
            missing.append(img_ref)

    return {
        "existing": sorted(existing),
        "missing": sorted(missing)
    }


def upload_image_to_media_storage(
    image_path: Path,
    api_base: str = "http://localhost:8000",
    visibility: str = "private"
) -> Dict:
    """Upload a single image to media storage."""
    url = f"{api_base}/api/media/upload"

    try:
        # Detect MIME type properly
        import mimetypes
        mime_type, _ = mimetypes.guess_type(str(image_path))
        if not mime_type:
            # Fallback for common image types
            ext = image_path.suffix.lower()
            mime_map = {
                '.png': 'image/png',
                '.jpg': 'image/jpeg',
                '.jpeg': 'image/jpeg',
                '.webp': 'image/webp',
                '.gif': 'image/gif',
                '.svg': 'image/svg+xml'
            }
            mime_type = mime_map.get(ext, 'application/octet-stream')

        with open(image_path, 'rb') as f:
            files = {'file': (image_path.name, f, mime_type)}
            data = {'visibility': visibility}

            response = requests.post(url, files=files, data=data, timeout=60)

        if response.status_code in [200, 201]:
            result = response.json()
            return {
                "status": "success",
                "filename": image_path.name,
                "media_id": result.get("media_id"),
                "url": result.get("url"),
                "deduplicated": result.get("deduplicated", False)
            }
        else:
            return {
                "status": "error",
                "filename": image_path.name,
                "error": f"HTTP {response.status_code}: {response.text}"
            }

    except Exception as e:
        return {
            "status": "error",
            "filename": image_path.name,
            "error": str(e)
        }


def bulk_upload_images(
    existing_images: List[str],
    external_media_path: str = "/app/external_media",
    api_base: str = "http://localhost:8000",
    visibility: str = "private",
    concurrency: int = 5
) -> Dict:
    """Upload all existing images to media storage with concurrency control."""
    external_path = Path(external_media_path)

    results = {
        "uploaded": [],
        "deduplicated": [],
        "errors": []
    }

    total = len(existing_images)
    print(f"\n🚀 Uploading {total} images with concurrency={concurrency}...\n")

    def upload_single(image_name: str):
        image_path = external_path / image_name
        return upload_image_to_media_storage(image_path, api_base, visibility)

    with ThreadPoolExecutor(max_workers=concurrency) as executor:
        futures = {executor.submit(upload_single, img): img for img in existing_images}

        for i, future in enumerate(as_completed(futures), 1):
            result = future.result()

            if result["status"] == "success":
                if result.get("deduplicated"):
                    results["deduplicated"].append(result)
                    print(f"[{i}/{total}] ♻️  {result['filename']} (already exists)")
                else:
                    results["uploaded"].append(result)
                    print(f"[{i}/{total}] ✅ {result['filename']} → {result['media_id'][:16]}...")
            else:
                results["errors"].append(result)
                print(f"[{i}/{total}] ❌ {result['filename']}: {result['error'][:60]}")

    return results


def add_filename_mappings_for_deduplicated(deduplicated_results: List[Dict]):
    """Add filename mappings to database for deduplicated files."""
    if not deduplicated_results:
        return

    print(f"\n📝 Adding filename mappings for {len(deduplicated_results)} deduplicated files...")

    engine = create_engine(settings.database_url)

    with engine.connect() as conn:
        for result in deduplicated_results:
            sha256 = result.get("media_id")
            filename = result.get("filename")

            if sha256 and filename:
                # Update filename if not already set
                conn.execute(text("""
                    UPDATE media
                    SET filename = :filename
                    WHERE sha256 = :sha256
                    AND (filename IS NULL OR filename = '')
                """), {"filename": filename, "sha256": sha256})

        conn.commit()

    print(f"✅ Filename mappings added!")


def analyze_images():
    """Analyze TiddlyWiki images - what exists, what's missing."""
    print("🔍 Analyzing TiddlyWiki image references...\n")

    # Extract references from database
    print("📊 Extracting image references from database...")
    image_refs = extract_image_references()
    print(f"✅ Found {len(image_refs)} unique image references\n")

    # Check which exist in external_media
    print("📁 Checking external_media mount for existing files...")
    status = check_existing_images(image_refs)

    print(f"\n📊 Analysis Results:")
    print(f"   Total References: {len(image_refs)}")
    print(f"   ✅ Existing Files: {len(status['existing'])}")
    print(f"   ❌ Missing Files: {len(status['missing'])}\n")

    # Show existing files
    if status['existing']:
        print(f"✅ Existing Images ({len(status['existing'])}):")
        for img in status['existing'][:20]:
            print(f"   • {img}")
        if len(status['existing']) > 20:
            print(f"   ... and {len(status['existing']) - 20} more")
        print()

    # Show missing files
    if status['missing']:
        print(f"❌ Missing Images ({len(status['missing'])}):")
        for img in status['missing'][:20]:
            print(f"   • {img}")
        if len(status['missing']) > 20:
            print(f"   ... and {len(status['missing']) - 20} more")
        print()

    # Save detailed report
    report_path = Path("tiddlywiki_image_report.txt")
    with open(report_path, 'w') as f:
        f.write("TiddlyWiki Image Migration Report\n")
        f.write("=" * 50 + "\n\n")
        f.write(f"Total References: {len(image_refs)}\n")
        f.write(f"Existing Files: {len(status['existing'])}\n")
        f.write(f"Missing Files: {len(status['missing'])}\n\n")

        f.write("EXISTING FILES:\n")
        f.write("-" * 50 + "\n")
        for img in status['existing']:
            f.write(f"{img}\n")

        f.write("\nMISSING FILES:\n")
        f.write("-" * 50 + "\n")
        for img in status['missing']:
            f.write(f"{img}\n")

    print(f"📄 Detailed report saved to: {report_path}\n")

    return status


def upload_images():
    """Upload all existing TiddlyWiki images to media storage."""
    print("🚀 TiddlyWiki Image Migration - Upload Mode\n")

    # Analyze first
    status = check_existing_images(extract_image_references())

    if not status['existing']:
        print("❌ No existing images found in external_media mount.")
        print("   Run with --analyze to see what's missing.\n")
        return

    print(f"📦 Found {len(status['existing'])} images to upload\n")

    # Confirm
    confirm = input("Continue with upload? [y/N]: ")
    if confirm.lower() != 'y':
        print("❌ Upload cancelled.")
        return

    # Upload
    results = bulk_upload_images(
        status['existing'],
        external_media_path="/app/external_media",
        api_base="http://localhost:8000",
        visibility="private",
        concurrency=5
    )

    # Add filename mappings for deduplicated files
    if results['deduplicated']:
        add_filename_mappings_for_deduplicated(results['deduplicated'])

    # Summary
    print(f"\n{'=' * 60}")
    print("📊 Upload Summary:")
    print(f"   ✅ Uploaded: {len(results['uploaded'])}")
    print(f"   ♻️  Deduplicated: {len(results['deduplicated'])}")
    print(f"   ❌ Errors: {len(results['errors'])}")
    print(f"{'=' * 60}\n")

    if results['errors']:
        print("❌ Errors encountered:")
        for error in results['errors'][:10]:
            print(f"   • {error['filename']}: {error['error']}")
        if len(results['errors']) > 10:
            print(f"   ... and {len(results['errors']) - 10} more")
        print()


if __name__ == "__main__":
    import sys

    if len(sys.argv) < 2:
        print("Usage:")
        print("  python -m scripts.tiddlywiki_image_migration --analyze")
        print("  python -m scripts.tiddlywiki_image_migration --upload")
        sys.exit(1)

    mode = sys.argv[1]

    if mode == "--analyze":
        analyze_images()
    elif mode == "--upload":
        upload_images()
    else:
        print(f"Unknown mode: {mode}")
        sys.exit(1)
