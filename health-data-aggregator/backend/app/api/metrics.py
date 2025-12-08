"""Health metrics endpoints."""

from datetime import datetime, timedelta
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import and_, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_db
from app.middleware.auth import get_current_user
from app.models import DailyAggregate, HealthMetric, User
from app.schemas import (
    DailyAggregateResponse,
    HealthMetricBulkCreate,
    HealthMetricCreate,
    HealthMetricResponse,
)
from app.services.aggregation import AggregationService

router = APIRouter()


@router.post("/", response_model=HealthMetricResponse, status_code=status.HTTP_201_CREATED)
async def create_metric(
    metric_data: HealthMetricCreate,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Create a new health metric."""
    metric = HealthMetric(
        user_id=current_user.id,
        **metric_data.model_dump(),
    )
    db.add(metric)
    await db.commit()
    await db.refresh(metric)

    return metric


@router.post(
    "/bulk", response_model=list[HealthMetricResponse], status_code=status.HTTP_201_CREATED
)
async def create_metrics_bulk(
    bulk_data: HealthMetricBulkCreate,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Create multiple health metrics in bulk."""
    metrics = [HealthMetric(user_id=current_user.id, **m.model_dump()) for m in bulk_data.metrics]
    db.add_all(metrics)
    await db.commit()

    for metric in metrics:
        await db.refresh(metric)

    return metrics


@router.get("/", response_model=list[HealthMetricResponse])
async def get_metrics(
    metric_type: str | None = None,
    source: str | None = None,
    start_date: datetime | None = None,
    end_date: datetime | None = None,
    page: int = Query(1, ge=1),
    size: int = Query(50, ge=1, le=100),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Get health metrics with filtering and pagination."""
    query = select(HealthMetric).where(HealthMetric.user_id == current_user.id)

    if metric_type:
        query = query.where(HealthMetric.metric_type == metric_type)
    if source:
        query = query.where(HealthMetric.source == source)
    if start_date:
        query = query.where(HealthMetric.recorded_at >= start_date)
    if end_date:
        query = query.where(HealthMetric.recorded_at <= end_date)

    query = query.order_by(HealthMetric.recorded_at.desc())
    query = query.offset((page - 1) * size).limit(size)

    result = await db.execute(query)
    metrics = result.scalars().all()

    return metrics


@router.get("/types")
async def get_metric_types(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Get all available metric types for the user."""
    query = (
        select(HealthMetric.metric_type).where(HealthMetric.user_id == current_user.id).distinct()
    )

    result = await db.execute(query)
    types = [row[0] for row in result.all()]

    return {"metric_types": types}


@router.get("/sources")
async def get_data_sources(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Get all data sources for the user."""
    query = select(HealthMetric.source).where(HealthMetric.user_id == current_user.id).distinct()

    result = await db.execute(query)
    sources = [row[0] for row in result.all()]

    return {"sources": sources}


@router.get("/daily", response_model=list[DailyAggregateResponse])
async def get_daily_aggregates(
    start_date: datetime | None = None,
    end_date: datetime | None = None,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Get daily aggregated health metrics."""
    query = select(DailyAggregate).where(DailyAggregate.user_id == current_user.id)

    if start_date:
        query = query.where(DailyAggregate.date >= start_date)
    if end_date:
        query = query.where(DailyAggregate.date <= end_date)

    query = query.order_by(DailyAggregate.date.desc())

    result = await db.execute(query)
    aggregates = result.scalars().all()

    return aggregates


@router.get("/summary")
async def get_metrics_summary(
    days: int = Query(7, ge=1, le=365),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Get a summary of health metrics for the specified period."""
    start_date = datetime.utcnow() - timedelta(days=days)

    # Get aggregated stats
    query = select(
        func.avg(DailyAggregate.total_steps).label("avg_steps"),
        func.avg(DailyAggregate.avg_heart_rate).label("avg_heart_rate"),
        func.avg(DailyAggregate.total_sleep_minutes).label("avg_sleep"),
        func.avg(DailyAggregate.calories_burned).label("avg_calories"),
        func.count(DailyAggregate.id).label("days_with_data"),
    ).where(
        and_(
            DailyAggregate.user_id == current_user.id,
            DailyAggregate.date >= start_date,
        )
    )

    result = await db.execute(query)
    row = result.one()

    return {
        "period_days": days,
        "average_steps": row.avg_steps,
        "average_heart_rate": row.avg_heart_rate,
        "average_sleep_minutes": row.avg_sleep,
        "average_calories": row.avg_calories,
        "days_with_data": row.days_with_data,
    }


@router.get("/{metric_id}", response_model=HealthMetricResponse)
async def get_metric(
    metric_id: UUID,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Get a specific health metric by ID."""
    query = select(HealthMetric).where(
        and_(
            HealthMetric.id == metric_id,
            HealthMetric.user_id == current_user.id,
        )
    )

    result = await db.execute(query)
    metric = result.scalar_one_or_none()

    if not metric:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Metric not found")

    return metric


@router.delete("/{metric_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_metric(
    metric_id: UUID,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Delete a specific health metric."""
    query = select(HealthMetric).where(
        and_(
            HealthMetric.id == metric_id,
            HealthMetric.user_id == current_user.id,
        )
    )

    result = await db.execute(query)
    metric = result.scalar_one_or_none()

    if not metric:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Metric not found")

    await db.delete(metric)
    await db.commit()


@router.post("/aggregate", response_model=list[DailyAggregateResponse])
async def aggregate_metrics(
    days: int = Query(30, ge=1, le=365, description="Number of days to aggregate"),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Aggregate raw health metrics into daily summaries for the specified period."""
    service = AggregationService(db, current_user.id)
    aggregates = await service.aggregate_missing_days(days)
    return aggregates
