import os
import uuid
from datetime import datetime, timezone

from sqlalchemy import ARRAY, JSON, Boolean, Column, DDL, DateTime, Float, ForeignKey, Index, Integer, String, Text, create_engine, event
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.ext.declarative import declarative_base
from sqlalchemy.orm import sessionmaker
from pgvector.sqlalchemy import Vector

# Database setup
DATABASE_URL = os.getenv(
    "DATABASE_URL", "postgresql://agent:secret@postgres:5432/agentic"
)


def _engine_kwargs() -> dict:
    """Connection-pool config from env (docker-compose passes these; the engine
    previously ignored them). pool_pre_ping recovers dropped connections,
    pool_recycle avoids handing out stale ones."""
    kwargs: dict = {"pool_pre_ping": True, "pool_recycle": 1800}
    if v := os.getenv("DB_POOL_SIZE"):
        kwargs["pool_size"] = int(v)
    if v := os.getenv("DB_MAX_OVERFLOW"):
        kwargs["max_overflow"] = int(v)
    if v := os.getenv("DB_POOL_TIMEOUT"):
        kwargs["pool_timeout"] = int(v)
    if os.getenv("DB_ECHO", "").lower() == "true":
        kwargs["echo"] = True
    return kwargs


# Single shared engine + connection pool for the whole app. Other modules MUST
# import this (`from models import engine`) instead of calling create_engine()
# themselves — that previously created several independent pools.
engine = create_engine(DATABASE_URL, **_engine_kwargs())
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
Base = declarative_base()


# Database Models
class Conversation(Base):
    __tablename__ = "conversations"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    session_id = Column(String(255), unique=True, nullable=False)
    title = Column(Text)
    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)
    meta = Column(JSON, default={})


class Message(Base):
    __tablename__ = "messages"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    conversation_id = Column(UUID(as_uuid=True), nullable=False)
    role = Column(String(50), nullable=False)
    content = Column(Text, nullable=False)
    message_type = Column(String(100), default="text")
    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=None, onupdate=datetime.utcnow)
    meta = Column(JSON, default={})

    # pgvector embedding for semantic search (Layer 1)
    embedding = Column(Vector(1536))
    embedded_at = Column(DateTime)

    # Layer 2: Deep LLM analysis tracking
    deep_analyzed_at = Column(DateTime)  # When deep analysis was performed

    # Stable note identity points at the current immutable content snapshot.
    # `content` remains a compatibility projection while older readers are
    # migrated; revision rows are the authoritative history.
    current_revision_id = Column(
        UUID(as_uuid=True),
        ForeignKey(
            "message_revisions.id",
            name="fk_messages_current_revision",
            deferrable=True,
            initially="DEFERRED",
        ),
        nullable=False,
    )


class MessageRevision(Base):
    """Immutable, full-content snapshot belonging to a stable Message note."""

    __tablename__ = "message_revisions"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    message_id = Column(
        UUID(as_uuid=True),
        ForeignKey("messages.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    parent_revision_id = Column(
        UUID(as_uuid=True),
        ForeignKey("message_revisions.id", ondelete="RESTRICT"),
        nullable=True,
    )
    content = Column(Text, nullable=False)
    content_hash = Column(String(64), nullable=False)
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)
    edit_session_id = Column(String(255), nullable=True)
    save_kind = Column(String(20), nullable=False, default="autosave")
    restored_from_revision_id = Column(
        UUID(as_uuid=True),
        ForeignKey("message_revisions.id", ondelete="SET NULL"),
        nullable=True,
    )
    embedding = Column(Vector(1536), nullable=True)
    embedded_at = Column(DateTime, nullable=True)
    deep_analyzed_at = Column(DateTime, nullable=True)


class Work(Base):
    """Stable Work identity; only its current revision pointer may change."""

    __tablename__ = "works"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    current_revision_id = Column(
        UUID(as_uuid=True),
        ForeignKey(
            "work_revisions.id",
            name="fk_works_current_revision",
            deferrable=True,
            initially="DEFERRED",
        ),
        nullable=False,
    )
    created_at = Column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        nullable=False,
    )
    deleted_at = Column(DateTime(timezone=True), nullable=True)


