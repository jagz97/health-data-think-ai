"""
SQLAlchemy ORM Models for Health Data Aggregator.

This module defines all database models for the application, including:
    - User: Authentication and user profile
    - DataSource: Connected health data sources (Fitbit, Apple Health, etc.)
    - HealthMetric: Individual health readings (heart rate, steps, etc.)
    - DailyAggregate: Computed daily summaries of health metrics
    - Insight: AI-generated health insights and recommendations
    - Correlation: Discovered correlations between metrics
    - Anomaly Tables: Domain-specific anomaly detection results
    - FoodDiary: Nutrition tracking from MyFitnessPal
    - HealthDocument: Vector embeddings for RAG search

All models use UUID primary keys and UTC timestamps with timezone support.
Indexes are defined for common query patterns to optimize performance.
"""

from datetime import UTC, datetime
from uuid import uuid4

from sqlalchemy import JSON, Boolean, Column, Float, ForeignKey, Index, Integer, String, Text
from sqlalchemy.dialects.postgresql import TIMESTAMP, UUID
from sqlalchemy.orm import relationship

from app.database import Base


def utc_now() -> datetime:
    """
    Return the current UTC time with timezone info.

    Returns:
        datetime: Current UTC datetime with tzinfo set.
    """
    return datetime.now(UTC)


# =============================================================================
# User & Authentication Models
# =============================================================================


class User(Base):
    """
    User account for authentication and data ownership.

    All health data is associated with a user via user_id foreign keys.
    Uses bcrypt-hashed passwords and JWT tokens for authentication.

    Attributes:
        id: UUID primary key.
        email: Unique email address for login.
        hashed_password: Bcrypt hash of user's password.
        full_name: Optional display name.
        is_active: Whether user can login (for soft-disable).
        is_superuser: Admin privileges flag.
        created_at: Account creation timestamp.
        updated_at: Last modification timestamp.
    """

    __tablename__ = "users"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid4)
    email = Column(String(255), unique=True, index=True, nullable=False)
    hashed_password = Column(String(255), nullable=False)
    full_name = Column(String(255))
    is_active = Column(Boolean, default=True)
    is_superuser = Column(Boolean, default=False)
    created_at = Column(TIMESTAMP(timezone=True), default=utc_now)
    updated_at = Column(TIMESTAMP(timezone=True), default=utc_now, onupdate=utc_now)

    # Relationships
    metrics = relationship("HealthMetric", back_populates="user")
    data_sources = relationship("DataSource", back_populates="user")
    insights = relationship("Insight", back_populates="user")


# =============================================================================
# Data Source Models
# =============================================================================


class DataSource(Base):
    """
    Connected health data source (e.g., Fitbit, Apple Health, Garmin).

    Stores OAuth tokens for API access and tracks synchronization state.
    Tokens should be encrypted at rest in production.

    Attributes:
        id: UUID primary key.
        user_id: Owner of this data source connection.
        source_type: Identifier like 'fitbit', 'apple_health', 'garmin'.
        access_token: OAuth access token (should be encrypted).
        refresh_token: OAuth refresh token (should be encrypted).
        token_expires_at: When the access token expires.
        last_sync_at: Last successful data sync timestamp.
        is_active: Whether to continue syncing from this source.
    """

    __tablename__ = "data_sources"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid4)
    user_id = Column(UUID(as_uuid=True), ForeignKey("users.id"), nullable=False)
    source_type = Column(String(50), nullable=False)  # fitbit, apple_health, etc.
    access_token = Column(Text)  # Encrypted
    refresh_token = Column(Text)  # Encrypted
    token_expires_at = Column(TIMESTAMP(timezone=True))
    last_sync_at = Column(TIMESTAMP(timezone=True))
    is_active = Column(Boolean, default=True)
    created_at = Column(TIMESTAMP(timezone=True), default=utc_now)

    # Relationships
    user = relationship("User", back_populates="data_sources")


# =============================================================================
# Health Metric Models
# =============================================================================


