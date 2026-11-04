from datetime import datetime
from typing import Any, Dict, List, Literal, Optional
from uuid import UUID

from pydantic import BaseModel, Field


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


class WorkNodeInput(BaseModel):
    node_id: UUID
    parent_node_id: Optional[UUID] = None
    note_id: Optional[UUID] = None
    position: int = Field(ge=0)
    kind: Literal[
        "section", "chapter", "scene", "sequence", "material", "frontmatter"
    ]
    title_override: Optional[str] = None
    synopsis: Optional[str] = None
    node_status: Literal["idea", "draft", "revision", "done"] = "idea"
    target_words: Optional[int] = Field(default=None, ge=0)
    include_in_compile: bool = True
    metadata: Dict[str, Any] = Field(default_factory=dict)


class WorkDocumentInput(BaseModel):
    title: str = Field(min_length=1, max_length=300)
    work_type: Literal["research", "essay", "book", "film"] = "essay"
    status: Literal["active", "paused", "complete"] = "active"
    nodes: List[WorkNodeInput] = Field(default_factory=list)


class WorkReplaceInput(WorkDocumentInput):
    base_revision_id: UUID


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
    meta: Optional[dict] = None


class ConversationResponse(BaseModel):
    id: str
    session_id: str
    title: Optional[str]
    created_at: datetime
    updated_at: datetime
    messages: List[MessageResponse]
    message_count: int


class ConversationOverviewCounts(BaseModel):
    human: int
    assistant: int
    steps: int


class ConversationOverviewItem(BaseModel):
    id: str
    title: Optional[str] = None
    provider: str
    project: Optional[str] = None
    started_at: Optional[datetime] = None
    last_message_at: Optional[datetime] = None
    counts: ConversationOverviewCounts
    message_count: int


class ConversationOverviewResponse(BaseModel):
    items: List[ConversationOverviewItem]
    total: int
    limit: int
    offset: int


# Analytics Models
class AnalyticsStatus(BaseModel):
    status: str
    message: str
    timestamp: datetime
    details: Optional[Dict[str, Any]] = None


class BrowserSourceResult(BaseModel):
    kind: str = "browser_history"
    title: str
    url: str
    visited_at: Optional[str] = None
    provider: Optional[str] = None
    annotation: str = ""


class SearchResult(BaseModel):
    rank: int
    score: float
    type: str
    content: str
    tags: List[str]
    source: Optional[BrowserSourceResult] = None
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