class WorkRevision(Base):
    """An immutable full structure snapshot for a Work."""

    __tablename__ = "work_revisions"
    __table_args__ = (
        Index("idx_work_revisions_work_content_hash", "work_id", "content_hash"),
    )

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    work_id = Column(
        UUID(as_uuid=True),
        ForeignKey("works.id", name="fk_work_revisions_work"),
        nullable=False,
        index=True,
    )
    parent_revision_id = Column(
        UUID(as_uuid=True),
        ForeignKey("work_revisions.id", name="fk_work_revisions_parent"),
        nullable=True,
    )
    title = Column(Text, nullable=False)
    work_type = Column(String(32), nullable=False)
    status = Column(String(32), nullable=False)
    content_hash = Column(String(64), nullable=False)
    change_kind = Column(String(32), nullable=False)
    created_at = Column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        nullable=False,
    )


class WorkRevisionNode(Base):
    """One node in a complete immutable Work revision outline."""

    __tablename__ = "work_revision_nodes"

    revision_id = Column(
        UUID(as_uuid=True),
        ForeignKey("work_revisions.id", name="fk_work_revision_nodes_revision"),
        primary_key=True,
    )
    node_id = Column(UUID(as_uuid=True), primary_key=True)
    parent_node_id = Column(UUID(as_uuid=True), nullable=True)
    # This deliberately remains a plain nullable ID: referenced Notes can be
    # deleted while historical Work structure stays readable.
    note_id = Column(UUID(as_uuid=True), nullable=True, index=True)
    position = Column(Integer, nullable=False)
    kind = Column(String(32), nullable=False)
    title_override = Column(Text, nullable=True)
    synopsis = Column(Text, nullable=True)
    node_status = Column(String(32), nullable=False, default="idea")
    target_words = Column(Integer, nullable=True)
    include_in_compile = Column(Boolean, nullable=False, default=True)
    metadata_json = Column("metadata", JSON, nullable=False, default=dict)


class Classification(Base):
    __tablename__ = "classifications"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    message_id = Column(UUID(as_uuid=True), nullable=False)
    revision_id = Column(
        UUID(as_uuid=True),
        ForeignKey("message_revisions.id", ondelete="CASCADE"),
        nullable=False,
    )
    intent = Column(String(255))
    confidence = Column(Integer)
    summary = Column(Text)
    created_at = Column(DateTime, default=datetime.utcnow)


class ClassificationTag(Base):
    __tablename__ = "classification_tags"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    classification_id = Column(UUID(as_uuid=True), nullable=False)
    tag = Column(String(255), nullable=False)


class WellnessSession(Base):
    __tablename__ = "wellness_sessions"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    started_at = Column(DateTime, nullable=False, index=True)  # Index for duplicate checking
    duration_minutes = Column(Integer, nullable=False)
    activity = Column(String(100), nullable=False, index=True)  # Index for filtering
    preset = Column(String(255), nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow)
    meta = Column(JSON, default={})