class HealthMetric(Base):
    """
    Individual health metric reading (time-series data point).

    Stores raw health data from various sources. Each record represents
    a single measurement at a specific point in time.

    Common metric_type values:
        - heart_rate: BPM reading
        - steps: Step count (typically hourly or daily)
        - sleep: Sleep duration in minutes
        - calories: Calories burned
        - weight: Body weight
        - hrv: Heart rate variability

    Indexes are optimized for:
        - User-specific time range queries
        - Metric type filtering
        - Source-based filtering

    Attributes:
        id: UUID primary key.
        user_id: Owner of this metric.
        source: Data source identifier (e.g., 'apple_health', 'fitbit').
        metric_type: Type of measurement (e.g., 'heart_rate', 'steps').
        value: Numeric value of the measurement.
        unit: Unit of measurement (e.g., 'bpm', 'steps', 'minutes').
        recorded_at: When this measurement was taken.
        metadata: Additional JSON data (device info, etc.).
    """

    __tablename__ = "health_metrics"
    __table_args__ = (
        # Optimized indexes for time-series queries
        Index("idx_health_metrics_user_time", "user_id", "recorded_at"),
        Index("idx_health_metrics_type_time", "metric_type", "recorded_at"),
        Index("idx_health_metrics_user_type_time", "user_id", "metric_type", "recorded_at"),
        Index("idx_health_metrics_source", "source"),
    )

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid4)
    user_id = Column(UUID(as_uuid=True), ForeignKey("users.id"), nullable=False)
    source = Column(String(50), nullable=False)  # Source of the data
    metric_type = Column(String(50), nullable=False)  # steps, heart_rate, sleep, etc.
    value = Column(Float, nullable=False)
    unit = Column(String(20))
    recorded_at = Column(TIMESTAMP(timezone=True), nullable=False)
    extra_data = Column("metadata", JSON, default={})  # "metadata" is reserved in SQLAlchemy
    created_at = Column(TIMESTAMP(timezone=True), default=utc_now)

    # Relationships
    user = relationship("User", back_populates="metrics")


# =============================================================================
# Aggregation Models
# =============================================================================


class DailyAggregate(Base):
    """
    Pre-computed daily aggregates of health metrics.

    Stores daily summaries computed from raw HealthMetric records.
    Used for dashboard display and trend analysis to avoid expensive
    real-time aggregation queries.

    Aggregates are computed by the AggregationService and include
    statistics like averages, min/max, and totals for each metric type.

    Attributes:
        id: UUID primary key.
        user_id: Owner of this aggregate.
        date: The date this aggregate represents (midnight UTC).
        total_steps: Sum of all step readings.
        avg_heart_rate: Mean heart rate for the day.
        min_heart_rate: Lowest heart rate recorded.
        max_heart_rate: Highest heart rate recorded.
        total_sleep_minutes: Total sleep duration.
        deep_sleep_minutes: Deep sleep stage duration.
        rem_sleep_minutes: REM sleep stage duration.
        light_sleep_minutes: Light sleep stage duration.
        calories_burned: Total calories burned.
        active_minutes: Minutes of active exercise.
        weight: Body weight (last reading of day).
        body_fat_percentage: Body fat % (last reading of day).
        hrv: Heart rate variability average.
        spo2: Blood oxygen saturation average.
        stress_score: Stress/recovery score.
        sources_used: List of data sources that contributed.
    """

    __tablename__ = "daily_aggregates"
    __table_args__ = (
        # Index for dashboard queries
        Index("idx_daily_aggregates_user_type_date", "user_id", "date"),
    )

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid4)
    user_id = Column(UUID(as_uuid=True), ForeignKey("users.id"), nullable=False)
    date = Column(TIMESTAMP(timezone=True), nullable=False)

    # Aggregated values
    total_steps = Column(Integer)
    avg_heart_rate = Column(Float)
    min_heart_rate = Column(Float)
    max_heart_rate = Column(Float)
    total_sleep_minutes = Column(Integer)
    deep_sleep_minutes = Column(Integer)
    rem_sleep_minutes = Column(Integer)
    light_sleep_minutes = Column(Integer)
    calories_burned = Column(Float)
    active_minutes = Column(Integer)
    weight = Column(Float)
    body_fat_percentage = Column(Float)
    hrv = Column(Float)  # Heart rate variability
    spo2 = Column(Float)  # Blood oxygen
    stress_score = Column(Float)

    # Metadata
    sources_used = Column(JSON, default=[])
    created_at = Column(TIMESTAMP(timezone=True), default=utc_now)
    updated_at = Column(TIMESTAMP(timezone=True), default=utc_now, onupdate=utc_now)


# =============================================================================
# AI-Generated Content Models
# =============================================================================


class Insight(Base):
    """
    AI-generated health insight or recommendation.

    Stores insights generated by the RAG service or anomaly detector.
    Insights can be correlations, anomaly explanations, or wellness tips.

    Attributes:
        id: UUID primary key.
        user_id: Owner of this insight.
        insight_type: Category (correlation, anomaly, recommendation).
        title: Short summary of the insight.
        description: Detailed explanation or recommendation.
        severity: Priority level (info, warning, critical).
        related_metrics: JSON array of metric types involved.
        confidence_score: AI confidence in this insight (0-1).
        is_read: Whether user has seen this insight.
    """

    __tablename__ = "insights"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid4)
    user_id = Column(UUID(as_uuid=True), ForeignKey("users.id"), nullable=False)
    insight_type = Column(String(50), nullable=False)  # correlation, anomaly, recommendation
    title = Column(String(255), nullable=False)
    description = Column(Text, nullable=False)
    severity = Column(String(20))  # info, warning, critical
    related_metrics = Column(JSON, default=[])
    confidence_score = Column(Float)
    is_read = Column(Boolean, default=False)
    created_at = Column(TIMESTAMP(timezone=True), default=utc_now)

    # Relationships
    user = relationship("User", back_populates="insights")


