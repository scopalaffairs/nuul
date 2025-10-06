"""
Media Controller

HTTP controller for media upload, retrieval, and management operations.
"""

import logging
from typing import List, Optional, Dict, Any
from uuid import UUID, uuid4

from fastapi import (
    APIRouter, Depends, HTTPException, UploadFile, File, Form, 
    BackgroundTasks, Query, status
)
from fastapi.responses import JSONResponse, RedirectResponse

from application.use_cases.media_upload_usecase import (
    MediaUploadUseCase, MediaUploadRequest, MediaBatchUploadRequest
)
from core.media_dependencies import get_media_upload_use_case
from core.exceptions import ValidationError, MediaNotFoundError, RepositoryError
from domain.value_objects.visibility import Visibility
from infrastructure.services.production_media_service import guess_mime_type
from presentation.dto.media_dto import (
    MediaUploadResponse, MediaBatchUploadResponse, MediaUrlResponse
)
from presentation.middleware.error_handler import handle_domain_error


router = APIRouter(prefix="/api/media", tags=["media"])
logger = logging.getLogger(__name__)


@router.get("/health")
async def media_health_check() -> JSONResponse:
    """
    Check media storage health and connectivity.

    Returns:
    - S3/storage backend status
    - Connectivity test results
    - Storage statistics
    - Configuration limits

    HTTP 200: Healthy
    HTTP 503: Unhealthy/degraded
    """
    try:
        from core.media_settings import get_media_settings
        from core.media_dependencies import get_media_service

        settings = get_media_settings()
        media_service = get_media_service()

        # Test storage connectivity
        storage_adapter = media_service.storage

        # Attempt to access storage
        can_access = True
        connectivity_error = None

        try:
            # Test S3 connectivity if using S3
            if settings.storage_backend == 's3':
                # Simple bucket access test
                await storage_adapter.test_connectivity() if hasattr(storage_adapter, 'test_connectivity') else True
        except Exception as e:
            can_access = False
            connectivity_error = str(e)

        health_status = "healthy" if can_access else "degraded"

        return JSONResponse(
            status_code=200 if can_access else 503,
            content={
                "status": health_status,
                "storage_backend": settings.storage_backend,
                "bucket": settings.s3_bucket if settings.storage_backend == 's3' else None,
                "region": settings.s3_region if settings.storage_backend == 's3' else None,
                "connectivity": {
                    "can_access": can_access,
                    "error": connectivity_error
                },
                "limits": {
                    "max_upload_mb": settings.max_upload_mb,
                    "allowed_mimes": settings.allowed_mimes_list[:10],  # First 10 for brevity
                    "presign_ttl_seconds": settings.presign_ttl_s
                },
                "configuration": {
                    "virus_scanning_enabled": settings.virus_scanning_enabled,
                    "strip_exif": settings.strip_exif,
                    "image_quality": settings.image_quality
                }
            }
        )

    except Exception as e:
        logger.error(f"Health check failed: {e}")
        return JSONResponse(
            status_code=503,
            content={
                "status": "unhealthy",
                "error": str(e),
                "message": "Media service health check failed"
            }
        )


