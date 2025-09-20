"""
Production Storage Adapters

AWS S3 focused storage adapters with proper error handling,
logging, and production features.
"""

import asyncio
import logging
from datetime import datetime, timedelta
from typing import NamedTuple, Optional, Dict, Any
from urllib.parse import urljoin

import boto3
from botocore.exceptions import ClientError, NoCredentialsError, BotoCoreError
from botocore.config import Config


logger = logging.getLogger(__name__)


class StoredObject(NamedTuple):
    """Represents a stored object with metadata."""
    bucket: str
    key: str
    size_bytes: int
    last_modified: datetime
    etag: Optional[str] = None
    content_type: Optional[str] = None


class S3StorageAdapter:
    """
    Production AWS S3 storage adapter.
    
    Features:
    - Proper error handling and logging
    - Presigned URL generation with CDN support
    - Content-addressed storage patterns
    - Async/await interface
    """

    def __init__(
        self,
        s3_client,
        bucket: str,
        cdn_base_url: Optional[str] = None
    ):
        """
        Initialize S3 storage adapter.
        
        Args:
            s3_client: Configured boto3 S3 client
            bucket: S3 bucket name
            cdn_base_url: Optional CDN base URL for public objects
        """
        self.s3_client = s3_client
        self.bucket = bucket
        self.cdn_base_url = cdn_base_url.rstrip('/') if cdn_base_url else None
        
        logger.info(f"S3StorageAdapter initialized for bucket: {bucket}")
        if self.cdn_base_url:
            logger.info(f"CDN enabled: {self.cdn_base_url}")

    async def put_bytes(
        self, 
        key: str, 
        data: bytes, 
        content_type: Optional[str] = None,
        metadata: Optional[Dict[str, str]] = None,
        visibility: str = "private"
    ) -> StoredObject:
        """
        Store bytes data in S3.
        
        Args:
            key: S3 object key (content-addressed)
            data: Bytes to store
            content_type: MIME type
            metadata: Additional metadata
            visibility: Access level (private/org/public)
            
        Returns:
            StoredObject with metadata
        """
        try:
            # Prepare S3 put parameters
            put_args = {
                'Bucket': self.bucket,
                'Key': key,
                'Body': data,
            }
            
            if content_type:
                put_args['ContentType'] = content_type
            
            # Set ACL based on visibility
            if visibility == "public":
                put_args['ACL'] = 'public-read'
            else:
                put_args['ACL'] = 'private'
            
            # Add metadata
            if metadata:
                put_args['Metadata'] = {k: str(v) for k, v in metadata.items()}
            
            # Add cache control for public objects
            if visibility == "public":
                put_args['CacheControl'] = 'max-age=31536000'  # 1 year
            
            # Store in S3 (run in thread pool to avoid blocking)
            loop = asyncio.get_event_loop()
            response = await loop.run_in_executor(
                None,
                lambda: self.s3_client.put_object(**put_args)
            )
            
            # Log successful upload
            logger.info(
                f"S3 upload successful: {key} ({len(data)} bytes, {content_type})"
            )
            
            return StoredObject(
                bucket=self.bucket,
                key=key,
                size_bytes=len(data),
                last_modified=datetime.utcnow(),
                etag=response.get('ETag', '').strip('"'),
                content_type=content_type
            )
            
        except ClientError as e:
            error_code = e.response['Error']['Code']
            logger.error(f"S3 ClientError storing {key}: {error_code} - {e}")
            raise RuntimeError(f"S3 storage failed: {error_code}")
            
        except Exception as e:
            logger.error(f"Unexpected error storing {key}: {e}")
            raise RuntimeError(f"S3 storage failed: {str(e)}")

    async def get_bytes(self, key: str) -> bytes:
        """
        Retrieve bytes data from S3.
        
        Args:
            key: S3 object key
            
        Returns:
            Object bytes
        """
        try:
            loop = asyncio.get_event_loop()
            response = await loop.run_in_executor(
                None,
                lambda: self.s3_client.get_object(Bucket=self.bucket, Key=key)
            )
            
            data = response['Body'].read()
            logger.debug(f"S3 download successful: {key} ({len(data)} bytes)")
            return data
            
        except ClientError as e:
            error_code = e.response['Error']['Code']
            if error_code == 'NoSuchKey':
                raise FileNotFoundError(f"S3 object not found: {key}")
            logger.error(f"S3 ClientError retrieving {key}: {error_code}")
            raise RuntimeError(f"S3 retrieval failed: {error_code}")
            
        except Exception as e:
            logger.error(f"Unexpected error retrieving {key}: {e}")
            raise RuntimeError(f"S3 retrieval failed: {str(e)}")

    async def exists(self, key: str) -> bool:
        """
        Check if object exists in S3.
        
        Args:
            key: S3 object key
            
        Returns:
            True if object exists
        """
        try:
            loop = asyncio.get_event_loop()
            await loop.run_in_executor(
                None,
                lambda: self.s3_client.head_object(Bucket=self.bucket, Key=key)
            )
            return True
            
        except ClientError as e:
            error_code = e.response['Error']['Code']
            if error_code in ('NoSuchKey', '404'):
                return False
            logger.error(f"S3 error checking existence of {key}: {error_code}")
            raise RuntimeError(f"S3 existence check failed: {error_code}")
            
        except Exception as e:
            logger.error(f"Unexpected error checking {key}: {e}")
            return False

    async def delete(self, key: str) -> bool:
        """
        Delete object from S3.
        
        Args:
            key: S3 object key
            
        Returns:
            True if object was deleted
        """
        try:
            loop = asyncio.get_event_loop()
            await loop.run_in_executor(
                None,
                lambda: self.s3_client.delete_object(Bucket=self.bucket, Key=key)
            )
            
            logger.info(f"S3 delete successful: {key}")
            return True
            
        except ClientError as e:
            error_code = e.response['Error']['Code']
            if error_code in ('NoSuchKey', '404'):
                logger.warning(f"S3 delete - object not found: {key}")
                return False
            logger.error(f"S3 error deleting {key}: {error_code}")
            raise RuntimeError(f"S3 delete failed: {error_code}")
            
        except Exception as e:
            logger.error(f"Unexpected error deleting {key}: {e}")
            raise RuntimeError(f"S3 delete failed: {str(e)}")

    async def presign_get_url(
        self, 
        key: str, 
        expires_in: int = 900,
        visibility: str = "private"
    ) -> str:
        """
        Generate presigned URL for S3 object.
        
        Args:
            key: S3 object key
            expires_in: URL expiration time in seconds
            visibility: Object visibility level
            
        Returns:
            Presigned URL or CDN URL for public objects
        """
        try:
            # For public objects with CDN, return CDN URL
            if visibility == "public" and self.cdn_base_url:
                cdn_url = f"{self.cdn_base_url}/{key}"
                logger.debug(f"Returning CDN URL for public object: {cdn_url}")
                return cdn_url
            
            # Generate presigned URL for private/org objects
            loop = asyncio.get_event_loop()
            url = await loop.run_in_executor(
                None,
                lambda: self.s3_client.generate_presigned_url(
                    'get_object',
                    Params={'Bucket': self.bucket, 'Key': key},
                    ExpiresIn=expires_in
                )
            )
            
            logger.debug(f"Generated presigned URL for {key} (expires in {expires_in}s)")
            return url
            
        except ClientError as e:
            error_code = e.response['Error']['Code']
            logger.error(f"S3 error generating presigned URL for {key}: {error_code}")
            raise RuntimeError(f"Presigned URL generation failed: {error_code}")
            
        except Exception as e:
            logger.error(f"Unexpected error generating presigned URL for {key}: {e}")
            raise RuntimeError(f"Presigned URL generation failed: {str(e)}")

    async def get_object_info(self, key: str) -> Optional[StoredObject]:
        """
        Get S3 object metadata without downloading content.
        
        Args:
            key: S3 object key
            
        Returns:
            StoredObject with metadata or None if not found
        """
        try:
            loop = asyncio.get_event_loop()
            response = await loop.run_in_executor(
                None,
                lambda: self.s3_client.head_object(Bucket=self.bucket, Key=key)
            )
            
            return StoredObject(
                bucket=self.bucket,
                key=key,
                size_bytes=response['ContentLength'],
                last_modified=response['LastModified'],
                etag=response.get('ETag', '').strip('"'),
                content_type=response.get('ContentType')
            )
            
        except ClientError as e:
            error_code = e.response['Error']['Code']
            if error_code in ('NoSuchKey', '404'):
                return None
            logger.error(f"S3 error getting info for {key}: {error_code}")
            raise RuntimeError(f"S3 info retrieval failed: {error_code}")
            
        except Exception as e:
            logger.error(f"Unexpected error getting info for {key}: {e}")
            return None

    def get_public_url(self, key: str) -> Optional[str]:
        """
        Get public URL for object (CDN or S3 public URL).
        
        Args:
            key: S3 object key
            
        Returns:
            Public URL if available
        """
        if self.cdn_base_url:
            return f"{self.cdn_base_url}/{key}"
        
        # Return S3 public URL (only works if object is public)
        return f"https://{self.bucket}.s3.amazonaws.com/{key}"


