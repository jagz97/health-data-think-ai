"""
FastAPI Application Entry Point.

This module initializes and configures the FastAPI application, including:
    - Database connection and table creation
    - pgvector extension setup for RAG embeddings
    - CORS middleware for frontend access
    - Logging and error handling middleware
    - API router registration
    - Automatic data seeding for development

The application uses an async lifespan handler to manage startup and
shutdown tasks, ensuring clean database connections and proper resource
cleanup.

Startup Tasks:
    1. Create all database tables (if not exist)
    2. Add pgvector embedding column to health_documents
    3. Seed demo data if AUTO_SEED_DATA is enabled

API Routes:
    - /api/v1/health: Health check endpoints
    - /api/v1/users: Authentication and user management
    - /api/v1/metrics: Health metrics CRUD
    - /api/v1/insights: AI-generated insights and chat
    - /api/v1/anomalies: Anomaly detection and viewing
    - /api/v1/nutrition: Food diary and nutrition tracking
"""

import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api import anomalies, health, insights, metrics, nutrition, users
from app.config import settings
from app.database import Base, engine
from app.middleware.error_handler import error_handler_middleware
from app.middleware.logging import LoggingMiddleware
from app.services.seed import seed_database

logger = logging.getLogger(__name__)


# =============================================================================
# Database Initialization
# =============================================================================


async def add_vector_column_if_missing(conn) -> None:
    """
    Add pgvector embedding column to health_documents if it doesn't exist.

    This function ensures the vector column and IVFFlat index are present
    for semantic search functionality. It's called during startup after
    SQLAlchemy creates the base table structure.

    The embedding column stores 1536-dimensional vectors from OpenAI's
    text-embedding-3-small model. The IVFFlat index enables fast
    approximate nearest neighbor search using cosine similarity.

    Args:
        conn: AsyncConnection from SQLAlchemy engine.
    """
    from sqlalchemy import text

    # Check if column exists
    result = await conn.execute(
        text("""
        SELECT column_name FROM information_schema.columns
        WHERE table_name = 'health_documents' AND column_name = 'embedding'
    """)
    )

    if result.fetchone() is None:
        # Add vector column (1536 dimensions for OpenAI text-embedding-3-small)
        await conn.execute(text("ALTER TABLE health_documents ADD COLUMN embedding vector(1536)"))
        # Create IVFFlat index for cosine similarity search
        await conn.execute(
            text("""
            CREATE INDEX IF NOT EXISTS ix_health_documents_embedding
            ON health_documents USING ivfflat (embedding vector_cosine_ops)
            WITH (lists = 100)
        """)
        )
        logger.info("Added embedding column and index to health_documents")


# =============================================================================
# Application Lifespan
# =============================================================================


@asynccontextmanager
async def lifespan(app: FastAPI):
    """
    Application lifespan context manager.

    Handles startup and shutdown tasks:

    Startup:
        - Creates database tables from SQLAlchemy models
        - Adds pgvector embedding column if missing
        - Seeds demo data if AUTO_SEED_DATA is enabled

    Shutdown:
        - Disposes of database engine connections

    Yields:
        Control back to FastAPI to run the application.
    """
    # Startup
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
        # Add pgvector column after table creation
        await add_vector_column_if_missing(conn)

    # Auto-seed database if enabled
    if settings.AUTO_SEED_DATA:
        logger.info("Auto-seeding database...")
        await seed_database()
        logger.info("Database seeding complete")

    yield

    # Shutdown
    await engine.dispose()


# =============================================================================
# Application Setup
# =============================================================================


app = FastAPI(
    title="Health Data Aggregator",
    description="AI-powered health data aggregation and insights platform",
    version="0.1.0",
    lifespan=lifespan,
)


# =============================================================================
# Middleware Configuration
# =============================================================================

# Custom middleware (added first, runs after CORS)
app.middleware("http")(error_handler_middleware)
app.add_middleware(LoggingMiddleware)

# CORS middleware (added last, runs first to handle OPTIONS preflight)
# When allow_origins is ["*"], we can't use allow_credentials=True
cors_origins = settings.CORS_ORIGINS
allow_all_origins = cors_origins == ["*"]

app.add_middleware(
    CORSMiddleware,
    allow_origins=cors_origins,
    allow_credentials=not allow_all_origins,  # Can't use credentials with wildcard
    allow_methods=["*"],
    allow_headers=["*"],
)


# =============================================================================
# API Router Registration
# =============================================================================

app.include_router(health.router, prefix="/api/v1", tags=["health"])
app.include_router(users.router, prefix="/api/v1/users", tags=["users"])
app.include_router(metrics.router, prefix="/api/v1/metrics", tags=["metrics"])
app.include_router(insights.router, prefix="/api/v1/insights", tags=["insights"])
app.include_router(anomalies.router, prefix="/api/v1/anomalies", tags=["anomalies"])
app.include_router(nutrition.router, prefix="/api/v1/nutrition", tags=["nutrition"])


# =============================================================================
# Root Endpoint
# =============================================================================


@app.get("/")
async def root():
    """
    Root endpoint for basic API information.

    Returns:
        dict: API name and version information.
    """
    return {"message": "Health Data Aggregator API", "version": "0.1.0"}
