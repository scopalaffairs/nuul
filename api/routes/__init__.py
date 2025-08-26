"""
Routes package for the Agentic Knowledge API.

This package contains all API route definitions organized by functionality:
- messages: Message creation and management
- conversations: Conversation retrieval and management
- analytics: Analytics, search, and clustering functionality
"""

from .analytics.analytics import router as analytics_router
from .analytics.classifications import router as classifications_router
from .analytics.clusters import router as clusters_router
from .analytics.status import router as status_router
from .analytics.suggest_tags import router as suggest_tags_router
from .conversations import router as conversations_router
from .messages import router as messages_router

__all__ = ["messages_router", "conversations_router", "analytics_router"]
