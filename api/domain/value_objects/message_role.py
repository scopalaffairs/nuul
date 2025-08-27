"""
Message Role Value Object
"""

from enum import Enum


class MessageRole(Enum):
    """
    Represents the role of the message sender.
    
    Value object that encapsulates valid message roles and their behavior.
    """
    USER = "user"
    ASSISTANT = "assistant"
    SYSTEM = "system"

    def __str__(self) -> str:
        return self.value

    @property
    def is_human(self) -> bool:
        """Check if this role represents a human sender."""
        return self == MessageRole.USER

    @property
    def is_ai(self) -> bool:
        """Check if this role represents an AI sender."""
        return self == MessageRole.ASSISTANT

    @property
    def is_system(self) -> bool:
        """Check if this role represents a system message."""
        return self == MessageRole.SYSTEM

    @classmethod
    def from_string(cls, role_str: str) -> 'MessageRole':
        """
        Create MessageRole from string with validation.
        
        Args:
            role_str: String representation of the role
            
        Returns:
            MessageRole enum value
            
        Raises:
            ValueError: If role_str is not a valid role
        """
        if not role_str or not isinstance(role_str, str):
            raise ValueError("Role must be a non-empty string")
        
        role_str_clean = role_str.strip().lower()
        
        for role in cls:
            if role.value.lower() == role_str_clean:
                return role
        
        valid_roles = [role.value for role in cls]
        raise ValueError(f"Invalid role '{role_str}'. Valid roles: {valid_roles}")

    @classmethod
    def get_valid_roles(cls) -> list[str]:
        """Get list of all valid role strings."""
        return [role.value for role in cls]

    def can_be_classified(self) -> bool:
        """Check if messages with this role can be classified by AI."""
        # Only user messages are typically classified
        return self == MessageRole.USER

    def should_trigger_ai_response(self) -> bool:
        """Check if messages with this role should trigger an AI response."""
        return self == MessageRole.USER