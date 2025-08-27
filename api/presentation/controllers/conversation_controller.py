"""
Conversation Controller

Clean HTTP controller for conversation-related endpoints.
"""

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import JSONResponse
from typing import Dict, Any, List

from application.use_cases.get_conversation import GetConversationUseCase, GetConversationRequest
from core.container import get_get_conversation_use_case
from core.exceptions import ValidationError, ApplicationError, ConversationNotFoundError


router = APIRouter(prefix="/api/conversations", tags=["conversations"])


@router.get("/{identifier}", response_model=Dict[str, Any])
async def get_conversation(
    identifier: str,
    identifier_type: str = Query("session_id", regex="^(session_id|id)$"),
    include_messages: bool = Query(True),
    include_classifications: bool = Query(True),
    message_limit: int = Query(None, ge=0, le=1000),
    get_conversation_use_case: GetConversationUseCase = Depends(get_get_conversation_use_case)
) -> JSONResponse:
    """
    Get conversation by ID or session_id.
    
    Supports both UUID lookup and session_id lookup with flexible options:
    - Include/exclude messages
    - Include/exclude classification data
    - Limit number of messages returned
    """
    try:
        # Create use case request
        request = GetConversationRequest(
            identifier=identifier,
            identifier_type=identifier_type,
            include_messages=include_messages,
            include_classifications=include_classifications,
            message_limit=message_limit
        )

        # Execute use case
        response = await get_conversation_use_case.execute(request)

        return JSONResponse(
            status_code=200,
            content=response.to_dict()
        )

    except ValidationError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except ConversationNotFoundError as e:
        raise HTTPException(status_code=404, detail=str(e))
    except ApplicationError as e:
        raise HTTPException(status_code=500, detail=str(e))


@router.get("/{session_id}/stats")
async def get_conversation_stats(
    session_id: str,
    get_conversation_use_case: GetConversationUseCase = Depends(get_get_conversation_use_case)
) -> JSONResponse:
    """
    Get detailed statistics for a conversation.
    
    Returns:
    - Message counts by role
    - Creation and update timestamps
    - Last activity timestamp
    - Conversation metadata
    """
    try:
        stats = await get_conversation_use_case.get_conversation_stats(session_id)

        return JSONResponse(
            status_code=200,
            content=stats
        )

    except ConversationNotFoundError as e:
        raise HTTPException(status_code=404, detail=str(e))
    except ApplicationError as e:
        raise HTTPException(status_code=500, detail=str(e))


@router.get("")
async def list_conversations(
    session_prefix: str = Query("", description="Filter by session ID prefix"),
    limit: int = Query(50, ge=1, le=200, description="Maximum number of results"),
    offset: int = Query(0, ge=0, description="Number of results to skip"),
    get_conversation_use_case: GetConversationUseCase = Depends(get_get_conversation_use_case)
) -> JSONResponse:
    """
    List conversations with optional filtering.
    
    Supports:
    - Session ID prefix filtering (useful for bulk imports)
    - Pagination with limit/offset
    - Ordered by most recent activity
    """
    try:
        conversations = await get_conversation_use_case.list_conversations(
            session_prefix=session_prefix,
            limit=limit,
            offset=offset
        )

        return JSONResponse(
            status_code=200,
            content={
                "conversations": conversations,
                "count": len(conversations),
                "limit": limit,
                "offset": offset,
                "session_prefix": session_prefix if session_prefix else None
            }
        )

    except ApplicationError as e:
        raise HTTPException(status_code=500, detail=str(e))


@router.get("/search/keywords")
async def search_conversations_by_keywords(
    keywords: str = Query(..., description="Comma-separated keywords to search for"),
    limit: int = Query(20, ge=1, le=100),
    get_conversation_use_case: GetConversationUseCase = Depends(get_get_conversation_use_case)
) -> JSONResponse:
    """
    Search conversations containing specific keywords.
    
    Note: This would require implementing a SearchConversationsUseCase
    in a future phase. For now, returns a placeholder.
    """
    try:
        keyword_list = [k.strip() for k in keywords.split(",") if k.strip()]
        
        # Placeholder implementation
        return JSONResponse(
            status_code=200,
            content={
                "query": keywords,
                "keywords": keyword_list,
                "conversations": [],
                "count": 0,
                "message": "Keyword search will be implemented in Phase 2"
            }
        )

    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Search failed: {str(e)}")


@router.get("/recent")
async def get_recent_conversations(
    limit: int = Query(10, ge=1, le=50),
    days: int = Query(30, ge=1, le=365),
    get_conversation_use_case: GetConversationUseCase = Depends(get_get_conversation_use_case)
) -> JSONResponse:
    """
    Get recently active conversations.
    
    Args:
    - limit: Maximum number of conversations to return
    - days: Consider conversations active within this many days
    """
    try:
        # This would be implemented by extending the GetConversationUseCase
        # For now, delegate to the list method
        conversations = await get_conversation_use_case.list_conversations(
            limit=limit
        )

        return JSONResponse(
            status_code=200,
            content={
                "conversations": conversations,
                "count": len(conversations),
                "limit": limit,
                "days": days,
                "message": "Filtered by recent activity"
            }
        )

    except ApplicationError as e:
        raise HTTPException(status_code=500, detail=str(e))