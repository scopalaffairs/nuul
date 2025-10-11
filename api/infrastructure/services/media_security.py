"""
Media Security

Security features for media storage including virus scanning,
content validation, and access control.
"""

import logging
import hashlib
import magic
from typing import Optional, List, Dict, Any, Tuple
from dataclasses import dataclass
from pathlib import Path

from core.exceptions import ValidationError


logger = logging.getLogger(__name__)


@dataclass
class SecurityScanResult:
    """Result of security scanning."""
    is_safe: bool
    threats_detected: List[str]
    scan_time_ms: int
    scanner_version: str
    additional_info: Dict[str, Any]


@dataclass
class ContentValidationResult:
    """Result of content validation."""
    is_valid: bool
    detected_mime: str
    claimed_mime: str
    validation_errors: List[str]
    metadata: Dict[str, Any]


class MediaSecurityScanner:
    """
    Security scanner for uploaded media files.
    
    Provides virus scanning, content validation, and security checks.
    """
    
    # Dangerous file extensions
    DANGEROUS_EXTENSIONS = {
        '.exe', '.bat', '.cmd', '.com', '.pif', '.scr', '.vbs', '.js',
        '.jar', '.app', '.deb', '.pkg', '.dmg', '.msi', '.run', '.bin',
        '.sh', '.bash', '.zsh', '.fish', '.ps1', '.psm1', '.psd1',
        '.pl', '.py', '.rb', '.php', '.jsp', '.asp', '.aspx'
    }
    
    # Allowed MIME types for images
    SAFE_IMAGE_MIMES = {
        'image/jpeg', 'image/png', 'image/gif', 'image/webp',
        'image/bmp', 'image/tiff', 'image/svg+xml'
    }
    
    # Allowed MIME types for documents
    SAFE_DOCUMENT_MIMES = {
        'application/pdf', 'text/plain', 'text/markdown',
        'application/vnd.openxmlformats-officedocument.wordprocessingml.document',
        'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
        'application/vnd.openxmlformats-officedocument.presentationml.presentation'
    }
    
    # Maximum file sizes by type (in bytes)
    MAX_SIZES = {
        'image': 50 * 1024 * 1024,    # 50MB for images
        'document': 100 * 1024 * 1024, # 100MB for documents
        'default': 10 * 1024 * 1024    # 10MB default
    }
    
    def __init__(self, virus_scanning_enabled: bool = True):
        """
        Initialize security scanner.
        
        Args:
            virus_scanning_enabled: Whether to enable virus scanning
        """
        self.virus_scanning_enabled = virus_scanning_enabled
        self._init_virus_scanner()
    
    def _init_virus_scanner(self):
        """Initialize virus scanning engine."""
        if self.virus_scanning_enabled:
            try:
                # In production, this would initialize ClamAV or similar
                # For now, we'll use a stub implementation
                logger.info("🛡️ Virus scanning enabled (stub implementation)")
                self.virus_scanner_available = True
            except Exception as e:
                logger.warning(f"Failed to initialize virus scanner: {e}")
                self.virus_scanner_available = False
        else:
            logger.info("🛡️ Virus scanning disabled")
            self.virus_scanner_available = False
    
    async def scan_file(
        self,
        file_data: bytes,
        filename: str,
        claimed_mime: str
    ) -> SecurityScanResult:
        """
        Perform comprehensive security scan on file.
        
        Args:
            file_data: File content
            filename: Original filename
            claimed_mime: MIME type claimed by client
            
        Returns:
            SecurityScanResult with scan details
        """
        import time
        start_time = time.time()
        
        threats_detected = []
        additional_info = {}
        
        try:
            # 1. File extension check
            self._check_file_extension(filename, threats_detected)
            
            # 2. Content validation
            content_result = self._validate_content(file_data, claimed_mime)
            if not content_result.is_valid:
                threats_detected.extend(content_result.validation_errors)
            additional_info['content_validation'] = content_result
            
            # 3. Size validation
            self._check_file_size(file_data, claimed_mime, threats_detected)
            
            # 4. Magic number validation
            self._check_magic_numbers(file_data, claimed_mime, threats_detected)
            
            # 5. Virus scanning (if enabled)
            if self.virus_scanner_available:
                virus_result = await self._scan_for_viruses(file_data)
                if not virus_result['is_clean']:
                    threats_detected.extend(virus_result['threats'])
                additional_info['virus_scan'] = virus_result
            
            # 6. Embedded content check (only if virus scanning enabled)
            if self.virus_scanner_available:
                self._check_embedded_content(file_data, claimed_mime, threats_detected)
            
            scan_time_ms = int((time.time() - start_time) * 1000)
            
            return SecurityScanResult(
                is_safe=len(threats_detected) == 0,
                threats_detected=threats_detected,
                scan_time_ms=scan_time_ms,
                scanner_version="MediaSecurityScanner-1.0",
                additional_info=additional_info
            )
            
        except Exception as e:
            logger.error(f"Security scan failed: {e}")
            # Fail secure - if scan fails, consider unsafe
            return SecurityScanResult(
                is_safe=False,
                threats_detected=[f"Security scan error: {str(e)}"],
                scan_time_ms=int((time.time() - start_time) * 1000),
                scanner_version="MediaSecurityScanner-1.0",
                additional_info={'error': str(e)}
            )
    
    def _check_file_extension(self, filename: str, threats: List[str]) -> None:
        """Check file extension for dangerous types."""
        if not filename:
            return
        
        file_path = Path(filename.lower())
        
        # Check for dangerous extensions
        if file_path.suffix in self.DANGEROUS_EXTENSIONS:
            threats.append(f"Dangerous file extension: {file_path.suffix}")
        
        # Check for double extensions (e.g., .jpg.exe)
        if len(file_path.suffixes) > 1:
            for suffix in file_path.suffixes:
                if suffix in self.DANGEROUS_EXTENSIONS:
                    threats.append(f"Dangerous extension in filename: {suffix}")
    
    def _validate_content(self, file_data: bytes, claimed_mime: str) -> ContentValidationResult:
        """Validate file content matches claimed MIME type."""
        validation_errors = []
        metadata = {}
        
        try:
            # Detect actual MIME type
            mime_detector = magic.Magic(mime=True)
            detected_mime = mime_detector.from_buffer(file_data)
            
            metadata['detected_mime'] = detected_mime
            metadata['file_size'] = len(file_data)
            
            # Check if detected MIME matches claimed MIME
            if detected_mime != claimed_mime:
                # Allow some common variations
                allowed_variations = {
                    'image/jpg': 'image/jpeg',  # Common mistake
                    'image/jpeg': 'image/jpg',
                    'text/x-python': 'text/plain',  # Python files as text
                    'application/x-empty': 'application/octet-stream'  # Empty files
                }
                
                if not (
                    allowed_variations.get(claimed_mime) == detected_mime or
                    allowed_variations.get(detected_mime) == claimed_mime
                ):
                    validation_errors.append(
                        f"MIME type mismatch: claimed '{claimed_mime}', detected '{detected_mime}'"
                    )
            
            # Check if MIME type is allowed
            all_safe_mimes = self.SAFE_IMAGE_MIMES | self.SAFE_DOCUMENT_MIMES
            if detected_mime not in all_safe_mimes and detected_mime != 'text/plain':
                validation_errors.append(f"MIME type not allowed: {detected_mime}")
            
            return ContentValidationResult(
                is_valid=len(validation_errors) == 0,
                detected_mime=detected_mime,
                claimed_mime=claimed_mime,
                validation_errors=validation_errors,
                metadata=metadata
            )
            
        except Exception as e:
            logger.warning(f"Content validation failed: {e}")
            return ContentValidationResult(
                is_valid=False,
                detected_mime='unknown',
                claimed_mime=claimed_mime,
                validation_errors=[f"Content validation error: {str(e)}"],
                metadata={'error': str(e)}
            )
    
    def _check_file_size(self, file_data: bytes, mime_type: str, threats: List[str]) -> None:
        """Check file size limits."""
        file_size = len(file_data)
        
        # Determine size limit based on MIME type
        if mime_type.startswith('image/'):
            max_size = self.MAX_SIZES['image']
            type_name = 'image'
        elif mime_type in self.SAFE_DOCUMENT_MIMES:
            max_size = self.MAX_SIZES['document']
            type_name = 'document'
        else:
            max_size = self.MAX_SIZES['default']
            type_name = 'file'
        
        if file_size > max_size:
            threats.append(
                f"File too large: {file_size:,} bytes exceeds {max_size:,} byte limit for {type_name}"
            )
        
        # Check for suspiciously small files that claim to be images
        if mime_type.startswith('image/') and file_size < 100:
            threats.append("Suspiciously small image file")
    
    def _check_magic_numbers(self, file_data: bytes, claimed_mime: str, threats: List[str]) -> None:
        """Check file magic numbers for consistency."""
        if not file_data:
            return
        
        # Common file magic numbers
        magic_numbers = {
            b'\xFF\xD8\xFF': 'image/jpeg',
            b'\x89PNG\r\n\x1a\n': 'image/png',
            b'GIF87a': 'image/gif',
            b'GIF89a': 'image/gif',
            b'RIFF': 'image/webp',  # (followed by WEBP later in header)
            b'%PDF': 'application/pdf',
            b'PK\x03\x04': 'application/zip',  # Also used by Office docs
        }
        
        # Check magic numbers
        for magic_bytes, expected_mime in magic_numbers.items():
            if file_data.startswith(magic_bytes):
                # Special handling for WEBP
                if magic_bytes == b'RIFF' and len(file_data) > 12:
                    if b'WEBP' in file_data[8:12]:
                        expected_mime = 'image/webp'
                    else:
                        continue  # Not a WEBP file
                
                # Check consistency
                if claimed_mime.startswith('image/') and expected_mime.startswith('image/'):
                    # Allow different image formats (loose check)
                    pass
                elif claimed_mime != expected_mime:
                    # For Office documents, they use ZIP format
                    if (expected_mime == 'application/zip' and 
                        claimed_mime.startswith('application/vnd.openxmlformats')):
                        pass  # This is expected
                    else:
                        threats.append(
                            f"Magic number mismatch: file appears to be {expected_mime}, "
                            f"but claimed as {claimed_mime}"
                        )
                break
    
    async def _scan_for_viruses(self, file_data: bytes) -> Dict[str, Any]:
        """
        Scan file for viruses.
        
        This is a stub implementation. In production, this would
        integrate with ClamAV or similar antivirus engine.
        """
        # Simulate virus scanning
        await asyncio.sleep(0.01)  # Simulate scan time
        
        # Check for simple virus signatures (demo purposes)
        virus_signatures = [
            b'X5O!P%@AP[4\\PZX54(P^)7CC)7}$EICAR',  # EICAR test signature
            b'<script>',  # Basic script injection
            b'<?php',     # PHP code
        ]
        
        threats = []
        for signature in virus_signatures:
            if signature in file_data:
                threats.append(f"Malicious pattern detected: {signature.decode('utf-8', errors='ignore')}")
        
        return {
            'is_clean': len(threats) == 0,
            'threats': threats,
            'scanner': 'StubVirusScanner',
            'definitions_version': '20241201'
        }
    
    def _check_embedded_content(self, file_data: bytes, mime_type: str, threats: List[str]) -> None:
        """Check for embedded malicious content."""
        
        # Check for script injections in any file type
        script_patterns = [
            b'<script',
            b'javascript:',
            b'vbscript:',
            b'onload=',
            b'onerror=',
            b'onclick=',
        ]
        
        for pattern in script_patterns:
            if pattern in file_data.lower():
                threats.append(f"Potential script injection detected: {pattern.decode('utf-8', errors='ignore')}")
        
        # Check for suspicious metadata in images
        if mime_type.startswith('image/'):
            # Look for embedded PHP, ASP, or other server-side code
            server_code_patterns = [
                b'<?php',
                b'<%',
                b'<\x00?\x00p\x00h\x00p',  # Unicode-encoded PHP
            ]
            
            for pattern in server_code_patterns:
                if pattern in file_data:
                    threats.append("Potential server-side code embedded in image")
                    break