class KBEdge(Base):
    """Knowledge Base Edge - Pre-computed relationships between messages"""
    __tablename__ = "kb_edge"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    source_id = Column(UUID(as_uuid=True), nullable=False)
    target_id = Column(UUID(as_uuid=True), nullable=False)
    source_revision_id = Column(
        UUID(as_uuid=True),
        ForeignKey("message_revisions.id", ondelete="CASCADE"),
        nullable=False,
    )
    target_revision_id = Column(
        UUID(as_uuid=True),
        ForeignKey("message_revisions.id", ondelete="CASCADE"),
        nullable=False,
    )

    # Layer 1: Base similarity weights
    semantic_weight = Column(Float, nullable=False, default=0)
    shared_tag_weight = Column(Float, nullable=False, default=0)
    conversation_weight = Column(Float, nullable=False, default=0)

    # Layer 2: Deep LLM analysis (Phase 2)
    deep_analysis_weight = Column(Float, default=0)  # LLM-discovered boost
    connection_type = Column(String(100))  # aspiration_to_action, wound_to_recovery, etc.
    relationship_axis = Column(ARRAY(String))  # ["dream", "project"], ["trauma", "healing"]
    deep_explanation = Column(Text)  # Why this connection exists beyond vectors
    # Revisions the deep fields were computed from; NULL = unknown (pre-008).
    deep_source_revision_id = Column(UUID(as_uuid=True))
    deep_target_revision_id = Column(UUID(as_uuid=True))

    # Final blended weight: base + deep boost
    weight = Column(Float, nullable=False)

    # Reasons for connection
    reasons = Column(ARRAY(Text), default=[])

    # Suggestion metadata (for LLM-suggested edges)
    suggestion_metadata = Column(JSON, default={})

    # Discriminates who created this edge: 'auto' | 'suggested' | 'manual'.
    # Guards in kb_edge_builder.py and kb_suggestion_service.py prevent
    # 'manual' edges from being downgraded when auto/suggestion pipelines
    # recompute the same (source_id, target_id) pair.
    origin = Column(String(20), nullable=False, default="auto")

    computed_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)


class KBEdgeUpdateLog(Base):
    """Track when each message last had its edges computed"""
    __tablename__ = "kb_edge_update_log"

    message_id = Column(UUID(as_uuid=True), primary_key=True)
    revision_id = Column(
        UUID(as_uuid=True),
        ForeignKey("message_revisions.id", ondelete="CASCADE"),
        nullable=False,
    )
    last_computed = Column(DateTime, default=datetime.utcnow)
    edge_count = Column(Integer, default=0)
    computation_time_ms = Column(Integer, default=0)


class KBSuggestionCache(Base):
    """LLM suggestion cache with SHA256 deduplication"""
    __tablename__ = "kb_suggestion_cache"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    message_id = Column(UUID(as_uuid=True), nullable=False)
    input_hash = Column(String(64), nullable=False, unique=True)
    suggestions = Column(JSON, nullable=False, default=[])
    prompt_version = Column(String(20), default='v1')
    model_used = Column(String(50))
    tokens_used = Column(Integer)
    created_at = Column(DateTime, default=datetime.utcnow)
    last_suggested_at = Column(DateTime, default=datetime.utcnow)


class Interpretation(Base):
    """A stated claim, interpretation, decision or proposal (migration 008)."""

    __tablename__ = "interpretations"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    kind = Column(String(16), nullable=False)
    statement = Column(Text, nullable=False)
    author = Column(String(16), nullable=False)
    replaces_id = Column(
        UUID(as_uuid=True), ForeignKey("interpretations.id", ondelete="SET NULL")
    )
    promoted_from_canvas_id = Column(UUID(as_uuid=True))
    promoted_from_connection_id = Column(String(64))
    promoted_at = Column(DateTime)
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)


