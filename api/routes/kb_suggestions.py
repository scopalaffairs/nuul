"""
KB Suggestions API Routes

LLM-powered connection suggestions with caching and human-in-the-loop confirmation.
"""

from typing import List, Optional
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session
from sqlalchemy import text
from pydantic import BaseModel, Field

from apps.interpretations import changed_revisions
from models import get_db, Message, KBEdge
from apps.kb_suggestion_service import (
    KBSuggestionService,
    suggest_connections_for_message
)


router = APIRouter(prefix="/api/kb")


# Request/Response Models
class SuggestLinksRequest(BaseModel):
    force: bool = Field(False, description="Bypass 24h rate limit")
    k_neighbors: int = Field(8, ge=1, le=20, description="Top-K neighbors to consider")
    max_suggestions: int = Field(5, ge=1, le=10, description="Max suggestions to generate")
    create_edges: bool = Field(True, description="Automatically create suggested edges")


class SuggestLinksResponse(BaseModel):
    message_id: str
    suggestions: List[dict]
    cached: bool = False
    cache_key: Optional[str] = None
    rate_limited: bool = False
    edges_created: Optional[int] = None
    edge_ids: Optional[List[str]] = None
    tokens_used: Optional[int] = None
    response_time_ms: Optional[int] = None
    message: Optional[str] = None


class ConfirmSuggestionsRequest(BaseModel):
    edge_ids: List[str] = Field(..., description="Edge IDs to confirm")


class DismissSuggestionsRequest(BaseModel):
    edge_ids: List[str] = Field(..., description="Edge IDs to dismiss")


class BatchActionResponse(BaseModel):
    action: str
    count: int
    edge_ids: List[str]


class PendingSuggestionsResponse(BaseModel):
    message_id: str
    pending_suggestions: List[dict]
    count: int


# Endpoints
@router.post("/{message_id}/suggest-links", response_model=SuggestLinksResponse)
async def suggest_links(
    message_id: str,
    request: SuggestLinksRequest,
    db: Session = Depends(get_db)
):
    """
    Generate LLM-powered connection suggestions (idempotent with SHA256 caching).

    - Single bounded prompt to Claude
    - Up to 5 suggested connections with reasons
    - Cached by input hash (neighbors + tags + prompt version)
    - 24h rate limit unless force=true
    - Suggested edges have damped weight (×0.85)

    Args:
        message_id: Message to suggest connections for
        request: Suggestion parameters

    Returns:
        Suggestions with cache status and created edges
    """
    try:
        msg_uuid = UUID(message_id)
    except ValueError:
        raise HTTPException(status_code=400, detail="Invalid message_id format")

    # Check message exists
    message = db.query(Message).filter(Message.id == msg_uuid).first()
    if not message:
        raise HTTPException(status_code=404, detail="Message not found")

    # Generate suggestions
    service = KBSuggestionService()

    try:
        result = await service.suggest_connections(
            db,
            msg_uuid,
            force=request.force,
            k_neighbors=request.k_neighbors,
            max_suggestions=request.max_suggestions
        )
    except TimeoutError as error:
        raise HTTPException(status_code=504, detail="Suggestion generation timed out") from error
    except RuntimeError as error:
        raise HTTPException(status_code=502, detail="Suggestion generation failed") from error

    # Create edges if requested
    if request.create_edges and result.get('suggestions'):
        edge_ids = await service.create_suggested_edges(
            db, msg_uuid, result['suggestions'], result.get('source_revision_id')
        )
        result['edges_created'] = len(edge_ids)
        result['edge_ids'] = [str(eid) for eid in edge_ids]

    return SuggestLinksResponse(
        message_id=message_id,
        **result
    )


@router.get("/{message_id}/pending-suggestions", response_model=PendingSuggestionsResponse)
async def get_pending_suggestions(
    message_id: str,
    db: Session = Depends(get_db)
):
    """
    Get pending (unconfirmed, undismissed) suggestions for a message.

    Returns:
        List of suggestions awaiting user confirmation
    """
    try:
        msg_uuid = UUID(message_id)
    except ValueError:
        raise HTTPException(status_code=400, detail="Invalid message_id format")

    # Get suggested edges that are pending
    query = text("""
        SELECT
            e.id,
            e.target_id,
            e.weight,
            e.reasons,
            e.suggestion_metadata,
            m.content as target_content
        FROM kb_edge e
        JOIN messages m ON m.id = e.target_id
        WHERE e.source_id = :message_id
            AND e.suggestion_metadata->>'llm' = 'suggested'
            AND (e.suggestion_metadata->>'confirmed' IS NULL OR (e.suggestion_metadata->>'confirmed')::boolean = false)
            AND (e.suggestion_metadata->>'dismissed' IS NULL OR (e.suggestion_metadata->>'dismissed')::boolean = false)
    """)

    results = db.execute(query, {"message_id": str(msg_uuid)}).fetchall()
    changed = {str(r) for r in changed_revisions(
        db, [
            (row.suggestion_metadata or {}).get(key)
            for row in results for key in ("source_revision_id", "target_revision_id")
        ]
    )}

    suggestions = []
    for row in results:
        metadata = row.suggestion_metadata or {}
        suggestions.append({
            "needs_review": bool(
                {metadata.get("source_revision_id"), metadata.get("target_revision_id")} & changed
            ) if metadata.get("source_revision_id") else None,
            "edge_id": str(row.id),
            "target_id": str(row.target_id),
            "target_content": row.target_content[:200],
            "weight": row.weight,
            "reason": metadata.get('reason', 'Unknown'),
            "confidence": metadata.get('confidence', 0.7),
            "suggested_at": metadata.get('suggested_at')
        })

    return PendingSuggestionsResponse(
        message_id=message_id,
        pending_suggestions=suggestions,
        count=len(suggestions)
    )


