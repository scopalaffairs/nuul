"""
Database Session Management

Session factory and context managers for database operations.
"""

import logging
from contextlib import contextmanager
from typing import Generator

from sqlalchemy import Engine
from sqlalchemy.orm import sessionmaker, Session


logger = logging.getLogger(__name__)


def create_session_factory(engine: Engine) -> sessionmaker:
    """
    Create a session factory for the given engine.
    
    Args:
        engine: Database engine
        
    Returns:
        Configured session factory
    """
    session_factory = sessionmaker(
        bind=engine,
        autocommit=False,
        autoflush=False,
        expire_on_commit=False  # Keep objects accessible after commit
    )
    
    logger.info("✅ Database session factory created")
    return session_factory


@contextmanager
def get_db_session(session_factory: sessionmaker) -> Generator[Session, None, None]:
    """
    Context manager for database sessions.
    
    Args:
        session_factory: Session factory
        
    Yields:
        Database session
    """
    session = session_factory()
    try:
        yield session
        session.commit()
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()


class DatabaseSessionManager:
    """
    Database session manager for dependency injection.
    
    Provides session lifecycle management for repositories.
    """
    
    def __init__(self, session_factory: sessionmaker):
        self._session_factory = session_factory
        
    def get_session(self) -> Session:
        """Get a new database session."""
        return self._session_factory()
    
    @contextmanager
    def session_scope(self) -> Generator[Session, None, None]:
        """Context manager for database sessions with automatic commit/rollback."""
        session = self._session_factory()
        try:
            yield session
            session.commit()
        except Exception:
            session.rollback()
            raise
        finally:
            session.close()
    
    async def async_session_scope(self) -> Generator[Session, None, None]:
        """Async context manager for database sessions."""
        # For now, we'll use sync sessions
        # In a future version, we could migrate to async SQLAlchemy
        with self.session_scope() as session:
            yield session