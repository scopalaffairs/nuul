"""
Storage Adapters for Media Files

Provides abstraction over different storage backends (S3, Local filesystem)
with consistent interface for storing and retrieving media files.
"""

import asyncio
import os
import shutil
from abc import ABC, abstractmethod
from datetime import datetime, timedelta
from pathlib import Path
from typing import NamedTuple, Optional, Protocol, Union
from urllib.parse import urljoin

import boto3
from botocore.exceptions import ClientError, NoCredentialsError
from botocore.config import Config


class StoredObject(NamedTuple):
    """
    Represents a stored object with metadata.
    """
    bucket: str
    key: str
    size_bytes: int
    last_modified: datetime
    etag: Optional[str] = None
    content_type: Optional[str] = None


class StorageAdapter(Protocol):
    """
    Protocol defining the interface for storage adapters.
    
    All storage backends must implement these methods.
    """

    async def put_bytes(
        self, 
        bucket: str, 
        key: str, 
        data: bytes, 
        content_type: Optional[str] = None,
        metadata: Optional[dict] = None
    ) -> StoredObject:
        """Store bytes data at the given bucket/key location."""
        ...

    async def get_bytes(self, bucket: str, key: str) -> bytes:
        """Retrieve bytes data from the given bucket/key location."""
        ...

    async def exists(self, bucket: str, key: str) -> bool:
        """Check if object exists at the given bucket/key location."""
        ...

    async def delete(self, bucket: str, key: str) -> bool:
        """Delete object at the given bucket/key location. Returns True if deleted."""
        ...

    async def presign_get(
        self, 
        bucket: str, 
        key: str, 
        expires_in: int = 3600
    ) -> str:
        """Generate a presigned URL for GET access to the object."""
        ...

    async def get_object_info(self, bucket: str, key: str) -> Optional[StoredObject]:
        """Get object metadata without downloading the content."""
        ...


class S3StorageAdapter:
    """
    S3-compatible storage adapter using boto3.
    
    Works with AWS S3, MinIO, DigitalOcean Spaces, Cloudflare R2, etc.
    """

    def __init__(
        self,
        endpoint_url: Optional[str] = None,
        region: str = "us-east-1",
        access_key: Optional[str] = None,
        secret_key: Optional[str] = None,
        use_ssl: bool = True
    ):
        """
        Initialize S3 storage adapter.
        
        Args:
            endpoint_url: Custom S3 endpoint (for MinIO, R2, etc.)
            region: AWS region
            access_key: AWS access key ID
            secret_key: AWS secret access key
            use_ssl: Whether to use HTTPS
        """
        self.endpoint_url = endpoint_url
        self.region = region
        self.use_ssl = use_ssl
        
        # Configure boto3 client
        config = Config(
            region_name=region,
            retries={'max_attempts': 3, 'mode': 'adaptive'}
        )
        
        session = boto3.Session()
        
        self.s3_client = session.client(
            's3',
            endpoint_url=endpoint_url,
            aws_access_key_id=access_key,
            aws_secret_access_key=secret_key,
            config=config,
            use_ssl=use_ssl
        )

    async def put_bytes(
        self, 
        bucket: str, 
        key: str, 
        data: bytes, 
        content_type: Optional[str] = None,
        metadata: Optional[dict] = None
    ) -> StoredObject:
        """Store bytes data in S3."""
        try:
            extra_args = {}
            if content_type:
                extra_args['ContentType'] = content_type
            if metadata:
                extra_args['Metadata'] = {k: str(v) for k, v in metadata.items()}

            # Run in thread pool to avoid blocking
            loop = asyncio.get_event_loop()
            await loop.run_in_executor(
                None,
                lambda: self.s3_client.put_object(
                    Bucket=bucket,
                    Key=key,
                    Body=data,
                    **extra_args
                )
            )

            # Get object info to return StoredObject
            info = await self.get_object_info(bucket, key)
            if info:
                return info
            else:
                # Fallback if info retrieval fails
                return StoredObject(
                    bucket=bucket,
                    key=key,
                    size_bytes=len(data),
                    last_modified=datetime.utcnow(),
                    content_type=content_type
                )

        except ClientError as e:
            raise RuntimeError(f"Failed to store object in S3: {e}")

    async def get_bytes(self, bucket: str, key: str) -> bytes:
        """Retrieve bytes data from S3."""
        try:
            loop = asyncio.get_event_loop()
            response = await loop.run_in_executor(
                None,
                lambda: self.s3_client.get_object(Bucket=bucket, Key=key)
            )
            return response['Body'].read()

        except ClientError as e:
            if e.response['Error']['Code'] == 'NoSuchKey':
                raise FileNotFoundError(f"Object not found: s3://{bucket}/{key}")
            raise RuntimeError(f"Failed to retrieve object from S3: {e}")

    async def exists(self, bucket: str, key: str) -> bool:
        """Check if object exists in S3."""
        try:
            loop = asyncio.get_event_loop()
            await loop.run_in_executor(
                None,
                lambda: self.s3_client.head_object(Bucket=bucket, Key=key)
            )
            return True
        except ClientError as e:
            if e.response['Error']['Code'] in ('NoSuchKey', '404'):
                return False
            raise RuntimeError(f"Failed to check object existence in S3: {e}")

    async def delete(self, bucket: str, key: str) -> bool:
        """Delete object from S3."""
        try:
            loop = asyncio.get_event_loop()
            await loop.run_in_executor(
                None,
                lambda: self.s3_client.delete_object(Bucket=bucket, Key=key)
            )
            return True
        except ClientError as e:
            if e.response['Error']['Code'] in ('NoSuchKey', '404'):
                return False
            raise RuntimeError(f"Failed to delete object from S3: {e}")

    async def presign_get(
        self, 
        bucket: str, 
        key: str, 
        expires_in: int = 3600
    ) -> str:
        """Generate presigned URL for S3 object."""
        try:
            loop = asyncio.get_event_loop()
            url = await loop.run_in_executor(
                None,
                lambda: self.s3_client.generate_presigned_url(
                    'get_object',
                    Params={'Bucket': bucket, 'Key': key},
                    ExpiresIn=expires_in
                )
            )
            return url
        except ClientError as e:
            raise RuntimeError(f"Failed to generate presigned URL: {e}")

    async def get_object_info(self, bucket: str, key: str) -> Optional[StoredObject]:
        """Get S3 object metadata."""
        try:
            loop = asyncio.get_event_loop()
            response = await loop.run_in_executor(
                None,
                lambda: self.s3_client.head_object(Bucket=bucket, Key=key)
            )
            
            return StoredObject(
                bucket=bucket,
                key=key,
                size_bytes=response['ContentLength'],
                last_modified=response['LastModified'],
                etag=response.get('ETag', '').strip('"'),
                content_type=response.get('ContentType')
            )
        except ClientError as e:
            if e.response['Error']['Code'] in ('NoSuchKey', '404'):
                return None
            raise RuntimeError(f"Failed to get object info from S3: {e}")


