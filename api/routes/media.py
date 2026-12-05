"""
Media Upload & Render API Routes

Handles file uploads, processing, and rendering for the knowledge base.
"""

from typing import Optional
from uuid import UUID, uuid4
from fastapi import APIRouter, BackgroundTasks, File, UploadFile, HTTPException, Form, Depends
from fastapi.responses import Response
from sqlalchemy.orm import Session
from sqlalchemy import func, text

from models import get_db, Media as MediaModel, MediaRendition as MediaRenditionModel
from domain.value_objects.visibility import Visibility
from infrastructure.services.media_service import MediaService, ProcessingResult
from infrastructure.services.storage_adapters import LocalStorageAdapter
import os
import re

router = APIRouter()

# Initialize media service with local storage
# Path is mounted as Docker volume: ./volumes/media -> /media_storage (outside /app to avoid conflicts)
MEDIA_STORAGE_PATH = os.getenv("MEDIA_STORAGE_PATH", "/media_storage")


def _env_flag(name: str, default: bool) -> bool:
    raw = os.getenv(name)
    if raw is None:
        return default
    return raw.strip().lower() in ("1", "true", "yes", "on")


# STRIP_EXIF controls whether GPSInfo is dropped from the EXIF metadata we
# record for an image. It defaults to True because that is the privacy-safe
# answer: photographs routinely carry the coordinates they were taken at, and
# this is a personal knowledge base whose notes get embedded and searched.
# Note what it does NOT do: the original file is always stored byte-for-byte,
# so this strips the *recorded metadata*, not the bytes on disk.
STRIP_EXIF = _env_flag("STRIP_EXIF", True)

storage_adapter = LocalStorageAdapter(base_path=MEDIA_STORAGE_PATH)
media_service = MediaService(
    storage_adapter=storage_adapter,
    default_bucket="kb-media",
    max_file_size_mb=200,
    strip_exif=STRIP_EXIF,
    enable_virus_scan=False  # No scanner is deployed; see docs/superpowers/OPEN-FINDINGS.md
)

_SHA256_RE = re.compile(r'^[0-9a-f]{64}$', re.IGNORECASE)


def _looks_like_sha256(value: str) -> bool:
    """True if the value is a 64-character hex string (a media content hash)."""
    return bool(value and _SHA256_RE.match(value))


async def _run_ocr_background(sha256: str, file_data: bytes, mime_type: str):
    """Background task: extract OCR text and store in media.ocr_text."""
    from apps.media_ocr import extract_text
    from models import SessionLocal, Media as MediaModel

    try:
        text = await extract_text(file_data, mime_type)
        if not text:
            return

        db = SessionLocal()
        try:
            media = db.query(MediaModel).filter(MediaModel.sha256 == sha256).first()
            if media:
                media.ocr_text = text
                db.commit()
                import logging
                logging.getLogger(__name__).info("OCR done for %s (%d chars)", sha256[:12], len(text))
        finally:
            db.close()
    except Exception as exc:
        import logging
        logging.getLogger(__name__).warning("OCR background task failed for %s: %s", sha256[:12], exc)


def persist_media_result(db: Session, result: ProcessingResult, filename: str) -> dict:
    """Writes a ProcessingResult's Media + renditions to the database
    (dedup-aware by sha256), returning the same response shape upload_media
    returns to its caller. Shared by upload_media and the tus media
    dispatch branch (BulkImportManager._process_streamed_file) so both
    paths persist identically.
    """
    media_entity = result.media

    # Check if media already exists (deduplication by SHA256)
    existing = db.query(MediaModel).filter(MediaModel.sha256 == media_entity.sha256).first()

    if existing:
        # File already exists, return existing record
        existing_renditions = db.query(MediaRenditionModel).filter(
            MediaRenditionModel.media_sha256 == media_entity.sha256
        ).all()

        return {
            "media_id": existing.sha256,
            "filename": filename,
            "mime": existing.mime,
            "size_bytes": existing.size_bytes,
            "width": existing.width,
            "height": existing.height,
            "url": f"/api/media/render/{existing.sha256}",
            "renditions": [
                {
                    "kind": r.kind,
                    "url": f"/api/media/render/{existing.sha256}/{r.kind}"
                }
                for r in existing_renditions
            ],
            "processing_time_ms": 0,
            "deduplicated": True
        }

    # Create database record
    db_media = MediaModel(
        sha256=media_entity.sha256,
        mime=media_entity.mime,
        size_bytes=media_entity.size_bytes,
        width=media_entity.width,
        height=media_entity.height,
        storage_bucket=media_entity.storage_bucket,
        storage_key_original=media_entity.storage_key_original,
        owner_id=media_entity.owner_id,
        visibility=media_entity.visibility.value,
        filename=filename,  # Store original filename for lookups
        exif=media_entity.exif,
        ocr_text=media_entity.ocr_text
    )
    db.add(db_media)

    # Save renditions
    for rendition in result.renditions_created:
        db_rendition = MediaRenditionModel(
            id=rendition.id,
            media_sha256=rendition.media_sha256,
            kind=rendition.kind,
            storage_bucket=rendition.storage_bucket,
            storage_key=rendition.storage_key,
            width=rendition.width,
            height=rendition.height,
            size_bytes=rendition.size_bytes
        )
        db.add(db_rendition)

    db.commit()

    return {
        "media_id": media_entity.sha256,
        "filename": filename,
        "mime": media_entity.mime,
        "size_bytes": media_entity.size_bytes,
        "width": media_entity.width,
        "height": media_entity.height,
        "url": f"/api/media/render/{media_entity.sha256}",
        "renditions": [
            {
                "kind": r.kind,
                "url": f"/api/media/render/{media_entity.sha256}/{r.kind}"
            }
            for r in result.renditions_created
        ],
        "processing_time_ms": result.processing_time_ms
    }


