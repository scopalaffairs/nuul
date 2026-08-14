"""
Qdrant client singleton, in the shell of a DI container.

This is a **holdover** from the removed Clean-Architecture layering, not a
pattern to extend. Do not wire new code through it — routes call `apps/`
service functions directly.

It survives for exactly one reason: `routes/analytics/qdrant_export.py`
resolves `container.qdrant_client` to get a shared Qdrant handle, and
`main.py` calls `configure_container_from_env()` to populate it.

Trimmed 2026-08-11. Five other providers (database_engine,
database_session_factory, openai_client, event_bus, background_task_service)
were declared here and **never resolved by anything**. Because
`dependency_injector` takes provider targets as strings and resolves them
lazily, they kept pointing at modules long after those modules died — the
declarations looked like evidence the modules were alive, and were the only
"references" a grep would find. Those modules have now been deleted and the
providers with them.
"""

from dependency_injector import containers, providers


class Container(containers.DeclarativeContainer):
    """Holds the shared Qdrant client. See the module docstring."""

    # Configuration
    config = providers.Configuration()

    # The only live provider. The DB engine lives in models.py; OpenAI access
    # goes through infrastructure/external_apis/openai_gateway.py.
    qdrant_client = providers.Singleton(
        "infrastructure.external_apis.qdrant_client.QdrantClientWrapper",
        url=config.provided.qdrant_url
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
    
    container.config.from_dict(config_dict)