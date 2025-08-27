"""
Chat with AI Use Case

Handles conversational AI interactions with memory and context.
"""

import uuid
from datetime import datetime
from typing import Dict, Any, List, Optional

from core.exceptions import ValidationError, ApplicationError, ExternalServiceError
from domain.entities.conversation import Conversation
from domain.entities.message import Message
from domain.repositories.conversation_repository import ConversationRepository
from domain.repositories.message_repository import MessageRepository
from domain.value_objects.message_role import MessageRole
from domain.value_objects.message_type import MessageType


class ChatRequest:
    """Request model for AI chat."""
    
    def __init__(
        self,
        session_id: str,
        content: str,
        include_memory: bool = True,
        max_context_messages: int = 10,
        meta: Dict[str, Any] = None
    ):
        self.session_id = session_id
        self.content = content
        self.include_memory = include_memory
        self.max_context_messages = max_context_messages
        self.meta = meta or {}

    def validate(self) -> None:
        """Validate the chat request."""
        if not self.session_id or not self.session_id.strip():
            raise ValidationError("Session ID is required")
        
        if not self.content or not self.content.strip():
            raise ValidationError("Message content is required")
        
        if len(self.content) > 10000:
            raise ValidationError("Message content cannot exceed 10,000 characters")
        
        if self.max_context_messages < 0 or self.max_context_messages > 50:
            raise ValidationError("Context messages must be between 0 and 50")


class ChatResponse:
    """Response model for AI chat."""
    
    def __init__(
        self,
        success: bool,
        user_message: Dict[str, Any],
        ai_response: Dict[str, Any],
        conversation_id: str,
        context_used: Dict[str, Any] = None,
        requires_background_processing: bool = False,
        error: str = None
    ):
        self.success = success
        self.user_message = user_message
        self.ai_response = ai_response
        self.conversation_id = conversation_id
        self.context_used = context_used or {}
        self.requires_background_processing = requires_background_processing
        self.error = error

    def to_dict(self) -> Dict[str, Any]:
        """Convert response to dictionary."""
        result = {
            "success": self.success,
            "user_message": self.user_message,
            "ai_response": self.ai_response,
            "conversation_id": self.conversation_id,
        }
        
        if self.context_used:
            result["context_used"] = self.context_used
        
        if self.requires_background_processing:
            result["requires_background_processing"] = True
        
        if self.error:
            result["error"] = self.error
        
        return result


