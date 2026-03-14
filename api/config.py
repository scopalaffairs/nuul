"""
Configuration management for the Agentic Knowledge API.
"""

import os
from typing import Optional

# Handle both pydantic v1 and v2
try:
    from pydantic_settings import BaseSettings
except ImportError:
    try:
        from pydantic import BaseSettings
    except ImportError:
        # Fallback for older versions
        class BaseSettings:
            def __init__(self, **kwargs):
                for key, value in kwargs.items():
                    setattr(self, key, value)


class Settings(BaseSettings):
    """Application settings with environment variable support."""

    # Database
    database_url: str = "postgresql://agent:secret@postgres:5432/agentic"

    # API Settings
    api_title: str = "Agentic Knowledge API"
    api_version: str = "1.0.0"
    api_description: str = "API for agentic knowledge management and analytics"

    # CORS Settings
    cors_origins: list = ["*"]
    cors_allow_credentials: bool = True
    cors_allow_methods: list = ["*"]
    cors_allow_headers: list = ["*"]

    # Analytics Settings
    clustering_temp_dir: str = "/tmp"
    max_search_results: int = 50
    default_search_limit: int = 10

    # Background Tasks
    enable_auto_clustering: bool = True
    classification_timeout: int = 30  # seconds

    # File Paths
    knowledge_report_path: str = "knowledge_analysis_report.json"
    clustering_state_path: str = "/tmp/clustering_state.json"
    cluster_result_path: str = "/tmp/last_cluster_result.json"
    auto_update_log_path: str = "/tmp/auto_update_log.json"

    class Config:
        env_file = ".env"
        env_prefix = "AGENTIC_"


# Global settings instance
settings = Settings()

# OpenAI model — override via OPENAI_MODEL env var in .env
OPENAI_MODEL = os.getenv("OPENAI_MODEL", "gpt-4.1-mini")


def get_settings() -> Settings:
    """Get application settings."""
    return settings


# Environment-specific configurations
class DevelopmentSettings(Settings):
    """Development environment settings."""

    debug: bool = True
    database_url: str = "postgresql://agent:secret@postgres:5432/agentic"


class ProductionSettings(Settings):
    """Production environment settings."""

    debug: bool = False
    cors_origins: list = [
        "https://your-frontend-domain.com",
        "https://api.your-domain.com",
    ]


class TestSettings(Settings):
    """Test environment settings."""

    database_url: str = "postgresql://agent:secret@postgres:5432/agentic_test"
    clustering_temp_dir: str = "/tmp/test"


def get_environment_settings() -> Settings:
    """Get settings based on environment."""
    env = os.getenv("ENVIRONMENT", "development").lower()

    if env == "production":
        return ProductionSettings()
    elif env == "test":
        return TestSettings()
    else:
        return DevelopmentSettings()