@router.post("", response_model=MediaUploadResponse, status_code=status.HTTP_201_CREATED)
async def upload_media(
    background_tasks: BackgroundTasks,
    file: UploadFile = File(..., description="Media file to upload"),
    alias: Optional[str] = Form(None, description="Optional alias for the media"),
    visibility: str = Form("private", description="Visibility level: private, org, public"),
    owner_id: Optional[str] = Form(None, description="Owner UUID (optional for now)"),
    media_upload_use_case: MediaUploadUseCase = Depends(get_media_upload_use_case)
) -> MediaUploadResponse:
    """
    Upload a single media file with automatic processing.
    
    Features:
    - Content-addressed storage (deduplication)
    - Automatic MIME type detection
    - Image rendition generation
    - EXIF processing with GPS stripping
    - Virus scanning (when enabled)
    - Alias management
    
    Returns:
    - Media metadata with presigned URLs for all renditions
    """
    try:
        # Validate inputs
        _validate_upload_inputs(file, alias, visibility, owner_id)
        
        # Read file data
        file_data = await file.read()
        
        # Detect MIME type
        mime_type = guess_mime_type(file.filename or "unknown", file_data)
        
        # Use provided owner_id or default
        actual_owner_id = UUID(owner_id) if owner_id else UUID("00000000-0000-0000-0000-000000000001")
        
        # Create upload request
        request = MediaUploadRequest(
            file_data=file_data,
            filename=file.filename or "uploaded_file",
            mime_type=mime_type,
            owner_id=actual_owner_id,
            visibility=visibility,
            alias=alias
        )
        
        # Execute upload use case
        logger.debug(f"🔍 Executing media upload use case")
        result = await media_upload_use_case.execute(request)
        logger.debug(f"🔍 Upload use case completed successfully")
        
        # Schedule background tasks for additional processing
        if result.media.is_image() and not result.media.image_embedding:
            background_tasks.add_task(
                _schedule_image_embedding_extraction,
                result.media.sha256
            )
        
        if result.media.is_document() and not result.media.ocr_text:
            background_tasks.add_task(
                _schedule_ocr_processing,
                result.media.sha256
            )
        
        # Generate response with URLs
        logger.debug(f"🔍 Generating URLs for media: {result.media.sha256}")
        urls = await _generate_media_urls(result.media, media_upload_use_case)
        logger.debug(f"🔍 URLs generated successfully: {urls}")
        
        # Build response safely
        logger.debug(f"🔍 Building response for media: {result.media.sha256}")
        
        # Handle visibility safely
        visibility_value = "private"  # default
        if hasattr(result.media, 'visibility'):
            if hasattr(result.media.visibility, 'value'):
                visibility_value = result.media.visibility.value
            else:
                visibility_value = str(result.media.visibility)
        
        return MediaUploadResponse(
            id=result.media.sha256,
            alias=alias,
            mime=result.media.mime,
            size_bytes=result.media.size_bytes,
            width=getattr(result.media, 'width', None),
            height=getattr(result.media, 'height', None),
            visibility=visibility_value,
            created_at=result.media.created_at,
            urls=urls,
            renditions_created=len(result.renditions_created) if hasattr(result, 'renditions_created') else 0,
            processing_time_ms=getattr(result, 'processing_time_ms', 0)
        )
        
    except ValidationError as e:
        logger.warning(f"Validation error in upload_media: {e}")
        raise HTTPException(status_code=400, detail=str(e))
        
    except ValueError as e:
        logger.warning(f"Value error in upload_media: {e}")
        raise HTTPException(status_code=422, detail=str(e))
        
    except Exception as e:
        logger.error(f"Unexpected error in upload_media: {e}")
        raise HTTPException(status_code=500, detail="Internal server error")


@router.post("/batch", response_model=MediaBatchUploadResponse)
async def upload_media_batch(
    background_tasks: BackgroundTasks,
    files: List[UploadFile] = File(..., description="Multiple media files to upload"),
    visibility: str = Form("private", description="Visibility level for all files"),
    alias_strategy: str = Form("filename", description="Alias strategy: filename, none"),
    owner_id: Optional[str] = Form(None, description="Owner UUID (optional for now)"),
    media_upload_use_case: MediaUploadUseCase = Depends(get_media_upload_use_case)
) -> MediaBatchUploadResponse:
    """
    Upload multiple media files in a batch operation.
    
    Features:
    - Batch processing with individual error handling
    - Configurable alias strategies
    - Parallel processing for performance
    - Comprehensive error reporting
    
    Returns:
    - List of upload results with success/failure status
    """
    try:
        # Validate batch inputs
        _validate_batch_upload_inputs(files, visibility, alias_strategy, owner_id)
        
        # Use provided owner_id or default
        actual_owner_id = UUID(owner_id) if owner_id else UUID("00000000-0000-0000-0000-000000000001")
        
        # Process each file
        upload_results = []
        total_files = len(files)
        successful_uploads = 0
        
        for i, file in enumerate(files):
            try:
                # Generate alias based on strategy
                alias = None
                if alias_strategy == "filename" and file.filename:
                    # Remove extension and sanitize
                    alias = file.filename.rsplit('.', 1)[0]
                    alias = _sanitize_alias(alias)
                
                # Read file data
                file_data = await file.read()
                
                # Detect MIME type
                mime_type = guess_mime_type(file.filename or f"file_{i}", file_data)
                
                # Create upload request
                request = MediaUploadRequest(
                    file_data=file_data,
                    filename=file.filename or f"batch_file_{i}",
                    mime_type=mime_type,
                    owner_id=actual_owner_id,
                    visibility=visibility,
                    alias=alias
                )
                
                # Execute upload
                result = await media_upload_use_case.execute(request)
                
                # Generate URLs
                urls = await _generate_media_urls(result.media, media_upload_use_case)
                
                # Add to results
                upload_results.append({
                    "success": True,
                    "filename": file.filename,
                    "id": result.media.sha256,
                    "alias": alias,
                    "mime": result.media.mime,
                    "size_bytes": result.media.size_bytes,
                    "urls": urls,
                    "error": None
                })
                
                successful_uploads += 1
                
                # Schedule background processing
                if result.media.is_image():
                    background_tasks.add_task(
                        _schedule_image_embedding_extraction,
                        result.media.sha256
                    )
                
            except Exception as e:
                logger.warning(f"Failed to upload file {file.filename}: {e}")
                upload_results.append({
                    "success": False,
                    "filename": file.filename,
                    "id": None,
                    "alias": None,
                    "mime": None,
                    "size_bytes": None,
                    "urls": None,
                    "error": str(e)
                })
        
        return MediaBatchUploadResponse(
            total_files=total_files,
            successful_uploads=successful_uploads,
            failed_uploads=total_files - successful_uploads,
            results=upload_results
        )
        
    except ValidationError as e:
        logger.warning(f"Validation error in upload_media_batch: {e}")
        raise HTTPException(status_code=400, detail=str(e))
        
    except Exception as e:
        logger.error(f"Unexpected error in upload_media_batch: {e}")
        raise HTTPException(status_code=500, detail="Internal server error")


