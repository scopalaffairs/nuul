"""
Media Service for File Ingestion and Processing

Handles file upload, virus scanning, EXIF processing, rendition generation,
and storage coordination.
"""

import hashlib
import io
import json
import mimetypes
import os
from datetime import datetime
from typing import Dict, List, Optional, Tuple, Any, NamedTuple
from uuid import UUID, uuid4

from PIL import Image, ImageOps, ExifTags
from PIL.ExifTags import TAGS, GPSTAGS
from PIL.TiffImagePlugin import IFDRational

from domain.entities.media import Media, MediaRendition
from domain.value_objects.visibility import Visibility
from infrastructure.services.storage_adapters import StorageAdapter


class ScanResult(NamedTuple):
    """Virus scan result."""
    status: str  # 'clean', 'infected', 'skipped'
    engine: str
    details: Optional[str] = None


class ProcessingResult(NamedTuple):
    """Media processing result."""
    media: Media
    renditions_created: List[MediaRendition]
    processing_time_ms: int


class MediaService:
    """
    Service for media file ingestion, processing, and storage.
    
    Handles the complete workflow from file upload to rendition generation.
    """

    def __init__(
        self,
        storage_adapter: StorageAdapter,
        default_bucket: str = "kb-media",
        max_file_size_mb: int = 200,
        allowed_mimes: Optional[List[str]] = None,
        strip_exif: bool = True,
        enable_virus_scan: bool = False
    ):
        """
        Initialize media service.
        
        Args:
            storage_adapter: Storage backend adapter
            default_bucket: Default storage bucket
            max_file_size_mb: Maximum file size in MB
            allowed_mimes: List of allowed MIME types
            strip_exif: Whether to strip GPS EXIF data
            enable_virus_scan: Whether to enable virus scanning
        """
        self.storage = storage_adapter
        self.default_bucket = default_bucket
        self.max_file_size_bytes = max_file_size_mb * 1024 * 1024
        self.strip_exif = strip_exif
        self.enable_virus_scan = enable_virus_scan
        
        # Default allowed MIME types
        # Extended for: Künstler, Software Engineer, Vater, Heilpraktiker, Yogi
        self.allowed_mimes = allowed_mimes or [
            # Images
            'image/jpeg', 'image/png', 'image/webp', 'image/gif',
            # Videos
            'video/mp4', 'video/webm', 'video/quicktime',
            # Audio (extended: mp3, wav, aif, aiff, flac, ogg, aac)
            'audio/mpeg',       # mp3
            'audio/wav',        # wav
            'audio/x-wav',      # wav (alternative)
            'audio/x-aiff',     # aif/aiff
            'audio/aiff',       # aiff (alternative)
            'audio/flac',       # flac
            'audio/ogg',        # ogg
            'audio/aac',        # aac
            'audio/x-m4a',      # m4a
            # Documents
            'application/pdf'
        ]

    async def ingest_file(
        self,
        file_data: bytes,
        filename: str,
        mime_type: str,
        owner_id: UUID,
        visibility: str = "private"
    ) -> ProcessingResult:
        """
        Ingest a file through the complete processing pipeline.
        
        Args:
            file_data: Raw file bytes
            filename: Original filename
            mime_type: MIME type of the file
            owner_id: UUID of the file owner
            visibility: Visibility level ('private', 'org', 'public')
        
        Returns:
            ProcessingResult with media entity and created renditions
        """
        start_time = datetime.now()
        
        # Validate file
        self._validate_file(file_data, mime_type)
        
        # Calculate content hash
        sha256_hash = self._calculate_sha256(file_data)
        
        # Virus scan
        if self.enable_virus_scan:
            scan_result = await self._virus_scan(file_data)
            if scan_result.status == 'infected':
                raise ValueError(f"File failed virus scan: {scan_result.details}")
        
        # Extract metadata
        width, height = None, None
        exif_data = None
        
        if mime_type.startswith('image/'):
            width, height, exif_data = await self._process_image_metadata(
                file_data, strip_gps=self.strip_exif
            )
        
        # Generate storage key
        storage_key = self._generate_storage_key(sha256_hash, 'original')
        
        # Store original file
        await self.storage.put_bytes(
            bucket=self.default_bucket,
            key=storage_key,
            data=file_data,
            content_type=mime_type,
            metadata={
                'original_filename': filename,
                'owner_id': str(owner_id),
                'visibility': visibility
            }
        )
        
        # Create media entity
        media = Media(
            sha256=sha256_hash,
            mime=mime_type,
            size_bytes=len(file_data),
            width=width,
            height=height,
            storage_bucket=self.default_bucket,
            storage_key_original=storage_key,
            created_at=datetime.utcnow(),
            owner_id=owner_id,
            visibility=Visibility.from_string(visibility),
            exif=exif_data
        )
        
        # Generate renditions for images
        renditions = []
        if mime_type.startswith('image/'):
            renditions = await self._generate_image_renditions(
                file_data, sha256_hash, mime_type
            )
            for rendition in renditions:
                media.add_rendition(rendition)
        
        processing_time = (datetime.now() - start_time).total_seconds() * 1000
        
        return ProcessingResult(
            media=media,
            renditions_created=renditions,
            processing_time_ms=int(processing_time)
        )

    async def ingest_file_from_path(
        self,
        file_path: str,
        filename: str,
        mime_type: str,
        owner_id: UUID,
        visibility: str = "private"
    ) -> ProcessingResult:
        """Path-based sibling of ingest_file() for tus-delivered uploads.

        Hashes and stores the original file by streaming from disk — no
        single `bytes` object ever holds the whole file for that path. Image
        metadata/rendition generation is unavoidably bytes-based (PIL decodes
        the whole image in memory regardless of input source) and is the one
        place this function still reads the file fully into memory, exactly
        as `ingest_file` already does — see
        docs/superpowers/specs/2026-09-04-upload-streaming-design.md §4.3.
        Non-image files (video/audio/PDF — typically the larger uploads) never
        have their bytes materialized by this function at all.

        This intentionally duplicates a small amount of `ingest_file`'s
        entity-construction logic rather than delegating to it: delegating
        (`return await self.ingest_file(file_data=<fully-read-bytes>, ...)`)
        would defeat the entire point, since the whole file would then be
        materialized in memory before the streaming hash/store path ever ran.
        """
        start_time = datetime.now()

        file_size = os.path.getsize(file_path)
        if file_size > self.max_file_size_bytes:
            raise ValueError(f"File size exceeds maximum of {self.max_file_size_bytes // (1024*1024)}MB")
        if mime_type not in self.allowed_mimes:
            raise ValueError(f"MIME type {mime_type} not allowed")

        sha256 = hashlib.sha256()
        with open(file_path, "rb") as f:
            while chunk := f.read(1024 * 1024):
                sha256.update(chunk)
        sha256_hash = sha256.hexdigest()

        # Virus scanning is a stub today (`_virus_scan` always returns "clean"
        # / "skipped") and disabled at the singleton level
        # (`enable_virus_scan=False` in routes/media.py) — see
        # docs/superpowers/OPEN-FINDINGS.md. Not wired here: it would need
        # bytes, same limitation `ingest_file` already has if scanning is ever
        # turned on. Guard so this doesn't silently skip a real scan if
        # someone enables it later without revisiting this path.
        if self.enable_virus_scan:
            raise NotImplementedError(
                "ingest_file_from_path does not support virus scanning yet — "
                "enable_virus_scan is currently False everywhere it's constructed"
            )

        width, height = None, None
        exif_data = None
        file_data_for_renditions = None
        if mime_type.startswith('image/'):
            with open(file_path, "rb") as f:
                file_data_for_renditions = f.read()
            width, height, exif_data = await self._process_image_metadata(
                file_data_for_renditions, strip_gps=self.strip_exif
            )

        storage_key = self._generate_storage_key(sha256_hash, 'original')
        await self.storage.put_file(
            bucket=self.default_bucket,
            key=storage_key,
            file_path=file_path,
            content_type=mime_type,
            metadata={
                'original_filename': filename,
                'owner_id': str(owner_id),
                'visibility': visibility
            }
        )

        media = Media(
            sha256=sha256_hash,
            mime=mime_type,
            size_bytes=file_size,
            width=width,
            height=height,
            storage_bucket=self.default_bucket,
            storage_key_original=storage_key,
            created_at=datetime.utcnow(),
            owner_id=owner_id,
            visibility=Visibility.from_string(visibility),
            exif=exif_data
        )

        renditions = []
        if mime_type.startswith('image/') and file_data_for_renditions is not None:
            renditions = await self._generate_image_renditions(
                file_data_for_renditions, sha256_hash, mime_type
            )
            for rendition in renditions:
                media.add_rendition(rendition)

        processing_time = (datetime.now() - start_time).total_seconds() * 1000

        return ProcessingResult(
            media=media,
            renditions_created=renditions,
            processing_time_ms=int(processing_time)
        )

    async def resolve_presigned_url(
        self,
        id_or_alias: str,
        kind: str = 'fit_1024',
        ttl_seconds: int = 900
    ) -> str:
        """
        Resolve a media ID or alias to a presigned URL.
        
        Args:
            id_or_alias: Media SHA256 hash or alias
            kind: Rendition kind ('original', 'fit_1024', 'thumb_256')
            ttl_seconds: URL expiration time in seconds
        
        Returns:
            Presigned URL for the requested media
        """
        # For now, assume id_or_alias is SHA256 hash
        # In production, you'd query the repository to resolve aliases
        sha256_hash = id_or_alias
        
        if kind == 'original':
            storage_key = self._generate_storage_key(sha256_hash, 'original')
        else:
            storage_key = self._generate_storage_key(sha256_hash, kind)
        
        return await self.storage.presign_get(
            bucket=self.default_bucket,
            key=storage_key,
            expires_in=ttl_seconds
        )

    def _validate_file(self, file_data: bytes, mime_type: str) -> None:
        """Validate file size and MIME type."""
        if len(file_data) > self.max_file_size_bytes:
            raise ValueError(f"File size exceeds maximum of {self.max_file_size_bytes // (1024*1024)}MB")
        
        if mime_type not in self.allowed_mimes:
            raise ValueError(f"MIME type {mime_type} not allowed")

    def _calculate_sha256(self, data: bytes) -> str:
        """Calculate SHA256 hash of file data."""
        return hashlib.sha256(data).hexdigest()

    def _generate_storage_key(self, sha256_hash: str, kind: str) -> str:
        """
        Generate storage key for content-addressed storage.
        
        Format: {kind}/{sha[:2]}/{sha}[.{extension}]
        """
        prefix = sha256_hash[:2]
        
        if kind == 'original':
            return f"original/{prefix}/{sha256_hash}"
        else:
            return f"renditions/{kind}/{prefix}/{sha256_hash}"

    async def _virus_scan(self, data: bytes) -> ScanResult:
        """
        Perform virus scan on file data.
        
        This is a stub implementation. In production, you'd integrate
        with ClamAV, VirusTotal, or another scanning service.
        """
        # Stub implementation - always returns clean
        return ScanResult(
            status="skipped",
            engine="stub",
            details="Virus scanning not implemented"
        )

    async def _process_image_metadata(
        self, 
        image_data: bytes, 
        strip_gps: bool = True
    ) -> Tuple[Optional[int], Optional[int], Optional[Dict[str, Any]]]:
        """
        Extract image dimensions and EXIF data.
        
        Args:
            image_data: Raw image bytes
            strip_gps: Whether to remove GPS EXIF data
            
        Returns:
            Tuple of (width, height, exif_dict)
        """
        try:
            with Image.open(io.BytesIO(image_data)) as img:
                # Read EXIF from the ORIGINAL image, before transposing.
                # ImageOps.exif_transpose() returns a copy that is a plain
                # Image.Image, and `_getexif` is defined on JpegImageFile — so
                # reading EXIF after the transpose silently found nothing and
                # every upload recorded exif = NULL. getexif() is the modern
                # API and works on both.
                raw_exif = img.getexif()

                oriented = ImageOps.exif_transpose(img)
                width, height = oriented.size

                exif_data = self._serialize_exif(raw_exif, strip_gps=strip_gps)
                return width, height, exif_data

        except Exception:
            # If image processing fails, return None values
            return None, None, None

    @staticmethod
    def _serialize_exif(raw_exif, strip_gps: bool = True) -> Optional[Dict[str, Any]]:
        """Turn a Pillow Exif mapping into something the JSON column accepts.

        `strip_gps` is the STRIP_EXIF contract: drop GPSInfo entirely, keep the
        rest. It affects the metadata we RECORD — the original file is always
        stored byte-for-byte, so this is not redaction of the image itself.
        """
        if not raw_exif:
            return None

        def jsonable(value):
            if isinstance(value, bytes):
                return value.decode('utf-8', errors='ignore')
            if isinstance(value, IFDRational):
                # IFDRational is not JSON-serializable; a zero denominator is
                # legal in EXIF and would raise on float().
                try:
                    return float(value)
                except (ZeroDivisionError, ValueError):
                    return str(value)
            if isinstance(value, (str, int, float, bool)) or value is None:
                return value
            if isinstance(value, dict):
                return {str(k): jsonable(v) for k, v in value.items()}
            if hasattr(value, '__iter__'):
                try:
                    return [jsonable(v) for v in value]
                except Exception:
                    return str(value)
            return str(value)

        exif_dict: Dict[str, Any] = {}
        for tag_id, value in raw_exif.items():
            tag = TAGS.get(tag_id, tag_id)

            if tag == 'GPSInfo':
                if strip_gps:
                    continue
                # At the top level GPSInfo is a file OFFSET, not the data.
                # get_ifd resolves it to the actual GPS block.
                try:
                    gps = raw_exif.get_ifd(0x8825)
                    value = {GPSTAGS.get(k, str(k)): jsonable(v) for k, v in gps.items()}
                except Exception:
                    value = str(value)
            else:
                value = jsonable(value)

            exif_dict[str(tag)] = value

        return exif_dict or None

    async def _generate_image_renditions(
        self,
        original_data: bytes,
        sha256_hash: str,
        mime_type: str
    ) -> List[MediaRendition]:
        """
        Generate image renditions (thumbnails and web-optimized versions).
        
        Args:
            original_data: Original image bytes
            sha256_hash: SHA256 hash of the original
            mime_type: Original MIME type
            
        Returns:
            List of created MediaRendition objects
        """
        renditions = []
        
        try:
            with Image.open(io.BytesIO(original_data)) as original_img:
                # Apply EXIF orientation
                original_img = ImageOps.exif_transpose(original_img)
                
                # Convert to RGB if necessary (for JPEG output)
                if original_img.mode in ('RGBA', 'LA', 'P'):
                    original_img = original_img.convert('RGB')
                
                # Generate thumbnail (256px max dimension)
                thumb_rendition = await self._create_image_rendition(
                    original_img, sha256_hash, 'thumb_256', 256, quality=85
                )
                if thumb_rendition:
                    renditions.append(thumb_rendition)
                
                # Generate web-optimized version (1024px max dimension)
                # Only if original is larger than 1024px
                max_dim = max(original_img.size)
                if max_dim > 1024:
                    fit_rendition = await self._create_image_rendition(
                        original_img, sha256_hash, 'fit_1024', 1024, quality=90
                    )
                    if fit_rendition:
                        renditions.append(fit_rendition)
        
        except Exception as e:
            # If rendition generation fails, log and continue
            print(f"Failed to generate renditions for {sha256_hash}: {e}")
        
        return renditions

    async def _create_image_rendition(
        self,
        original_img: Image.Image,
        sha256_hash: str,
        kind: str,
        max_dimension: int,
        quality: int = 85
    ) -> Optional[MediaRendition]:
        """
        Create a single image rendition.
        
        Args:
            original_img: PIL Image object
            sha256_hash: SHA256 hash of original
            kind: Rendition kind
            max_dimension: Maximum dimension (width or height)
            quality: JPEG quality (1-100)
            
        Returns:
            MediaRendition object or None if creation failed
        """
        try:
            # Calculate new dimensions maintaining aspect ratio
            width, height = original_img.size
            if max(width, height) <= max_dimension:
                # Image is already smaller than target
                return None
            
            ratio = min(max_dimension / width, max_dimension / height)
            new_width = int(width * ratio)
            new_height = int(height * ratio)
            
            # Resize with high-quality resampling
            resized_img = original_img.resize(
                (new_width, new_height),
                Image.Resampling.LANCZOS
            )
            
            # Save to bytes with optimization
            output_buffer = io.BytesIO()
            save_kwargs = {
                'format': 'JPEG',
                'quality': quality,
                'optimize': True,
                'progressive': True
            }
            
            resized_img.save(output_buffer, **save_kwargs)
            rendition_data = output_buffer.getvalue()
            
            # Generate storage key and store
            storage_key = self._generate_storage_key(sha256_hash, kind)
            await self.storage.put_bytes(
                bucket=self.default_bucket,
                key=storage_key,
                data=rendition_data,
                content_type='image/jpeg',
                metadata={
                    'rendition_kind': kind,
                    'original_sha256': sha256_hash
                }
            )
            
            # Create MediaRendition entity
            return MediaRendition(
                id=uuid4(),
                media_sha256=sha256_hash,
                kind=kind,
                storage_bucket=self.default_bucket,
                storage_key=storage_key,
                width=new_width,
                height=new_height,
                size_bytes=len(rendition_data)
            )
            
        except Exception as e:
            print(f"Failed to create {kind} rendition: {e}")
            return None


def guess_mime_type(filename: str, file_data: Optional[bytes] = None) -> str:
    """
    Guess MIME type from filename and optionally file content.
    
    Args:
        filename: Original filename
        file_data: Optional file content for magic number detection
        
    Returns:
        MIME type string
    """
    # Try to guess from filename
    mime_type, _ = mimetypes.guess_type(filename)
    
    if mime_type:
        return mime_type
    
    # Fallback magic number detection for common types
    if file_data and len(file_data) >= 4:
        # JPEG
        if file_data.startswith(b'\xff\xd8\xff'):
            return 'image/jpeg'
        # PNG
        elif file_data.startswith(b'\x89PNG\r\n\x1a\n'):
            return 'image/png'
        # WebP
        elif file_data[8:12] == b'WEBP':
            return 'image/webp'
        # PDF
        elif file_data.startswith(b'%PDF'):
            return 'application/pdf'
        # MP4
        elif b'ftyp' in file_data[4:12]:
            return 'video/mp4'
    
    # Default fallback
    return 'application/octet-stream'