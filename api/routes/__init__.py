"""
Routes package for the Agentic Knowledge API.

This package contains all API route definitions organized by functionality:
- messages: Message creation and management
- conversations: Conversation retrieval and management
- analytics: Analytics, search, and clustering functionality
"""

from .analytics import router as analytics_router
from .conversations import router as conversations_router
from .messages import router as messages_router

__all__ = ["messages_router", "conversations_router", "analytics_router"]