@router.post("/upload")
async def upload_media(
    file: UploadFile = File(...),
    visibility: str = Form("private"),
    background_tasks: BackgroundTasks = None,
    db: Session = Depends(get_db)
):
    """
    Upload and process a media file.

    Supports:
    - Images: JPEG, PNG, WebP, GIF
    - Videos: MP4, WebM, QuickTime
    - Audio: MP3, WAV, AIF, AIFF, FLAC, OGG, AAC, M4A
    - Documents: PDF

    Automatically generates renditions for images.

    Args:
        file: Uploaded file
        visibility: Visibility level ('private', 'org', 'public')

    Returns:
        {
            "media_id": "sha256_hash",
            "filename": "original_filename.ext",
            "mime": "image/jpeg",
            "size_bytes": 1024000,
            "url": "/api/media/render/sha256_hash"
        }
    """
    # Stream the upload to a temp file on disk in chunks — never buffer the
    # whole body in memory. `ingest_file_from_path` hashes and stores from
    # this path directly, so a large video/audio/PDF upload never has its
    # full bytes held in one `bytes` object (images still get bytes-loaded
    # once, internally, for the existing PIL-based metadata/rendition step —
    # see media_service.py's ingest_file_from_path docstring).
    import tempfile

    with tempfile.NamedTemporaryFile(delete=False) as tmp:
        tmp_path = tmp.name
        while chunk := await file.read(1024 * 1024):
            tmp.write(chunk)

    # Determine MIME type
    mime_type = file.content_type or "application/octet-stream"

    # Default owner (for now - later integrate with auth)
    owner_id = uuid4()

    # Rejections the CALLER can fix — unsupported type, oversized file, bad
    # visibility — are 400s. They used to fall into the blanket handler below
    # and come back as 500, which told the client the server was broken when
    # the request was simply not acceptable.
    try:
        result = await media_service.ingest_file_from_path(
            file_path=tmp_path,
            filename=file.filename,
            mime_type=mime_type,
            owner_id=owner_id,
            visibility=visibility
        )
    except ValueError as err:
        raise HTTPException(status_code=400, detail=str(err))
    finally:
        os.unlink(tmp_path)

    try:

        # Save to database (shared with the tus media dispatch branch in
        # BulkImportManager._process_streamed_file, so both paths persist
        # identically — see persist_media_result above)
        media_entity = result.media
        response = persist_media_result(db, result, file.filename)

        # Trigger OCR in background for images and PDFs — but only for a
        # fresh insert, matching the previous behavior where the dedup
        # branch returned immediately and never reached this code. Re-OCRing
        # already-processed content on every duplicate re-upload would be
        # pure waste (same bytes, same sha256, OCR already ran the first
        # time this content was seen).
        #
        # The upload is now streamed to a temp file and stored via
        # ingest_file_from_path (see above), and that temp file is already
        # unlinked by the time we get here — there is no `file_data` bytes
        # object left over the way there was under the old ingest_file(bytes)
        # path. Read the bytes back from storage instead: the file is already
        # durably stored at this point, so this is the same approach
        # `trigger_ocr` (below) already uses to (re-)run OCR for existing
        # media.
        if not response.get("deduplicated") and background_tasks and media_entity.mime and (
            media_entity.mime.startswith("image/") or media_entity.mime == "application/pdf"
        ):
            ocr_file_data = await storage_adapter.get_bytes(
                bucket=media_entity.storage_bucket,
                key=media_entity.storage_key_original,
            )
            background_tasks.add_task(
                _run_ocr_background,
                media_entity.sha256,
                ocr_file_data,
                media_entity.mime,
            )

        return response

    except Exception as e:
        db.rollback()
        raise HTTPException(status_code=500, detail=f"Upload failed: {str(e)}")


