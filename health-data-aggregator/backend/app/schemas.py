"""
Pydantic Schemas for API Request/Response Validation.

This module defines all Pydantic models used for:
    - Request body validation (Create/Update schemas)
    - Response serialization (Response schemas)
    - Data transfer objects between layers

All schemas use Pydantic v2 features:
    - `from_attributes = True` for ORM model conversion
    - `Field()` for validation constraints
    - Type hints for automatic validation

Naming Conventions:
    - *Base: Shared fields between create/update/response
    - *Create: Fields required for creating a resource
    - *Update: Fields that can be updated (usually all optional)
    - *Response: Fields returned to clients (includes id, timestamps)
"""

from datetime import datetime
from typing import Any
from uuid import UUID

from pydantic import BaseModel, EmailStr, Field

# =============================================================================
# User Schemas
# =============================================================================


class UserBase(BaseModel):
    """
    Base user schema with shared fields.

    Attributes:
        email: User's email address (validated format).
        full_name: Optional display name.
    """

    email: EmailStr
    full_name: str | None = None


class UserCreate(UserBase):
    """
    Schema for user registration.

    Extends UserBase with password requirement.
    Password must be at least 8 characters.
    """

    password: str = Field(..., min_length=8)


class UserUpdate(BaseModel):
    """
    Schema for updating user profile.

    All fields are optional - only provided fields are updated.
    """

    email: EmailStr | None = None
    full_name: str | None = None
    password: str | None = None


class UserResponse(UserBase):
    """
    User response schema for API responses.

    Includes server-generated fields like id and timestamps.
    """

    id: UUID
    is_active: bool
    created_at: datetime

    class Config:
        from_attributes = True


# =============================================================================
# Authentication Schemas
# =============================================================================


class Token(BaseModel):
    """
    JWT token response after successful authentication.

    Attributes:
        access_token: The JWT token string.
        token_type: Always "bearer" for Bearer token auth.
    """

    access_token: str
    token_type: str = "bearer"


class LoginRequest(BaseModel):
    """
    Login request with credentials.

    Attributes:
        email: User's email address.
        password: Plain text password (validated server-side).
    """

    email: str
    password: str


class TokenData(BaseModel):
    """
    Decoded JWT token payload.

    Used internally for passing user identity between middleware.
    """

    user_id: UUID | None = None


# =============================================================================
# Health Metric Schemas
# =============================================================================


class HealthMetricBase(BaseModel):
    """
    Base schema for health metric data.

    Attributes:
        source: Data source identifier (e.g., 'apple_health', 'fitbit').
        metric_type: Type of measurement (e.g., 'heart_rate', 'steps').
        value: Numeric value of the reading.
        unit: Unit of measurement (e.g., 'bpm', 'steps').
        recorded_at: Timestamp when measurement was taken.
        metadata: Additional context as JSON.
    """

    source: str
    metric_type: str
    value: float
    unit: str | None = None
    recorded_at: datetime
    metadata: dict | None = {}


class HealthMetricCreate(HealthMetricBase):
    """Schema for creating a single health metric reading."""

    pass


class HealthMetricResponse(HealthMetricBase):
    """
    Health metric response with server-generated fields.

    Includes the assigned UUID and creation timestamp.
    """

    id: UUID
    user_id: UUID
    created_at: datetime

    class Config:
        from_attributes = True


class HealthMetricBulkCreate(BaseModel):
    """
    Schema for bulk-creating multiple health metrics.

    Used for efficient batch imports of historical data.
    """

    metrics: list[HealthMetricCreate]


# =============================================================================
# Daily Aggregate Schemas
# =============================================================================


class DailyAggregateResponse(BaseModel):
    """
    Pre-computed daily health summary.

    Contains aggregated values for all health metrics for a single day.
    Used by the dashboard for efficient display without real-time computation.

    Attributes:
        total_steps: Sum of all step readings.
        avg_heart_rate: Mean heart rate for the day.
        min_heart_rate: Lowest heart rate recorded.
        max_heart_rate: Highest heart rate recorded.
        total_sleep_minutes: Total time asleep.
        deep_sleep_minutes: Deep sleep stage duration.
        rem_sleep_minutes: REM sleep stage duration.
        light_sleep_minutes: Light sleep stage duration.
        calories_burned: Total calories expended.
        active_minutes: Minutes of moderate+ activity.
        hrv: Heart rate variability average.
        spo2: Blood oxygen saturation average.
        sources_used: List of data sources that contributed.
    """

    id: UUID
    user_id: UUID
    date: datetime
    total_steps: int | None = None
    avg_heart_rate: float | None = None
    min_heart_rate: float | None = None
    max_heart_rate: float | None = None
    total_sleep_minutes: int | None = None
    deep_sleep_minutes: int | None = None
    rem_sleep_minutes: int | None = None
    light_sleep_minutes: int | None = None
    calories_burned: float | None = None
    active_minutes: int | None = None
    weight: float | None = None
    body_fat_percentage: float | None = None
    hrv: float | None = None
    spo2: float | None = None
    stress_score: float | None = None
    sources_used: list[str] = []

    class Config:
        from_attributes = True