class LocalStorageAdapter:
    """
    Local filesystem storage adapter for development and testing.
    
    Stores files in a local directory structure mimicking S3 buckets.
    """

    def __init__(self, base_path: Union[str, Path] = "/tmp/media_storage"):
        """
        Initialize local storage adapter.
        
        Args:
            base_path: Base directory for storage
        """
        self.base_path = Path(base_path)
        self.base_path.mkdir(parents=True, exist_ok=True)

    def _get_file_path(self, bucket: str, key: str) -> Path:
        """Get full file path for bucket/key combination."""
        bucket_path = self.base_path / bucket
        bucket_path.mkdir(parents=True, exist_ok=True)
        return bucket_path / key

    def _ensure_parent_dir(self, file_path: Path) -> None:
        """Ensure parent directory exists."""
        file_path.parent.mkdir(parents=True, exist_ok=True)

    async def put_bytes(
        self, 
        bucket: str, 
        key: str, 
        data: bytes, 
        content_type: Optional[str] = None,
        metadata: Optional[dict] = None
    ) -> StoredObject:
        """Store bytes data in local filesystem."""
        file_path = self._get_file_path(bucket, key)
        self._ensure_parent_dir(file_path)

        try:
            # Write file atomically
            temp_path = file_path.with_suffix('.tmp')
            temp_path.write_bytes(data)
            temp_path.rename(file_path)

            # Store metadata as extended attributes or separate file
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
            return StoredObject(
                bucket=bucket,
                key=key,
                size_bytes=stat.st_size,
                last_modified=datetime.fromtimestamp(stat.st_mtime),
                content_type=content_type
            )

        except Exception as e:
            raise RuntimeError(f"Failed to store file locally: {e}")

    async def put_file(
        self,
        bucket: str,
        key: str,
        file_path: Union[str, Path],
        content_type: Optional[str] = None,
        metadata: Optional[dict] = None,
    ) -> StoredObject:
        """Store a file already on disk, streaming it into place rather than
        requiring the caller to have already read it into a `bytes` object.

        Sibling of `put_bytes` for path-based callers (e.g. tus-delivered
        uploads) — same atomic-write-then-rename pattern, same `.meta`
        sidecar, same `StoredObject` return shape. Not part of the
        `StorageAdapter` Protocol; `S3StorageAdapter` is confirmed dead code
        (see docs/CLAUDE.md -> "Dead code removed 2026-08-11") so there is no
        second adapter to keep in sync.
        """
        dest_path = self._get_file_path(bucket, key)
        self._ensure_parent_dir(dest_path)

        try:
            temp_path = dest_path.with_suffix('.tmp')
            with open(file_path, 'rb') as src, open(temp_path, 'wb') as dst:
                shutil.copyfileobj(src, dst)
            temp_path.rename(dest_path)

            if metadata or content_type:
                meta_path = dest_path.with_suffix('.meta')
                meta_data = {}
                if content_type:
                    meta_data['content_type'] = content_type
                if metadata:
                    meta_data.update(metadata)

                import json
                meta_path.write_text(json.dumps(meta_data))

            stat = dest_path.stat()
            return StoredObject(
                bucket=bucket,
                key=key,
                size_bytes=stat.st_size,
                last_modified=datetime.fromtimestamp(stat.st_mtime),
                content_type=content_type
            )

        except Exception as e:
            raise RuntimeError(f"Failed to store file locally: {e}")

    async def get_bytes(self, bucket: str, key: str) -> bytes:
        """Retrieve bytes data from local filesystem."""
        file_path = self._get_file_path(bucket, key)
        
        if not file_path.exists():
            raise FileNotFoundError(f"File not found: {file_path}")

        try:
            return file_path.read_bytes()
        except Exception as e:
            raise RuntimeError(f"Failed to read file: {e}")

    async def exists(self, bucket: str, key: str) -> bool:
        """Check if file exists in local filesystem."""
        file_path = self._get_file_path(bucket, key)
        return file_path.exists()

    async def delete(self, bucket: str, key: str) -> bool:
        """Delete file from local filesystem."""
        file_path = self._get_file_path(bucket, key)
        meta_path = file_path.with_suffix('.meta')
        
        if not file_path.exists():
            return False

        try:
            file_path.unlink()
            if meta_path.exists():
                meta_path.unlink()
            return True
        except Exception as e:
            raise RuntimeError(f"Failed to delete file: {e}")

    async def presign_get(
        self, 
        bucket: str, 
        key: str, 
        expires_in: int = 3600
    ) -> str:
        """
        Generate a pseudo-presigned URL for local files.
        
        For local development, this returns a file:// URL or a localhost HTTP URL.
        In production, you'd want to serve these through a web server.
        """
        file_path = self._get_file_path(bucket, key)
        
        if not file_path.exists():
            raise FileNotFoundError(f"File not found: {file_path}")

        # For development, return file:// URL
        # In production, you'd serve through HTTP server
        return f"file://{file_path.absolute()}"

    async def get_object_info(self, bucket: str, key: str) -> Optional[StoredObject]:
        """Get local file metadata."""
        file_path = self._get_file_path(bucket, key)
        
        if not file_path.exists():
            return None

        try:
            stat = file_path.stat()
            
            # Try to read content type from metadata file
            content_type = None
            meta_path = file_path.with_suffix('.meta')
            if meta_path.exists():
                import json
                try:
                    meta_data = json.loads(meta_path.read_text())
                    content_type = meta_data.get('content_type')
                except (json.JSONDecodeError, Exception):
                    pass

            return StoredObject(
                bucket=bucket,
                key=key,
                size_bytes=stat.st_size,
                last_modified=datetime.fromtimestamp(stat.st_mtime),
                content_type=content_type
            )
        except Exception as e:
            raise RuntimeError(f"Failed to get file info: {e}")