class MediaAccessControl:
    """
    Access control for media files.
    
    Handles visibility-based access control and authorization.
    """
    
    def __init__(self):
        """Initialize access control."""
        self.logger = logging.getLogger(f"{__name__}.MediaAccessControl")
    
    def check_upload_permission(
        self,
        user_id: Optional[str],
        visibility: str,
        file_size: int,
        mime_type: str
    ) -> Tuple[bool, Optional[str]]:
        """
        Check if user has permission to upload file.
        
        Args:
            user_id: User identifier (None for anonymous)
            visibility: Requested visibility level
            file_size: File size in bytes
            mime_type: File MIME type
            
        Returns:
            Tuple of (is_allowed, denial_reason)
        """
        # Anonymous users restrictions
        if not user_id:
            if visibility == 'public':
                return False, "Anonymous users cannot upload public files"
            
            if file_size > 10 * 1024 * 1024:  # 10MB limit for anonymous
                return False, "File too large for anonymous upload"
        
        # Check file type restrictions
        if not self._is_mime_type_allowed(mime_type):
            return False, f"File type not allowed: {mime_type}"
        
        # Organization-level uploads require authentication
        if visibility == 'org' and not user_id:
            return False, "Organization uploads require authentication"
        
        return True, None
    
    def check_access_permission(
        self,
        user_id: Optional[str],
        media_visibility: str,
        media_owner_id: str
    ) -> Tuple[bool, Optional[str]]:
        """
        Check if user can access media.
        
        Args:
            user_id: User identifier (None for anonymous)
            media_visibility: Media visibility level
            media_owner_id: Media owner identifier
            
        Returns:
            Tuple of (is_allowed, denial_reason)
        """
        # Public media is accessible to everyone
        if media_visibility == 'public':
            return True, None
        
        # Private media only accessible to owner
        if media_visibility == 'private':
            if user_id == media_owner_id:
                return True, None
            else:
                return False, "Private media only accessible to owner"
        
        # Organization media accessible to authenticated users
        # In production, this would check organization membership
        if media_visibility == 'org':
            if user_id:
                return True, None
            else:
                return False, "Organization media requires authentication"
        
        return False, f"Unknown visibility level: {media_visibility}"
    
    def _is_mime_type_allowed(self, mime_type: str) -> bool:
        """Check if MIME type is allowed for upload."""
        allowed_mimes = {
            # Images
            'image/jpeg', 'image/png', 'image/gif', 'image/webp',
            'image/bmp', 'image/tiff', 'image/svg+xml',
            
            # Documents
            'application/pdf', 'text/plain', 'text/markdown',
            'application/vnd.openxmlformats-officedocument.wordprocessingml.document',
            'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
            'application/vnd.openxmlformats-officedocument.presentationml.presentation',
            
            # Archives (with restrictions)
            'application/zip', 'application/x-tar', 'application/gzip'
        }
        
        return mime_type in allowed_mimes


