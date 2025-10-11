"""
Media Domain Entity

Core business entity for media files with content-addressed storage,
renditions, and metadata management.
"""

from dataclasses import dataclass, field
from datetime import datetime
from typing import Dict, List, Optional, Any
from uuid import UUID
import re

from ..value_objects.visibility import Visibility


@dataclass
class Media:
    """
    Core media entity representing a file with content-addressed storage.
    
    Uses SHA256 as primary key for deduplication and content addressing.
    Encapsulates business rules for media files and metadata.
    """
    sha256: str  # Primary key - 64 character hex
    mime: str
    size_bytes: int
    width: Optional[int]
    height: Optional[int]
    storage_bucket: str
    storage_key_original: str
    created_at: datetime
    owner_id: UUID
    visibility: Visibility
    exif: Optional[Dict[str, Any]] = None
    ocr_text: Optional[str] = None
    image_embedding: Optional[List[float]] = None
    renditions: List['MediaRendition'] = field(default_factory=list)

    def __post_init__(self):
        """Enforce business invariants after initialization."""
        self._validate_sha256()
        self._validate_mime_type()
        self._validate_size()
        self._validate_dimensions()
        self._validate_storage_key()
        
    def _validate_sha256(self) -> None:
        """Validate SHA256 hash format."""
        if not self.sha256:
            raise ValueError("SHA256 cannot be empty")
        if len(self.sha256) != 64:
            raise ValueError("SHA256 must be exactly 64 characters")
        if not re.match(r'^[a-f0-9]{64}$', self.sha256.lower()):
            raise ValueError("SHA256 must contain only hexadecimal characters")
            
    def _validate_mime_type(self) -> None:
        """Validate MIME type format."""
        if not self.mime:
            raise ValueError("MIME type cannot be empty")
        if not re.match(r'^[a-z0-9][a-z0-9!#$&\-\^_]*\/[a-z0-9][a-z0-9!#$&\-\^_.]*$', self.mime):
            raise ValueError("Invalid MIME type format")
            
    def _validate_size(self) -> None:
        """Validate file size."""
        if self.size_bytes < 0:
            raise ValueError("File size cannot be negative")
        if self.size_bytes > 200 * 1024 * 1024:  # 200MB default max
            raise ValueError("File size exceeds maximum allowed")
            
    def _validate_dimensions(self) -> None:
        """Validate image dimensions if present."""
        if self.width is not None and self.width <= 0:
            raise ValueError("Width must be positive")
        if self.height is not None and self.height <= 0:
            raise ValueError("Height must be positive")
        
        # Both or neither should be set for images
        if (self.width is None) != (self.height is None):
            if self.is_image():
                raise ValueError("Both width and height must be set for images")
                
    def _validate_storage_key(self) -> None:
        """Validate storage key format."""
        if not self.storage_key_original:
            raise ValueError("Storage key cannot be empty")
        if not re.match(r'^[a-zA-Z0-9/_\-\.]+$', self.storage_key_original):
            raise ValueError("Storage key contains invalid characters")

    def is_image(self) -> bool:
        """Check if this media is an image."""
        return self.mime.startswith('image/')
        
    def is_video(self) -> bool:
        """Check if this media is a video."""
        return self.mime.startswith('video/')
        
    def is_audio(self) -> bool:
        """Check if this media is audio."""
        return self.mime.startswith('audio/')
        
    def is_document(self) -> bool:
        """Check if this media is a document."""
        return self.mime.startswith('application/')

    @property
    def file_extension(self) -> str:
        """Get the appropriate file extension based on MIME type."""
        mime_to_ext = {
            'image/jpeg': '.jpg',
            'image/png': '.png',
            'image/webp': '.webp',
            'image/gif': '.gif',
            'video/mp4': '.mp4',
            'video/webm': '.webm',
            'video/quicktime': '.mov',
            'audio/mpeg': '.mp3',
            'audio/wav': '.wav',
            'audio/flac': '.flac',
            'application/pdf': '.pdf'
        }
        return mime_to_ext.get(self.mime, '')

    @property
    def aspect_ratio(self) -> Optional[float]:
        """Calculate aspect ratio if dimensions are available."""
        if self.width and self.height:
            return self.width / self.height
        return None

    @property
    def size_mb(self) -> float:
        """Get file size in megabytes."""
        return self.size_bytes / (1024 * 1024)

    def has_rendition(self, kind: str) -> bool:
        """Check if a specific rendition exists."""
        return any(r.kind == kind for r in self.renditions)
        
    def get_rendition(self, kind: str) -> Optional['MediaRendition']:
        """Get a specific rendition by kind."""
        return next((r for r in self.renditions if r.kind == kind), None)
        
    def add_rendition(self, rendition: 'MediaRendition') -> None:
        """Add a rendition to this media."""
        if rendition.media_sha256 != self.sha256:
            raise ValueError("Rendition media_sha256 must match this media's SHA256")
        
        # Remove existing rendition of the same kind
        self.renditions = [r for r in self.renditions if r.kind != rendition.kind]
        self.renditions.append(rendition)
        
    def best_rendition_for_width(self, target_width: int) -> Optional['MediaRendition']:
        """Get the best rendition for a target width."""
        if not self.renditions:
            return None
            
        # Filter to renditions with known width
        sized_renditions = [r for r in self.renditions if r.width is not None]
        if not sized_renditions:
            return self.renditions[0]  # Return any available rendition
            
        # Find the smallest rendition that meets or exceeds target width
        suitable = [r for r in sized_renditions if r.width >= target_width]
        if suitable:
            return min(suitable, key=lambda r: r.width)
            
        # If none meet the target, return the largest available
        return max(sized_renditions, key=lambda r: r.width)

    def set_exif_data(self, exif_data: Dict[str, Any], strip_gps: bool = True) -> None:
        """Set EXIF data with optional GPS stripping."""
        if not self.is_image():
            raise ValueError("EXIF data can only be set for images")
            
        cleaned_exif = dict(exif_data)
        
        if strip_gps:
            # Remove GPS-related EXIF tags for privacy
            gps_tags = [
                'GPS GPSLatitude', 'GPS GPSLatitudeRef',
                'GPS GPSLongitude', 'GPS GPSLongitudeRef',
                'GPS GPSAltitude', 'GPS GPSAltitudeRef',
                'GPS GPSTimeStamp', 'GPS GPSDateStamp'
            ]
            for tag in gps_tags:
                cleaned_exif.pop(tag, None)
                
        self.exif = cleaned_exif

    def add_ocr_text(self, text: str) -> None:
        """Add OCR-extracted text."""
        if not text or not text.strip():
            self.ocr_text = None
        else:
            self.ocr_text = text.strip()

    def set_image_embedding(self, embedding: List[float]) -> None:
        """Set image embedding vector."""
        if not self.is_image():
            raise ValueError("Image embedding can only be set for images")
        if not embedding:
            raise ValueError("Embedding cannot be empty")
        self.image_embedding = embedding

    def is_public(self) -> bool:
        """Check if media is publicly accessible."""
        return self.visibility == Visibility.PUBLIC
        
    def is_private(self) -> bool:
        """Check if media is private to owner."""
        return self.visibility == Visibility.PRIVATE
        
    def is_org_visible(self) -> bool:
        """Check if media is visible to organization."""
        return self.visibility == Visibility.ORG

    def can_access(self, user_id: UUID, user_org_id: Optional[UUID] = None) -> bool:
        """Check if a user can access this media."""
        if self.is_public():
            return True
        if self.is_private():
            return user_id == self.owner_id
        if self.is_org_visible() and user_org_id:
            # For now, assume owner belongs to same org if org visibility
            return user_id == self.owner_id or user_org_id is not None
        return False