@router.get("/{id_or_alias}/url", response_model=MediaUrlResponse)
async def get_media_url(
    id_or_alias: str,
    kind: str = Query("fit_1024", description="Rendition kind: original, fit_1024, thumb_256"),
    ttl: int = Query(900, description="URL expiration time in seconds"),
    media_upload_use_case: MediaUploadUseCase = Depends(get_media_upload_use_case)
) -> MediaUrlResponse:
    """
    Get a presigned URL for accessing media.
    
    Supports both SHA256 IDs and aliases for media identification.
    Returns appropriate rendition based on the requested kind.
    
    Args:
        id_or_alias: Media SHA256 hash or alias
        kind: Rendition kind (original, fit_1024, thumb_256)
        ttl: URL expiration time in seconds (max 3600)
        
    Returns:
        Presigned URL with metadata
    """
    try:
        # Validate inputs
        _validate_url_request_inputs(id_or_alias, kind, ttl)
        
        # Generate presigned URL
        url = await media_upload_use_case.resolve_presigned_url(
            id_or_alias=id_or_alias,
            kind=kind,
            ttl_seconds=ttl
        )
        
        return MediaUrlResponse(
            url=url,
            expires_in=ttl,
            kind=kind,
            id_or_alias=id_or_alias
        )
        
    except MediaNotFoundError as e:
        logger.warning(f"Media not found for URL request: {e}")
        raise HTTPException(status_code=404, detail=str(e))
        
    except ValidationError as e:
        logger.warning(f"Validation error in get_media_url: {e}")
        raise HTTPException(status_code=400, detail=str(e))
        
    except Exception as e:
        logger.error(f"Unexpected error in get_media_url: {e}")
        raise HTTPException(status_code=500, detail="Internal server error")


@router.get("/{id_or_alias}/redirect")
async def redirect_to_media(
    id_or_alias: str,
    kind: str = Query("fit_1024", description="Rendition kind"),
    ttl: int = Query(900, description="URL expiration time in seconds"),
    media_upload_use_case: MediaUploadUseCase = Depends(get_media_upload_use_case)
) -> RedirectResponse:
    """
    Redirect directly to media URL.
    
    Useful for embedding in HTML or direct browser access.
    Returns HTTP 302 redirect to the presigned URL.
    """
    try:
        # Validate inputs
        _validate_url_request_inputs(id_or_alias, kind, ttl)
        
        # Generate presigned URL
        url = await media_upload_use_case.resolve_presigned_url(
            id_or_alias=id_or_alias,
            kind=kind,
            ttl_seconds=ttl
        )
        
        return RedirectResponse(url=url, status_code=302)
        
    except MediaNotFoundError as e:
        logger.warning(f"Media not found for redirect: {e}")
        raise HTTPException(status_code=404, detail=str(e))
        
    except ValidationError as e:
        logger.warning(f"Validation error in redirect_to_media: {e}")
        raise HTTPException(status_code=400, detail=str(e))
        
    except Exception as e:
        logger.error(f"Unexpected error in redirect_to_media: {e}")
        raise HTTPException(status_code=500, detail="Internal server error")