# =============================================================================
# Data Source Schemas
# =============================================================================


class DataSourceCreate(BaseModel):
    """
    Schema for connecting a new health data source.

    Attributes:
        source_type: Identifier for the source (e.g., 'fitbit', 'garmin').
        access_token: OAuth access token for API access.
        refresh_token: OAuth refresh token for token renewal.
    """

    source_type: str
    access_token: str | None = None
    refresh_token: str | None = None


class DataSourceResponse(BaseModel):
    """
    Connected data source information.

    Returns status of a data source connection including
    last sync time and active status.
    """

    id: UUID
    source_type: str
    last_sync_at: datetime | None = None
    is_active: bool
    created_at: datetime

    class Config:
        from_attributes = True


# =============================================================================
# Insight Schemas
# =============================================================================


class InsightBase(BaseModel):
    """
    Base schema for AI-generated insights.

    Attributes:
        insight_type: Category (correlation, anomaly, recommendation).
        title: Short summary of the insight.
        description: Detailed explanation.
        severity: Priority level (info, warning, critical).
        related_metrics: List of metric types involved.
        confidence_score: AI confidence in this insight (0-1).
    """

    insight_type: str
    title: str
    description: str
    severity: str | None = "info"
    related_metrics: list[str] = []
    confidence_score: float | None = None


class InsightCreate(InsightBase):
    """Schema for creating a new insight record."""

    pass


class InsightResponse(InsightBase):
    """
    Insight response with server-generated fields.

    Includes read status for notification tracking.
    """

    id: UUID
    user_id: UUID
    is_read: bool
    created_at: datetime

    class Config:
        from_attributes = True


# =============================================================================
# Correlation Schemas
# =============================================================================


class CorrelationResponse(BaseModel):
    """
    Statistical correlation between two metrics.

    Represents a discovered relationship, e.g., "sleep affects heart rate".

    Attributes:
        metric_a: First metric in the correlation pair.
        metric_b: Second metric in the correlation pair.
        correlation_coefficient: Pearson r value (-1 to 1).
        p_value: Statistical significance (lower = more significant).
        sample_size: Number of data points analyzed.
        direction: 'positive' or 'negative'.
        strength: 'weak', 'moderate', or 'strong'.
    """

    id: UUID
    metric_a: str
    metric_b: str
    correlation_coefficient: float
    p_value: float | None = None
    sample_size: int | None = None
    direction: str | None = None
    strength: str | None = None
    calculated_at: datetime

    class Config:
        from_attributes = True


# =============================================================================
# Anomaly Schemas
# =============================================================================


class AnomalyResponse(BaseModel):
    """
    Detected anomaly in health metrics.

    Represents a significant deviation from the user's baseline.
    Includes both statistical context (z-score) and human-readable
    explanations for user-friendly display.

    Attributes:
        metric_type: Type of metric with the anomaly.
        value: The anomalous value detected.
        expected_value: User's baseline for comparison.
        z_score: Standard deviations from baseline.
        severity: low/medium/high based on z-score.
        is_resolved: Whether user has addressed this.
        anomaly_type: Category (spike, drop, etc.).
        description: Human-readable explanation.
        ai_explanation: LLM-generated insight.
        context: Additional analysis details (JSON).
    """

    id: UUID
    metric_type: str
    value: float
    expected_value: float | None = None
    z_score: float
    detected_at: datetime
    severity: str | None = None
    is_resolved: bool
    created_at: datetime
    # Enhanced fields
    anomaly_type: str | None = None
    description: str | None = None
    ai_explanation: str | None = None
    context: dict | None = None
    notification_sent_at: datetime | None = None

    class Config:
        from_attributes = True


class AnomalySummary(BaseModel):
    """
    Aggregated summary of user's anomalies.

    Used for dashboard overview widgets.
    """

    total_count: int
    by_severity: dict[str, int]
    by_metric: dict[str, int]
    unresolved: int


class RunDetectionRequest(BaseModel):
    """
    Request parameters for anomaly detection run.

    Attributes:
        baseline_days: Days of historical data for baseline (14-90).
        detection_days: Days to scan for anomalies (1-30).
    """

    baseline_days: int = Field(default=30, ge=14, le=90)
    detection_days: int = Field(default=7, ge=1, le=30)


