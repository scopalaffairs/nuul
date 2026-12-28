"""
Async database engine + session — the runway for migrating endpoints off the
synchronous engine (which blocks the event loop when called inside `async def`
handlers).

This lives ALONGSIDE the synchronous engine in `models.py`; nothing is forced to
use it. Endpoints opt in incrementally via `Depends(get_async_db)` as they are
migrated, each verified to keep its HTTP contract identical. Pool configuration
is shared with the sync engine (same env vars).
"""
from typing import AsyncGenerator

from sqlalchemy.ext.asyncio import (
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)

from models import DATABASE_URL, _engine_kwargs

# Same DSN as the sync engine, but using the asyncpg driver.
# (current deployments use a plain `postgresql://` URL.)
ASYNC_DATABASE_URL = DATABASE_URL.replace(
    "postgresql://", "postgresql+asyncpg://", 1
)

async_engine = create_async_engine(ASYNC_DATABASE_URL, **_engine_kwargs())
AsyncSessionLocal = async_sessionmaker(
    async_engine, class_=AsyncSession, expire_on_commit=False
)


async def get_async_db() -> AsyncGenerator[AsyncSession, None]:
    """FastAPI dependency yielding an AsyncSession.

    Commits on success, rolls back on error, always closes — mirroring the
    semantics of the sync `get_db` so migrated endpoints behave identically.
    """
    async with AsyncSessionLocal() as session:
        try:
            yield session
            await session.commit()
        except Exception:
            await session.rollback()
            raise
