"""
Message Controller

Clean HTTP controller for message-related endpoints.
"""

from fastapi import APIRouter, Depends, HTTPException, BackgroundTasks
from fastapi.responses import JSONResponse
from typing import Dict, Any

from application.use_cases.create_message import CreateMessageUseCase, CreateMessageRequest
from application.use_cases.chat_with_ai import ChatWithAIUseCase, ChatRequest
from core.container import get_create_message_use_case, get_chat_with_ai_use_case, get_background_task_service
from core.exceptions import ValidationError, ApplicationError, ExternalServiceError
from presentation.dto.message_dto import MessageCreateDTO, ChatRequestDTO
from presentation.middleware.error_handler import handle_domain_error


router = APIRouter(prefix="/api/messages", tags=["messages"])


@router.post("", response_model=Dict[str, Any])
async def create_message(
    message_dto: MessageCreateDTO,
    background_tasks: BackgroundTasks,
    create_message_use_case: CreateMessageUseCase = Depends(get_create_message_use_case),
    background_service = Depends(get_background_task_service)
) -> JSONResponse:
    """
    Create a new message and trigger classification.
    
    Clean controller that:
    1. Validates HTTP input via DTO
    2. Converts DTO to use case request
    3. Executes use case
    4. Schedules background tasks
    5. Returns HTTP response
    """
    try:
        # Convert DTO to use case request
        request = CreateMessageRequest(
            session_id=message_dto.session_id,
            content=message_dto.content,
            role=message_dto.role,
            message_type=message_dto.message_type,
            meta=message_dto.meta
        )

        # Execute use case
        response = await create_message_use_case.execute(request)

        # Schedule background processing if needed
        if response.requires_classification:
            background_tasks.add_task(
                background_service.schedule_classification,
                response.message_id
            )

        if response.requires_clustering:
            background_tasks.add_task(
                background_service.schedule_clustering_update
            )

        return JSONResponse(
            status_code=201,
            content=response.to_dict()
        )

    except ValidationError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except ApplicationError as e:
        raise HTTPException(status_code=500, detail=str(e))


@router.post("/chat", response_model=Dict[str, Any])
async def chat_with_ai(
    chat_dto: ChatRequestDTO,
    background_tasks: BackgroundTasks,
    chat_use_case: ChatWithAIUseCase = Depends(get_chat_with_ai_use_case),
    background_service = Depends(get_background_task_service)
) -> JSONResponse:
    """
    Chat with AI assistant using memory and context.
    
    Enhanced chat endpoint with:
    - Conversation memory
    - Context-aware responses
    - Background processing for linking and classification
    """
    try:
        # Convert DTO to use case request
        request = ChatRequest(
            session_id=chat_dto.session_id,
            content=chat_dto.content,
            include_memory=chat_dto.include_memory,
            max_context_messages=chat_dto.max_context_messages,
            meta=chat_dto.meta
        )

        # Execute use case
        response = await chat_use_case.execute(request)

        # Schedule background processing
        if response.requires_background_processing:
            # Schedule classification for user message
            background_tasks.add_task(
                background_service.schedule_classification,
                response.user_message["id"]
            )
            
            # Schedule intelligent linking
            background_tasks.add_task(
                background_service.schedule_message_linking,
                response.user_message["id"],
                request.content
            )
            
            # Schedule clustering update
            background_tasks.add_task(
                background_service.schedule_clustering_update
            )

        return JSONResponse(
            status_code=200,
            content=response.to_dict()
        )

    except ValidationError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except ExternalServiceError as e:
        # Handle AI service errors gracefully
        return JSONResponse(
            status_code=200,
            content={
                "success": False,
                "user_message": {
                    "content": chat_dto.content,
                    "created_at": "error"
                },
                "ai_response": {
                    "content": f"Entschuldigung, ich hatte ein technisches Problem: {str(e)}",
                    "error": True
                },
                "conversation_id": "unknown"
            }
        )
    except ApplicationError as e:
        raise HTTPException(status_code=500, detail=str(e))


@router.get("/insights/{session_id}")
async def get_session_insights(
    session_id: str,
    limit: int = 10
):
    """
    Get AI-extracted insights for a session.
    
    Note: This endpoint would use an ExtractInsightsUseCase
    that we haven't implemented yet in this phase.
    """
    # Placeholder implementation
    return {
        "session_id": session_id,
        "insights": [],
        "message": "Insights extraction will be implemented in Phase 2"
    }


@router.post("/extract-knowledge")
async def extract_knowledge_from_conversation(
    session_id: str,
    format_type: str = "markdown"
):
    """
    Extract knowledge document from conversation.
    
    Note: This endpoint would use a KnowledgeExtractionUseCase
    that we haven't implemented yet in this phase.
    """
    # Placeholder implementation
    return {
        "session_id": session_id,
        "format": format_type,
        "message": "Knowledge extraction will be implemented in Phase 2"
    }


@router.get("/links/{message_id}")
async def get_message_links(message_id: str):
    """
    Get links for a specific message.
    
    Note: This endpoint would use a MessageLinkingUseCase
    that we haven't implemented yet in this phase.
    """
    # Placeholder implementation
    return {
        "message_id": message_id,
        "links": [],
        "message": "Message linking will be implemented in Phase 2"
    }


@router.post("/links")
async def create_manual_link(
    source_message_id: str,
    target_message_id: str,
    link_type: str = "manual",
    reason: str = None,
    strength: float = 0.8
):
    """
    Create manual link between messages.
    
    Note: This endpoint would use a CreateMessageLinkUseCase
    that we haven't implemented yet in this phase.
    """
    # Placeholder implementation
    return {
        "source_message_id": source_message_id,
        "target_message_id": target_message_id,
        "message": "Message linking will be implemented in Phase 2"
    }