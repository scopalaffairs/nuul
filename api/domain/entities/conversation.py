"""
Conversation Domain Entity
"""

from dataclasses import dataclass
from datetime import datetime
from typing import Dict, List, Optional, Any
from uuid import UUID

from .message import Message


@dataclass
class Conversation:
    """
    Core conversation entity representing a session-based conversation.
    
    This entity encapsulates the business rules and invariants for conversations.
    """
    id: UUID
    session_id: str
    created_at: datetime
    updated_at: datetime
    meta: Dict[str, Any]
    messages: List[Message]
    title: Optional[str] = None
    source: str = "direct"  # chatgpt, file, direct

    def __post_init__(self):
        """Enforce business invariants after initialization."""
        if not self.session_id or not self.session_id.strip():
            raise ValueError("Conversation must have a valid session_id")
        
        if len(self.session_id) > 255:
            raise ValueError("Session ID cannot exceed 255 characters")

    @property
    def message_count(self) -> int:
        """Get the total number of messages in this conversation."""
        return len(self.messages)

    @property
    def user_message_count(self) -> int:
        """Get the number of user messages in this conversation."""
        return len([msg for msg in self.messages if msg.role == "user"])

    @property
    def ai_message_count(self) -> int:
        """Get the number of AI messages in this conversation."""
        return len([msg for msg in self.messages if msg.role == "assistant"])

    def add_message(self, message: Message) -> None:
        """
        Add a message to the conversation.
        
        Business rule: Messages must belong to this conversation.
        """
        if message.conversation_id != self.id:
            raise ValueError("Message conversation_id must match this conversation's id")
        
        self.messages.append(message)
        self.updated_at = datetime.utcnow()

    def get_recent_messages(self, limit: int = 10) -> List[Message]:
        """Get the most recent messages in chronological order."""
        if limit <= 0:
            raise ValueError("Limit must be positive")
        
        return sorted(self.messages, key=lambda m: m.created_at, reverse=True)[:limit]

    def get_user_messages(self) -> List[Message]:
        """Get all user messages in chronological order."""
        user_messages = [msg for msg in self.messages if msg.role == "user"]
        return sorted(user_messages, key=lambda m: m.created_at)

    def has_messages(self) -> bool:
        """Check if conversation has any messages."""
        return len(self.messages) > 0

    def update_title(self, new_title: str) -> None:
        """
        Update conversation title with business validation.
        """
        if not new_title or not new_title.strip():
            raise ValueError("Title cannot be empty")
        
        if len(new_title) > 500:
            raise ValueError("Title cannot exceed 500 characters")
        
        self.title = new_title.strip()
        self.updated_at = datetime.utcnow()

    def add_metadata(self, key: str, value: Any) -> None:
        """Add metadata to the conversation."""
        if not key or not key.strip():
            raise ValueError("Metadata key cannot be empty")
        
        self.meta[key] = value
        self.updated_at = datetime.utcnow()

    def get_metadata(self, key: str, default: Any = None) -> Any:
        """Get metadata value with default fallback."""
        return self.meta.get(key, default)