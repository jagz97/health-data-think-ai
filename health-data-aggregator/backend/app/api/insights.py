"""
Insight Generation API Endpoints.

This module provides endpoints for AI-powered health insights:
    - GET /: Retrieve stored insights with filtering
    - POST /generate: Generate new insights from recent data
    - POST /daily-summary: Generate a daily health summary
    - POST /chat: Interactive wellness Q&A via RAG

Insights are generated using the WellnessRAG service which combines
semantic search over health documents with OpenAI for synthesis.
"""

from datetime import UTC, datetime
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import and_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_db
from app.middleware.auth import get_current_user
from app.models import (
    ActivityAnomaly,
    Anomaly,
    CalorieAnomaly,
    Correlation,
    DailyAggregate,
    HeartRateAnomaly,
    Insight,
    RecoveryAnomaly,
    SleepAnomaly,
    User,
)
from app.schemas import (
    AnomalyResponse,
    ChatRequest,
    ChatResponse,
    CorrelationResponse,
    InsightResponse,
)

router = APIRouter()


# =============================================================================
# Insight Retrieval
# =============================================================================


@router.get("/", response_model=list[InsightResponse])
async def get_insights(
    insight_type: str | None = None,
    severity: str | None = None,
    unread_only: bool = False,
    page: int = Query(1, ge=1),
    size: int = Query(20, ge=1, le=100),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """
    Get AI-generated insights for the current user.

    Retrieves stored insights with optional filtering by type and severity.
    Supports pagination for efficient loading.

    Args:
        insight_type: Filter by type (correlation, anomaly, recommendation).
        severity: Filter by severity (info, warning, critical).
        unread_only: If True, only return unread insights.
        page: Page number for pagination (1-indexed).
        size: Number of results per page (max 100).

    Returns:
        List of InsightResponse objects ordered by creation date (newest first).
    """
    query = select(Insight).where(Insight.user_id == current_user.id)

    if insight_type:
        query = query.where(Insight.insight_type == insight_type)
    if severity:
        query = query.where(Insight.severity == severity)
    if unread_only:
        query = query.where(Insight.is_read == False)  # noqa: E712

    query = query.order_by(Insight.created_at.desc())
    query = query.offset((page - 1) * size).limit(size)

    result = await db.execute(query)
    insights = result.scalars().all()

    return insights


# =============================================================================
# Insight Generation
# =============================================================================


@router.post("/generate")
async def generate_insights(
    days: int = Query(7, ge=1, le=90),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """
    Generate AI-powered health insights for recent data.

    Analyzes anomalies and patterns from the specified time period
    to generate proactive health observations and recommendations.

    Args:
        days: Number of days of data to analyze (1-90, default 7).

    Returns:
        dict containing:
            - insights: List of generated insight strings
            - period: Time period analyzed
            - anomalies_analyzed: Number of anomalies reviewed
    """
    from app.services.wellness_rag import WellnessRAG

    rag_service = WellnessRAG(db, current_user.id)
    result = await rag_service.get_health_insights(days=days)

    return {
        "insights": result["insights"],
        "period": result["period"],
        "anomalies_analyzed": result["anomalies_count"],
    }


# =============================================================================
# Daily Summary Generation
# =============================================================================


@router.post("/daily-summary")
async def generate_daily_summary(
    date: str = Query(..., description="Date in YYYY-MM-DD format"),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """
    Generate a comprehensive daily health summary.

    Combines daily aggregated metrics with detected anomalies to provide
    a personalized, AI-generated summary of the day's health data.

    Args:
        date: Target date in YYYY-MM-DD format.

    Returns:
        dict containing:
            - date: The requested date
            - date_label: Human-readable date (e.g., "January 15, 2024")
            - weekday: Day of week (e.g., "Monday")
            - summary: AI-generated summary text
            - metrics: Daily aggregate data (if available)
            - anomalies_count: Number of anomalies detected that day

    Raises:
        HTTPException: 400 if date format is invalid.
    """
    from app.services.wellness_rag import WellnessRAG

    # Parse the date
    try:
        target_date = datetime.strptime(date, "%Y-%m-%d")
        start_dt = target_date.replace(hour=0, minute=0, second=0, tzinfo=UTC)
        end_dt = target_date.replace(hour=23, minute=59, second=59, tzinfo=UTC)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail="Invalid date format. Use YYYY-MM-DD") from exc

    # Get daily aggregate
    result = await db.execute(
        select(DailyAggregate).where(
            and_(
                DailyAggregate.user_id == current_user.id,
                DailyAggregate.date >= start_dt,
                DailyAggregate.date <= end_dt,
            )
        )
    )
    daily_aggregate = result.scalar_one_or_none()

    # Get anomalies for that day from all domain tables
    all_anomalies = []
    domain_models = [
        ("heart_rate", HeartRateAnomaly),
        ("calorie", CalorieAnomaly),
        ("activity", ActivityAnomaly),
        ("sleep", SleepAnomaly),
        ("recovery", RecoveryAnomaly),
    ]

    for domain_name, model in domain_models:
        query = select(model).where(
            and_(
                model.user_id == current_user.id,
                model.detected_at >= start_dt,
                model.detected_at <= end_dt,
            )
        )
        anomaly_result = await db.execute(query)
        domain_anomalies = anomaly_result.scalars().all()
        for a in domain_anomalies:
            all_anomalies.append(
                {
                    "domain": domain_name,
                    "type": a.anomaly_type,
                    "severity": a.severity,
                    "description": a.description,
                }
            )

    # Format date nicely
    date_label = target_date.strftime("%B %d, %Y")
    weekday = target_date.strftime("%A")

    # Build context for AI summary
    metrics_context = []
    if daily_aggregate:
        if daily_aggregate.total_steps:
            metrics_context.append(f"Steps: {daily_aggregate.total_steps:,}")
        if daily_aggregate.avg_heart_rate:
            metrics_context.append(f"Average heart rate: {daily_aggregate.avg_heart_rate:.0f} bpm")
        if daily_aggregate.total_sleep_minutes:
            hours = daily_aggregate.total_sleep_minutes / 60
            metrics_context.append(f"Sleep: {hours:.1f} hours")
        if daily_aggregate.calories_burned:
            metrics_context.append(f"Calories burned: {daily_aggregate.calories_burned:,.0f}")
        if daily_aggregate.active_minutes:
            metrics_context.append(f"Active minutes: {daily_aggregate.active_minutes}")

    anomaly_context = []
    for a in all_anomalies:
        anomaly_context.append(f"- [{a['severity'].upper()}] {a['domain']}: {a['description']}")

    # Generate AI summary if we have data
    if not metrics_context and not anomaly_context:
        return {
            "date": date,
            "date_label": date_label,
            "weekday": weekday,
            "summary": f"No health data recorded for {weekday}, {date_label}.",
            "metrics": None,
            "anomalies_count": 0,
        }

    # Build prompt for AI
    prompt_parts = [f"Generate a brief, friendly daily health summary for {weekday}, {date_label}."]

    if metrics_context:
        prompt_parts.append("\nMetrics recorded:\n" + "\n".join(metrics_context))

    if anomaly_context:
        prompt_parts.append("\nNotable events detected:\n" + "\n".join(anomaly_context))

    prompt_parts.append(
        "\nProvide a 2-3 sentence personalized summary. Be encouraging but honest about any concerns. Don't just list the metrics - interpret them."
    )

    prompt = "\n".join(prompt_parts)

    # Use WellnessRAG to generate the summary
    rag_service = WellnessRAG(db, current_user.id)

    try:
        response = rag_service.client.chat.completions.create(
            model=rag_service.chat_model,
            messages=[
                {
                    "role": "system",
                    "content": "You are a friendly health assistant providing daily health summaries. Be concise, encouraging, and actionable.",
                },
                {"role": "user", "content": prompt},
            ],
            max_tokens=200,
            temperature=0.7,
        )
        summary = response.choices[0].message.content
    except Exception:
        # Fallback to a simple summary
        if anomaly_context:
            summary = f"On {weekday}, {len(all_anomalies)} health event(s) were detected. " + (
                metrics_context[0] if metrics_context else "Review the anomalies below for details."
            )
        else:
            summary = f"Your health metrics on {weekday} looked stable. " + (
                f"You recorded {metrics_context[0].lower()}." if metrics_context else ""
            )

    # Build metrics response
    metrics_response = None
    if daily_aggregate:
        metrics_response = {
            "steps": daily_aggregate.total_steps,
            "avg_heart_rate": round(daily_aggregate.avg_heart_rate)
            if daily_aggregate.avg_heart_rate
            else None,
            "sleep_hours": round(daily_aggregate.total_sleep_minutes / 60, 1)
            if daily_aggregate.total_sleep_minutes
            else None,
            "calories_burned": round(daily_aggregate.calories_burned)
            if daily_aggregate.calories_burned
            else None,
            "active_minutes": daily_aggregate.active_minutes,
        }

    return {
        "date": date,
        "date_label": date_label,
        "weekday": weekday,
        "summary": summary,
        "metrics": metrics_response,
        "anomalies_count": len(all_anomalies),
    }


# =============================================================================
# Correlation Endpoints
# =============================================================================


@router.get("/correlations", response_model=list[CorrelationResponse])
async def get_correlations(
    min_strength: float | None = Query(None, ge=-1, le=1),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """
    Get discovered correlations between health metrics.

    Returns statistical correlations found between different metric types,
    such as the relationship between sleep duration and heart rate.

    Args:
        min_strength: Minimum correlation coefficient to include (-1 to 1).

    Returns:
        List of CorrelationResponse objects ordered by strength.
    """
    query = select(Correlation).where(Correlation.user_id == current_user.id)

    if min_strength is not None:
        query = query.where(Correlation.correlation_coefficient >= min_strength)

    query = query.order_by(Correlation.correlation_coefficient.desc())

    result = await db.execute(query)
    correlations = result.scalars().all()

    return correlations


@router.post("/correlations/analyze")
async def analyze_correlations(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """
    Trigger correlation analysis on health data.

    Note: Currently not implemented. Will be integrated with RAG pipeline.

    Raises:
        HTTPException: 501 Not Implemented.
    """
    raise HTTPException(
        status_code=status.HTTP_501_NOT_IMPLEMENTED,
        detail="Correlation analysis will be re-implemented with RAG pipeline",
    )


# =============================================================================
# Legacy Anomaly Endpoints (prefer /api/v1/anomalies/ routes)
# =============================================================================


@router.get("/anomalies", response_model=list[AnomalyResponse])
async def get_anomalies(
    severity: str | None = None,
    unresolved_only: bool = False,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """
    Get detected anomalies from the legacy anomalies table.

    Note: For domain-specific anomalies with richer context,
    use the /api/v1/anomalies/ endpoints instead.

    Args:
        severity: Filter by severity (low, medium, high).
        unresolved_only: If True, only return unresolved anomalies.

    Returns:
        List of AnomalyResponse objects ordered by detection date.
    """
    query = select(Anomaly).where(Anomaly.user_id == current_user.id)

    if severity:
        query = query.where(Anomaly.severity == severity)
    if unresolved_only:
        query = query.where(Anomaly.is_resolved == False)  # noqa: E712

    query = query.order_by(Anomaly.detected_at.desc())

    result = await db.execute(query)
    anomalies = result.scalars().all()

    return anomalies


@router.post("/anomalies/detect")
async def detect_anomalies(
    days: int = Query(30, ge=1, le=365),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """
    Trigger domain-specific anomaly detection.

    Runs the DomainAnomalyDetector to analyze health data and
    populate domain-specific anomaly tables (heart rate, sleep, etc.).

    Note: Prefer using /api/v1/anomalies/detect for the primary endpoint.

    Returns:
        dict with message, total count, and breakdown by domain.
    """
    from app.services.domain_anomaly_detector import DomainAnomalyDetector

    detector = DomainAnomalyDetector(db, current_user.id)
    results = await detector.detect_all_domain_anomalies()

    total = sum(len(a) for a in results.values())
    return {
        "message": f"Detected {total} anomalies",
        "anomalies_count": total,
        "by_domain": {domain: len(anomalies) for domain, anomalies in results.items()},
    }


@router.patch("/anomalies/{anomaly_id}/resolve")
async def resolve_anomaly(
    anomaly_id: UUID,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """
    Mark a legacy anomaly as resolved.

    Args:
        anomaly_id: UUID of the anomaly to resolve.

    Returns:
        Success message.

    Raises:
        HTTPException: 404 if anomaly not found or not owned by user.
    """
    query = select(Anomaly).where(
        and_(
            Anomaly.id == anomaly_id,
            Anomaly.user_id == current_user.id,
        )
    )

    result = await db.execute(query)
    anomaly = result.scalar_one_or_none()

    if not anomaly:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Anomaly not found")

    anomaly.is_resolved = True
    await db.commit()

    return {"message": "Anomaly marked as resolved"}


# =============================================================================
# Chat / RAG Endpoints
# =============================================================================


@router.post("/chat", response_model=ChatResponse)
async def chat_with_health_data(
    chat_request: ChatRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """
    Chat with AI about your health data using RAG.

    Uses the WellnessRAG service to answer health-related questions
    by retrieving relevant context from indexed health documents
    and synthesizing an answer using OpenAI.

    Supported question types:
        - Causal: "Why did my heart rate drop yesterday?"
        - Historical: "Have I had similar sleep issues before?"
        - Factor: "What factors affect my heart rate?"
        - Correlation: "How does sleep correlate with my heart rate?"
        - Trend: "What's my step trend this week?"
        - Comparison: "How does today compare to last week?"
        - Recommendation: "What should I do to improve my sleep?"

    Args:
        chat_request: ChatRequest with message and optional context.

    Returns:
        ChatResponse with AI answer and source documents used.
    """
    from app.services.wellness_rag import WellnessRAG

    rag_service = WellnessRAG(db, current_user.id)
    result = await rag_service.answer_health_question(
        question=chat_request.message,
        include_sources=True,
    )

    return ChatResponse(
        response=result["answer"],
        sources=result.get("sources", []),
        confidence=None,  # Could add confidence scoring later
    )


# =============================================================================
# Individual Insight Management
# =============================================================================


@router.get("/{insight_id}", response_model=InsightResponse)
async def get_insight(
    insight_id: UUID,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """
    Get a specific insight by ID.

    Args:
        insight_id: UUID of the insight to retrieve.

    Returns:
        InsightResponse for the requested insight.

    Raises:
        HTTPException: 404 if insight not found or not owned by user.
    """
    query = select(Insight).where(
        and_(
            Insight.id == insight_id,
            Insight.user_id == current_user.id,
        )
    )

    result = await db.execute(query)
    insight = result.scalar_one_or_none()

    if not insight:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Insight not found")

    return insight


@router.patch("/{insight_id}/read")
async def mark_insight_read(
    insight_id: UUID,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """
    Mark an insight as read.

    Used for notification tracking to know which insights
    the user has already seen.

    Args:
        insight_id: UUID of the insight to mark as read.

    Returns:
        Success message.

    Raises:
        HTTPException: 404 if insight not found or not owned by user.
    """
    query = select(Insight).where(
        and_(
            Insight.id == insight_id,
            Insight.user_id == current_user.id,
        )
    )

    result = await db.execute(query)
    insight = result.scalar_one_or_none()

    if not insight:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Insight not found")

    insight.is_read = True
    await db.commit()

    return {"message": "Insight marked as read"}
