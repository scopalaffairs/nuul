"""
Create Message Use Case

Handles the creation of new messages and their associated workflows.
"""

import uuid
from datetime import datetime
from typing import Dict, Any

from core.exceptions import ValidationError, ApplicationError
from domain.entities.conversation import Conversation
from domain.entities.message import Message
from domain.repositories.conversation_repository import ConversationRepository
from domain.repositories.message_repository import MessageRepository
from domain.value_objects.message_role import MessageRole
from domain.value_objects.message_type import MessageType


class CreateMessageRequest:
    """Request model for creating a message."""
    
    def __init__(
        self,
        session_id: str,
        content: str,
        role: str = "user",
        message_type: str = "text",
        meta: Dict[str, Any] = None
    ):
        self.session_id = session_id
        self.content = content
        self.role = role
        self.message_type = message_type
        self.meta = meta or {}

    def validate(self) -> None:
        """Validate the request."""
        if not self.session_id or not self.session_id.strip():
            raise ValidationError("Session ID is required")
        
        if not self.content or not self.content.strip():
            raise ValidationError("Message content is required")
        
        if len(self.content) > 10000:
            raise ValidationError("Message content cannot exceed 10,000 characters")
        
        # Validate role
        try:
            MessageRole.from_string(self.role)
        except ValueError as e:
            raise ValidationError(f"Invalid message role: {e}")
        
        # Validate message type
        try:
            MessageType.from_string(self.message_type)
        except ValueError as e:
            raise ValidationError(f"Invalid message type: {e}")


class CreateMessageResponse:
    """Response model for message creation."""
    
    def __init__(
        self,
        success: bool,
        message_id: str,
        conversation_id: str,
        content: str,
        created_at: datetime,
        requires_classification: bool = False,
        requires_clustering: bool = False,
        error: str = None
    ):
        self.success = success
        self.message_id = message_id
        self.conversation_id = conversation_id
        self.content = content
        self.created_at = created_at
        self.requires_classification = requires_classification
        self.requires_clustering = requires_clustering
        self.error = error

    def to_dict(self) -> Dict[str, Any]:
        """Convert response to dictionary."""
        result = {
            "success": self.success,
            "message_id": self.message_id,
            "conversation_id": self.conversation_id,
            "content": self.content,
            "created_at": self.created_at.isoformat(),
        }
        
        if self.requires_classification:
            result["requires_classification"] = True
        
        if self.requires_clustering:
            result["requires_clustering"] = True
        
        if self.error:
            result["error"] = self.error
        
        return result


class CreateMessageUseCase:
    """
    Use case for creating new messages.
    
    Responsibilities:
    1. Validate message creation request
    2. Find or create conversation
    3. Create message entity
    4. Persist message
    5. Determine background processing requirements
    """

    def __init__(
        self,
        message_repository: MessageRepository,
        conversation_repository: ConversationRepository
    ):
        self._message_repository = message_repository
        self._conversation_repository = conversation_repository

    async def execute(self, request: CreateMessageRequest) -> CreateMessageResponse:
        """
        Execute the create message use case.
        
        Args:
            request: The message creation request
            
        Returns:
            CreateMessageResponse with operation result
            
        Raises:
            ValidationError: If request validation fails
            ApplicationError: If use case execution fails
        """
        try:
            # 1. Validate request
            request.validate()

            # 2. Find or create conversation
            conversation = await self._find_or_create_conversation(request.session_id)

            # 3. Create message entity
            message = self._create_message_entity(request, conversation.id)

            # 4. Persist message
            saved_message = await self._message_repository.create(message)

            # 5. Update conversation
            conversation.add_message(saved_message)
            await self._conversation_repository.update(conversation)

            # 6. Determine background processing needs
            requires_classification = message.role.can_be_classified()
            requires_clustering = message.role.is_human and message.has_sufficient_content_for_analysis()

            return CreateMessageResponse(
                success=True,
                message_id=str(saved_message.id),
                conversation_id=str(conversation.id),
                content=saved_message.content,
                created_at=saved_message.created_at,
                requires_classification=requires_classification,
                requires_clustering=requires_clustering
            )

        except ValidationError:
            # Re-raise validation errors
            raise
        except Exception as e:
            raise ApplicationError(
                f"Failed to create message: {str(e)}",
                {"session_id": request.session_id, "error": str(e)}
            )

    async def _find_or_create_conversation(self, session_id: str) -> Conversation:
        """Find existing conversation or create a new one."""
        # Try to find existing conversation
        conversation = await self._conversation_repository.get_by_session_id(session_id)
        
        if conversation:
            return conversation

        # Create new conversation
        new_conversation = Conversation(
            id=uuid.uuid4(),
            session_id=session_id,
            title="New Conversation",
            created_at=datetime.utcnow(),
            updated_at=datetime.utcnow(),
            meta={},
            messages=[]
        )
        
        return await self._conversation_repository.create(new_conversation)

    def _create_message_entity(self, request: CreateMessageRequest, conversation_id: uuid.UUID) -> Message:
        """Create a message entity from the request."""
        return Message(
            id=uuid.uuid4(),
            conversation_id=conversation_id,
            role=MessageRole.from_string(request.role),
            content=request.content.strip(),
            message_type=MessageType.from_string(request.message_type),
            created_at=datetime.utcnow(),
            meta=request.meta.copy()
        )

    async def get_message_by_id(self, message_id: str) -> Message:
        """
        Utility method to retrieve a message by ID.
        
        Args:
            message_id: UUID string of the message
            
        Returns:
            Message entity
            
        Raises:
            ValidationError: If message_id is invalid
            MessageNotFoundError: If message doesn't exist
        """
        try:
            message_uuid = uuid.UUID(message_id)
        except ValueError:
            raise ValidationError(f"Invalid message ID format: {message_id}")
        
        message = await self._message_repository.get_by_id(message_uuid)
        if not message:
            from core.exceptions import MessageNotFoundError
            raise MessageNotFoundError(message_id)
        
        return message