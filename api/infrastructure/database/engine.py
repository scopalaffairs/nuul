"""
Database Engine Configuration

Centralized database engine management with connection pooling.
"""

import logging
from typing import Optional

from sqlalchemy import create_engine, Engine
from sqlalchemy.pool import StaticPool


logger = logging.getLogger(__name__)


def create_database_engine(
    database_url: str,
    echo: bool = False,
    pool_size: int = 5,
    max_overflow: int = 10,
    pool_pre_ping: bool = True,
    pool_recycle: int = 3600
) -> Engine:
    """
    Create a configured database engine.
    
    Args:
        database_url: Database connection URL
        echo: Whether to log SQL statements
        pool_size: Size of the connection pool
        max_overflow: Maximum overflow connections
        pool_pre_ping: Enable connection health checks
        pool_recycle: Recycle connections after this many seconds
        
    Returns:
        Configured SQLAlchemy engine
    """
    # Special handling for SQLite (for testing)
    if database_url.startswith("sqlite"):
        engine = create_engine(
            database_url,
            echo=echo,
            poolclass=StaticPool,
            connect_args={
                "check_same_thread": False,  # Required for SQLite with threading
            }
        )
        logger.info(f"✅ SQLite database engine created: {database_url}")
        return engine
    
    # PostgreSQL configuration
    engine = create_engine(
        database_url,
        echo=echo,
        pool_size=pool_size,
        max_overflow=max_overflow,
        pool_pre_ping=pool_pre_ping,
        pool_recycle=pool_recycle,
        # Connection arguments for PostgreSQL
        connect_args={
            "application_name": "agentic_api",
            "connect_timeout": 10,
        }
    )
    
    logger.info(f"✅ PostgreSQL database engine created with pool_size={pool_size}")
    return engine


def get_database_url_from_env() -> str:
    """
    Get database URL from environment with fallback.
    
    Returns:
        Database connection URL
    """
    import os
    
    # Check for DATABASE_URL first (production)
    if db_url := os.getenv("DATABASE_URL"):
        return db_url
    
    # Fallback to individual components
    db_host = os.getenv("DB_HOST", "postgres")
    db_port = os.getenv("DB_PORT", "5432") 
    db_user = os.getenv("DB_USER", "agent")
    db_password = os.getenv("DB_PASSWORD", "secret")
    db_name = os.getenv("DB_NAME", "agentic")
    
    return f"postgresql://{db_user}:{db_password}@{db_host}:{db_port}/{db_name}"


def create_test_engine() -> Engine:
    """
    Create an in-memory SQLite engine for testing.
    
    Returns:
        Test database engine
    """
    engine = create_engine(
        "sqlite:///:memory:",
        echo=False,
        poolclass=StaticPool,
        connect_args={"check_same_thread": False}
    )
    
    logger.info("✅ Test database engine created (SQLite in-memory)")
    return engine


def health_check_engine(engine: Engine) -> bool:
    """
    Perform a health check on the database engine.
    
    Args:
        engine: Database engine to check
        
    Returns:
        True if healthy, False otherwise
    """
    try:
        with engine.connect() as connection:
            connection.execute("SELECT 1")
        return True
    except Exception as e:
        logger.error(f"Database health check failed: {e}")
        return False