@router.get("/render/{sha256}")
async def render_media(
    sha256: str,
    rendition: Optional[str] = None,
    db: Session = Depends(get_db)
):
    """
    Render a media file by SHA256 hash.

    Args:
        sha256: SHA256 hash of the media file
        rendition: Optional rendition kind ('thumb_256', 'fit_1024', 'original')

    Returns:
        Media file as HTTP response with appropriate content type
    """
    try:
        # Find media in database
        media = db.query(MediaModel).filter(MediaModel.sha256 == sha256).first()

        if not media:
            raise HTTPException(status_code=404, detail="Media not found")

        # Determine which file to serve
        if rendition:
            # Find specific rendition
            db_rendition = db.query(MediaRenditionModel).filter(
                MediaRenditionModel.media_sha256 == sha256,
                MediaRenditionModel.kind == rendition
            ).first()

            if not db_rendition:
                raise HTTPException(status_code=404, detail=f"Rendition '{rendition}' not found")

            storage_key = db_rendition.storage_key
        else:
            # Serve original
            storage_key = media.storage_key_original

        # Read file from storage
        file_data = await storage_adapter.get_bytes(
            bucket=media.storage_bucket,
            key=storage_key
        )

        # Return with appropriate content type
        return Response(
            content=file_data,
            media_type=media.mime,
            headers={
                "Cache-Control": "public, max-age=31536000",  # Cache for 1 year
                "Content-Disposition": f'inline; filename="{sha256}{_get_extension(media.mime)}"'
            }
        )

    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Render failed: {str(e)}")


@router.get("/{sha256}/url")
async def get_media_url(
    sha256: str,
    kind: str = "fit_1024",
    db: Session = Depends(get_db)
):
    """
    Return a URL for the given media + rendition kind.

    Called by the frontend PresignedImage component.
    For local storage, returns the direct render endpoint URL.

    The path segment may be a sha256 hash, an original filename, or an alias.
    Anything that is not a direct sha256 hit is handed back as a by-name
    resolver URL, which resolves filename/alias/external mount at serve time.
    kind: 'fit_1024' | 'thumb_256' | 'original'
    """
    from urllib.parse import quote

    media = None
    if _looks_like_sha256(sha256):
        media = db.query(MediaModel).filter(MediaModel.sha256 == sha256).first()

    if not media:
        # Not a direct sha256 hit (e.g. a filename or alias). Return a resolver
        # URL so the client still gets something loadable instead of a 404.
        return {
            "url": f"/api/media/by-name/{quote(sha256, safe='')}?kind={kind}",
            "kind": kind,
            "expires_in": 3600,
            "id_or_alias": sha256,
        }

    if kind != "original":
        rendition = db.query(MediaRenditionModel).filter(
            MediaRenditionModel.media_sha256 == sha256,
            MediaRenditionModel.kind == kind
        ).first()

        if rendition:
            return {"url": f"/api/media/render/{sha256}/{kind}", "kind": kind, "expires_in": 3600, "id_or_alias": sha256}

    # Fall back to original
    return {"url": f"/api/media/render/{sha256}", "kind": "original", "expires_in": 3600, "id_or_alias": sha256}


async def _serve_store_media(media: MediaModel, kind: Optional[str], db: Session) -> Response:
    """Serve bytes for a media record from local storage (rendition or original)."""
    storage_key = media.storage_key_original
    if kind and kind not in ("original", ""):
        rendition = db.query(MediaRenditionModel).filter(
            MediaRenditionModel.media_sha256 == media.sha256,
            MediaRenditionModel.kind == kind,
        ).first()
        if rendition:
            storage_key = rendition.storage_key

    file_data = await storage_adapter.get_bytes(
        bucket=media.storage_bucket or "kb-media",
        key=storage_key,
    )
    return Response(
        content=file_data,
        media_type=media.mime or "application/octet-stream",
        headers={
            "Cache-Control": "public, max-age=31536000",
            "Content-Disposition": f'inline; filename="{media.filename or media.sha256}"',
        },
    )


