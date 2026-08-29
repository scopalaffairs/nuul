from datetime import datetime
from typing import Any, Dict, List, Literal, Optional
from uuid import UUID

from pydantic import BaseModel


# Request Models
class MessageCreate(BaseModel):
    session_id: str
    content: str
    role: str = "user"
    message_type: str = "text"
    meta: Optional[dict] = {}


class MessageUpdate(BaseModel):
    content: str
    base_revision_id: Optional[UUID] = None
    edit_session_id: Optional[str] = None
    save_kind: Literal["autosave", "checkpoint", "restore"] = "autosave"
    restored_from_revision_id: Optional[UUID] = None


class MessageRestore(BaseModel):
    base_revision_id: UUID
    edit_session_id: Optional[str] = None


class ClassificationCreate(BaseModel):
    intent: str
    confidence: Optional[int] = None
    summary: Optional[str] = None
    tags: List[str] = []


# Response Models
class MessageResponse(BaseModel):
    id: str
    conversation_id: str
    role: str
    content: str
    message_type: str
    created_at: datetime
    updated_at: Optional[datetime] = None
    classification: Optional[dict] = None


class ConversationResponse(BaseModel):
    id: str
    session_id: str
    title: Optional[str]
    created_at: datetime
    updated_at: datetime
    messages: List[MessageResponse]
    message_count: int


# Analytics Models
class AnalyticsStatus(BaseModel):
    status: str
    message: str
    timestamp: datetime
    details: Optional[Dict[str, Any]] = None


class SearchResult(BaseModel):
    rank: int
    score: float
    type: str
    content: str
    tags: List[str]
    clusters: Optional[List[int]] = None
    session_id: Optional[str] = None
    conversation_id: Optional[str] = None  # Added for frontend navigation
    message_id: Optional[str] = None
    created_at: Optional[str] = None


class SearchResponse(BaseModel):
    query: str
    results: List[SearchResult]
    result_count: int
    search_type: str
    timestamp: datetime