def cdn_url(bucket: str, key: str, cdn_base_url: Optional[str] = None) -> Optional[str]:
    """
    Generate CDN URL for public objects.
    
    Args:
        bucket: Storage bucket name
        key: Object key
        cdn_base_url: Base URL for CDN (e.g., https://cdn.example.com)
    
    Returns:
        CDN URL if CDN base URL is configured, None otherwise
    """
    if not cdn_base_url:
        return None
    
    # Ensure CDN base URL ends with /
    if not cdn_base_url.endswith('/'):
        cdn_base_url += '/'
    
    # Construct CDN URL: {cdn_base}/{bucket}/{key}
    return urljoin(cdn_base_url, f"{bucket}/{key}")


def create_storage_adapter(
    backend: str,
    **kwargs
) -> Union[S3StorageAdapter, LocalStorageAdapter]:
    """
    Factory function to create storage adapter based on backend type.
    
    Args:
        backend: 's3' or 'local'
        **kwargs: Additional configuration for the adapter
    
    Returns:
        Configured storage adapter instance
    """
    backend = backend.lower()
    
    if backend == 's3':
        return S3StorageAdapter(**kwargs)
    elif backend == 'local':
        return LocalStorageAdapter(**kwargs)
    else:
        raise ValueError(f"Unsupported storage backend: {backend}")