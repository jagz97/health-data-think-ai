"""
SQLAlchemy Database Configuration Module.

This module provides the async database engine, session factory, and base class
for ORM models. It uses SQLAlchemy 2.0's async support with PostgreSQL.

The database connection is configured via the DATABASE_URL environment variable,
which should be an async PostgreSQL connection string:
    postgresql+asyncpg://user:password@host:port/database

Usage:
    >>> from app.database import get_db, Base
    >>> async def my_endpoint(db: AsyncSession = Depends(get_db)):
    ...     result = await db.execute(select(User))
    ...     return result.scalars().all()
"""

from collections.abc import AsyncGenerator

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.orm import declarative_base

from app.config import settings

# =============================================================================
# Database Engine Configuration
# =============================================================================

# Create async engine with PostgreSQL + asyncpg driver
# echo=True in debug mode for SQL query logging
engine = create_async_engine(
    settings.DATABASE_URL,
    echo=settings.DEBUG,  # Log SQL queries when DEBUG=True
    future=True,  # Use SQLAlchemy 2.0 style
)


# =============================================================================
# Session Factory
# =============================================================================

# Create async session factory for dependency injection
# expire_on_commit=False prevents attribute access issues after commit
AsyncSessionLocal = async_sessionmaker(
    engine,
    class_=AsyncSession,
    expire_on_commit=False,  # Keep objects accessible after commit
    autocommit=False,
    autoflush=False,  # Manual flush control for better performance
)


# =============================================================================
# ORM Base Class
# =============================================================================

# Base class for all SQLAlchemy ORM models
Base = declarative_base()


# =============================================================================
# Dependency Injection
# =============================================================================


async def get_db() -> AsyncGenerator[AsyncSession, None]:
    """
    FastAPI dependency that provides a database session.

    Creates a new async session for each request, automatically handling
    commit on success and rollback on failure. The session is closed
    after the request completes.

    Yields:
        AsyncSession: An async SQLAlchemy session for database operations.

    Raises:
        Exception: Re-raises any database exception after rollback.

    Example:
        >>> @router.get("/users")
        >>> async def get_users(db: AsyncSession = Depends(get_db)):
        ...     result = await db.execute(select(User))
        ...     return result.scalars().all()
    """
    async with AsyncSessionLocal() as session:
        try:
            yield session
            await session.commit()
        except Exception:
            await session.rollback()
            raise
        finally:
            await session.close()
