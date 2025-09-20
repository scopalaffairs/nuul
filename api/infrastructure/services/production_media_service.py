"""
Production Media Service

Enhanced media service with virus scanning, comprehensive logging,
background task integration, and production-ready features.
"""

import hashlib
import io
import json
import logging
import mimetypes
from datetime import datetime
from typing import Dict, List, Optional, Tuple, Any, NamedTuple
from uuid import UUID, uuid4

from PIL import Image, ImageOps, ExifTags
from PIL.ExifTags import TAGS, GPSTAGS

from domain.entities.media import Media, MediaRendition
from domain.value_objects.visibility import Visibility
from infrastructure.services.production_storage_adapters import S3StorageAdapter, LocalStorageAdapter
from infrastructure.services.media_security import (
    MediaSecurityScanner, MediaAccessControl, MediaAuditLogger,
    create_security_scanner, create_access_control, create_audit_logger
)


logger = logging.getLogger(__name__)


class ScanResult(NamedTuple):
    """Virus scan result."""
    status: str  # 'clean', 'infected', 'skipped', 'error'
    engine: str
    threat_name: Optional[str] = None
    details: Optional[str] = None


class ProcessingResult(NamedTuple):
    """Media processing result with comprehensive metadata."""
    media: Media
    renditions_created: List[MediaRendition]
    processing_time_ms: int
    scan_result: ScanResult
    warnings: List[str]