@router.get("/by-name/{ref:path}")
async def serve_media_by_name(
    ref: str,
    kind: Optional[str] = None,
    db: Session = Depends(get_db),
):
    """
    Robust media resolver used by the TiddlyWiki/Markdown converter and the
    frontend. Resolves a reference (sha256, original filename, or alias) to the
    actual bytes, trying each source in order:

        1. media store by sha256
        2. media store by filename (case-insensitive, exact then basename)
        3. media_aliases -> media store
        4. external TiddlyWiki mount (read-only)

    This means a link keeps working whether the file lives in the media store,
    is only addressable by its original filename, or still sits in the external
    wiki images folder.
    """
    import pathlib
    import mimetypes
    import urllib.parse

    ref = urllib.parse.unquote(ref or "").strip()
    if not ref:
        raise HTTPException(status_code=404, detail="Empty media reference")

    # 1. Direct sha256 hit
    if _looks_like_sha256(ref):
        media = db.query(MediaModel).filter(MediaModel.sha256 == ref.lower()).first()
        if media:
            try:
                return await _serve_store_media(media, kind, db)
            except Exception:
                pass  # bytes missing on disk -> try other sources below

    # 2. By filename (exact case-insensitive, then basename)
    media = db.query(MediaModel).filter(
        func.lower(MediaModel.filename) == ref.lower()
    ).first()
    if not media:
        base = ref.split("/")[-1]
        if base != ref:
            media = db.query(MediaModel).filter(
                func.lower(MediaModel.filename) == base.lower()
            ).first()
    if media:
        try:
            return await _serve_store_media(media, kind, db)
        except Exception:
            pass

    # 3. Alias -> sha256 (media_aliases is not an ORM model; query directly)
    try:
        row = db.execute(
            text("SELECT media_sha256 FROM media_aliases WHERE alias = :a LIMIT 1"),
            {"a": ref},
        ).first()
        if row:
            media = db.query(MediaModel).filter(MediaModel.sha256 == row[0]).first()
            if media:
                return await _serve_store_media(media, kind, db)
    except Exception:
        pass

    # 4. External TiddlyWiki mount (read-only)
    external_media_path = pathlib.Path("/app/external_media")
    candidate = external_media_path / ref.split("/")[-1]
    try:
        if (
            candidate.exists()
            and candidate.is_file()
            and str(candidate.resolve()).startswith(str(external_media_path.resolve()))
        ):
            data = candidate.read_bytes()
            mime_type, _ = mimetypes.guess_type(str(candidate))
            return Response(
                content=data,
                media_type=mime_type or "application/octet-stream",
                headers={
                    "Cache-Control": "public, max-age=31536000",
                    "Content-Disposition": f'inline; filename="{candidate.name}"',
                },
            )
    except HTTPException:
        raise
    except Exception:
        pass

    raise HTTPException(status_code=404, detail=f"Media not found: {ref}")


@router.get("/info/{sha256}")
async def get_media_info(
    sha256: str,
    db: Session = Depends(get_db)
):
    """
    Get metadata for a media file.

    Args:
        sha256: SHA256 hash of the media file

    Returns:
        Media metadata and available renditions
    """
    media = db.query(MediaModel).filter(MediaModel.sha256 == sha256).first()

    if not media:
        raise HTTPException(status_code=404, detail="Media not found")

    # Get renditions
    renditions = db.query(MediaRenditionModel).filter(
        MediaRenditionModel.media_sha256 == sha256
    ).all()

    return {
        "sha256": media.sha256,
        "mime": media.mime,
        "size_bytes": media.size_bytes,
        "width": media.width,
        "height": media.height,
        "visibility": media.visibility,
        "created_at": media.created_at.isoformat(),
        "exif": media.exif,
        "ocr_text": media.ocr_text,
        "renditions": [
            {
                "kind": r.kind,
                "width": r.width,
                "height": r.height,
                "size_bytes": r.size_bytes,
                "url": f"/api/media/render/{media.sha256}/{r.kind}"
            }
            for r in renditions
        ]
    }


@router.post("/ocr/{sha256}")
async def trigger_ocr(
    sha256: str,
    background_tasks: BackgroundTasks,
    db: Session = Depends(get_db),
):
    """
    Manually trigger OCR text extraction for a media file.
    Useful for files uploaded before OCR was enabled.
    """
    media = db.query(MediaModel).filter(MediaModel.sha256 == sha256).first()
    if not media:
        raise HTTPException(status_code=404, detail="Media not found")

    if not (media.mime.startswith("image/") or media.mime == "application/pdf"):
        raise HTTPException(status_code=400, detail="OCR only supported for images and PDFs")

    # Read file from storage
    try:
        file_data = await storage_adapter.get_bytes(
            bucket=media.storage_bucket or "kb-media",
            key=media.storage_key_original,
        )
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"Could not read file from storage: {exc}")

    background_tasks.add_task(_run_ocr_background, sha256, file_data, media.mime)

    return {"status": "ocr_triggered", "sha256": sha256}