class MediaAuditLogger:
    """
    Audit logging for media operations.
    
    Logs all media-related operations for security and compliance.
    """
    
    def __init__(self):
        """Initialize audit logger."""
        self.logger = logging.getLogger('media.audit')
        
        # Configure audit logger with specific format
        if not self.logger.handlers:
            handler = logging.StreamHandler()
            formatter = logging.Formatter(
                '%(asctime)s - AUDIT - %(levelname)s - %(message)s'
            )
            handler.setFormatter(formatter)
            self.logger.addHandler(handler)
            self.logger.setLevel(logging.INFO)
    
    def log_upload(
        self,
        user_id: Optional[str],
        media_id: str,
        filename: str,
        file_size: int,
        mime_type: str,
        visibility: str,
        success: bool,
        error_message: Optional[str] = None
    ):
        """Log media upload attempt."""
        self.logger.info(
            f"UPLOAD - user:{user_id or 'anonymous'} "
            f"media:{media_id} filename:{filename} "
            f"size:{file_size} mime:{mime_type} "
            f"visibility:{visibility} success:{success} "
            f"error:{error_message or 'none'}"
        )
    
    def log_access(
        self,
        user_id: Optional[str],
        media_id: str,
        access_type: str,  # 'view', 'download', 'url_generation'
        success: bool,
        ip_address: Optional[str] = None,
        user_agent: Optional[str] = None
    ):
        """Log media access attempt."""
        self.logger.info(
            f"ACCESS - user:{user_id or 'anonymous'} "
            f"media:{media_id} type:{access_type} "
            f"success:{success} ip:{ip_address or 'unknown'} "
            f"agent:{user_agent or 'unknown'}"
        )
    
    def log_security_event(
        self,
        event_type: str,  # 'virus_detected', 'suspicious_file', 'access_denied'
        user_id: Optional[str],
        details: Dict[str, Any],
        severity: str = 'medium'  # 'low', 'medium', 'high', 'critical'
    ):
        """Log security-related events."""
        self.logger.warning(
            f"SECURITY - type:{event_type} user:{user_id or 'anonymous'} "
            f"severity:{severity} details:{details}"
        )
    
    def log_admin_action(
        self,
        admin_user_id: str,
        action: str,  # 'delete_media', 'change_visibility', 'bulk_operation'
        target_media_id: Optional[str],
        additional_info: Optional[Dict[str, Any]] = None
    ):
        """Log administrative actions."""
        self.logger.info(
            f"ADMIN - admin:{admin_user_id} action:{action} "
            f"target:{target_media_id or 'multiple'} "
            f"info:{additional_info or {}}"
        )


# Factory functions for dependency injection

def create_security_scanner(virus_scanning_enabled: bool = True) -> MediaSecurityScanner:
    """Create media security scanner."""
    return MediaSecurityScanner(virus_scanning_enabled=virus_scanning_enabled)


def create_access_control() -> MediaAccessControl:
    """Create media access control."""
    return MediaAccessControl()


def create_audit_logger() -> MediaAuditLogger:
    """Create media audit logger."""
    return MediaAuditLogger()


# Import asyncio for virus scanning
import asyncio