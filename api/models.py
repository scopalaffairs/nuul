import os
import uuid
from datetime import datetime

from sqlalchemy import JSON, ARRAY, Column, DateTime, Float, Integer, String, Text, create_engine
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.ext.declarative import declarative_base
from sqlalchemy.orm import sessionmaker
from pgvector.sqlalchemy import Vector

# Database setup
DATABASE_URL = os.getenv(
    "DATABASE_URL", "postgresql://agent:secret@postgres:5432/agentic"
)
engine = create_engine(DATABASE_URL)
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
    meta = Column(JSON, default={})

    # pgvector embedding for semantic search
    embedding = Column(Vector(1536))
    embedded_at = Column(DateTime)


class Classification(Base):
    __tablename__ = "classifications"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    message_id = Column(UUID(as_uuid=True), nullable=False)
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

    # Blended weight: w = 0.7*semantic + 0.2*shared_tag + 0.1*same_conversation
    weight = Column(Float, nullable=False)
    semantic_weight = Column(Float, nullable=False, default=0)
    shared_tag_weight = Column(Float, nullable=False, default=0)
    conversation_weight = Column(Float, nullable=False, default=0)

    # Reasons for connection
    reasons = Column(ARRAY(Text), default=[])

    # Suggestion metadata (for LLM-suggested edges)
    suggestion_metadata = Column(JSON, default={})

    computed_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)


class KBEdgeUpdateLog(Base):
    """Track when each message last had its edges computed"""
    __tablename__ = "kb_edge_update_log"

    message_id = Column(UUID(as_uuid=True), primary_key=True)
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


# Dependency function
def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
