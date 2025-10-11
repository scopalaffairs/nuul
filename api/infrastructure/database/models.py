"""
Database Models for Media System

SQLAlchemy models for media, renditions, and aliases.
"""

from datetime import datetime
from typing import List, Optional, Dict, Any
from uuid import uuid4

from sqlalchemy import (
    Column, DateTime, Integer, String, Text, Boolean, Float,
    ForeignKey, Index, CheckConstraint, JSON
)
from sqlalchemy.dialects.postgresql import UUID, ARRAY
from sqlalchemy.ext.declarative import declarative_base
from sqlalchemy.orm import relationship, Mapped, mapped_column

from models import Base  # Use existing Base from main models


class MediaModel(Base):
    """
    Media model for content-addressed file storage.
    
    Uses SHA256 as primary key for deduplication and content addressing.
    """
    __tablename__ = "media"

    # Primary key is SHA256 hash
    sha256: Mapped[str] = mapped_column(String(64), primary_key=True)
    
    # File metadata
    mime: Mapped[str] = mapped_column(String(100), nullable=False)
    size_bytes: Mapped[int] = mapped_column(Integer, nullable=False)
    width: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    height: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    
    # Storage information
    storage_bucket: Mapped[str] = mapped_column(String(255), nullable=False)
    storage_key_original: Mapped[str] = mapped_column(String(512), nullable=False)
    
    # Timestamps and ownership
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow, nullable=False)
    owner_id: Mapped[UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    visibility: Mapped[str] = mapped_column(String(20), nullable=False, default="private")
    
    # Optional metadata
    exif: Mapped[Optional[Dict[str, Any]]] = mapped_column(JSON, nullable=True)
    ocr_text: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    image_embedding: Mapped[Optional[List[float]]] = mapped_column(ARRAY(Float), nullable=True)
    
    # Relationships
    renditions: Mapped[List["MediaRenditionModel"]] = relationship(
        "MediaRenditionModel", 
        back_populates="media",
        cascade="all, delete-orphan"
    )
    aliases: Mapped[List["MediaAliasModel"]] = relationship(
        "MediaAliasModel",
        back_populates="media",
        cascade="all, delete-orphan"
    )

    # Constraints
    __table_args__ = (
        CheckConstraint('size_bytes >= 0', name='media_size_positive'),
        CheckConstraint('width IS NULL OR width > 0', name='media_width_positive'),
        CheckConstraint('height IS NULL OR height > 0', name='media_height_positive'),
        CheckConstraint("visibility IN ('private', 'org', 'public')", name='media_visibility_valid'),
        CheckConstraint("mime ~ '^[a-z0-9][a-z0-9!#$&\\-\\^_]*/[a-z0-9][a-z0-9!#$&\\-\\^_.]*$'", name='media_mime_valid'),
        Index('idx_media_owner_created', 'owner_id', 'created_at'),
        Index('idx_media_mime', 'mime'),
        Index('idx_media_visibility', 'visibility'),
        Index('idx_media_size', 'size_bytes'),
        Index('idx_media_dimensions', 'width', 'height'),
        Index('idx_media_ocr_text', 'ocr_text'),  # For text search
    )


class MediaRenditionModel(Base):
    """
    Media rendition model for processed versions of media files.
    
    Stores different sizes/formats (thumbnails, web-optimized, etc.)
    """
    __tablename__ = "media_renditions"

    id: Mapped[UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid4)
    media_sha256: Mapped[str] = mapped_column(
        String(64), 
        ForeignKey("media.sha256", ondelete="CASCADE"),
        nullable=False
    )
    
    # Rendition type
    kind: Mapped[str] = mapped_column(String(50), nullable=False)
    
    # Storage information
    storage_bucket: Mapped[str] = mapped_column(String(255), nullable=False)
    storage_key: Mapped[str] = mapped_column(String(512), nullable=False)
    
    # Optional dimensions and size
    width: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    height: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    size_bytes: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    
    # Relationships
    media: Mapped["MediaModel"] = relationship("MediaModel", back_populates="renditions")

    # Constraints
    __table_args__ = (
        CheckConstraint("kind IN ('thumb_256', 'fit_1024', 'original')", name='rendition_kind_valid'),
        CheckConstraint('width IS NULL OR width > 0', name='rendition_width_positive'),
        CheckConstraint('height IS NULL OR height > 0', name='rendition_height_positive'),
        CheckConstraint('size_bytes IS NULL OR size_bytes >= 0', name='rendition_size_positive'),
        Index('idx_rendition_media_kind', 'media_sha256', 'kind'),
        Index('idx_rendition_kind', 'kind'),
        # Unique constraint for media+kind combination
        Index('idx_rendition_unique', 'media_sha256', 'kind', unique=True),
    )


class MediaAliasModel(Base):
    """
    Media alias model for user-friendly names.
    
    Allows accessing media by memorable names instead of SHA256 hashes.
    """
    __tablename__ = "media_aliases"

    alias: Mapped[str] = mapped_column(String(255), primary_key=True)
    media_sha256: Mapped[str] = mapped_column(
        String(64),
        ForeignKey("media.sha256", ondelete="CASCADE"),
        nullable=False
    )
    
    # Relationships
    media: Mapped["MediaModel"] = relationship("MediaModel", back_populates="aliases")

    # Constraints
    __table_args__ = (
        # Case-insensitive unique constraint on alias
        Index('idx_alias_unique_lower', 'alias', unique=True, postgresql_where="alias IS NOT NULL"),
        Index('idx_alias_media', 'media_sha256'),
        CheckConstraint("alias ~ '^[a-zA-Z0-9._-]+$'", name='alias_format_valid'),
        CheckConstraint('length(alias) >= 1 AND length(alias) <= 255', name='alias_length_valid'),
    )


# Vector storage model for future image similarity search
class MediaEmbeddingModel(Base):
    """
    Media embedding model for vector similarity search.
    
    Separate table for embeddings to optimize vector operations.
    """
    __tablename__ = "media_embeddings"

    media_sha256: Mapped[str] = mapped_column(
        String(64),
        ForeignKey("media.sha256", ondelete="CASCADE"),
        primary_key=True
    )
    
    # Vector embedding (would use pgvector in production)
    embedding: Mapped[List[float]] = mapped_column(ARRAY(Float), nullable=False)
    model_name: Mapped[str] = mapped_column(String(100), nullable=False, default="clip-vit-base-patch32")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow, nullable=False)
    
    # Relationships
    media: Mapped["MediaModel"] = relationship("MediaModel")

    # Constraints
    __table_args__ = (
        Index('idx_embedding_model', 'model_name'),
        Index('idx_embedding_created', 'created_at'),
        # In production, would add vector similarity index:
        # Index('idx_embedding_vector', 'embedding', postgresql_using='ivfflat', postgresql_ops={'embedding': 'vector_cosine_ops'}),
    )