# =============================================================================
# Correlation Models
# =============================================================================


class Correlation(Base):
    """
    Discovered statistical correlation between two metrics.

    Stores correlation analysis results computed by the CorrelationService.
    Used to identify relationships like "sleep affects heart rate".

    Attributes:
        id: UUID primary key.
        user_id: Owner of this correlation.
        metric_a: First metric in the correlation pair.
        metric_b: Second metric in the correlation pair.
        correlation_coefficient: Pearson r value (-1 to 1).
        p_value: Statistical significance.
        sample_size: Number of data points analyzed.
        direction: positive or negative.
        strength: weak, moderate, or strong.
    """

    __tablename__ = "correlations"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid4)
    user_id = Column(UUID(as_uuid=True), ForeignKey("users.id"), nullable=False)
    metric_a = Column(String(50), nullable=False)
    metric_b = Column(String(50), nullable=False)
    correlation_coefficient = Column(Float, nullable=False)
    p_value = Column(Float)
    sample_size = Column(Integer)
    direction = Column(String(20))  # positive, negative
    strength = Column(String(20))  # weak, moderate, strong
    calculated_at = Column(TIMESTAMP(timezone=True), default=utc_now)


# =============================================================================
# Legacy Anomaly Model
# =============================================================================


class Anomaly(Base):
    """
    Legacy anomaly detection results (generic across all metric types).

    Note: New code should use domain-specific anomaly tables (HeartRateAnomaly,
    SleepAnomaly, etc.) which provide richer context for each anomaly type.

    Anomalies are detected using z-score analysis against user's baseline.
    Values with z-scores > 2.0 are flagged as potential anomalies.

    Attributes:
        id: UUID primary key.
        user_id: Owner of this anomaly.
        metric_type: Type of metric (heart_rate, steps, etc.).
        value: The anomalous value detected.
        expected_value: Baseline value for comparison.
        z_score: Standard deviations from baseline.
        detected_at: When the anomaly was recorded.
        severity: low (z>2), medium (z>2.5), high (z>3).
        is_resolved: Whether user has addressed this anomaly.
        anomaly_type: spike, drop, sustained_deviation, pattern_break.
        description: Human-readable explanation.
        ai_explanation: LLM-generated insight about the anomaly.
        context: JSON with additional analysis details.
    """

    __tablename__ = "anomalies"
    __table_args__ = (
        # Index for anomaly lookups
        Index("idx_anomalies_user_metric", "user_id", "metric_type", "detected_at"),
    )

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid4)
    user_id = Column(UUID(as_uuid=True), ForeignKey("users.id"), nullable=False)
    metric_type = Column(String(50), nullable=False)
    value = Column(Float, nullable=False)
    expected_value = Column(Float)
    z_score = Column(Float, nullable=False)
    detected_at = Column(TIMESTAMP(timezone=True), nullable=False)
    severity = Column(String(20))  # low, medium, high
    is_resolved = Column(Boolean, default=False)
    created_at = Column(TIMESTAMP(timezone=True), default=utc_now)

    # Enhanced anomaly fields
    anomaly_type = Column(String(50))  # spike, drop, sustained_deviation, pattern_break
    description = Column(Text)  # Human-readable explanation
    ai_explanation = Column(Text)  # Bedrock-generated insight
    context = Column(
        JSON, default={}
    )  # {"baseline_mean": 62, "baseline_std": 4, "days_elevated": 3}
    notification_sent_at = Column(TIMESTAMP(timezone=True))  # When user was notified


# =============================================================================
# Domain-Specific Anomaly Tables
# =============================================================================
# These tables provide rich, domain-specific context for different types of
# health anomalies. They enable better RAG summarization and more targeted
# insights compared to the generic Anomaly table.
# =============================================================================


