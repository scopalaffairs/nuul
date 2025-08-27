"""
Get Conversation Use Case

Handles retrieval of conversations with their messages and metadata.
"""

import uuid
from typing import Dict, Any, List, Optional

from core.exceptions import ValidationError, ApplicationError, ConversationNotFoundError
from domain.entities.conversation import Conversation
from domain.entities.message import Message
from domain.repositories.conversation_repository import ConversationRepository
from domain.repositories.message_repository import MessageRepository


class GetConversationRequest:
    """Request model for getting a conversation."""
    
    def __init__(
        self,
        identifier: str,
        identifier_type: str = "session_id",  # "session_id" or "id"
        include_messages: bool = True,
        include_classifications: bool = True,
        message_limit: Optional[int] = None
    ):
        self.identifier = identifier
        self.identifier_type = identifier_type
        self.include_messages = include_messages
        self.include_classifications = include_classifications
        self.message_limit = message_limit

    def validate(self) -> None:
        """Validate the request."""
        if not self.identifier or not self.identifier.strip():
            raise ValidationError("Identifier is required")
        
        if self.identifier_type not in ["session_id", "id"]:
            raise ValidationError("Identifier type must be 'session_id' or 'id'")
        
        if self.identifier_type == "id":
            try:
                uuid.UUID(self.identifier)
            except ValueError:
                raise ValidationError("Invalid UUID format for conversation ID")
        
        if self.message_limit is not None and (self.message_limit < 0 or self.message_limit > 1000):
            raise ValidationError("Message limit must be between 0 and 1000")


class GetConversationResponse:
    """Response model for conversation retrieval."""
    
    def __init__(
        self,
        conversation: Conversation,
        messages: List[Message] = None,
        message_count: int = 0
    ):
        self.conversation = conversation
        self.messages = messages or []
        self.message_count = message_count

    def to_dict(self) -> Dict[str, Any]:
        """Convert response to dictionary."""
        result = {
            "id": str(self.conversation.id),
            "session_id": self.conversation.session_id,
            "title": self.conversation.title,
            "created_at": self.conversation.created_at.isoformat(),
            "updated_at": self.conversation.updated_at.isoformat(),
            "meta": self.conversation.meta,
            "message_count": self.message_count
        }

        if self.messages:
            result["messages"] = [
                {
                    "id": str(msg.id),
                    "role": str(msg.role),
                    "content": msg.content,
                    "message_type": str(msg.message_type),
                    "created_at": msg.created_at.isoformat(),
                    "meta": msg.meta,
                    "classification": (
                        {
                            "id": str(msg.classification.id),
                            "intent": msg.classification.intent,
                            "confidence": msg.classification.confidence,
                            "summary": msg.classification.summary,
                            "tags": msg.classification.get_tags(),
                            "created_at": msg.classification.created_at.isoformat()
                        } if msg.classification else None
                    )
                }
                for msg in self.messages
            ]
        else:
            result["messages"] = []

        return result