# Optional: Media access log for analytics
class MediaAccessLogModel(Base):
    """
    Media access log for analytics and monitoring.
    
    Tracks when and how media files are accessed.
    """
    __tablename__ = "media_access_log"

    id: Mapped[UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid4)
    media_sha256: Mapped[str] = mapped_column(
        String(64),
        ForeignKey("media.sha256", ondelete="CASCADE"),
        nullable=False
    )
    
    # Access information
    accessed_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow, nullable=False)
    access_type: Mapped[str] = mapped_column(String(50), nullable=False)  # 'view', 'download', 'embed'
    rendition_kind: Mapped[Optional[str]] = mapped_column(String(50), nullable=True)
    
    # Client information
    user_agent: Mapped[Optional[str]] = mapped_column(String(512), nullable=True)
    ip_address: Mapped[Optional[str]] = mapped_column(String(45), nullable=True)  # IPv6 compatible
    referer: Mapped[Optional[str]] = mapped_column(String(512), nullable=True)
    
    # Relationships
    media: Mapped["MediaModel"] = relationship("MediaModel")

    # Constraints
    __table_args__ = (
        CheckConstraint("access_type IN ('view', 'download', 'embed', 'thumbnail')", name='access_type_valid'),
        Index('idx_access_media_time', 'media_sha256', 'accessed_at'),
        Index('idx_access_type', 'access_type'),
        Index('idx_access_time', 'accessed_at'),
        # Partition-friendly index for log retention
        Index('idx_access_partition', 'accessed_at', 'access_type'),
    )


# Optional: Media processing queue
class MediaProcessingQueueModel(Base):
    """
    Media processing queue for background tasks.
    
    Tracks rendition generation and other processing tasks.
    """
    __tablename__ = "media_processing_queue"

    id: Mapped[UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid4)
    media_sha256: Mapped[str] = mapped_column(
        String(64),
        ForeignKey("media.sha256", ondelete="CASCADE"),
        nullable=False
    )
    
    # Task information
    task_type: Mapped[str] = mapped_column(String(50), nullable=False)  # 'rendition', 'ocr', 'embedding'
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="pending")
    priority: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    
    # Processing metadata
    task_data: Mapped[Optional[Dict[str, Any]]] = mapped_column(JSON, nullable=True)
    error_message: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    retry_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    
    # Timestamps
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow, nullable=False)
    started_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    completed_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    
    # Relationships
    media: Mapped["MediaModel"] = relationship("MediaModel")

    # Constraints
    __table_args__ = (
        CheckConstraint("task_type IN ('rendition', 'ocr', 'embedding', 'analysis')", name='task_type_valid'),
        CheckConstraint("status IN ('pending', 'processing', 'completed', 'failed', 'cancelled')", name='status_valid'),
        CheckConstraint('retry_count >= 0', name='retry_count_positive'),
        CheckConstraint('priority >= 0', name='priority_positive'),
        Index('idx_queue_status_priority', 'status', 'priority'),
        Index('idx_queue_media', 'media_sha256'),
        Index('idx_queue_task_type', 'task_type'),
        Index('idx_queue_created', 'created_at'),
    )