class HeartRateAnomaly(Base):
    """
    Heart rate related anomalies with cardiac-specific context.

    Detects anomalies including:
        - hr_spike: Sudden heart rate elevation (z-score > threshold)
        - hr_drop: Sudden heart rate decrease
        - resting_hr_elevated: Morning resting HR above baseline
        - hrv_low: Heart rate variability below normal
        - hrv_drop: Sudden HRV decrease (stress indicator)

    The detector analyzes 14 days of heart rate data to establish
    user-specific baselines, then flags readings that deviate
    significantly from the norm.

    Attributes:
        anomaly_type: Category of heart rate anomaly detected.
        value: The actual heart rate value.
        expected_value: User's baseline for this context.
        z_score: Standard deviations from baseline.
        severity: low/medium/high based on z-score thresholds.
        hr_type: Whether this is active, resting, or recovery HR.
        peak_value: Maximum HR during the anomaly window.
        trough_value: Minimum HR during the anomaly window.
        duration_minutes: How long the anomaly persisted.
        recovery_time_minutes: Time to return to baseline.
        hrv_rmssd: HRV metric (root mean square successive diff).
        hrv_sdnn: HRV metric (standard deviation NN intervals).
        context: JSON with baseline_mean, baseline_std, percent_deviation.
    """

    __tablename__ = "heart_rate_anomalies"
    __table_args__ = (Index("idx_hr_anomalies_user_detected", "user_id", "detected_at"),)

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid4)
    user_id = Column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False)

    # Core anomaly fields
    anomaly_type = Column(
        String(50), nullable=False
    )  # hr_spike, hr_drop, resting_hr_elevated, hrv_low, hrv_drop
    value = Column(Float, nullable=False)  # Actual value recorded
    expected_value = Column(Float)  # Baseline/expected value
    z_score = Column(Float, nullable=False)
    severity = Column(String(20), nullable=False)  # low, medium, high
    detected_at = Column(TIMESTAMP(timezone=True), nullable=False)

    # Heart rate specific fields
    hr_type = Column(String(30))  # active, resting, recovery
    peak_value = Column(Float)  # Max HR during anomaly window
    trough_value = Column(Float)  # Min HR during anomaly window
    duration_minutes = Column(Integer)  # How long the anomaly lasted
    recovery_time_minutes = Column(Integer)  # Time to return to baseline

    # HRV specific fields (when anomaly_type is hrv_*)
    hrv_rmssd = Column(Float)  # Root mean square of successive differences
    hrv_sdnn = Column(Float)  # Standard deviation of NN intervals

    # Context and explanations
    description = Column(Text)
    ai_explanation = Column(Text)
    context = Column(JSON, default={})  # baseline_mean, baseline_std, percent_deviation, etc.

    # Source reference
    source_anomaly_id = Column(UUID(as_uuid=True), ForeignKey("anomalies.id"), nullable=True)

    # Status tracking
    is_resolved = Column(Boolean, default=False)
    notification_sent_at = Column(TIMESTAMP(timezone=True))
    created_at = Column(TIMESTAMP(timezone=True), default=utc_now)

    # Relationships
    user = relationship("User")


class SleepAnomaly(Base):
    """
    Sleep-related anomalies with comprehensive sleep metrics.

    Detects anomalies including:
        - duration_deficit: Slept significantly less than baseline
        - duration_excess: Slept significantly more than usual
        - quality_low: Poor sleep efficiency or score
        - stage_imbalance: Abnormal deep/REM/light sleep ratios
        - timing_irregular: Unusual bedtime or wake time

    Includes detailed sleep stage breakdown and timing analysis
    for rich context in RAG-generated summaries.

    Attributes:
        total_sleep_minutes: Total time asleep.
        deficit_minutes: Difference from target (negative = surplus).
        deep_sleep_minutes: Time in deep sleep stage.
        rem_sleep_minutes: Time in REM sleep stage.
        light_sleep_minutes: Time in light sleep stage.
        awake_minutes: Time awake during sleep period.
        sleep_efficiency: Percentage of time in bed actually asleep.
        times_awakened: Number of wake episodes during night.
        bedtime_deviation_minutes: Difference from usual bedtime.
    """

    __tablename__ = "sleep_anomalies"
    __table_args__ = (Index("idx_sleep_anomalies_user_detected", "user_id", "detected_at"),)

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid4)
    user_id = Column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False)

    # Core anomaly fields
    anomaly_type = Column(
        String(50), nullable=False
    )  # duration_deficit, duration_excess, quality_low, stage_imbalance, timing_irregular
    value = Column(Float, nullable=False)  # e.g., total sleep minutes
    expected_value = Column(Float)
    z_score = Column(Float, nullable=False)
    severity = Column(String(20), nullable=False)
    detected_at = Column(TIMESTAMP(timezone=True), nullable=False)  # Night of sleep

    # Sleep duration fields
    total_sleep_minutes = Column(Integer)
    deficit_minutes = Column(Integer)  # Negative = surplus
    target_sleep_minutes = Column(Integer)  # User's goal or baseline

    # Sleep stage fields (in minutes)
    deep_sleep_minutes = Column(Integer)
    rem_sleep_minutes = Column(Integer)
    light_sleep_minutes = Column(Integer)
    awake_minutes = Column(Integer)

    # Sleep quality fields
    sleep_efficiency = Column(Float)  # Percentage (0-100)
    sleep_score = Column(Float)  # If provided by device
    times_awakened = Column(Integer)

    # Timing fields
    bedtime = Column(TIMESTAMP(timezone=True))
    wake_time = Column(TIMESTAMP(timezone=True))
    bedtime_deviation_minutes = Column(Integer)  # vs usual bedtime

    # Context and explanations
    description = Column(Text)
    ai_explanation = Column(Text)
    context = Column(JSON, default={})

    # Source reference
    source_anomaly_id = Column(UUID(as_uuid=True), ForeignKey("anomalies.id"), nullable=True)

    # Status tracking
    is_resolved = Column(Boolean, default=False)
    notification_sent_at = Column(TIMESTAMP(timezone=True))
    created_at = Column(TIMESTAMP(timezone=True), default=utc_now)

    # Relationships
    user = relationship("User")


