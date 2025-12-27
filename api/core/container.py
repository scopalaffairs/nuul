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

    # Repositories removed - not needed in simplified architecture
    # Routes now access database directly via models.py and schemas.py

    # Domain services removed - business logic now in apps/ modules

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


# Dependency provider functions removed - not needed in simplified architecture
# Routes now access services directly from apps/ modules


# Testing utilities removed - simplified architecture doesn't need complex mocking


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