class InterpretationEvidence(Base):
    """One pin of one note revision; only retired_at/retire_reason ever change."""

    __tablename__ = "interpretation_evidence"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    interpretation_id = Column(
        UUID(as_uuid=True),
        ForeignKey("interpretations.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    message_id = Column(UUID(as_uuid=True), nullable=False, index=True)
    revision_id = Column(
        UUID(as_uuid=True), ForeignKey("message_revisions.id", ondelete="SET NULL")
    )
    stance = Column(String(12), nullable=False)
    added_at = Column(DateTime, default=datetime.utcnow, nullable=False)
    retired_at = Column(DateTime)
    retire_reason = Column(String(24))


class EmbeddingCache(Base):
    """
    Cache for OpenAI embeddings to reduce API costs
    Uses SHA256 content hash for deduplication
    """
    __tablename__ = "embedding_cache"

    content_hash = Column(String(64), primary_key=True)  # SHA256 hash
    content = Column(Text, nullable=False)
    embedding = Column(Vector(1536), nullable=False)

    # Cache management
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)
    last_accessed_at = Column(DateTime, default=datetime.utcnow, nullable=False)
    hit_count = Column(Integer, default=0, nullable=False)
    ttl_hours = Column(Integer, default=24, nullable=False)

    # Metadata
    model_used = Column(String(50), default="text-embedding-3-small")
    tokens_used = Column(Integer)


class Media(Base):
    """
    Media files with content-addressed storage (SHA256 as primary key)
    Supports images, videos, audio, and documents
    """
    __tablename__ = "media"

    sha256 = Column(String(64), primary_key=True)  # Content hash as ID
    mime = Column(String(100), nullable=False)
    size_bytes = Column(Integer, nullable=False)
    width = Column(Integer)  # For images/videos
    height = Column(Integer)  # For images/videos

    # Storage
    storage_bucket = Column(String(100), nullable=False)
    storage_key_original = Column(String(500), nullable=False)

    # Ownership & visibility
    owner_id = Column(UUID(as_uuid=True), nullable=False)
    visibility = Column(String(20), default="private")  # private, org, public

    # Filename tracking (for TiddlyWiki compatibility and user-friendly references)
    filename = Column(String(500), nullable=True, index=True)  # Original filename for lookups

    # Metadata
    exif = Column(JSON)  # EXIF data for images
    ocr_text = Column(Text)  # OCR-extracted text
    image_embedding = Column(Vector(512))  # CLIP embeddings for image search

    # Timestamps
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)


class MediaRendition(Base):
    """
    Processed versions of media files (thumbnails, optimized versions, etc.)
    """
    __tablename__ = "media_renditions"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    media_sha256 = Column(String(64), nullable=False)  # FK to Media
    kind = Column(String(50), nullable=False)  # 'thumb_256', 'fit_1024', 'original'

    # Storage
    storage_bucket = Column(String(100), nullable=False)
    storage_key = Column(String(500), nullable=False)

    # Dimensions
    width = Column(Integer)
    height = Column(Integer)
    size_bytes = Column(Integer)


# Fresh disposable databases created directly from SQLAlchemy metadata (the
# Canvas integration suite is one) must enforce the same invariant as
# migration 006. Raw SQL producers are covered by the migration; ORM-only
# schemas get the equivalent triggers here after every table exists.
event.listen(
    Base.metadata,
    "after_create",
    DDL("""
        CREATE EXTENSION IF NOT EXISTS pgcrypto;

        CREATE OR REPLACE FUNCTION prepare_initial_message_revision()
        RETURNS TRIGGER AS $$
        BEGIN
            IF NEW.current_revision_id IS NULL THEN
                NEW.current_revision_id := gen_random_uuid();
            END IF;
            NEW.content := replace(replace(NEW.content, E'\\r\\n', E'\\n'), E'\\r', E'\\n');
            RETURN NEW;
        END;
        $$ LANGUAGE plpgsql;

        CREATE OR REPLACE FUNCTION insert_initial_message_revision()
        RETURNS TRIGGER AS $$
        BEGIN
            INSERT INTO message_revisions (
                id, message_id, content, content_hash, created_at, save_kind
            ) VALUES (
                NEW.current_revision_id,
                NEW.id,
                NEW.content,
                encode(digest(convert_to(NEW.content, 'UTF8'), 'sha256'), 'hex'),
                COALESCE(NEW.created_at, NOW()),
                'initial'
            ) ON CONFLICT (id) DO NOTHING;
            RETURN NEW;
        END;
        $$ LANGUAGE plpgsql;

        DROP TRIGGER IF EXISTS trg_prepare_initial_message_revision ON messages;
        CREATE TRIGGER trg_prepare_initial_message_revision
            BEFORE INSERT ON messages
            FOR EACH ROW EXECUTE FUNCTION prepare_initial_message_revision();

        DROP TRIGGER IF EXISTS trg_insert_initial_message_revision ON messages;
        CREATE TRIGGER trg_insert_initial_message_revision
            AFTER INSERT ON messages
            FOR EACH ROW EXECUTE FUNCTION insert_initial_message_revision();
    """),
)


# Dependency function
def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