class CalorieAnomaly(Base):
    """
    Calorie and nutrition anomalies with macro breakdown.

    Detects anomalies including:
        - deficit: Daily intake below goal (potential undereating)
        - surplus: Daily intake above goal (overeating)
        - macro_imbalance: Protein/carbs/fat ratio off target
        - streak_deficit: Multiple consecutive days of deficit
        - high_sodium: Sodium intake above recommended levels
        - high_sugar: Sugar intake above recommended levels

    Integrates with FoodDiary entries for detailed nutrition context.
    Useful for identifying eating patterns that may affect health.

    Attributes:
        calories_consumed: Total calories eaten.
        calories_goal: User's target intake.
        calories_burned: Calories burned from activity.
        net_calories: consumed - burned.
        deficit_calories: Positive = under goal, negative = over.
        protein_grams, carbs_grams, fat_grams: Macro breakdown.
        protein_percent, carbs_percent, fat_percent: Macro ratios.
        streak_days: Consecutive days of this pattern.
        cumulative_deficit: Total deficit over streak period.
    """

    __tablename__ = "calorie_anomalies"
    __table_args__ = (Index("idx_calorie_anomalies_user_detected", "user_id", "detected_at"),)

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid4)
    user_id = Column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False)

    # Core anomaly fields
    anomaly_type = Column(
        String(50), nullable=False
    )  # deficit, surplus, macro_imbalance, streak_deficit, binge
    value = Column(Float, nullable=False)  # Actual calories consumed
    expected_value = Column(Float)  # Goal/baseline
    z_score = Column(Float, nullable=False)
    severity = Column(String(20), nullable=False)
    detected_at = Column(TIMESTAMP(timezone=True), nullable=False)

    # Calorie fields
    calories_consumed = Column(Integer)
    calories_goal = Column(Integer)
    calories_burned = Column(Integer)  # From activity
    net_calories = Column(Integer)  # consumed - burned
    deficit_calories = Column(Integer)  # Positive = deficit, negative = surplus

    # Macro fields (grams)
    protein_grams = Column(Float)
    carbs_grams = Column(Float)
    fat_grams = Column(Float)
    fiber_grams = Column(Float)
    sugar_grams = Column(Float)
    sodium_mg = Column(Float)

    # Macro imbalance indicators
    protein_percent = Column(Float)
    carbs_percent = Column(Float)
    fat_percent = Column(Float)
    imbalanced_macro = Column(String(20))  # Which macro is out of range

    # Streak tracking (for multi-day patterns)
    streak_days = Column(Integer)  # Consecutive days of this pattern
    cumulative_deficit = Column(Integer)  # Total over streak

    # Context and explanations
    description = Column(Text)
    ai_explanation = Column(Text)
    context = Column(JSON, default={})

    # Source reference
    source_anomaly_id = Column(UUID(as_uuid=True), ForeignKey("anomalies.id"), nullable=True)
    food_diary_id = Column(UUID(as_uuid=True), ForeignKey("food_diaries.id"), nullable=True)

    # Status tracking
    is_resolved = Column(Boolean, default=False)
    notification_sent_at = Column(TIMESTAMP(timezone=True))
    created_at = Column(TIMESTAMP(timezone=True), default=utc_now)

    # Relationships
    user = relationship("User")
    food_diary = relationship("FoodDiary")


