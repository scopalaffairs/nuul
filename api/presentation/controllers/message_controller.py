"""
Message Controller

Clean HTTP controller for message-related endpoints.
"""

from fastapi import APIRouter, Depends, HTTPException, BackgroundTasks
from fastapi.responses import JSONResponse
from typing import Dict, Any

from application.use_cases.create_message import CreateMessageUseCase, CreateMessageRequest
from core.container import get_create_message_use_case, get_background_task_service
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
    background_service = Depends(get_background_task_service)
) -> JSONResponse:
    """
    Chat with AI assistant using memory and context.
    
    Enhanced chat endpoint with:
    - Conversation memory  
    - Context-aware responses
    - Background processing for linking and classification
    
    TEMPORARY: Uses legacy AI service until clean architecture is complete
    """
    try:
        # TEMPORARY: Use legacy AI service directly
        # This will be replaced with clean architecture use case in Phase 2
        from apps.conversational_agent import get_ai_response
        from sqlalchemy import create_engine, text
        from config import get_environment_settings
        import uuid
        import json
        from datetime import datetime
        
        settings = get_environment_settings()
        engine = create_engine(settings.database_url)
        
        # Create message and get AI response using raw SQL
        with engine.connect() as conn:
            # Find or create conversation
            conv_result = conn.execute(text("""
                SELECT id FROM conversations WHERE session_id = :session_id LIMIT 1
            """), {"session_id": chat_dto.session_id}).fetchone()
            
            if conv_result:
                conversation_id = conv_result.id
            else:
                # Create new conversation
                conversation_id = uuid.uuid4()
                conn.execute(text("""
                    INSERT INTO conversations (id, session_id, title, created_at, updated_at)
                    VALUES (:id, :session_id, :title, :created_at, :updated_at)
                """), {
                    "id": conversation_id,
                    "session_id": chat_dto.session_id,
                    "title": chat_dto.content[:50] + "..." if len(chat_dto.content) > 50 else chat_dto.content,
                    "created_at": datetime.utcnow(),
                    "updated_at": datetime.utcnow()
                })
            
            # Create user message
            user_message_id = uuid.uuid4()
            conn.execute(text("""
                INSERT INTO messages (id, conversation_id, role, content, message_type, created_at, meta)
                VALUES (:id, :conversation_id, :role, :content, :message_type, :created_at, :meta)
            """), {
                "id": user_message_id,
                "conversation_id": conversation_id,
                "role": "user",
                "content": chat_dto.content,
                "message_type": "text",
                "created_at": datetime.utcnow(),
                "meta": json.dumps(chat_dto.meta or {})
            })
            
            # Get AI response
            ai_response_data = await get_ai_response(chat_dto.session_id, chat_dto.content)
            
            # Create AI message
            ai_message_id = uuid.uuid4()
            conn.execute(text("""
                INSERT INTO messages (id, conversation_id, role, content, message_type, created_at, meta)
                VALUES (:id, :conversation_id, :role, :content, :message_type, :created_at, :meta)
            """), {
                "id": ai_message_id,
                "conversation_id": conversation_id,
                "role": "assistant",
                "content": ai_response_data["response"],
                "message_type": "ai_response",
                "created_at": datetime.utcnow(),
                "meta": json.dumps({
                    "context_used": ai_response_data.get("context_used", {}),
                    "insights_extracted": ai_response_data.get("insights_extracted", []),
                    "model": "gpt-4"
                })
            })
            
            conn.commit()
            
            return JSONResponse(
                status_code=200,
                content={
                    "success": True,
                    "user_message": {
                        "id": str(user_message_id),
                        "content": chat_dto.content,
                        "created_at": datetime.utcnow().isoformat(),
                        "role": "user"
                    },
                    "ai_response": {
                        "id": str(ai_message_id),
                        "content": ai_response_data["response"],
                        "created_at": datetime.utcnow().isoformat(),
                        "role": "assistant",
                        "context_used": ai_response_data.get("context_used", {}),
                        "insights_extracted": len(ai_response_data.get("insights_extracted", []))
                    },
                    "conversation_id": str(conversation_id)
                }
            )

    except Exception as e:
        # Handle all errors gracefully
        return JSONResponse(
            status_code=200,
            content={
                "success": False,
                "user_message": {
                    "content": chat_dto.content,
                    "created_at": datetime.utcnow().isoformat() if 'datetime' in locals() else "error"
                },
                "ai_response": {
                    "content": f"Entschuldigung, es gab einen Fehler: {str(e)}",
                    "error": True
                },
                "conversation_id": "unknown"
            }
        )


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