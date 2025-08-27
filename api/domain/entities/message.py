"""
Message Domain Entity
"""

from dataclasses import dataclass
from datetime import datetime
from typing import Dict, List, Optional, Any
from uuid import UUID

from ..value_objects.message_role import MessageRole
from ..value_objects.message_type import MessageType


@dataclass
class Message:
    """
    Core message entity representing a single message in a conversation.
    
    Encapsulates business rules and invariants for messages.
    """
    id: UUID
    conversation_id: UUID
    role: MessageRole
    content: str
    message_type: MessageType
    created_at: datetime
    meta: Dict[str, Any]
    classification: Optional['Classification'] = None

    def __post_init__(self):
        """Enforce business invariants after initialization."""
        if not self.content or not self.content.strip():
            raise ValueError("Message content cannot be empty")
        
        if len(self.content) > 10000:
            raise ValueError("Message content cannot exceed 10,000 characters")

    @property
    def content_preview(self, max_length: int = 150) -> str:
        """Get a truncated preview of the message content."""
        if len(self.content) <= max_length:
            return self.content
        return self.content[:max_length] + "..."

    @property
    def word_count(self) -> int:
        """Get the approximate word count of the message."""
        return len(self.content.split())

    @property
    def is_user_message(self) -> bool:
        """Check if this is a user message."""
        return self.role == MessageRole.USER

    @property
    def is_ai_message(self) -> bool:
        """Check if this is an AI assistant message."""
        return self.role == MessageRole.ASSISTANT

    @property
    def is_classified(self) -> bool:
        """Check if this message has been classified."""
        return self.classification is not None

    def add_metadata(self, key: str, value: Any) -> None:
        """Add metadata to the message."""
        if not key or not key.strip():
            raise ValueError("Metadata key cannot be empty")
        
        self.meta[key] = value

    def get_metadata(self, key: str, default: Any = None) -> Any:
        """Get metadata value with default fallback."""
        return self.meta.get(key, default)

    def set_classification(self, classification: 'Classification') -> None:
        """
        Set the classification for this message.
        
        Business rule: Only user messages can be classified.
        """
        if not self.is_user_message:
            raise ValueError("Only user messages can be classified")
        
        if classification.message_id != self.id:
            raise ValueError("Classification message_id must match this message's id")
        
        self.classification = classification

    def has_sufficient_content_for_analysis(self, min_length: int = 10) -> bool:
        """Check if message has enough content for meaningful analysis."""
        return len(self.content.strip()) >= min_length

    def contains_keywords(self, keywords: List[str], case_sensitive: bool = False) -> bool:
        """Check if message content contains any of the given keywords."""
        if not keywords:
            return False
        
        content = self.content if case_sensitive else self.content.lower()
        search_keywords = keywords if case_sensitive else [k.lower() for k in keywords]
        
        return any(keyword in content for keyword in search_keywords)

    def get_tags(self) -> List[str]:
        """Get classification tags if available."""
        if not self.classification:
            return []
        return self.classification.get_tags()


# Forward reference resolution
from .classification import Classification
Message.__annotations__['classification'] = Optional[Classification]