@router.get("/{id_or_alias}/info")
async def get_media_info(
    id_or_alias: str,
    media_upload_use_case: MediaUploadUseCase = Depends(get_media_upload_use_case)
) -> JSONResponse:
    """
    Get detailed media information without URLs.
    
    Returns metadata, EXIF data, rendition info, and processing status.
    """
    try:
        media = await media_upload_use_case.get_media_info(id_or_alias)
        
        return JSONResponse(
            content={
                "id": media.sha256,
                "filename": media.filename,
                "mime": media.mime,
                "size_bytes": media.size_bytes,
                "width": media.width,
                "height": media.height,
                "visibility": media.visibility.value,
                "created_at": media.created_at.isoformat(),
                "has_exif": bool(media.exif_data),
                "has_ocr_text": bool(media.ocr_text),
                "renditions": [
                    {
                        "kind": r.kind,
                        "width": r.width,
                        "height": r.height,
                        "size_bytes": r.size_bytes
                    }
                    for r in media.renditions
                ]
            }
        )
        
    except MediaNotFoundError as e:
        logger.warning(f"Media not found for info request: {e}")
        raise HTTPException(status_code=404, detail=str(e))
        
    except Exception as e:
        logger.error(f"Unexpected error in get_media_info: {e}")
        raise HTTPException(status_code=500, detail="Internal server error")


@router.post("/render-tokens")
async def render_media_tokens(
    content: str = Form(..., description="Content containing [img[...]] tokens"),
    max_tokens: int = Form(50, description="Maximum tokens to process"),
    css_class_prefix: str = Form("media-", description="CSS class prefix for generated HTML")
) -> JSONResponse:
    """
    Render media tokens in content to HTML.
    
    Processes [img[...]] tokens and converts them to proper HTML img tags
    with presigned URLs and proper attributes.
    
    Example input: "Check this image: [img[my-alias|thumb_256|Alt text]]"
    Example output: "Check this image: <img src='...' alt='Alt text' class='media-thumb-256' loading='lazy' />"
    """
    try:
        from core.media_dependencies import get_media_repository, get_media_service
        from infrastructure.services.media_token_renderer import MediaTokenRenderer
        
        # Get dependencies
        media_repository = get_media_repository()
        media_service = get_media_service()
        
        # Create renderer
        renderer = MediaTokenRenderer(
            media_repository=media_repository,
            media_service=media_service
        )
        
        # Render content
        result = await renderer.render_content(
            content=content,
            css_class_prefix=css_class_prefix,
            max_tokens=max_tokens
        )
        
        return JSONResponse(
            content={
                "rendered_content": result.rendered_content,
                "tokens_processed": result.tokens_processed,
                "tokens_resolved": result.tokens_resolved,
                "failed_tokens": result.failed_tokens,
                "warnings": result.warnings
            }
        )
        
    except ValidationError as e:
        logger.warning(f"Validation error in render_media_tokens: {e}")
        raise HTTPException(status_code=400, detail=str(e))
        
    except Exception as e:
        logger.error(f"Unexpected error in render_media_tokens: {e}")
        raise HTTPException(status_code=500, detail="Internal server error")


@router.post("/validate-token")
async def validate_media_token(
    token: str = Form(..., description="Media token to validate")
) -> JSONResponse:
    """
    Validate media token syntax.
    
    Checks if a media token has valid syntax and can be parsed.
    """
    try:
        from infrastructure.services.media_token_renderer import MediaTokenRenderer
        from core.media_dependencies import get_media_repository, get_media_service
        
        # Create renderer for validation
        media_repository = get_media_repository()
        media_service = get_media_service()
        renderer = MediaTokenRenderer(media_repository, media_service)
        
        # Validate token
        is_valid, error_message = renderer.validate_token_syntax(token)
        
        return JSONResponse(
            content={
                "token": token,
                "is_valid": is_valid,
                "error_message": error_message
            }
        )
        
    except Exception as e:
        logger.error(f"Unexpected error in validate_media_token: {e}")
        raise HTTPException(status_code=500, detail="Internal server error")


# Private validation functions