class ChatWithAIUseCase:
    """
    Use case for conversational AI with memory and context.
    
    Responsibilities:
    1. Create user message
    2. Build conversation context
    3. Generate AI response using external service
    4. Create AI message
    5. Update conversation
    6. Schedule background processing
    """

    def __init__(
        self,
        message_repository: MessageRepository,
        conversation_repository: ConversationRepository,
        ai_response_service: 'AIResponseService'
    ):
        self._message_repository = message_repository
        self._conversation_repository = conversation_repository
        self._ai_response_service = ai_response_service

    async def execute(self, request: ChatRequest) -> ChatResponse:
        """
        Execute the chat with AI use case.
        
        Args:
            request: The chat request
            
        Returns:
            ChatResponse with user message and AI response
            
        Raises:
            ValidationError: If request validation fails
            ApplicationError: If use case execution fails
        """
        try:
            # 1. Validate request
            request.validate()

            # 2. Find or create conversation
            conversation = await self._find_or_create_conversation(request.session_id)

            # 3. Create user message
            user_message = await self._create_user_message(request, conversation.id)

            # 4. Build context for AI
            context = await self._build_conversation_context(
                conversation, 
                request.content,
                request.max_context_messages if request.include_memory else 0
            )

            # 5. Generate AI response
            ai_response_data = await self._ai_response_service.generate_response(
                session_id=request.session_id,
                user_message=request.content,
                context=context
            )

            # 6. Create AI message
            ai_message = await self._create_ai_message(
                conversation.id,
                ai_response_data["response"],
                ai_response_data.get("meta", {})
            )

            # 7. Update conversation
            conversation.add_message(user_message)
            conversation.add_message(ai_message)
            await self._conversation_repository.update(conversation)

            return ChatResponse(
                success=True,
                user_message={
                    "id": str(user_message.id),
                    "content": user_message.content,
                    "created_at": user_message.created_at.isoformat(),
                    "role": str(user_message.role)
                },
                ai_response={
                    "id": str(ai_message.id),
                    "content": ai_message.content,
                    "created_at": ai_message.created_at.isoformat(),
                    "role": str(ai_message.role),
                    "model_used": ai_response_data.get("model", "unknown")
                },
                conversation_id=str(conversation.id),
                context_used=ai_response_data.get("context_used", {}),
                requires_background_processing=True
            )

        except ValidationError:
            # Re-raise validation errors
            raise
        except ExternalServiceError:
            # Re-raise external service errors
            raise
        except Exception as e:
            raise ApplicationError(
                f"Failed to execute chat: {str(e)}",
                {"session_id": request.session_id, "error": str(e)}
            )

    async def _find_or_create_conversation(self, session_id: str) -> Conversation:
        """Find existing conversation or create a new one."""
        conversation = await self._conversation_repository.get_by_session_id(session_id)
        
        if conversation:
            return conversation

        # Create new conversation with a better title
        new_conversation = Conversation(
            id=uuid.uuid4(),
            session_id=session_id,
            title="New Chat Session",
            created_at=datetime.utcnow(),
            updated_at=datetime.utcnow(),
            meta={"chat_enabled": True},
            messages=[]
        )
        
        return await self._conversation_repository.create(new_conversation)

    async def _create_user_message(self, request: ChatRequest, conversation_id: uuid.UUID) -> Message:
        """Create and persist user message."""
        user_message = Message(
            id=uuid.uuid4(),
            conversation_id=conversation_id,
            role=MessageRole.USER,
            content=request.content.strip(),
            message_type=MessageType.TEXT,
            created_at=datetime.utcnow(),
            meta=request.meta.copy()
        )
        
        return await self._message_repository.create(user_message)

    async def _create_ai_message(
        self, 
        conversation_id: uuid.UUID, 
        content: str,
        meta: Dict[str, Any]
    ) -> Message:
        """Create and persist AI response message."""
        ai_message = Message(
            id=uuid.uuid4(),
            conversation_id=conversation_id,
            role=MessageRole.ASSISTANT,
            content=content,
            message_type=MessageType.AI_RESPONSE,
            created_at=datetime.utcnow(),
            meta=meta
        )
        
        return await self._message_repository.create(ai_message)

    async def _build_conversation_context(
        self, 
        conversation: Conversation, 
        current_message: str,
        max_messages: int
    ) -> Dict[str, Any]:
        """Build conversation context for AI response generation."""
        context = {
            "conversation_id": str(conversation.id),
            "session_id": conversation.session_id,
            "current_message": current_message,
            "recent_messages": [],
            "conversation_stats": {
                "total_messages": conversation.message_count,
                "user_messages": conversation.user_message_count,
                "ai_messages": conversation.ai_message_count
            }
        }

        if max_messages > 0 and conversation.has_messages():
            # Get recent messages for context
            recent_messages = conversation.get_recent_messages(max_messages)
            
            context["recent_messages"] = [
                {
                    "role": str(msg.role),
                    "content": msg.content,
                    "created_at": msg.created_at.isoformat(),
                    "message_type": str(msg.message_type)
                }
                for msg in recent_messages
            ]

        return context

    async def get_conversation_history(
        self, 
        session_id: str, 
        limit: int = 50
    ) -> List[Dict[str, Any]]:
        """
        Get conversation history for a session.
        
        Args:
            session_id: Session identifier
            limit: Maximum number of messages to return
            
        Returns:
            List of message dictionaries
        """
        try:
            messages = await self._message_repository.get_messages_by_session_id(
                session_id=session_id,
                limit=limit
            )
            
            return [
                {
                    "id": str(msg.id),
                    "role": str(msg.role),
                    "content": msg.content,
                    "message_type": str(msg.message_type),
                    "created_at": msg.created_at.isoformat(),
                    "meta": msg.meta
                }
                for msg in messages
            ]
        
        except Exception as e:
            raise ApplicationError(
                f"Failed to get conversation history: {str(e)}",
                {"session_id": session_id}
            )


# Service interface for AI response generation
class AIResponseService:
    """
    Abstract service for generating AI responses.
    
    This would be implemented in the domain services layer.
    """
    
    async def generate_response(
        self,
        session_id: str,
        user_message: str,
        context: Dict[str, Any]
    ) -> Dict[str, Any]:
        """
        Generate an AI response with context.
        
        Returns:
            Dictionary containing response, model info, and metadata
        """
        raise NotImplementedError("AIResponseService must be implemented")