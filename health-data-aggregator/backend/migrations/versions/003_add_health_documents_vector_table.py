"""Add health_documents table with pgvector embeddings for RAG.

This table stores human-readable health summaries with vector embeddings
for semantic search in the RAG wellness assistant.

Revision ID: 003_health_documents_vector
Revises: 002_enhance_anomalies
Create Date: 2025-12-06
"""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision = "003_health_documents_vector"
down_revision = "002_enhance_anomalies"
branch_labels = None
depends_on = None

# Vector dimensions for Amazon Titan Embed Text v2
EMBEDDING_DIMENSIONS = 1024


def upgrade() -> None:
    """Create health_documents table with vector embeddings."""

    # Ensure pgvector extension is available
    op.execute("CREATE EXTENSION IF NOT EXISTS vector")

    # Create document_type enum
    op.execute("""
        DO $$ BEGIN
            CREATE TYPE document_type AS ENUM (
                'anomaly_summary',
                'daily_summary', 
                'weekly_summary',
                'correlation',
                'pattern',
                'user_note'
            );
        EXCEPTION
            WHEN duplicate_object THEN null;
        END $$;
    """)

    # Create health_documents table
    op.create_table(
        "health_documents",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            primary_key=True,
            server_default=sa.text("uuid_generate_v4()"),
        ),
        sa.Column(
            "user_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("document_type", sa.String(50), nullable=False),
        sa.Column("content", sa.Text(), nullable=False),
        sa.Column(
            "metadata", postgresql.JSON(astext_type=sa.Text()), nullable=True, server_default="{}"
        ),
        sa.Column("source_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("source_type", sa.String(50), nullable=True),
        sa.Column("date_context", sa.Date(), nullable=True),
        sa.Column(
            "created_at",
            sa.TIMESTAMP(timezone=True),
            server_default=sa.text("NOW()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.TIMESTAMP(timezone=True),
            server_default=sa.text("NOW()"),
            onupdate=sa.text("NOW()"),
            nullable=True,
        ),
    )

    # Add vector column using raw SQL (pgvector type not natively supported by SQLAlchemy)
    op.execute("ALTER TABLE health_documents ADD COLUMN embedding vector(1024)")

    # Create indexes
    # User ID index for filtering
    op.create_index("ix_health_documents_user_id", "health_documents", ["user_id"])

    # Document type index for filtering by type
    op.create_index("ix_health_documents_document_type", "health_documents", ["document_type"])

    # Date context index for time-based filtering
    op.create_index("ix_health_documents_date_context", "health_documents", ["date_context"])

    # Source lookup index
    op.create_index("ix_health_documents_source", "health_documents", ["source_type", "source_id"])

    # Composite index for common query pattern: user + type + date range
    op.create_index(
        "ix_health_documents_user_type_date",
        "health_documents",
        ["user_id", "document_type", "date_context"],
    )

    # IVFFlat index for vector similarity search
    # Using cosine distance for semantic similarity
    # lists = sqrt(n) where n is expected number of vectors, start with 100 lists
    op.execute("""
        CREATE INDEX ix_health_documents_embedding 
        ON health_documents 
        USING ivfflat (embedding vector_cosine_ops)
        WITH (lists = 100);
    """)


def downgrade() -> None:
    """Drop health_documents table and related objects."""
    # Drop indexes
    op.execute("DROP INDEX IF EXISTS ix_health_documents_embedding")
    op.drop_index("ix_health_documents_user_type_date", table_name="health_documents")
    op.drop_index("ix_health_documents_source", table_name="health_documents")
    op.drop_index("ix_health_documents_date_context", table_name="health_documents")
    op.drop_index("ix_health_documents_document_type", table_name="health_documents")
    op.drop_index("ix_health_documents_user_id", table_name="health_documents")

    # Drop table
    op.drop_table("health_documents")

    # Drop enum type
    op.execute("DROP TYPE IF EXISTS document_type")