@dataclass
class MediaRendition:
    """
    Represents a processed version of a media file.
    
    Different renditions provide optimized versions for various use cases
    (thumbnails, web display, etc.).
    """
    id: UUID
    media_sha256: str  # Foreign key to Media
    kind: str  # 'thumb_256', 'fit_1024', 'original'
    storage_bucket: str
    storage_key: str
    width: Optional[int] = None
    height: Optional[int] = None
    size_bytes: Optional[int] = None

    def __post_init__(self):
        """Enforce business invariants after initialization."""
        self._validate_kind()
        self._validate_storage_key()
        self._validate_dimensions()
        
    def _validate_kind(self) -> None:
        """Validate rendition kind."""
        valid_kinds = {'thumb_256', 'fit_1024', 'original'}
        if self.kind not in valid_kinds:
            raise ValueError(f"Invalid rendition kind: {self.kind}. Must be one of {valid_kinds}")
            
    def _validate_storage_key(self) -> None:
        """Validate storage key format."""
        if not self.storage_key:
            raise ValueError("Storage key cannot be empty")
        if not re.match(r'^[a-zA-Z0-9/_\-\.]+$', self.storage_key):
            raise ValueError("Storage key contains invalid characters")
            
    def _validate_dimensions(self) -> None:
        """Validate dimensions if present."""
        if self.width is not None and self.width <= 0:
            raise ValueError("Width must be positive")
        if self.height is not None and self.height <= 0:
            raise ValueError("Height must be positive")

    @property
    def aspect_ratio(self) -> Optional[float]:
        """Calculate aspect ratio if dimensions are available."""
        if self.width and self.height:
            return self.width / self.height
        return None

    @property
    def size_mb(self) -> Optional[float]:
        """Get file size in megabytes."""
        if self.size_bytes is not None:
            return self.size_bytes / (1024 * 1024)
        return None

    def is_thumbnail(self) -> bool:
        """Check if this is a thumbnail rendition."""
        return self.kind == 'thumb_256'
        
    def is_web_optimized(self) -> bool:
        """Check if this is a web-optimized rendition."""
        return self.kind == 'fit_1024'
        
    def is_original(self) -> bool:
        """Check if this is the original file."""
        return self.kind == 'original'

    def matches_dimensions(self, width: int, height: int, tolerance: int = 10) -> bool:
        """Check if rendition dimensions match target within tolerance."""
        if self.width is None or self.height is None:
            return False
        
        width_match = abs(self.width - width) <= tolerance
        height_match = abs(self.height - height) <= tolerance
        return width_match and height_match


# Forward reference resolution for type hints
Media.__annotations__['renditions'] = List[MediaRendition]