class RunDetectionResponse(BaseModel):
    """
    Response from anomaly detection execution.

    Contains count and list of newly detected anomalies.
    """

    anomalies_found: int
    anomalies: list[AnomalyResponse]


# =============================================================================
# Food/Nutrition Schemas
# =============================================================================


class FoodItemBase(BaseModel):
    """
    Base schema for food item nutritional data.

    Attributes:
        name: Food name including serving description.
        calories: Energy content in kcal.
        carbohydrates: Carbs in grams.
        fat: Total fat in grams.
        protein: Protein in grams.
        sodium: Sodium in milligrams.
        sugar: Sugar in grams.
    """

    name: str
    serving_text: str | None = None
    calories: float = 0.0
    carbohydrates: float = 0.0
    fat: float = 0.0
    protein: float = 0.0
    sodium: float = 0.0
    sugar: float = 0.0
    fiber: float | None = None
    cholesterol: float | None = None
    saturated_fat: float | None = None
    trans_fat: float | None = None


class FoodItemCreate(FoodItemBase):
    """Schema for adding a food item to a meal."""

    pass


class FoodItemResponse(FoodItemBase):
    """Food item response with meal association."""

    id: UUID
    meal_id: UUID
    created_at: datetime

    class Config:
        from_attributes = True


class FoodMealBase(BaseModel):
    """
    Base schema for a meal (breakfast, lunch, dinner, snacks).

    Attributes:
        meal_type: Meal occasion name.
        total_*: Aggregate nutritional values from all items.
    """

    meal_type: str  # breakfast, lunch, dinner, snacks
    total_calories: float = 0.0
    total_carbohydrates: float = 0.0
    total_fat: float = 0.0
    total_protein: float = 0.0
    total_sodium: float = 0.0
    total_sugar: float = 0.0


class FoodMealCreate(FoodMealBase):
    """Schema for creating a meal with items."""

    items: list[FoodItemCreate] = []


class FoodMealResponse(FoodMealBase):
    """Meal response with nested food items."""

    id: UUID
    diary_id: UUID
    items: list[FoodItemResponse] = []
    created_at: datetime

    class Config:
        from_attributes = True


class FoodDiaryBase(BaseModel):
    """
    Base schema for daily food diary.

    Contains daily totals and goals for all macro nutrients.
    """

    date: datetime
    total_calories: float = 0.0
    total_carbohydrates: float = 0.0
    total_fat: float = 0.0
    total_protein: float = 0.0
    total_sodium: float = 0.0
    total_sugar: float = 0.0
    calorie_goal: float | None = None
    carbohydrate_goal: float | None = None
    fat_goal: float | None = None
    protein_goal: float | None = None
    sodium_goal: float | None = None
    sugar_goal: float | None = None


class FoodDiaryCreate(FoodDiaryBase):
    """Schema for creating a food diary with meals."""

    meals: list[FoodMealCreate] = []


class FoodDiaryResponse(FoodDiaryBase):
    """Full food diary response with nested meals and items."""

    id: UUID
    user_id: UUID
    meals: list[FoodMealResponse] = []
    created_at: datetime

    class Config:
        from_attributes = True


class FoodDiarySummary(BaseModel):
    """
    Lightweight food diary summary without nested items.

    Used for list views and dashboards where full details aren't needed.
    """

    id: UUID
    user_id: UUID
    date: datetime
    total_calories: float
    total_carbohydrates: float
    total_fat: float
    total_protein: float
    total_sodium: float
    total_sugar: float
    calorie_goal: float | None = None
    meal_count: int = 0
    item_count: int = 0

    class Config:
        from_attributes = True


# =============================================================================
# Chat/RAG Schemas
# =============================================================================


class ChatMessage(BaseModel):
    """
    Single message in a chat conversation.

    Attributes:
        role: 'user' or 'assistant'.
        content: The message text.
    """

    role: str  # user, assistant
    content: str


class ChatRequest(BaseModel):
    """
    Request to the wellness chat assistant.

    Attributes:
        message: User's health question.
        context: Previous messages for conversation context.
    """

    message: str
    context: list[ChatMessage] | None = []


class ChatResponse(BaseModel):
    """
    Response from the wellness chat assistant.

    Attributes:
        response: AI-generated answer to the health question.
        sources: Retrieved documents used for context.
        confidence: AI confidence score (0-1).
    """

    response: str
    sources: list[dict] = []
    confidence: float | None = None


# =============================================================================
# Generic Response Schemas
# =============================================================================


class MessageResponse(BaseModel):
    """Generic message response."""

    message: str


class PaginatedResponse(BaseModel):
    """Paginated response wrapper."""

    items: list[Any]
    total: int
    page: int
    size: int
    pages: int