class ActivityAnomaly(Base):
    """
    Physical activity anomalies with exercise-specific context.

    Detects anomalies including:
        - steps_low: Daily steps significantly below baseline
        - steps_high: Unusually high step count
        - inactive_day: Very low activity (sedentary day)
        - overtraining: Excessive workout intensity or duration
        - workout_intensity: Training load concerns

    Tracks both daily movement (steps, active minutes) and
    structured workouts for comprehensive activity analysis.

    Attributes:
        steps_count: Total daily steps.
        steps_goal: User's step goal.
        steps_deficit: Difference from goal.
        active_minutes: Minutes of moderate+ activity.
        sedentary_minutes: Minutes of sedentary time.
        workout_type: Type of exercise (running, cycling, etc.).
        workout_duration_minutes: Length of workout.
        workout_intensity: low/moderate/high/extreme.
        inactive_streak_days: Consecutive low-activity days.
    """

    __tablename__ = "activity_anomalies"
    __table_args__ = (Index("idx_activity_anomalies_user_detected", "user_id", "detected_at"),)

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid4)
    user_id = Column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False)

    # Core anomaly fields
    anomaly_type = Column(
        String(50), nullable=False
    )  # steps_low, steps_high, inactive_day, overtraining, workout_intensity
    value = Column(Float, nullable=False)
    expected_value = Column(Float)
    z_score = Column(Float, nullable=False)
    severity = Column(String(20), nullable=False)
    detected_at = Column(TIMESTAMP(timezone=True), nullable=False)

    # Step fields
    steps_count = Column(Integer)
    steps_goal = Column(Integer)
    steps_deficit = Column(Integer)

    # Activity time fields
    active_minutes = Column(Integer)
    sedentary_minutes = Column(Integer)
    floors_climbed = Column(Integer)

    # Distance/movement
    distance_meters = Column(Float)
    calories_burned = Column(Integer)

    # Workout specific
    workout_type = Column(String(50))  # running, cycling, strength, etc.
    workout_duration_minutes = Column(Integer)
    workout_intensity = Column(String(20))  # low, moderate, high, extreme

    # Streak tracking
    inactive_streak_days = Column(Integer)
    active_streak_days = Column(Integer)

    # Context and explanations
    description = Column(Text)
    ai_explanation = Column(Text)
    context = Column(JSON, default={})

    # Source reference
    source_anomaly_id = Column(UUID(as_uuid=True), ForeignKey("anomalies.id"), nullable=True)

    # Status tracking
    is_resolved = Column(Boolean, default=False)
    notification_sent_at = Column(TIMESTAMP(timezone=True))
    created_at = Column(TIMESTAMP(timezone=True), default=utc_now)

    # Relationships
    user = relationship("User")


class RecoveryAnomaly(Base):
    """
    Recovery and stress anomalies for training readiness assessment.

    Detects anomalies including:
        - hrv_declining: HRV trending downward over multiple days
        - stress_elevated: Sustained high stress levels
        - recovery_low: Poor recovery score
        - readiness_low: Low body readiness for training
        - strain_high: Excessive cumulative training strain

    Combines HRV analysis, stress metrics, and recovery indicators
    to assess overall readiness and prevent overtraining.

    Attributes:
        hrv_current: Current HRV reading.
        hrv_baseline: User's normal HRV.
        hrv_7day_avg: Rolling 7-day HRV average.
        hrv_trend: declining/stable/improving.
        hrv_trend_days: Days in current trend direction.
        stress_score: Stress level (0-100 if available).
        stress_level: low/moderate/high/very_high.
        recovery_score: Recovery readiness (0-100).
        body_battery: Garmin-style energy level (0-100).
    """

    __tablename__ = "recovery_anomalies"
    __table_args__ = (Index("idx_recovery_anomalies_user_detected", "user_id", "detected_at"),)

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid4)
    user_id = Column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False)

    # Core anomaly fields
    anomaly_type = Column(
        String(50), nullable=False
    )  # hrv_declining, stress_elevated, recovery_low, readiness_low, strain_high
    value = Column(Float, nullable=False)
    expected_value = Column(Float)
    z_score = Column(Float, nullable=False)
    severity = Column(String(20), nullable=False)
    detected_at = Column(TIMESTAMP(timezone=True), nullable=False)

    # HRV trend fields
    hrv_current = Column(Float)
    hrv_baseline = Column(Float)
    hrv_7day_avg = Column(Float)
    hrv_trend = Column(String(20))  # declining, stable, improving
    hrv_trend_days = Column(Integer)  # Days in current trend

    # Stress fields
    stress_score = Column(Float)  # 0-100 if available
    stress_level = Column(String(20))  # low, moderate, high, very_high
    stress_duration_hours = Column(Float)

    # Recovery fields
    recovery_score = Column(Float)  # 0-100 if available
    body_battery = Column(Float)  # Garmin-style 0-100
    readiness_score = Column(Float)  # Oura-style

    # Strain/load fields
    strain_score = Column(Float)  # WHOOP-style
    training_load = Column(Float)
    training_load_7day = Column(Float)

    # Physiological indicators
    resting_hr = Column(Float)
    respiratory_rate = Column(Float)
    skin_temperature_deviation = Column(Float)
    spo2 = Column(Float)

    # Context and explanations
    description = Column(Text)
    ai_explanation = Column(Text)
    context = Column(JSON, default={})

    # Source reference
    source_anomaly_id = Column(UUID(as_uuid=True), ForeignKey("anomalies.id"), nullable=True)

    # Status tracking
    is_resolved = Column(Boolean, default=False)
    notification_sent_at = Column(TIMESTAMP(timezone=True))
    created_at = Column(TIMESTAMP(timezone=True), default=utc_now)

    # Relationships
    user = relationship("User")