class LocalStorageAdapter:
    """
    Local filesystem storage adapter for development.
    
    Mimics S3 behavior for development and testing.
    """

    def __init__(self, base_path: str = "/tmp/media_storage"):
        """
        Initialize local storage adapter.
        
        Args:
            base_path: Base directory for storage
        """
        import os
        from pathlib import Path
        
        self.base_path = Path(base_path)
        self.base_path.mkdir(parents=True, exist_ok=True)
        
        logger.info(f"LocalStorageAdapter initialized: {self.base_path}")

    def _get_file_path(self, key: str) -> "Path":
        """Get full file path for key."""
        from pathlib import Path
        file_path = self.base_path / key
        file_path.parent.mkdir(parents=True, exist_ok=True)
        return file_path

    async def put_bytes(
        self, 
        key: str, 
        data: bytes, 
        content_type: Optional[str] = None,
        metadata: Optional[Dict[str, str]] = None,
        visibility: str = "private"
    ) -> StoredObject:
        """Store bytes in local filesystem."""
        file_path = self._get_file_path(key)
        
        try:
            # Write file atomically
            temp_path = file_path.with_suffix('.tmp')
            temp_path.write_bytes(data)
            temp_path.rename(file_path)
            
            # Store metadata if provided
            if metadata or content_type:
                meta_path = file_path.with_suffix('.meta')
                meta_data = {}
                if content_type:
                    meta_data['content_type'] = content_type
                if metadata:
                    meta_data.update(metadata)
                
                import json
                meta_path.write_text(json.dumps(meta_data))
            
            stat = file_path.stat()
            logger.debug(f"Local storage: {key} ({len(data)} bytes)")
            
            return StoredObject(
                bucket="local",
                key=key,
                size_bytes=stat.st_size,
                last_modified=datetime.fromtimestamp(stat.st_mtime),
                content_type=content_type
            )
            
        except Exception as e:
            logger.error(f"Local storage error for {key}: {e}")
            raise RuntimeError(f"Local storage failed: {e}")

    async def get_bytes(self, key: str) -> bytes:
        """Retrieve bytes from local filesystem."""
        file_path = self._get_file_path(key)
        
        if not file_path.exists():
            raise FileNotFoundError(f"Local file not found: {key}")
        
        try:
            return file_path.read_bytes()
        except Exception as e:
            logger.error(f"Local read error for {key}: {e}")
            raise RuntimeError(f"Local read failed: {e}")

    async def exists(self, key: str) -> bool:
        """Check if file exists locally."""
        file_path = self._get_file_path(key)
        return file_path.exists()

    async def delete(self, key: str) -> bool:
        """Delete file from local filesystem."""
        file_path = self._get_file_path(key)
        meta_path = file_path.with_suffix('.meta')
        
        if not file_path.exists():
            return False
        
        try:
            file_path.unlink()
            if meta_path.exists():
                meta_path.unlink()
            logger.debug(f"Local delete: {key}")
            return True
        except Exception as e:
            logger.error(f"Local delete error for {key}: {e}")
            raise RuntimeError(f"Local delete failed: {e}")

    async def presign_get_url(
        self, 
        key: str, 
        expires_in: int = 900,
        visibility: str = "private"
    ) -> str:
        """Generate file:// URL for local development."""
        file_path = self._get_file_path(key)
        
        if not file_path.exists():
            raise FileNotFoundError(f"Local file not found: {key}")
        
        # For development, return file:// URL
        return f"file://{file_path.absolute()}"

    async def get_object_info(self, key: str) -> Optional[StoredObject]:
        """Get local file metadata."""
        file_path = self._get_file_path(key)
        
        if not file_path.exists():
            return None
        
        try:
            stat = file_path.stat()
            
            # Try to read content type from metadata
            content_type = None
            meta_path = file_path.with_suffix('.meta')
            if meta_path.exists():
                import json
                try:
                    meta_data = json.loads(meta_path.read_text())
                    content_type = meta_data.get('content_type')
                except:
                    pass
            
            return StoredObject(
                bucket="local",
                key=key,
                size_bytes=stat.st_size,
                last_modified=datetime.fromtimestamp(stat.st_mtime),
                content_type=content_type
            )
            
        except Exception as e:
            logger.error(f"Local info error for {key}: {e}")
            return None