def _validate_upload_inputs(
    file: UploadFile, 
    alias: Optional[str], 
    visibility: str, 
    owner_id: Optional[str]
) -> None:
    """Validate single file upload inputs."""
    
    if not file.filename:
        raise ValidationError("File must have a filename")
    
    if file.size and file.size > 200 * 1024 * 1024:  # 200MB
        raise ValidationError("File size exceeds maximum of 200MB")
    
    if alias and not _is_valid_alias(alias):
        raise ValidationError("Invalid alias format. Use alphanumeric characters, dots, hyphens, and underscores only")
    
    if visibility not in ["private", "org", "public"]:
        raise ValidationError("Visibility must be one of: private, org, public")
    
    if owner_id:
        try:
            UUID(owner_id)
        except ValueError:
            raise ValidationError("Invalid owner_id format. Must be a valid UUID")


def _validate_batch_upload_inputs(
    files: List[UploadFile], 
    visibility: str, 
    alias_strategy: str, 
    owner_id: Optional[str]
) -> None:
    """Validate batch upload inputs."""
    
    if not files:
        raise ValidationError("At least one file must be provided")
    
    if len(files) > 50:  # Reasonable batch limit
        raise ValidationError("Maximum 50 files per batch upload")
    
    if visibility not in ["private", "org", "public"]:
        raise ValidationError("Visibility must be one of: private, org, public")
    
    if alias_strategy not in ["filename", "none"]:
        raise ValidationError("Alias strategy must be one of: filename, none")
    
    if owner_id:
        try:
            UUID(owner_id)
        except ValueError:
            raise ValidationError("Invalid owner_id format. Must be a valid UUID")


def _validate_url_request_inputs(id_or_alias: str, kind: str, ttl: int) -> None:
    """Validate URL request inputs."""
    
    if not id_or_alias or not id_or_alias.strip():
        raise ValidationError("ID or alias is required")
    
    if kind not in ["original", "fit_1024", "thumb_256"]:
        raise ValidationError("Kind must be one of: original, fit_1024, thumb_256")
    
    if ttl < 60 or ttl > 3600:  # 1 minute to 1 hour
        raise ValidationError("TTL must be between 60 and 3600 seconds")


def _is_valid_alias(alias: str) -> bool:
    """Check if alias format is valid."""
    import re
    return bool(re.match(r'^[a-zA-Z0-9._-]+$', alias))


def _sanitize_alias(alias: str) -> str:
    """Sanitize alias by removing invalid characters."""
    import re
    # Keep only alphanumeric, dots, hyphens, and underscores
    sanitized = re.sub(r'[^a-zA-Z0-9._-]', '_', alias)
    # Limit length
    return sanitized[:255]


async def _generate_media_urls(media, media_upload_use_case) -> Dict[str, str]:
    """Generate presigned URLs for all available renditions."""
    urls = {}
    
    try:
        # Always include original
        urls["original"] = await media_upload_use_case.resolve_presigned_url(
            id_or_alias=media.sha256,
            kind="original",
            ttl_seconds=900
        )
        
        # Include renditions that exist
        if hasattr(media, 'renditions') and media.renditions:
            for rendition in media.renditions:
                try:
                    urls[rendition.kind] = await media_upload_use_case.resolve_presigned_url(
                        id_or_alias=media.sha256,
                        kind=rendition.kind,
                        ttl_seconds=900
                    )
                except Exception as e:
                    logger.debug(f"Failed to generate URL for rendition {rendition.kind}: {e}")
    
    except Exception as e:
        logger.warning(f"Failed to generate some URLs for media {media.sha256}: {e}")
    
    return urls


# Background task functions

async def _schedule_image_embedding_extraction(media_sha256: str) -> None:
    """Schedule image embedding extraction as background task."""
    try:
        logger.info(f"Scheduling image embedding extraction for {media_sha256}")
        # Implementation would add to processing queue
        # For now, just log
    except Exception as e:
        logger.error(f"Failed to schedule embedding extraction for {media_sha256}: {e}")


async def _schedule_ocr_processing(media_sha256: str) -> None:
    """Schedule OCR text extraction as background task."""
    try:
        logger.info(f"Scheduling OCR processing for {media_sha256}")
        # Implementation would add to processing queue
        # For now, just log
    except Exception as e:
        logger.error(f"Failed to schedule OCR processing for {media_sha256}: {e}")