class GetConversationUseCase:
    """
    Use case for retrieving conversations.
    
    Responsibilities:
    1. Validate request
    2. Find conversation by identifier
    3. Load messages if requested
    4. Load classifications if requested
    5. Return formatted response
    """

    def __init__(
        self,
        conversation_repository: ConversationRepository,
        message_repository: MessageRepository
    ):
        self._conversation_repository = conversation_repository
        self._message_repository = message_repository

    async def execute(self, request: GetConversationRequest) -> GetConversationResponse:
        """
        Execute the get conversation use case.
        
        Args:
            request: The conversation retrieval request
            
        Returns:
            GetConversationResponse with conversation data
            
        Raises:
            ValidationError: If request validation fails
            ConversationNotFoundError: If conversation doesn't exist
            ApplicationError: If use case execution fails
        """
        try:
            # 1. Validate request
            request.validate()

            # 2. Find conversation
            conversation = await self._find_conversation(request)

            # 3. Load messages if requested
            messages = []
            message_count = 0

            if request.include_messages:
                messages = await self._load_messages(
                    conversation.id, 
                    request.message_limit
                )
                message_count = len(messages)
            else:
                # Get count only
                message_count = conversation.message_count

            return GetConversationResponse(
                conversation=conversation,
                messages=messages,
                message_count=message_count
            )

        except ValidationError:
            raise
        except ConversationNotFoundError:
            raise
        except Exception as e:
            raise ApplicationError(
                f"Failed to get conversation: {str(e)}",
                {
                    "identifier": request.identifier,
                    "identifier_type": request.identifier_type,
                    "error": str(e)
                }
            )

    async def _find_conversation(self, request: GetConversationRequest) -> Conversation:
        """Find conversation by identifier type."""
        conversation = None

        if request.identifier_type == "session_id":
            conversation = await self._conversation_repository.get_by_session_id(request.identifier)
        elif request.identifier_type == "id":
            conversation_uuid = uuid.UUID(request.identifier)
            conversation = await self._conversation_repository.get_by_id(conversation_uuid)

        if not conversation:
            raise ConversationNotFoundError(request.identifier, request.identifier_type)

        return conversation

    async def _load_messages(
        self, 
        conversation_id: uuid.UUID, 
        limit: Optional[int]
    ) -> List[Message]:
        """Load messages for the conversation."""
        return await self._message_repository.get_conversation_messages(
            conversation_id=conversation_id,
            limit=limit
        )

    async def get_conversation_stats(self, session_id: str) -> Dict[str, Any]:
        """
        Get detailed statistics for a conversation.
        
        Args:
            session_id: Session identifier
            
        Returns:
            Dictionary with conversation statistics
        """
        try:
            conversation = await self._conversation_repository.get_by_session_id(session_id)
            if not conversation:
                raise ConversationNotFoundError(session_id, "session_id")

            # Get message counts by role
            message_counts = await self._message_repository.get_message_count_by_role(conversation.id)

            # Get recent activity
            recent_messages = await self._message_repository.get_conversation_messages(
                conversation_id=conversation.id,
                limit=5
            )

            last_activity = None
            if recent_messages:
                last_activity = max(msg.created_at for msg in recent_messages)

            return {
                "conversation_id": str(conversation.id),
                "session_id": conversation.session_id,
                "title": conversation.title,
                "created_at": conversation.created_at.isoformat(),
                "updated_at": conversation.updated_at.isoformat(),
                "last_activity": last_activity.isoformat() if last_activity else None,
                "message_counts": message_counts,
                "total_messages": sum(message_counts.values()),
                "meta": conversation.meta
            }

        except ConversationNotFoundError:
            raise
        except Exception as e:
            raise ApplicationError(
                f"Failed to get conversation stats: {str(e)}",
                {"session_id": session_id}
            )

    async def list_conversations(
        self, 
        session_prefix: str = "",
        limit: int = 50,
        offset: int = 0
    ) -> List[Dict[str, Any]]:
        """
        List conversations with optional session prefix filter.
        
        Args:
            session_prefix: Optional prefix to filter session IDs
            limit: Maximum number of results
            offset: Number of results to skip
            
        Returns:
            List of conversation dictionaries
        """
        try:
            if session_prefix:
                conversations = await self._conversation_repository.list_by_session_prefix(
                    session_prefix=session_prefix,
                    limit=limit,
                    offset=offset
                )
            else:
                conversations = await self._conversation_repository.get_recent_conversations(limit=limit)

            return [
                {
                    "id": str(conv.id),
                    "session_id": conv.session_id,
                    "title": conv.title,
                    "created_at": conv.created_at.isoformat(),
                    "updated_at": conv.updated_at.isoformat(),
                    "message_count": conv.message_count,
                    "meta": conv.meta
                }
                for conv in conversations
            ]

        except Exception as e:
            raise ApplicationError(
                f"Failed to list conversations: {str(e)}",
                {"session_prefix": session_prefix, "limit": limit, "offset": offset}
            )