# =============================================================================
# Food Tracking Models (MyFitnessPal Integration)
# =============================================================================


class FoodDiary(Base):
    """
    Daily food diary entry containing nutrition summary for one day.

    Aggregates nutritional data from all meals in a day.
    Imported from MyFitnessPal diary exports (.tsv files).

    One FoodDiary record exists per user per day, containing:
        - Total nutritional values summed from all meals
        - Goal values for comparison (from MFP settings)
        - Links to individual FoodMeal records

    Attributes:
        date: The calendar date this diary represents.
        source: Data source (default: 'myfitnesspal').
        total_calories: Sum of calories from all meals.
        total_carbohydrates: Sum of carbs in grams.
        total_fat: Sum of fat in grams.
        total_protein: Sum of protein in grams.
        total_sodium: Sum of sodium in mg.
        total_sugar: Sum of sugar in grams.
        goal_*: User's daily goals for each nutrient.
    """

    __tablename__ = "food_diaries"
    __table_args__ = (Index("idx_food_diaries_user_date", "user_id", "date"),)

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid4)
    user_id = Column(UUID(as_uuid=True), ForeignKey("users.id"), nullable=False)
    date = Column(TIMESTAMP(timezone=True), nullable=False)
    source = Column(String(50), default="myfitnesspal")  # Source of the data

    # Daily totals (denormalized for quick access)
    total_calories = Column(Float)
    total_carbohydrates = Column(Float)
    total_fat = Column(Float)
    total_protein = Column(Float)
    total_sodium = Column(Float)
    total_sugar = Column(Float)

    # Goals for the day (from MFP)
    goal_calories = Column(Float)
    goal_carbohydrates = Column(Float)
    goal_fat = Column(Float)
    goal_protein = Column(Float)
    goal_sodium = Column(Float)
    goal_sugar = Column(Float)

    created_at = Column(TIMESTAMP(timezone=True), default=utc_now)
    updated_at = Column(TIMESTAMP(timezone=True), default=utc_now, onupdate=utc_now)

    # Relationships
    meals = relationship("FoodMeal", back_populates="diary", cascade="all, delete-orphan")


class FoodMeal(Base):
    """
    Single meal within a food diary (breakfast, lunch, dinner, snacks).

    Represents one meal occasion containing multiple FoodItem records.
    Meal names come directly from MyFitnessPal (e.g., "Breakfast",
    "Lunch", "Dinner", "Snacks", or custom meal names).

    Attributes:
        diary_id: Parent FoodDiary for this meal.
        meal_name: Name of the meal (e.g., "Breakfast", "Dinner").
        sequence: Order within the day (1=first meal, etc.).
        total_*: Sum of nutritional values from all items in meal.
    """

    __tablename__ = "food_meals"
    __table_args__ = (Index("idx_food_meals_diary", "diary_id"),)

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid4)
    diary_id = Column(UUID(as_uuid=True), ForeignKey("food_diaries.id"), nullable=False)
    meal_name = Column(String(100), nullable=False)  # "Breakfast", "Lunch", "MY food", etc.
    sequence = Column(Integer, default=1)  # Order within day

    # Meal totals (calculated from items)
    total_calories = Column(Float)
    total_carbohydrates = Column(Float)
    total_fat = Column(Float)
    total_protein = Column(Float)
    total_sodium = Column(Float)
    total_sugar = Column(Float)

    created_at = Column(TIMESTAMP(timezone=True), default=utc_now)

    # Relationships
    diary = relationship("FoodDiary", back_populates="meals")
    items = relationship("FoodItem", back_populates="meal", cascade="all, delete-orphan")