@router.get("/find-by-filename/{filename}")
async def find_media_by_filename(
    filename: str,
    db: Session = Depends(get_db)
):
    """
    Find media files by original filename.

    Useful for resolving TiddlyWiki relative image paths.

    Args:
        filename: Original filename to search for (case-insensitive)

    Returns:
        List of matching media files with their SHA256 hashes and URLs
    """
    # Case-insensitive search for filename
    matches = db.query(MediaModel).filter(
        MediaModel.filename.ilike(f"%{filename}%")
    ).all()

    if not matches:
        raise HTTPException(status_code=404, detail=f"No media found with filename: {filename}")

    return {
        "query": filename,
        "count": len(matches),
        "results": [
            {
                "sha256": media.sha256,
                "filename": media.filename,
                "mime": media.mime,
                "size_bytes": media.size_bytes,
                "url": f"/api/media/render/{media.sha256}",
                "created_at": media.created_at.isoformat()
            }
            for media in matches
        ]
    }


@router.get("/resolve/{filename}")
async def resolve_media(
    filename: str,
    db: Session = Depends(get_db)
):
    """
    Resolve media file from multiple sources (TiddlyWiki compatibility).

    Search order:
    1. Local media storage (by filename in DB)
    2. External media mount (/external_media for TiddlyWiki images)

    Args:
        filename: Filename to resolve (e.g., "IMG_3940.jpeg")

    Returns:
        Media file with appropriate content type or redirect URL
    """
    import pathlib

    # 1. Try local storage first (uploaded media)
    media = db.query(MediaModel).filter(MediaModel.filename == filename).first()

    if media:
        return {
            "source": "local",
            "url": f"/api/media/render/{media.sha256}",
            "filename": media.filename,
            "mime": media.mime
        }

    # 2. Try external media (TiddlyWiki mount)
    external_media_path = pathlib.Path("/app/external_media")
    external_file = external_media_path / filename

    if external_file.exists() and external_file.is_file():
        return {
            "source": "external",
            "url": f"/api/media/external/{filename}",
            "filename": filename,
            "exists": True
        }

    # 3. Not found anywhere
    raise HTTPException(status_code=404, detail=f"Media not found: {filename}")


@router.get("/external/{filename:path}")
async def serve_external_media(filename: str):
    """
    Serve media files from external mount (TiddlyWiki images).

    Args:
        filename: Path to file in external_media mount

    Returns:
        Media file with appropriate content type
    """
    import pathlib
    import mimetypes

    external_media_path = pathlib.Path("/app/external_media")
    file_path = external_media_path / filename

    # Security: Prevent path traversal
    if not str(file_path.resolve()).startswith(str(external_media_path.resolve())):
        raise HTTPException(status_code=403, detail="Access denied")

    if not file_path.exists() or not file_path.is_file():
        raise HTTPException(status_code=404, detail="File not found")

    # Read file
    try:
        with open(file_path, "rb") as f:
            file_data = f.read()

        # Guess MIME type
        mime_type, _ = mimetypes.guess_type(str(file_path))
        if not mime_type:
            mime_type = "application/octet-stream"

        return Response(
            content=file_data,
            media_type=mime_type,
            headers={
                "Cache-Control": "public, max-age=31536000",
                "Content-Disposition": f'inline; filename="{filename}"'
            }
        )
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Error reading file: {str(e)}")


def _get_extension(mime: str) -> str:
    """Get file extension from MIME type."""
    mime_to_ext = {
        # Images
        'image/jpeg': '.jpg',
        'image/png': '.png',
        'image/webp': '.webp',
        'image/gif': '.gif',
        # Videos
        'video/mp4': '.mp4',
        'video/webm': '.webm',
        'video/quicktime': '.mov',
        # Audio
        'audio/mpeg': '.mp3',
        'audio/wav': '.wav',
        'audio/x-wav': '.wav',
        'audio/x-aiff': '.aif',
        'audio/aiff': '.aiff',
        'audio/flac': '.flac',
        'audio/ogg': '.ogg',
        'audio/aac': '.aac',
        'audio/x-m4a': '.m4a',
        # Documents
        'application/pdf': '.pdf'
    }
    return mime_to_ext.get(mime, '')
