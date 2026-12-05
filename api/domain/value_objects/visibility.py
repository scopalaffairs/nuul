"""
Visibility Value Object

Defines visibility levels for media files and other content.
"""

from enum import Enum
from typing import Literal


class Visibility(str, Enum):
    """
    Visibility levels for media and content.
    
    Defines who can access the content:
    - PRIVATE: Only the owner can access
    - ORG: Members of the same organization can access  
    - PUBLIC: Anyone can access (useful for CDN caching)
    """
    PRIVATE = "private"
    ORG = "org"
    PUBLIC = "public"

    def __str__(self) -> str:
        return self.value

    def is_public(self) -> bool:
        """Check if visibility is public."""
        return self == Visibility.PUBLIC

    def is_private(self) -> bool:
        """Check if visibility is private."""
        return self == Visibility.PRIVATE

    def is_org_visible(self) -> bool:
        """Check if visibility is organization-level."""
        return self == Visibility.ORG

    def allows_caching(self) -> bool:
        """Check if this visibility level allows CDN caching."""
        return self == Visibility.PUBLIC

    def requires_authentication(self) -> bool:
        """Check if this visibility level requires authentication."""
        return self in (Visibility.PRIVATE, Visibility.ORG)

    @classmethod
    def from_string(cls, value: str) -> 'Visibility':
        """Create Visibility from string value."""
        try:
            return cls(value.lower())
        except ValueError:
            raise ValueError(f"Invalid visibility value: {value}. Must be one of: {', '.join([v.value for v in cls])}")

    @classmethod
    def default(cls) -> 'Visibility':
        """Get default visibility level."""
        return cls.PRIVATE


# Type alias for literal typing
VisibilityLiteral = Literal['private', 'org', 'public']