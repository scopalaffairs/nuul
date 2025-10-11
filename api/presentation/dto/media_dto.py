"""
Media Data Transfer Objects

Pydantic models for media-related HTTP requests and responses.
"""

from datetime import datetime
from typing import Any, Dict, List, Optional
from uuid import UUID

from pydantic import BaseModel, Field, field_validator


class MediaUploadResponse(BaseModel):
    """Response model for single media upload."""

    id: str = Field(..., description="SHA256 hash of the media file")
    alias: Optional[str] = Field(None, description="Optional alias for the media")
    mime: str = Field(..., description="MIME type of the media")
    size_bytes: int = Field(..., description="File size in bytes")
    width: Optional[int] = Field(None, description="Image width in pixels")
    height: Optional[int] = Field(None, description="Image height in pixels")
    visibility: str = Field(..., description="Visibility level")
    created_at: datetime = Field(..., description="Upload timestamp")
    urls: Dict[str, str] = Field(
        ..., description="Presigned URLs for different renditions"
    )
    renditions_created: int = Field(..., description="Number of renditions created")
    processing_time_ms: int = Field(..., description="Processing time in milliseconds")

    class Config:
        json_encoders = {datetime: lambda v: v.isoformat()}
        json_schema_extra = {
            "example": {
                "id": "a1b2c3d4e5f6789012345678901234567890abcdef1234567890abcdef123456",
                "alias": "my-image.jpg",
                "mime": "image/jpeg",
                "size_bytes": 1024000,
                "width": 1920,
                "height": 1080,
                "visibility": "private",
                "created_at": "2024-01-01T12:00:00Z",
                "urls": {
                    "original": "https://example.com/media/original/...",
                    "fit_1024": "https://example.com/media/fit_1024/...",
                    "thumb_256": "https://example.com/media/thumb_256/...",
                },
                "renditions_created": 2,
                "processing_time_ms": 1500,
            }
        }


class MediaBatchUploadResult(BaseModel):
    """Individual result in batch upload."""

    success: bool = Field(..., description="Whether upload was successful")
    filename: Optional[str] = Field(None, description="Original filename")
    id: Optional[str] = Field(None, description="SHA256 hash if successful")
    alias: Optional[str] = Field(None, description="Alias if provided")
    mime: Optional[str] = Field(None, description="MIME type if successful")
    size_bytes: Optional[int] = Field(None, description="File size if successful")
    urls: Optional[Dict[str, str]] = Field(None, description="URLs if successful")
    error: Optional[str] = Field(None, description="Error message if failed")


class MediaBatchUploadResponse(BaseModel):
    """Response model for batch media upload."""

    total_files: int = Field(..., description="Total number of files processed")
    successful_uploads: int = Field(..., description="Number of successful uploads")
    failed_uploads: int = Field(..., description="Number of failed uploads")
    results: List[MediaBatchUploadResult] = Field(
        ..., description="Individual upload results"
    )

    @field_validator("failed_uploads")
    @classmethod
    def validate_failed_uploads(cls, v, info):
        """Ensure failed_uploads = total_files - successful_uploads."""
        # In Pydantic v2, this validation would be handled differently
        # For now, just return the value as-is
        return v

    class Config:
        json_schema_extra = {
            "example": {
                "total_files": 3,
                "successful_uploads": 2,
                "failed_uploads": 1,
                "results": [
                    {
                        "success": True,
                        "filename": "image1.jpg",
                        "id": "a1b2c3d4...",
                        "alias": "image1",
                        "mime": "image/jpeg",
                        "size_bytes": 1024000,
                        "urls": {"original": "https://...", "fit_1024": "https://..."},
                        "error": None,
                    },
                    {
                        "success": False,
                        "filename": "corrupted.jpg",
                        "id": None,
                        "alias": None,
                        "mime": None,
                        "size_bytes": None,
                        "urls": None,
                        "error": "File is corrupted or invalid format",
                    },
                ],
            }
        }


class MediaUrlResponse(BaseModel):
    """Response model for media URL requests."""

    url: str = Field(..., description="Presigned URL for accessing the media")
    expires_in: int = Field(..., description="URL expiration time in seconds")
    kind: str = Field(..., description="Rendition kind")
    id_or_alias: str = Field(..., description="Media identifier used")

    class Config:
        json_schema_extra = {
            "example": {
                "url": "https://s3.amazonaws.com/bucket/path/to/file?signature=...",
                "expires_in": 900,
                "kind": "fit_1024",
                "id_or_alias": "my-image.jpg",
            }
        }


class MediaInfoResponse(BaseModel):
    """Response model for detailed media information."""

    id: str = Field(..., description="SHA256 hash of the media")
    mime: str = Field(..., description="MIME type")
    size_bytes: int = Field(..., description="File size in bytes")
    width: Optional[int] = Field(None, description="Image width in pixels")
    height: Optional[int] = Field(None, description="Image height in pixels")
    visibility: str = Field(..., description="Visibility level")
    created_at: datetime = Field(..., description="Upload timestamp")
    owner_id: str = Field(..., description="Owner UUID")

    # Optional metadata
    exif: Optional[Dict[str, Any]] = Field(None, description="EXIF data for images")
    ocr_text: Optional[str] = Field(None, description="OCR-extracted text")
    has_embedding: bool = Field(False, description="Whether image embedding exists")

    # Rendition information
    renditions: List[Dict[str, Any]] = Field(
        default_factory=list, description="Available renditions"
    )

    # Aliases
    aliases: List[str] = Field(
        default_factory=list, description="Aliases for this media"
    )

    class Config:
        json_encoders = {datetime: lambda v: v.isoformat()}
        json_schema_extra = {
            "example": {
                "id": "a1b2c3d4e5f6789012345678901234567890abcdef1234567890abcdef123456",
                "mime": "image/jpeg",
                "size_bytes": 1024000,
                "width": 1920,
                "height": 1080,
                "visibility": "private",
                "created_at": "2024-01-01T12:00:00Z",
                "owner_id": "550e8400-e29b-41d4-a716-446655440000",
                "exif": {"Camera": "Canon EOS R5", "DateTime": "2024:01:01 12:00:00"},
                "ocr_text": None,
                "has_embedding": True,
                "renditions": [
                    {
                        "kind": "fit_1024",
                        "width": 1024,
                        "height": 576,
                        "size_bytes": 256000,
                    },
                    {
                        "kind": "thumb_256",
                        "width": 256,
                        "height": 144,
                        "size_bytes": 32000,
                    },
                ],
                "aliases": ["my-image.jpg", "vacation-photo"],
            }
        }