class FoodItem(Base):
    """
    Individual food item within a meal.

    Represents a single food entry logged in MyFitnessPal, including
    the food name, serving size, and complete nutritional breakdown.

    Names often include serving information (e.g., "Chicken Breast, 4 oz")
    as imported from MFP. Extended nutrition fields support future
    expansion for micronutrient tracking.

    Attributes:
        meal_id: Parent FoodMeal for this item.
        name: Full food name including serving description.
        brand: Brand name if available.
        serving_description: Serving size (e.g., "60 g", "1 bar").
        calories: Energy content in kcal.
        carbohydrates: Carbs in grams.
        fat: Total fat in grams.
        protein: Protein in grams.
        sodium: Sodium in milligrams.
        sugar: Sugar in grams.
        fiber: Dietary fiber in grams (optional).
        saturated_fat: Saturated fat in grams (optional).
    """

    __tablename__ = "food_items"
    __table_args__ = (
        Index("idx_food_items_meal", "meal_id"),
        Index("idx_food_items_name", "name"),
    )

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid4)
    meal_id = Column(UUID(as_uuid=True), ForeignKey("food_meals.id"), nullable=False)

    # Food identification
    name = Column(String(500), nullable=False)  # Full name including serving
    brand = Column(String(255))  # Extracted brand if available
    serving_description = Column(String(255))  # e.g., "60 g", "1 bar", "2 TALL"

    # Nutritional values per serving
    calories = Column(Float, default=0)
    carbohydrates = Column(Float, default=0)  # grams
    fat = Column(Float, default=0)  # grams
    protein = Column(Float, default=0)  # grams
    sodium = Column(Float, default=0)  # mg
    sugar = Column(Float, default=0)  # grams

    # Extended nutrition (for future expansion)
    fiber = Column(Float)  # grams
    saturated_fat = Column(Float)  # grams
    cholesterol = Column(Float)  # mg
    potassium = Column(Float)  # mg

    # Metadata
    extra_data = Column("metadata", JSON, default={})
    created_at = Column(TIMESTAMP(timezone=True), default=utc_now)

    # Relationships
    meal = relationship("FoodMeal", back_populates="items")


class HealthDocument(Base):
    """
    Vector-indexed health document for RAG semantic search.

    Stores human-readable health summaries with vector embeddings
    for the wellness chat assistant. The EmbeddingService generates
    embeddings using OpenAI's text-embedding-3-small model.

    Documents are created from various sources:
        - anomaly_summary: Summaries of detected anomalies
        - daily_summary: Daily health overview
        - weekly_summary: Weekly trend analysis
        - correlation: Discovered metric correlations
        - pattern: Identified behavioral patterns

    The embedding column stores 1536-dimensional vectors for
    pgvector similarity search. Semantic search finds relevant
    documents based on query similarity, enabling contextual
    RAG responses.

    Attributes:
        document_type: Category (anomaly_summary, daily_summary, etc.).
        content: Human-readable text that was embedded.
        doc_metadata: Additional structured data (JSON).
        source_id: UUID of the source record (anomaly, insight, etc.).
        source_type: Type of source record.
        date_context: The date this document describes.

    Note:
        The 'embedding' column is added via raw SQL migration
        since SQLAlchemy doesn't natively support pgvector types.
    """

    __tablename__ = "health_documents"
    __table_args__ = (
        Index("ix_health_documents_user_id", "user_id"),
        Index("ix_health_documents_document_type", "document_type"),
        Index("ix_health_documents_date_context", "date_context"),
        Index("ix_health_documents_source", "source_type", "source_id"),
        Index("ix_health_documents_user_type_date", "user_id", "document_type", "date_context"),
    )

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid4)
    user_id = Column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False)

    # Document classification
    document_type = Column(
        String(50), nullable=False
    )  # anomaly_summary, daily_summary, correlation, pattern

    # Content for RAG
    content = Column(Text, nullable=False)  # Human-readable text for embedding
    doc_metadata = Column(
        "metadata", JSON, default={}
    )  # Additional structured data (mapped to 'metadata' in DB)

    # Note: embedding column is vector(1024) - added via raw SQL after table creation
    # because SQLAlchemy doesn't natively support pgvector type

    # Source tracking
    source_id = Column(UUID(as_uuid=True), nullable=True)  # Reference to source anomaly/insight
    source_type = Column(String(50), nullable=True)  # anomaly, insight, metric, etc.

    # Time context
    date_context = Column(
        TIMESTAMP(timezone=True), nullable=True
    )  # The date this document is about

    # Timestamps
    created_at = Column(TIMESTAMP(timezone=True), default=utc_now)
    updated_at = Column(TIMESTAMP(timezone=True), default=utc_now, onupdate=utc_now)

    # Relationships
    user = relationship("User")
