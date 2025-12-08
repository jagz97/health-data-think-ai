"""Add domain-specific anomaly tables.

Creates specialized anomaly tables for better organization and richer domain-specific fields:
- heart_rate_anomalies: HR spikes, resting HR, HRV issues
- sleep_anomalies: Duration, quality, stage imbalances
- calorie_anomalies: Deficits, surplus, macro imbalances
- activity_anomalies: Steps, active minutes, workout issues
- recovery_anomalies: HRV trends, stress, recovery scores

Revision ID: 004_domain_anomaly_tables
Revises: 003_health_documents_vector
Create Date: 2025-12-06
"""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision = "004_domain_anomaly_tables"
down_revision = "003_health_documents_vector"
branch_labels = None
depends_on = None


def upgrade() -> None:
    """Create domain-specific anomaly tables."""

    # Heart Rate Anomalies
    op.create_table(
        "heart_rate_anomalies",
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
        # Core anomaly fields
        sa.Column("anomaly_type", sa.String(50), nullable=False),
        sa.Column("value", sa.Float(), nullable=False),
        sa.Column("expected_value", sa.Float()),
        sa.Column("z_score", sa.Float(), nullable=False),
        sa.Column("severity", sa.String(20), nullable=False),
        sa.Column("detected_at", sa.TIMESTAMP(timezone=True), nullable=False),
        # Heart rate specific fields
        sa.Column("hr_type", sa.String(30)),
        sa.Column("peak_value", sa.Float()),
        sa.Column("trough_value", sa.Float()),
        sa.Column("duration_minutes", sa.Integer()),
        sa.Column("recovery_time_minutes", sa.Integer()),
        # HRV specific fields
        sa.Column("hrv_rmssd", sa.Float()),
        sa.Column("hrv_sdnn", sa.Float()),
        # Context and explanations
        sa.Column("description", sa.Text()),
        sa.Column("ai_explanation", sa.Text()),
        sa.Column("context", postgresql.JSON(astext_type=sa.Text()), server_default="{}"),
        # Source reference
        sa.Column(
            "source_anomaly_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("anomalies.id")
        ),
        # Status tracking
        sa.Column("is_resolved", sa.Boolean(), server_default="false"),
        sa.Column("notification_sent_at", sa.TIMESTAMP(timezone=True)),
        sa.Column("created_at", sa.TIMESTAMP(timezone=True), server_default=sa.text("NOW()")),
    )
    op.create_index(
        "idx_hr_anomalies_user_detected", "heart_rate_anomalies", ["user_id", "detected_at"]
    )

    # Sleep Anomalies
    op.create_table(
        "sleep_anomalies",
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
        # Core anomaly fields
        sa.Column("anomaly_type", sa.String(50), nullable=False),
        sa.Column("value", sa.Float(), nullable=False),
        sa.Column("expected_value", sa.Float()),
        sa.Column("z_score", sa.Float(), nullable=False),
        sa.Column("severity", sa.String(20), nullable=False),
        sa.Column("detected_at", sa.TIMESTAMP(timezone=True), nullable=False),
        # Sleep duration fields
        sa.Column("total_sleep_minutes", sa.Integer()),
        sa.Column("deficit_minutes", sa.Integer()),
        sa.Column("target_sleep_minutes", sa.Integer()),
        # Sleep stage fields
        sa.Column("deep_sleep_minutes", sa.Integer()),
        sa.Column("rem_sleep_minutes", sa.Integer()),
        sa.Column("light_sleep_minutes", sa.Integer()),
        sa.Column("awake_minutes", sa.Integer()),
        # Sleep quality fields
        sa.Column("sleep_efficiency", sa.Float()),
        sa.Column("sleep_score", sa.Float()),
        sa.Column("times_awakened", sa.Integer()),
        # Timing fields
        sa.Column("bedtime", sa.TIMESTAMP(timezone=True)),
        sa.Column("wake_time", sa.TIMESTAMP(timezone=True)),
        sa.Column("bedtime_deviation_minutes", sa.Integer()),
        # Context and explanations
        sa.Column("description", sa.Text()),
        sa.Column("ai_explanation", sa.Text()),
        sa.Column("context", postgresql.JSON(astext_type=sa.Text()), server_default="{}"),
        # Source reference
        sa.Column(
            "source_anomaly_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("anomalies.id")
        ),
        # Status tracking
        sa.Column("is_resolved", sa.Boolean(), server_default="false"),
        sa.Column("notification_sent_at", sa.TIMESTAMP(timezone=True)),
        sa.Column("created_at", sa.TIMESTAMP(timezone=True), server_default=sa.text("NOW()")),
    )
    op.create_index(
        "idx_sleep_anomalies_user_detected", "sleep_anomalies", ["user_id", "detected_at"]
    )

    # Calorie Anomalies
    op.create_table(
        "calorie_anomalies",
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
        # Core anomaly fields
        sa.Column("anomaly_type", sa.String(50), nullable=False),
        sa.Column("value", sa.Float(), nullable=False),
        sa.Column("expected_value", sa.Float()),
        sa.Column("z_score", sa.Float(), nullable=False),
        sa.Column("severity", sa.String(20), nullable=False),
        sa.Column("detected_at", sa.TIMESTAMP(timezone=True), nullable=False),
        # Calorie fields
        sa.Column("calories_consumed", sa.Integer()),
        sa.Column("calories_goal", sa.Integer()),
        sa.Column("calories_burned", sa.Integer()),
        sa.Column("net_calories", sa.Integer()),
        sa.Column("deficit_calories", sa.Integer()),
        # Macro fields
        sa.Column("protein_grams", sa.Float()),
        sa.Column("carbs_grams", sa.Float()),
        sa.Column("fat_grams", sa.Float()),
        sa.Column("fiber_grams", sa.Float()),
        sa.Column("sugar_grams", sa.Float()),
        sa.Column("sodium_mg", sa.Float()),
        # Macro imbalance indicators
        sa.Column("protein_percent", sa.Float()),
        sa.Column("carbs_percent", sa.Float()),
        sa.Column("fat_percent", sa.Float()),
        sa.Column("imbalanced_macro", sa.String(20)),
        # Streak tracking
        sa.Column("streak_days", sa.Integer()),
        sa.Column("cumulative_deficit", sa.Integer()),
        # Context and explanations
        sa.Column("description", sa.Text()),
        sa.Column("ai_explanation", sa.Text()),
        sa.Column("context", postgresql.JSON(astext_type=sa.Text()), server_default="{}"),
        # Source reference
        sa.Column(
            "source_anomaly_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("anomalies.id")
        ),
        sa.Column("food_diary_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("food_diaries.id")),
        # Status tracking
        sa.Column("is_resolved", sa.Boolean(), server_default="false"),
        sa.Column("notification_sent_at", sa.TIMESTAMP(timezone=True)),
        sa.Column("created_at", sa.TIMESTAMP(timezone=True), server_default=sa.text("NOW()")),
    )
    op.create_index(
        "idx_calorie_anomalies_user_detected", "calorie_anomalies", ["user_id", "detected_at"]
    )

    # Activity Anomalies
    op.create_table(
        "activity_anomalies",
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
        # Core anomaly fields
        sa.Column("anomaly_type", sa.String(50), nullable=False),
        sa.Column("value", sa.Float(), nullable=False),
        sa.Column("expected_value", sa.Float()),
        sa.Column("z_score", sa.Float(), nullable=False),
        sa.Column("severity", sa.String(20), nullable=False),
        sa.Column("detected_at", sa.TIMESTAMP(timezone=True), nullable=False),
        # Step fields
        sa.Column("steps_count", sa.Integer()),
        sa.Column("steps_goal", sa.Integer()),
        sa.Column("steps_deficit", sa.Integer()),
        # Activity time fields
        sa.Column("active_minutes", sa.Integer()),
        sa.Column("sedentary_minutes", sa.Integer()),
        sa.Column("floors_climbed", sa.Integer()),
        # Distance/movement
        sa.Column("distance_meters", sa.Float()),
        sa.Column("calories_burned", sa.Integer()),
        # Workout specific
        sa.Column("workout_type", sa.String(50)),
        sa.Column("workout_duration_minutes", sa.Integer()),
        sa.Column("workout_intensity", sa.String(20)),
        # Streak tracking
        sa.Column("inactive_streak_days", sa.Integer()),
        sa.Column("active_streak_days", sa.Integer()),
        # Context and explanations
        sa.Column("description", sa.Text()),
        sa.Column("ai_explanation", sa.Text()),
        sa.Column("context", postgresql.JSON(astext_type=sa.Text()), server_default="{}"),
        # Source reference
        sa.Column(
            "source_anomaly_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("anomalies.id")
        ),
        # Status tracking
        sa.Column("is_resolved", sa.Boolean(), server_default="false"),
        sa.Column("notification_sent_at", sa.TIMESTAMP(timezone=True)),
        sa.Column("created_at", sa.TIMESTAMP(timezone=True), server_default=sa.text("NOW()")),
    )
    op.create_index(
        "idx_activity_anomalies_user_detected", "activity_anomalies", ["user_id", "detected_at"]
    )

    # Recovery Anomalies
    op.create_table(
        "recovery_anomalies",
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
        # Core anomaly fields
        sa.Column("anomaly_type", sa.String(50), nullable=False),
        sa.Column("value", sa.Float(), nullable=False),
        sa.Column("expected_value", sa.Float()),
        sa.Column("z_score", sa.Float(), nullable=False),
        sa.Column("severity", sa.String(20), nullable=False),
        sa.Column("detected_at", sa.TIMESTAMP(timezone=True), nullable=False),
        # HRV trend fields
        sa.Column("hrv_current", sa.Float()),
        sa.Column("hrv_baseline", sa.Float()),
        sa.Column("hrv_7day_avg", sa.Float()),
        sa.Column("hrv_trend", sa.String(20)),
        sa.Column("hrv_trend_days", sa.Integer()),
        # Stress fields
        sa.Column("stress_score", sa.Float()),
        sa.Column("stress_level", sa.String(20)),
        sa.Column("stress_duration_hours", sa.Float()),
        # Recovery fields
        sa.Column("recovery_score", sa.Float()),
        sa.Column("body_battery", sa.Float()),
        sa.Column("readiness_score", sa.Float()),
        # Strain/load fields
        sa.Column("strain_score", sa.Float()),
        sa.Column("training_load", sa.Float()),
        sa.Column("training_load_7day", sa.Float()),
        # Physiological indicators
        sa.Column("resting_hr", sa.Float()),
        sa.Column("respiratory_rate", sa.Float()),
        sa.Column("skin_temperature_deviation", sa.Float()),
        sa.Column("spo2", sa.Float()),
        # Context and explanations
        sa.Column("description", sa.Text()),
        sa.Column("ai_explanation", sa.Text()),
        sa.Column("context", postgresql.JSON(astext_type=sa.Text()), server_default="{}"),
        # Source reference
        sa.Column(
            "source_anomaly_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("anomalies.id")
        ),
        # Status tracking
        sa.Column("is_resolved", sa.Boolean(), server_default="false"),
        sa.Column("notification_sent_at", sa.TIMESTAMP(timezone=True)),
        sa.Column("created_at", sa.TIMESTAMP(timezone=True), server_default=sa.text("NOW()")),
    )
    op.create_index(
        "idx_recovery_anomalies_user_detected", "recovery_anomalies", ["user_id", "detected_at"]
    )


def downgrade() -> None:
    """Drop domain-specific anomaly tables."""
    op.drop_index("idx_recovery_anomalies_user_detected", table_name="recovery_anomalies")
    op.drop_table("recovery_anomalies")

    op.drop_index("idx_activity_anomalies_user_detected", table_name="activity_anomalies")
    op.drop_table("activity_anomalies")

    op.drop_index("idx_calorie_anomalies_user_detected", table_name="calorie_anomalies")
    op.drop_table("calorie_anomalies")

    op.drop_index("idx_sleep_anomalies_user_detected", table_name="sleep_anomalies")
    op.drop_table("sleep_anomalies")

    op.drop_index("idx_hr_anomalies_user_detected", table_name="heart_rate_anomalies")
    op.drop_table("heart_rate_anomalies")