class ProductionMediaService:
    """
    Production-ready media service with comprehensive features.
    
    Features:
    - Virus scanning integration
    - Comprehensive logging and monitoring
    - Content-addressed storage with S3
    - Background task integration
    - Error resilience and recovery
    """

    def __init__(
        self,
        storage_adapter,
        settings,
        security_scanner: Optional[MediaSecurityScanner] = None,
        access_control: Optional[MediaAccessControl] = None,
        audit_logger: Optional[MediaAuditLogger] = None
    ):
        """
        Initialize production media service.
        
        Args:
            storage_adapter: Storage backend (S3 or Local)
            settings: Media storage settings
            security_scanner: Security scanner for virus checking
            access_control: Access control manager
            audit_logger: Audit logger for compliance
        """
        self.storage = storage_adapter
        self.settings = settings
        
        # Initialize security components
        self.security_scanner = security_scanner or create_security_scanner(
            virus_scanning_enabled=settings.virus_scanning_enabled
        )
        self.access_control = access_control or create_access_control()
        self.audit_logger = audit_logger or create_audit_logger()
        
        # Cache settings for performance
        self.max_file_size_bytes = settings.max_upload_mb * 1024 * 1024
        self.allowed_mimes = settings.allowed_mimes_list
        self.strip_exif = settings.strip_exif
        self.enable_virus_scan = settings.virus_scanning_enabled
        self.image_quality = settings.image_quality
        self.default_bucket = settings.s3_bucket
        
        # Quality settings for different renditions
        self.quality_settings = {
            'thumb_256': self.image_quality - 10,  # Lower quality for thumbnails
            'fit_1024': self.image_quality,        # Original quality for main renditions
            'original': 100                        # Always max quality for originals
        }
        
        logger.info(
            f"✅ ProductionMediaService initialized: "
            f"backend={settings.storage_backend}, max_size={settings.max_upload_mb}MB, "
            f"virus_scan={settings.virus_scanning_enabled}, strip_exif={settings.strip_exif}"
        )

    async def ingest_file(
        self,
        file_data: bytes,
        filename: str,
        mime_type: str,
        owner_id: UUID,
        visibility: str = "private"
    ) -> ProcessingResult:
        """
        Ingest file through complete production pipeline.
        
        Args:
            file_data: Raw file bytes
            filename: Original filename
            mime_type: MIME type
            owner_id: File owner UUID
            visibility: Visibility level
            
        Returns:
            ProcessingResult with comprehensive metadata
        """
        start_time = datetime.utcnow()
        warnings = []
        
        try:
            # Log upload attempt
            logger.info(
                f"🔄 Media upload started: {filename} ({len(file_data)} bytes, {mime_type}) "
                f"owner={owner_id}, visibility={visibility}"
            )
            
            # Check upload permissions
            can_upload, denial_reason = self.access_control.check_upload_permission(
                user_id=str(owner_id),
                visibility=visibility,
                file_size=len(file_data),
                mime_type=mime_type
            )
            if not can_upload:
                self.audit_logger.log_security_event(
                    event_type='upload_denied',
                    user_id=str(owner_id),
                    details={'reason': denial_reason, 'filename': filename, 'mime_type': mime_type},
                    severity='medium'
                )
                raise ValueError(f"Upload denied: {denial_reason}")
            
            # Calculate content hash early for logging
            sha256_hash = self._calculate_sha256(file_data)
            logger.info(f"📊 Media SHA256: {sha256_hash}")
            
            # Security scan
            security_result = await self.security_scanner.scan_file(
                file_data=file_data,
                filename=filename,
                claimed_mime=mime_type
            )
            
            if not security_result.is_safe:
                # Log security event
                self.audit_logger.log_security_event(
                    event_type='security_scan_failed',
                    user_id=str(owner_id),
                    details={
                        'filename': filename,
                        'sha256': sha256_hash,
                        'threats': security_result.threats_detected,
                        'scan_time_ms': security_result.scan_time_ms
                    },
                    severity='high'
                )
                
                logger.error(f"🚨 Security scan failed for {filename}: {security_result.threats_detected}")
                raise ValueError(f"File failed security scan: {', '.join(security_result.threats_detected)}")
            
            # Legacy scan result for compatibility
            scan_result = ScanResult(
                status='clean' if security_result.is_safe else 'infected',
                engine=security_result.scanner_version,
                threat_name=security_result.threats_detected[0] if security_result.threats_detected else None
            )
            
            # Handle additional_info which can be either dict or ContentValidationResult
            if security_result.additional_info:
                logger.debug(f"🔍 additional_info type: {type(security_result.additional_info)}")
                logger.debug(f"🔍 additional_info content: {security_result.additional_info}")
                
                if hasattr(security_result.additional_info, 'validation_errors'):
                    # ContentValidationResult object
                    if security_result.additional_info.validation_errors:
                        warnings.extend(security_result.additional_info.validation_errors)
                elif isinstance(security_result.additional_info, dict):
                    # Dictionary format
                    content_validation = security_result.additional_info.get('content_validation', {})
                    if hasattr(content_validation, 'validation_errors'):
                        # ContentValidationResult nested in dict
                        if content_validation.validation_errors:
                            warnings.extend(content_validation.validation_errors)
                    elif isinstance(content_validation, dict) and content_validation.get('validation_errors'):
                        # Nested dict format
                        warnings.extend(content_validation['validation_errors'])
            
            logger.info(f"🛡️ Security scan completed: {security_result.scan_time_ms}ms, safe={security_result.is_safe}")
            
            # Extract metadata
            width, height = None, None
            exif_data = None
            
            if mime_type.startswith('image/'):
                try:
                    width, height, exif_data = await self._process_image_metadata(
                        file_data, strip_gps=self.strip_exif
                    )
                    logger.debug(f"Image metadata: {width}x{height}, EXIF: {bool(exif_data)}")
                except Exception as e:
                    warnings.append(f"Image metadata extraction failed: {str(e)}")
                    logger.warning(f"Image metadata extraction failed for {filename}: {e}")
            
            # Generate content-addressed storage key
            storage_key = self._generate_content_addressed_key(sha256_hash, 'original')
            
            # Store original file
            stored_obj = await self.storage.put_bytes(
                key=storage_key,
                data=file_data,
                content_type=mime_type,
                metadata={
                    'original_filename': filename,
                    'owner_id': str(owner_id),
                    'visibility': visibility,
                    'sha256': sha256_hash,
                    'upload_time': start_time.isoformat()
                },
                visibility=visibility
            )
            
            logger.info(f"Original stored: {storage_key}")
            
            # Create media entity
            media = Media(
                sha256=sha256_hash,
                mime=mime_type,
                size_bytes=len(file_data),
                width=width,
                height=height,
                storage_bucket=self.default_bucket,
                storage_key_original=storage_key,
                created_at=start_time,
                owner_id=owner_id,
                visibility=Visibility.from_string(visibility),
                exif=exif_data
            )
            
            # Generate renditions for images
            renditions = []
            if mime_type.startswith('image/') and width and height:
                try:
                    renditions = await self._generate_image_renditions(
                        file_data, sha256_hash, mime_type, width, height
                    )
                    logger.info(f"Generated {len(renditions)} renditions for {sha256_hash}")
                    
                    for rendition in renditions:
                        media.add_rendition(rendition)
                        
                except Exception as e:
                    warnings.append(f"Rendition generation failed: {str(e)}")
                    logger.error(f"Rendition generation failed for {filename}: {e}")
            
            processing_time = (datetime.utcnow() - start_time).total_seconds() * 1000
            
            # Log successful completion
            logger.info(
                f"✅ Media upload completed: {sha256_hash} "
                f"({processing_time:.0f}ms, {len(renditions)} renditions)"
            )
            
            # Audit log successful upload
            self.audit_logger.log_upload(
                user_id=str(owner_id),
                media_id=sha256_hash,
                filename=filename,
                file_size=len(file_data),
                mime_type=mime_type,
                visibility=visibility,
                success=True
            )
            
            return ProcessingResult(
                media=media,
                renditions_created=renditions,
                processing_time_ms=int(processing_time),
                scan_result=scan_result,
                warnings=warnings
            )
            
        except Exception as e:
            processing_time = (datetime.utcnow() - start_time).total_seconds() * 1000
            logger.error(
                f"❌ Media upload failed: {filename} "
                f"({processing_time:.0f}ms) - {str(e)}"
            )
            
            # Audit log failed upload
            self.audit_logger.log_upload(
                user_id=str(owner_id),
                media_id=sha256_hash if 'sha256_hash' in locals() else 'unknown',
                filename=filename,
                file_size=len(file_data),
                mime_type=mime_type,
                visibility=visibility,
                success=False,
                error_message=str(e)
            )
            raise

    async def resolve_presigned_url(
        self,
        id_or_alias: str,
        kind: str = "fit_1024",
        ttl_seconds: int = 900,
        visibility: str = "private",
        user_id: Optional[str] = None,
        media_owner_id: Optional[str] = None
    ) -> str:
        """
        Resolve media ID or alias to presigned URL.
        
        Args:
            id_or_alias: Media SHA256 hash or alias
            kind: Rendition kind
            ttl_seconds: URL expiration
            visibility: Object visibility
            user_id: Requesting user ID (for access control)
            media_owner_id: Media owner ID (for access control)
            
        Returns:
            Presigned URL
        """
        # Check access permissions
        if media_owner_id:
            can_access, denial_reason = self.access_control.check_access_permission(
                user_id=user_id,
                media_visibility=visibility,
                media_owner_id=media_owner_id
            )
            if not can_access:
                self.audit_logger.log_access(
                    user_id=user_id,
                    media_id=id_or_alias,
                    access_type='url_generation',
                    success=False
                )
                self.audit_logger.log_security_event(
                    event_type='access_denied',
                    user_id=user_id,
                    details={'media_id': id_or_alias, 'reason': denial_reason, 'kind': kind},
                    severity='medium'
                )
                raise ValueError(f"Access denied: {denial_reason}")
        
        # Generate storage key (assuming id_or_alias is the SHA256 hash for now)
        storage_key = self._generate_content_addressed_key(id_or_alias, kind)
        
        # Check if object exists
        if not await self.storage.exists(storage_key):
            # Try original if rendition doesn't exist
            if kind != 'original':
                original_key = self._generate_content_addressed_key(id_or_alias, 'original')
                if await self.storage.exists(original_key):
                    storage_key = original_key
                    logger.warning(f"Rendition {kind} not found for {id_or_alias}, using original")
                else:
                    raise FileNotFoundError(f"Media not found: {id_or_alias}")
            else:
                raise FileNotFoundError(f"Media not found: {id_or_alias}")
        
        # Generate presigned URL
        url = await self.storage.presign_get_url(
            key=storage_key,
            expires_in=ttl_seconds,
            visibility=visibility
        )
        
        logger.debug(f"🔗 Presigned URL generated: {id_or_alias}/{kind} (TTL: {ttl_seconds}s)")
        
        # Log successful access
        self.audit_logger.log_access(
            user_id=user_id,
            media_id=id_or_alias,
            access_type='url_generation',
            success=True
        )
        
        return url

    def _validate_file(self, file_data: bytes, mime_type: str, filename: str) -> None:
        """Validate file with comprehensive checks."""
        if not file_data:
            raise ValueError("File data cannot be empty")
        
        if len(file_data) > self.max_file_size_bytes:
            raise ValueError(
                f"File size ({len(file_data)} bytes) exceeds maximum "
                f"of {self.max_file_size_bytes // (1024*1024)}MB"
            )
        
        if mime_type not in self.allowed_mimes:
            raise ValueError(f"MIME type {mime_type} not allowed")
        
        # Additional filename validation
        if not filename or not filename.strip():
            raise ValueError("Filename cannot be empty")
        
        if len(filename) > 255:
            raise ValueError("Filename too long (max 255 characters)")
        
        # Check for suspicious filename patterns
        suspicious_patterns = ['.exe', '.bat', '.cmd', '.scr', '.com']
        filename_lower = filename.lower()
        if any(pattern in filename_lower for pattern in suspicious_patterns):
            raise ValueError(f"Filename contains suspicious extension: {filename}")

    def _calculate_sha256(self, data: bytes) -> str:
        """Calculate SHA256 hash."""
        return hashlib.sha256(data).hexdigest()

    def _generate_content_addressed_key(self, sha256_hash: str, kind: str) -> str:
        """
        Generate content-addressed storage key.
        
        Format:
        - original/{sha[:2]}/{sha}
        - renditions/{kind}/{sha[:2]}/{sha}
        """
        prefix = sha256_hash[:2]
        
        if kind == 'original':
            return f"original/{prefix}/{sha256_hash}"
        else:
            return f"renditions/{kind}/{prefix}/{sha256_hash}"

    async def _virus_scan(self, data: bytes, filename: str) -> ScanResult:
        """
        Perform virus scan on file data.
        
        In production, this would integrate with:
        - ClamAV
        - VirusTotal API
        - AWS GuardDuty
        - Other commercial scanning services
        """
        if not self.enable_virus_scan:
            return ScanResult(
                status="skipped",
                engine="disabled",
                details="Virus scanning disabled"
            )
        
        try:
            # Placeholder for actual virus scanning implementation
            # In production, integrate with your preferred scanning service
            
            # Basic heuristic checks
            suspicious_signatures = [
                b'X5O!P%@AP[4\\PZX54(P^)7CC)7}$EICAR',  # EICAR test signature
                b'TVqQAAMAAAAEAAAA',  # PE header (Windows executable)
            ]
            
            for signature in suspicious_signatures:
                if signature in data:
                    return ScanResult(
                        status="infected",
                        engine="heuristic",
                        threat_name="Test.Signature.Detected",
                        details=f"Suspicious signature found in {filename}"
                    )
            
            # Simulate scan delay
            import asyncio
            await asyncio.sleep(0.1)
            
            return ScanResult(
                status="clean",
                engine="heuristic",
                details="No threats detected"
            )
            
        except Exception as e:
            logger.error(f"Virus scan error for {filename}: {e}")
            return ScanResult(
                status="error",
                engine="heuristic",
                details=str(e)
            )

    async def _process_image_metadata(
        self, 
        image_data: bytes, 
        strip_gps: bool = True
    ) -> Tuple[Optional[int], Optional[int], Optional[Dict[str, Any]]]:
        """Process image metadata with enhanced error handling."""
        try:
            with Image.open(io.BytesIO(image_data)) as img:
                # Apply EXIF orientation
                img = ImageOps.exif_transpose(img)
                width, height = img.size
                
                # Extract and clean EXIF data
                exif_data = None
                if hasattr(img, '_getexif') and img._getexif():
                    exif_dict = {}
                    exif = img._getexif()
                    
                    for tag_id, value in exif.items():
                        tag = TAGS.get(tag_id, tag_id)
                        
                        # Skip GPS data if strip_gps is enabled
                        if strip_gps and tag == 'GPSInfo':
                            continue
                        
                        # Convert complex types to JSON-serializable format
                        try:
                            if isinstance(value, bytes):
                                value = value.decode('utf-8', errors='ignore')
                            elif hasattr(value, '__iter__') and not isinstance(value, str):
                                value = list(value)
                        except:
                            value = str(value)
                        
                        exif_dict[tag] = value
                    
                    if exif_dict:
                        exif_data = exif_dict
                
                return width, height, exif_data
                
        except Exception as e:
            logger.warning(f"Image metadata processing failed: {e}")
            return None, None, None

    async def _generate_image_renditions(
        self,
        original_data: bytes,
        sha256_hash: str,
        mime_type: str,
        original_width: int,
        original_height: int
    ) -> List[MediaRendition]:
        """Generate optimized image renditions."""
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
                    original_img, sha256_hash, 'thumb_256', 256,
                    quality=self.quality_settings['thumb_256']
                )
                if thumb_rendition:
                    renditions.append(thumb_rendition)
                
                # Generate web-optimized version (1024px max dimension)
                max_dim = max(original_width, original_height)
                if max_dim > 1024:
                    fit_rendition = await self._create_image_rendition(
                        original_img, sha256_hash, 'fit_1024', 1024,
                        quality=self.quality_settings['fit_1024']
                    )
                    if fit_rendition:
                        renditions.append(fit_rendition)
        
        except Exception as e:
            logger.error(f"Rendition generation failed for {sha256_hash}: {e}")
            raise
        
        return renditions

    async def _create_image_rendition(
        self,
        original_img: Image.Image,
        sha256_hash: str,
        kind: str,
        max_dimension: int,
        quality: int = 85
    ) -> Optional[MediaRendition]:
        """Create single image rendition with optimized settings."""
        try:
            # Calculate new dimensions
            width, height = original_img.size
            if max(width, height) <= max_dimension:
                return None  # No need to resize
            
            ratio = min(max_dimension / width, max_dimension / height)
            new_width = int(width * ratio)
            new_height = int(height * ratio)
            
            # Resize with high-quality resampling
            resized_img = original_img.resize(
                (new_width, new_height),
                Image.Resampling.LANCZOS
            )
            
            # Save with optimized settings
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
            storage_key = self._generate_content_addressed_key(sha256_hash, kind)
            
            stored_obj = await self.storage.put_bytes(
                key=storage_key,
                data=rendition_data,
                content_type='image/jpeg',
                metadata={
                    'rendition_kind': kind,
                    'original_sha256': sha256_hash,
                    'width': str(new_width),
                    'height': str(new_height)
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
            logger.error(f"Failed to create {kind} rendition for {sha256_hash}: {e}")
            return None


def guess_mime_type(filename: str, file_data: Optional[bytes] = None) -> str:
    """Enhanced MIME type detection."""
    # Try filename first
    mime_type, _ = mimetypes.guess_type(filename)
    
    if mime_type:
        return mime_type
    
    # Magic number detection
    if file_data and len(file_data) >= 12:
        # JPEG
        if file_data.startswith(b'\xff\xd8\xff'):
            return 'image/jpeg'
        # PNG
        elif file_data.startswith(b'\x89PNG\r\n\x1a\n'):
            return 'image/png'
        # WebP
        elif file_data[8:12] == b'WEBP':
            return 'image/webp'
        # GIF
        elif file_data.startswith(b'GIF87a') or file_data.startswith(b'GIF89a'):
            return 'image/gif'
        # PDF
        elif file_data.startswith(b'%PDF'):
            return 'application/pdf'
        # MP4
        elif b'ftyp' in file_data[4:12]:
            return 'video/mp4'
    
    return 'application/octet-stream'