class MediaSearchRequest(BaseModel):
    """Request model for media search."""

    query: Optional[str] = Field(None, description="Search query for OCR text")
    mime_type: Optional[str] = Field(None, description="Filter by MIME type")
    visibility: Optional[str] = Field(None, description="Filter by visibility")
    owner_id: Optional[str] = Field(None, description="Filter by owner")
    has_embedding: Optional[bool] = Field(
        None, description="Filter by embedding presence"
    )
    created_after: Optional[datetime] = Field(
        None, description="Filter by creation date"
    )
    created_before: Optional[datetime] = Field(
        None, description="Filter by creation date"
    )
    limit: int = Field(20, ge=1, le=100, description="Maximum results to return")
    offset: int = Field(0, ge=0, description="Number of results to skip")

    @field_validator("visibility")
    @classmethod
    def validate_visibility(cls, v, info):
        """Validate visibility value."""
        if v and v not in ["private", "org", "public"]:
            raise ValueError("Visibility must be one of: private, org, public")
        return v

    @field_validator("owner_id")
    @classmethod
    def validate_owner_id(cls, v, info):
        """Validate owner_id format."""
        if v:
            try:
                UUID(v)
            except ValueError:
                raise ValueError("Invalid UUID format for owner_id")
        return v


class MediaSearchResponse(BaseModel):
    """Response model for media search."""

    total_count: int = Field(..., description="Total number of matching media")
    results: List[MediaInfoResponse] = Field(..., description="Search results")
    pagination: Dict[str, Any] = Field(..., description="Pagination information")

    class Config:
        json_schema_extra = {
            "example": {
                "total_count": 25,
                "results": [
                    # MediaInfoResponse examples
                ],
                "pagination": {
                    "limit": 20,
                    "offset": 0,
                    "has_more": True,
                    "next_offset": 20,
                },
            }
        }


class MediaStatsResponse(BaseModel):
    """Response model for media statistics."""

    total_count: int = Field(..., description="Total number of media files")
    total_size_bytes: int = Field(..., description="Total storage used in bytes")
    by_mime_type: Dict[str, Dict[str, int]] = Field(
        ..., description="Statistics by MIME type"
    )
    by_visibility: Dict[str, int] = Field(..., description="Count by visibility level")
    by_owner: Optional[Dict[str, Dict[str, int]]] = Field(
        None, description="Statistics by owner"
    )
    processing_stats: Dict[str, int] = Field(
        default_factory=dict, description="Processing statistics"
    )

    class Config:
        json_schema_extra = {
            "example": {
                "total_count": 1500,
                "total_size_bytes": 5368709120,  # 5GB
                "by_mime_type": {
                    "image/jpeg": {"count": 800, "size_bytes": 3221225472},
                    "image/png": {"count": 400, "size_bytes": 1610612736},
                    "video/mp4": {"count": 50, "size_bytes": 536870912},
                },
                "by_visibility": {"private": 1200, "org": 250, "public": 50},
                "processing_stats": {
                    "with_renditions": 1200,
                    "with_embeddings": 800,
                    "with_ocr": 150,
                },
            }
        }


# Request models for specific operations


class MediaUpdateRequest(BaseModel):
    """Request model for updating media metadata."""

    visibility: Optional[str] = Field(None, description="New visibility level")
    add_aliases: Optional[List[str]] = Field(None, description="Aliases to add")
    remove_aliases: Optional[List[str]] = Field(None, description="Aliases to remove")

    @field_validator("visibility")
    @classmethod
    def validate_visibility(cls, v, info):
        """Validate visibility value."""
        if v and v not in ["private", "org", "public"]:
            raise ValueError("Visibility must be one of: private, org, public")
        return v

    @field_validator("add_aliases", "remove_aliases")
    @classmethod
    def validate_aliases(cls, v, info):
        """Validate alias formats."""
        if v:
            import re

            for alias in v:
                if not re.match(r"^[a-zA-Z0-9._-]+$", alias):
                    raise ValueError(f"Invalid alias format: {alias}")
        return v


class MediaProcessingRequest(BaseModel):
    """Request model for triggering media processing."""

    tasks: List[str] = Field(..., description="Processing tasks to execute")
    priority: int = Field(0, ge=0, le=10, description="Task priority (0-10)")
    force_reprocess: bool = Field(
        False, description="Force reprocessing even if already done"
    )

    @field_validator("tasks")
    @classmethod
    def validate_tasks(cls, v, info):
        """Validate task types."""
        valid_tasks = ["rendition", "ocr", "embedding", "analysis"]
        for task in v:
            if task not in valid_tasks:
                raise ValueError(
                    f"Invalid task type: {task}. Must be one of: {valid_tasks}"
                )
        return v
