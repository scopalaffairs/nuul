"""
Dependency Injection Container

Centralized container for managing all application dependencies
following the Dependency Inversion Principle.
"""

from dependency_injector import containers, providers

from config import get_environment_settings


class Container(containers.DeclarativeContainer):
    """
    Application dependency injection container.
    
    This container manages all dependencies and their lifecycles,
    enabling loose coupling and testability.
    """

    # Configuration
    config = providers.Configuration()
    settings = providers.Singleton(get_environment_settings)

    # Database Infrastructure
    database_engine = providers.Callable(
        "infrastructure.database.engine.create_database_engine",
        database_url=settings.provided.database_url
    )

    database_session_factory = providers.Callable(
        "infrastructure.database.session.create_session_factory",
        engine=database_engine
    )

    # External Services
    openai_client = providers.Singleton(
        "infrastructure.external_apis.openai_client.OpenAIClient",
        api_key=config.provided.openai_api_key
    )

    qdrant_client = providers.Singleton(
        "infrastructure.external_apis.qdrant_client.QdrantClientWrapper", 
        url=config.provided.qdrant_url
    )

    # Repositories (Infrastructure Layer)
    conversation_repository = providers.Factory(
        "infrastructure.database.repositories.conversation_repository.SQLConversationRepository",
        session_factory=database_session_factory
    )

    message_repository = providers.Factory(
        "infrastructure.database.repositories.message_repository.SQLMessageRepository",
        session_factory=database_session_factory
    )

    classification_repository = providers.Factory(
        "infrastructure.database.repositories.classification_repository.SQLClassificationRepository",
        session_factory=database_session_factory
    )

    # Placeholder Domain Services (will be implemented in next phase)
    classification_service = providers.Object(None)  # Placeholder
    conversation_service = providers.Object(None)    # Placeholder  
    ai_response_service = providers.Object(None)     # Placeholder

    # Application Services (Use Cases)
    create_message_use_case = providers.Factory(
        "application.use_cases.create_message.CreateMessageUseCase",
        message_repository=message_repository,
        conversation_repository=conversation_repository
    )

    get_conversation_use_case = providers.Factory(
        "application.use_cases.get_conversation.GetConversationUseCase",
        conversation_repository=conversation_repository,
        message_repository=message_repository
    )

    # Placeholder for chat use case (needs AI service implementation)
    chat_with_ai_use_case = providers.Object(None)  # Placeholder
    extract_insights_use_case = providers.Object(None)  # Placeholder

    # Event Bus (for background tasks)  
    event_bus = providers.Singleton(
        "infrastructure.messaging.background_service.EventBus"
    )

    # Background Services
    background_task_service = providers.Factory(
        "infrastructure.messaging.background_service.BackgroundTaskService",
        event_bus=event_bus
    )


# Global container instance
container = Container()


def get_container() -> Container:
    """Get the application container instance."""
    return container


# Dependency provider functions for FastAPI
def get_create_message_use_case():
    """FastAPI dependency for CreateMessageUseCase."""
    return container.create_message_use_case()


def get_chat_with_ai_use_case():
    """FastAPI dependency for ChatWithAIUseCase."""
    # Placeholder implementation
    from application.use_cases.chat_with_ai import ChatResponse
    
    class PlaceholderChatUseCase:
        async def execute(self, request):
            return ChatResponse(
                success=False,
                user_message={"id": "placeholder", "content": request.content, "created_at": "2024-01-01T00:00:00Z"},
                ai_response={"content": "Chat functionality will be implemented in Phase 3", "error": True},
                conversation_id="placeholder",
                requires_background_processing=False
            )
    
    return PlaceholderChatUseCase()


def get_get_conversation_use_case():
    """FastAPI dependency for GetConversationUseCase.""" 
    return container.get_conversation_use_case()


def get_extract_insights_use_case():
    """FastAPI dependency for ExtractInsightsUseCase."""
    class PlaceholderInsightsUseCase:
        async def execute(self, session_id):
            return {"insights": [], "message": "Insights extraction will be implemented in Phase 3"}
    
    return PlaceholderInsightsUseCase()


def get_background_task_service():
    """FastAPI dependency for BackgroundTaskService."""
    return container.background_task_service()


# Testing utilities (only create when needed)
def create_test_container():
    """Create test container with mocked dependencies when needed."""
    try:
        # Only import test modules if they exist
        from tests.mocks.repositories import (
            MockConversationRepository,
            MockMessageRepository, 
            MockClassificationRepository
        )
        from tests.mocks.services import MockOpenAIClient
        
        class TestContainer(containers.DeclarativeContainer):
            conversation_repository = providers.Factory(MockConversationRepository)
            message_repository = providers.Factory(MockMessageRepository)
            classification_repository = providers.Factory(MockClassificationRepository)
            openai_client = providers.Factory(MockOpenAIClient)
        
        return TestContainer()
        
    except ImportError:
        # Test modules don't exist, return None
        return None


def override_container_for_testing():
    """Override container with test implementations."""
    test_container = create_test_container()
    if test_container:
        container.conversation_repository.override(test_container.conversation_repository)
        container.message_repository.override(test_container.message_repository)
        container.classification_repository.override(test_container.classification_repository)
        container.openai_client.override(test_container.openai_client)


def reset_container():
    """Reset container overrides (for testing cleanup)."""
    container.reset_override()


# Configuration helpers
def configure_container(**kwargs):
    """
    Configure the container with runtime values.
    
    Usage:
        configure_container(
            openai_api_key="sk-...",
            qdrant_url="http://localhost:6333"
        )
    """
    container.config.from_dict(kwargs)


def configure_container_from_env():
    """Configure container from environment variables."""
    import os
    
    config_dict = {}
    
    # OpenAI Configuration
    if openai_key := os.getenv("OPENAI_API_KEY"):
        config_dict["openai_api_key"] = openai_key
    
    # Qdrant Configuration
    if qdrant_url := os.getenv("QDRANT_URL", "http://qdrant:6333"):
        config_dict["qdrant_url"] = qdrant_url
    
    # Database Configuration
    if db_url := os.getenv("DATABASE_URL"):
        config_dict["database_url"] = db_url
    
    container.config.from_dict(config_dict)