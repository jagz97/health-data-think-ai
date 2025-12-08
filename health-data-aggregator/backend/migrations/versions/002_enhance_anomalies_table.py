"""Enhance anomalies table with additional fields for better detection tracking.

Revision ID: 002_enhance_anomalies
Revises: 001_food_tracking
Create Date: 2025-12-06
"""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision = "002_enhance_anomalies"
down_revision = "001_food_tracking"
branch_labels = None
depends_on = None


def upgrade() -> None:
    """Add enhanced anomaly fields."""
    # Add anomaly_type column
    op.add_column(
        "anomalies",
        sa.Column("anomaly_type", sa.String(50), nullable=True),
    )

    # Add description column for human-readable explanation
    op.add_column(
        "anomalies",
        sa.Column("description", sa.Text(), nullable=True),
    )

    # Add ai_explanation column for Bedrock-generated insights
    op.add_column(
        "anomalies",
        sa.Column("ai_explanation", sa.Text(), nullable=True),
    )

    # Add context column for additional metadata
    op.add_column(
        "anomalies",
        sa.Column(
            "context", postgresql.JSON(astext_type=sa.Text()), nullable=True, server_default="{}"
        ),
    )

    # Add notification_sent_at column to track when user was notified
    op.add_column(
        "anomalies",
        sa.Column("notification_sent_at", sa.TIMESTAMP(timezone=True), nullable=True),
    )


def downgrade() -> None:
    """Remove enhanced anomaly fields."""
    op.drop_column("anomalies", "notification_sent_at")
    op.drop_column("anomalies", "context")
    op.drop_column("anomalies", "ai_explanation")
    op.drop_column("anomalies", "description")
    op.drop_column("anomalies", "anomaly_type")