@router.post("/suggestions/confirm", response_model=BatchActionResponse)
async def confirm_suggestions(
    request: ConfirmSuggestionsRequest,
    db: Session = Depends(get_db)
):
    """
    Confirm suggested connections (batch action).

    - Marks suggestions as confirmed
    - Restores full weight (removes damping)
    - Human-in-the-loop approval

    Args:
        request: List of edge IDs to confirm

    Returns:
        Confirmation result
    """
    service = KBSuggestionService()

    try:
        edge_uuids = [UUID(eid) for eid in request.edge_ids]
    except ValueError:
        raise HTTPException(status_code=400, detail="Invalid edge_id in list")

    result = await service.batch_confirm(db, edge_uuids)

    return BatchActionResponse(
        action="confirm",
        count=result['confirmed_count'],
        edge_ids=result['confirmed_ids']
    )


@router.post("/suggestions/dismiss", response_model=BatchActionResponse)
async def dismiss_suggestions(
    request: DismissSuggestionsRequest,
    db: Session = Depends(get_db)
):
    """
    Dismiss suggested connections (batch action).

    - Marks suggestions as dismissed
    - Removes from pending list
    - Preserves for audit trail

    Args:
        request: List of edge IDs to dismiss

    Returns:
        Dismissal result
    """
    service = KBSuggestionService()

    try:
        edge_uuids = [UUID(eid) for eid in request.edge_ids]
    except ValueError:
        raise HTTPException(status_code=400, detail="Invalid edge_id in list")

    result = await service.batch_dismiss(db, edge_uuids)

    return BatchActionResponse(
        action="dismiss",
        count=result['dismissed_count'],
        edge_ids=result['dismissed_ids']
    )


@router.get("/suggestions/stats")
async def get_suggestion_stats(db: Session = Depends(get_db)):
    """
    Get suggestion statistics.

    Returns:
        Overall stats about suggestions, confirmations, dismissals
    """
    stats_query = text("""
        SELECT
            COUNT(*) FILTER (WHERE suggestion_metadata->>'llm' = 'suggested') as total_suggested,
            COUNT(*) FILTER (WHERE (suggestion_metadata->>'confirmed')::boolean = true) as total_confirmed,
            COUNT(*) FILTER (WHERE (suggestion_metadata->>'dismissed')::boolean = true) as total_dismissed,
            COUNT(*) FILTER (
                WHERE suggestion_metadata->>'llm' = 'suggested'
                AND (suggestion_metadata->>'confirmed' IS NULL OR (suggestion_metadata->>'confirmed')::boolean = false)
                AND (suggestion_metadata->>'dismissed' IS NULL OR (suggestion_metadata->>'dismissed')::boolean = false)
            ) as total_pending
        FROM kb_edge
        WHERE suggestion_metadata IS NOT NULL
    """)

    result = db.execute(stats_query).first()

    cache_stats_query = text("""
        SELECT
            COUNT(*) as total_cached,
            COUNT(DISTINCT message_id) as messages_with_cache,
            SUM(tokens_used) as total_tokens_used,
            AVG(tokens_used) as avg_tokens_per_request
        FROM kb_suggestion_cache
    """)

    cache_result = db.execute(cache_stats_query).first()

    return {
        "suggestions": {
            "total_suggested": result.total_suggested or 0,
            "total_confirmed": result.total_confirmed or 0,
            "total_dismissed": result.total_dismissed or 0,
            "total_pending": result.total_pending or 0,
            "confirmation_rate": (
                result.total_confirmed / result.total_suggested * 100
                if result.total_suggested > 0 else 0
            )
        },
        "cache": {
            "total_cached": cache_result.total_cached or 0,
            "messages_with_cache": cache_result.messages_with_cache or 0,
            "total_tokens_used": cache_result.total_tokens_used or 0,
            "avg_tokens_per_request": float(cache_result.avg_tokens_per_request or 0)
        }
    }
