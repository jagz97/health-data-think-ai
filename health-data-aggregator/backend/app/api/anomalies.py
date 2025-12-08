"""Anomaly detection API endpoints."""

from datetime import UTC, datetime, timedelta
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import and_, func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_db
from app.middleware.auth import get_current_user
from app.models import (
    ActivityAnomaly,
    Anomaly,
    CalorieAnomaly,
    HeartRateAnomaly,
    RecoveryAnomaly,
    SleepAnomaly,
    User,
)
from app.schemas import AnomalyResponse

router = APIRouter()


@router.get("/", response_model=list[AnomalyResponse])
async def get_anomalies(
    metric_type: str | None = None,
    severity: str | None = None,
    unresolved_only: bool = False,
    days: int = Query(default=30, ge=1, le=365),
    page: int = Query(default=1, ge=1),
    size: int = Query(default=20, ge=1, le=100),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """
    Get user's detected anomalies from legacy anomalies table.

    For domain-specific anomalies, use /domain/* endpoints instead.
    """
    cutoff = datetime.now(UTC) - timedelta(days=days)

    query = select(Anomaly).where(
        and_(
            Anomaly.user_id == current_user.id,
            Anomaly.detected_at >= cutoff,
        )
    )

    if metric_type:
        query = query.where(Anomaly.metric_type == metric_type)
    if severity:
        query = query.where(Anomaly.severity == severity)
    if unresolved_only:
        query = query.where(Anomaly.is_resolved == False)  # noqa: E712

    query = query.order_by(Anomaly.detected_at.desc())
    query = query.offset((page - 1) * size).limit(size)

    result = await db.execute(query)
    anomalies = result.scalars().all()

    return anomalies


@router.post("/detect")
async def run_anomaly_detection(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """
    Run domain-specific anomaly detection.

    Analyzes health data and populates specialized anomaly tables:
    - heart_rate_anomalies: HR spikes, drops, daily patterns
    - activity_anomalies: Step deficits, inactive streaks
    - calorie_anomalies: Calorie deficits, surplus, macro imbalances, sodium/sugar

    These domain-specific anomalies have rich fields for RAG summarization.
    """
    from app.services.domain_anomaly_detector import DomainAnomalyDetector

    detector = DomainAnomalyDetector(db, current_user.id)
    results = await detector.detect_all_domain_anomalies()

    # Count high-severity anomalies
    high_severity_anomalies = []
    for _domain, anomalies in results.items():
        high_severity_anomalies.extend([a for a in anomalies if a.severity == "high"])

    return {
        "status": "success",
        "summary": {domain: len(anomalies) for domain, anomalies in results.items()},
        "total_anomalies": sum(len(a) for a in results.values()),
        "high_priority_count": len(high_severity_anomalies),
        "details": {
            domain: [
                {
                    "id": str(a.id),
                    "type": a.anomaly_type,
                    "severity": a.severity,
                    "description": a.description,
                    "detected_at": a.detected_at.isoformat() if a.detected_at else None,
                }
                for a in anomalies
            ]
            for domain, anomalies in results.items()
        },
    }


# ============================================================================
# Domain-Specific Anomaly List Endpoints
# ============================================================================


@router.get("/domain/summary")
async def get_domain_anomaly_summary(
    days: int = Query(7, description="Number of days to summarize"),
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Get a summary of all domain-specific anomalies."""
    cutoff = datetime.now(UTC) - timedelta(days=days)

    domains = {
        "heart_rate": HeartRateAnomaly,
        "sleep": SleepAnomaly,
        "calorie": CalorieAnomaly,
        "activity": ActivityAnomaly,
        "recovery": RecoveryAnomaly,
    }

    summary = {}
    for domain_name, model in domains.items():
        result = await db.execute(
            select(func.count(model.id), model.severity)
            .where(
                and_(
                    model.user_id == current_user.id,
                    model.detected_at >= cutoff,
                )
            )
            .group_by(model.severity)
        )
        rows = result.all()

        domain_summary = {"total": 0, "high": 0, "medium": 0, "low": 0}
        for count, severity in rows:
            domain_summary[severity] = count
            domain_summary["total"] += count

        summary[domain_name] = domain_summary

    total = sum(d["total"] for d in summary.values())
    high_priority = sum(d["high"] for d in summary.values())

    return {
        "period_days": days,
        "total_anomalies": total,
        "high_priority": high_priority,
        "by_domain": summary,
    }


@router.get("/domain/all")
async def get_all_domain_anomalies(
    days: int = Query(7, ge=1, le=365, description="Number of days to fetch"),
    start_date: str | None = Query(None, description="Start date (YYYY-MM-DD) for filtering"),
    end_date: str | None = Query(None, description="End date (YYYY-MM-DD) for filtering"),
    severity: str | None = Query(None, description="Filter by severity: low, medium, high"),
    limit: int = Query(50, le=200),
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """
    Get all anomalies from all domain-specific tables, unified into a single list.

    Useful for dashboard display. Returns anomalies sorted by detected_at descending.
    """
    # Determine date range
    if start_date and end_date:
        try:
            start_dt = datetime.strptime(start_date, "%Y-%m-%d").replace(tzinfo=UTC)
            end_dt = datetime.strptime(end_date, "%Y-%m-%d").replace(
                hour=23, minute=59, second=59, tzinfo=UTC
            )
        except ValueError as exc:
            raise HTTPException(
                status_code=400, detail="Invalid date format. Use YYYY-MM-DD"
            ) from exc
    else:
        end_dt = datetime.now(UTC)
        start_dt = end_dt - timedelta(days=days)

    all_anomalies = []

    # Fetch from each domain table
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
        if severity:
            query = query.where(model.severity == severity)

        result = await db.execute(query)
        domain_anomalies = result.scalars().all()

        for a in domain_anomalies:
            all_anomalies.append(
                {
                    "id": str(a.id),
                    "domain": domain_name,
                    "metric_type": domain_name,
                    "anomaly_type": a.anomaly_type,
                    "severity": a.severity,
                    "value": getattr(a, "value", None)
                    or getattr(a, "hr_value", None)
                    or getattr(a, "daily_calories", None)
                    or getattr(a, "step_count", None),
                    "expected_value": getattr(a, "baseline_mean", None)
                    or getattr(a, "goal_calories", None),
                    "z_score": getattr(a, "z_score", None),
                    "description": a.description,
                    "ai_explanation": getattr(a, "ai_explanation", None),
                    "detected_at": a.detected_at.isoformat() if a.detected_at else None,
                    "is_resolved": getattr(a, "is_resolved", False),
                    "context": getattr(a, "context", None),
                }
            )

    # Sort by detected_at descending and limit
    all_anomalies.sort(key=lambda x: x["detected_at"] or "", reverse=True)
    return all_anomalies[:limit]


@router.get("/domain/heart-rate")
async def list_heart_rate_anomalies(
    severity: str | None = Query(None, description="Filter by severity: low, medium, high"),
    anomaly_type: str | None = Query(
        None, description="Filter by type: hr_spike, hr_drop, resting_hr_elevated, hrv_low"
    ),
    days: int = Query(30, ge=1, le=365),
    limit: int = Query(50, le=100),
    offset: int = Query(0),
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """List heart rate anomalies for the current user."""
    cutoff = datetime.now(UTC) - timedelta(days=days)

    query = select(HeartRateAnomaly).where(
        and_(
            HeartRateAnomaly.user_id == current_user.id,
            HeartRateAnomaly.detected_at >= cutoff,
        )
    )

    if severity:
        query = query.where(HeartRateAnomaly.severity == severity)
    if anomaly_type:
        query = query.where(HeartRateAnomaly.anomaly_type == anomaly_type)

    query = query.order_by(HeartRateAnomaly.detected_at.desc()).limit(limit).offset(offset)

    result = await db.execute(query)
    anomalies = result.scalars().all()

    return {
        "anomalies": [
            {
                "id": str(a.id),
                "anomaly_type": a.anomaly_type,
                "value": a.value,
                "expected_value": a.expected_value,
                "z_score": a.z_score,
                "severity": a.severity,
                "hr_type": a.hr_type,
                "peak_value": a.peak_value,
                "trough_value": a.trough_value,
                "duration_minutes": a.duration_minutes,
                "description": a.description,
                "detected_at": a.detected_at.isoformat() if a.detected_at else None,
                "is_resolved": a.is_resolved,
            }
            for a in anomalies
        ],
        "total": len(anomalies),
        "limit": limit,
        "offset": offset,
    }


@router.get("/domain/sleep")
async def list_sleep_anomalies(
    severity: str | None = Query(None),
    anomaly_type: str | None = Query(
        None, description="Filter by type: duration_deficit, quality_low, stage_imbalance"
    ),
    days: int = Query(30, ge=1, le=365),
    limit: int = Query(50, le=100),
    offset: int = Query(0),
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """List sleep anomalies for the current user."""
    cutoff = datetime.now(UTC) - timedelta(days=days)

    query = select(SleepAnomaly).where(
        and_(
            SleepAnomaly.user_id == current_user.id,
            SleepAnomaly.detected_at >= cutoff,
        )
    )

    if severity:
        query = query.where(SleepAnomaly.severity == severity)
    if anomaly_type:
        query = query.where(SleepAnomaly.anomaly_type == anomaly_type)

    query = query.order_by(SleepAnomaly.detected_at.desc()).limit(limit).offset(offset)

    result = await db.execute(query)
    anomalies = result.scalars().all()

    return {
        "anomalies": [
            {
                "id": str(a.id),
                "anomaly_type": a.anomaly_type,
                "value": a.value,
                "expected_value": a.expected_value,
                "z_score": a.z_score,
                "severity": a.severity,
                "total_sleep_minutes": a.total_sleep_minutes,
                "deficit_minutes": a.deficit_minutes,
                "sleep_efficiency": a.sleep_efficiency,
                "deep_sleep_minutes": a.deep_sleep_minutes,
                "rem_sleep_minutes": a.rem_sleep_minutes,
                "times_awakened": a.times_awakened,
                "description": a.description,
                "detected_at": a.detected_at.isoformat() if a.detected_at else None,
                "is_resolved": a.is_resolved,
            }
            for a in anomalies
        ],
        "total": len(anomalies),
        "limit": limit,
        "offset": offset,
    }


@router.get("/domain/calorie")
async def list_calorie_anomalies(
    severity: str | None = Query(None),
    anomaly_type: str | None = Query(
        None, description="Filter by type: deficit, surplus, macro_imbalance, streak_deficit"
    ),
    days: int = Query(30, ge=1, le=365),
    limit: int = Query(50, le=100),
    offset: int = Query(0),
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """List calorie anomalies for the current user."""
    cutoff = datetime.now(UTC) - timedelta(days=days)

    query = select(CalorieAnomaly).where(
        and_(
            CalorieAnomaly.user_id == current_user.id,
            CalorieAnomaly.detected_at >= cutoff,
        )
    )

    if severity:
        query = query.where(CalorieAnomaly.severity == severity)
    if anomaly_type:
        query = query.where(CalorieAnomaly.anomaly_type == anomaly_type)

    query = query.order_by(CalorieAnomaly.detected_at.desc()).limit(limit).offset(offset)

    result = await db.execute(query)
    anomalies = result.scalars().all()

    return {
        "anomalies": [
            {
                "id": str(a.id),
                "anomaly_type": a.anomaly_type,
                "value": a.value,
                "expected_value": a.expected_value,
                "z_score": a.z_score,
                "severity": a.severity,
                "calories_consumed": a.calories_consumed,
                "calories_goal": a.calories_goal,
                "calories_burned": a.calories_burned,
                "net_calories": a.net_calories,
                "deficit_calories": a.deficit_calories,
                "protein_grams": a.protein_grams,
                "carbs_grams": a.carbs_grams,
                "fat_grams": a.fat_grams,
                "streak_days": a.streak_days,
                "description": a.description,
                "detected_at": a.detected_at.isoformat() if a.detected_at else None,
                "is_resolved": a.is_resolved,
            }
            for a in anomalies
        ],
        "total": len(anomalies),
        "limit": limit,
        "offset": offset,
    }


@router.get("/domain/activity")
async def list_activity_anomalies(
    severity: str | None = Query(None),
    anomaly_type: str | None = Query(
        None, description="Filter by type: steps_low, steps_high, inactive_day"
    ),
    days: int = Query(30, ge=1, le=365),
    limit: int = Query(50, le=100),
    offset: int = Query(0),
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """List activity anomalies for the current user."""
    cutoff = datetime.now(UTC) - timedelta(days=days)

    query = select(ActivityAnomaly).where(
        and_(
            ActivityAnomaly.user_id == current_user.id,
            ActivityAnomaly.detected_at >= cutoff,
        )
    )

    if severity:
        query = query.where(ActivityAnomaly.severity == severity)
    if anomaly_type:
        query = query.where(ActivityAnomaly.anomaly_type == anomaly_type)

    query = query.order_by(ActivityAnomaly.detected_at.desc()).limit(limit).offset(offset)

    result = await db.execute(query)
    anomalies = result.scalars().all()

    return {
        "anomalies": [
            {
                "id": str(a.id),
                "anomaly_type": a.anomaly_type,
                "value": a.value,
                "expected_value": a.expected_value,
                "z_score": a.z_score,
                "severity": a.severity,
                "steps_count": a.steps_count,
                "steps_goal": a.steps_goal,
                "steps_deficit": a.steps_deficit,
                "active_minutes": a.active_minutes,
                "sedentary_minutes": a.sedentary_minutes,
                "calories_burned": a.calories_burned,
                "inactive_streak_days": a.inactive_streak_days,
                "description": a.description,
                "detected_at": a.detected_at.isoformat() if a.detected_at else None,
                "is_resolved": a.is_resolved,
            }
            for a in anomalies
        ],
        "total": len(anomalies),
        "limit": limit,
        "offset": offset,
    }


@router.get("/domain/recovery")
async def list_recovery_anomalies(
    severity: str | None = Query(None),
    anomaly_type: str | None = Query(
        None, description="Filter by type: hrv_declining, stress_elevated, recovery_low"
    ),
    days: int = Query(30, ge=1, le=365),
    limit: int = Query(50, le=100),
    offset: int = Query(0),
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """List recovery anomalies for the current user."""
    cutoff = datetime.now(UTC) - timedelta(days=days)

    query = select(RecoveryAnomaly).where(
        and_(
            RecoveryAnomaly.user_id == current_user.id,
            RecoveryAnomaly.detected_at >= cutoff,
        )
    )

    if severity:
        query = query.where(RecoveryAnomaly.severity == severity)
    if anomaly_type:
        query = query.where(RecoveryAnomaly.anomaly_type == anomaly_type)

    query = query.order_by(RecoveryAnomaly.detected_at.desc()).limit(limit).offset(offset)

    result = await db.execute(query)
    anomalies = result.scalars().all()

    return {
        "anomalies": [
            {
                "id": str(a.id),
                "anomaly_type": a.anomaly_type,
                "value": a.value,
                "expected_value": a.expected_value,
                "z_score": a.z_score,
                "severity": a.severity,
                "hrv_current": a.hrv_current,
                "hrv_baseline": a.hrv_baseline,
                "hrv_trend": a.hrv_trend,
                "stress_score": a.stress_score,
                "recovery_score": a.recovery_score,
                "resting_hr": a.resting_hr,
                "description": a.description,
                "detected_at": a.detected_at.isoformat() if a.detected_at else None,
                "is_resolved": a.is_resolved,
            }
            for a in anomalies
        ],
        "total": len(anomalies),
        "limit": limit,
        "offset": offset,
    }


# ============================================================================
# Legacy Generic Anomaly Endpoints
# ============================================================================


@router.get("/{anomaly_id}", response_model=AnomalyResponse)
async def get_anomaly(
    anomaly_id: UUID,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Get a specific anomaly by ID."""
    query = select(Anomaly).where(
        and_(
            Anomaly.id == anomaly_id,
            Anomaly.user_id == current_user.id,
        )
    )

    result = await db.execute(query)
    anomaly = result.scalar_one_or_none()

    if not anomaly:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Anomaly not found",
        )

    return anomaly


@router.patch("/{anomaly_id}/resolve")
async def resolve_anomaly(
    anomaly_id: UUID,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Mark an anomaly as resolved/acknowledged."""
    # Verify ownership
    query = select(Anomaly).where(
        and_(
            Anomaly.id == anomaly_id,
            Anomaly.user_id == current_user.id,
        )
    )

    result = await db.execute(query)
    anomaly = result.scalar_one_or_none()

    if not anomaly:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Anomaly not found",
        )

    # Update to resolved
    stmt = update(Anomaly).where(Anomaly.id == anomaly_id).values(is_resolved=True)
    await db.execute(stmt)
    await db.commit()

    return {"status": "resolved", "anomaly_id": str(anomaly_id)}


@router.post("/{anomaly_id}/explain")
async def get_ai_explanation(
    anomaly_id: UUID,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """
    Get AI-generated explanation for an anomaly.

    Uses AWS Bedrock to analyze the anomaly in context
    and provide actionable insights.
    """
    # TODO: Re-implement with RAG pipeline
    raise HTTPException(
        status_code=status.HTTP_501_NOT_IMPLEMENTED,
        detail="AI explanation will be re-implemented with RAG pipeline",
    )


# =============================================================================
# Summary Generator Endpoints
# =============================================================================


@router.get("/summaries/daily/{date}")
async def get_daily_summary(
    date: str,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """
    Get a human-readable summary of health data for a specific date.

    Date format: YYYY-MM-DD (e.g., 2025-12-04)
    """
    from datetime import date as date_type

    from app.services.summary_generator import SummaryGenerator

    try:
        target_date = date_type.fromisoformat(date)
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid date format. Use YYYY-MM-DD",
        ) from exc

    generator = SummaryGenerator(db, current_user.id)
    summary = await generator.generate_daily_health_summary(target_date)

    return {
        "date": date,
        "summary": summary,
    }


@router.get("/summaries/anomaly/{domain}/{anomaly_id}")
async def get_anomaly_summary(
    domain: str,
    anomaly_id: UUID,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """
    Get a rich, human-readable summary for a specific anomaly.

    Domain options: heart-rate, calorie, activity, sleep, recovery
    """
    from app.services.summary_generator import SummaryGenerator

    # Map domain to model
    domain_models = {
        "heart-rate": HeartRateAnomaly,
        "calorie": CalorieAnomaly,
        "activity": ActivityAnomaly,
        "sleep": SleepAnomaly,
        "recovery": RecoveryAnomaly,
    }

    model = domain_models.get(domain)
    if not model:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Invalid domain. Options: {', '.join(domain_models.keys())}",
        )

    # Get the anomaly
    query = select(model).where(
        and_(
            model.id == anomaly_id,
            model.user_id == current_user.id,
        )
    )

    result = await db.execute(query)
    anomaly = result.scalar_one_or_none()

    if not anomaly:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Anomaly not found",
        )

    generator = SummaryGenerator(db, current_user.id)
    summary = generator.generate_anomaly_summary(anomaly)

    return {
        "anomaly_id": str(anomaly_id),
        "domain": domain,
        "anomaly_type": anomaly.anomaly_type,
        "severity": anomaly.severity,
        "summary": summary,
    }


@router.get("/summaries/patterns")
async def get_pattern_summary(
    days: int = Query(7, description="Number of days to analyze"),
    domain: str | None = Query(
        None, description="Filter by domain (heart-rate, calorie, activity, sleep, recovery)"
    ),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """
    Get a summary of anomaly patterns over a time period.
    """
    from app.services.summary_generator import SummaryGenerator

    cutoff = datetime.now(UTC) - timedelta(days=days)
    all_anomalies = []

    # Domain filter
    domain_models = {
        "heart-rate": HeartRateAnomaly,
        "calorie": CalorieAnomaly,
        "activity": ActivityAnomaly,
        "sleep": SleepAnomaly,
        "recovery": RecoveryAnomaly,
    }

    if domain:
        if domain not in domain_models:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Invalid domain. Options: {', '.join(domain_models.keys())}",
            )
        models_to_query = {domain: domain_models[domain]}
    else:
        models_to_query = domain_models

    # Collect anomalies
    for _name, model in models_to_query.items():
        query = (
            select(model)
            .where(
                and_(
                    model.user_id == current_user.id,
                    model.detected_at >= cutoff,
                )
            )
            .order_by(model.detected_at.desc())
        )

        result = await db.execute(query)
        anomalies = list(result.scalars().all())
        all_anomalies.extend(anomalies)

    generator = SummaryGenerator(db, current_user.id)
    summary = await generator.generate_pattern_summary(all_anomalies)

    return {
        "days_analyzed": days,
        "domain_filter": domain,
        "total_anomalies": len(all_anomalies),
        "summary": summary,
    }


# ============================================================================
# Embedding & Vector Search Endpoints
# ============================================================================


@router.post("/embeddings/index-all")
async def index_all_anomalies_for_rag(
    days: int = Query(90, ge=7, le=365, description="Number of days to index"),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """
    Index all domain anomalies as vector embeddings for RAG.

    This creates HealthDocument records with embeddings for:
    - All heart rate anomalies
    - All calorie anomalies
    - All activity anomalies
    - All sleep anomalies
    - All recovery anomalies

    Documents are indexed with their summaries generated by SummaryGenerator.
    """
    from app.services.embedding_service import EmbeddingService

    service = EmbeddingService(db, current_user.id)
    results = await service.full_reindex(days=days)

    return {
        "status": "success",
        "message": "All anomalies indexed for RAG",
        "results": results,
    }


@router.post("/embeddings/index-daily/{date}")
async def index_daily_summary(
    date: str,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """
    Index a daily health summary as a vector embedding.

    Args:
        date: Date in YYYY-MM-DD format
    """
    from datetime import date as date_type

    from app.services.embedding_service import EmbeddingService

    try:
        target_date = date_type.fromisoformat(date)
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid date format. Use YYYY-MM-DD",
        ) from exc

    service = EmbeddingService(db, current_user.id)
    document = await service.create_document_from_daily_summary(target_date)

    if not document:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"No health data found for {date}",
        )

    return {
        "status": "success",
        "document_id": str(document.id),
        "document_type": document.document_type,
        "date": date,
    }


@router.post("/embeddings/search")
async def semantic_search_anomalies(
    query: str = Query(..., description="Natural language query to search health documents"),
    limit: int = Query(5, ge=1, le=20, description="Number of results to return"),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """
    Perform semantic search over indexed health documents.

    Uses vector similarity to find relevant anomalies and health summaries
    based on natural language queries like:
    - "When did I have high heart rate?"
    - "Show me calorie deficit days"
    - "What sleep issues have I had?"
    """
    from app.services.embedding_service import EmbeddingService

    service = EmbeddingService(db, current_user.id)
    results = await service.semantic_search(query, limit=limit)

    return {
        "query": query,
        "result_count": len(results),
        "results": [
            {
                "document_id": doc["id"],
                "document_type": doc["document_type"],
                "content": doc["content"][:500] + "..."
                if len(doc["content"]) > 500
                else doc["content"],
                "source_type": doc["source_type"],
                "date_context": doc["date_context"],
                "similarity_score": doc["similarity"],
            }
            for doc in results
        ],
    }


@router.get("/embeddings/status")
async def get_embedding_status(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """
    Get the current status of indexed health documents.

    Returns counts of indexed documents by type.
    """
    from app.models import HealthDocument

    # Count documents by type
    result = await db.execute(
        select(HealthDocument.document_type, func.count(HealthDocument.id))
        .where(HealthDocument.user_id == current_user.id)
        .group_by(HealthDocument.document_type)
    )
    type_counts = dict(result.all())

    # Get total count
    total_result = await db.execute(
        select(func.count(HealthDocument.id)).where(HealthDocument.user_id == current_user.id)
    )
    total = total_result.scalar() or 0

    return {
        "total_documents": total,
        "by_type": type_counts,
        "embedding_model": "text-embedding-3-small",
        "embedding_dimension": 1536,
    }
