"""
Daily Aggregation Service.

This module provides the AggregationService for computing daily summaries
from raw health metric readings. It processes time-series data into
pre-computed aggregates for efficient dashboard display.

The aggregation process:
    1. Fetches all HealthMetric records for the target date
    2. Groups metrics by type (heart_rate, steps, sleep, etc.)
    3. Computes aggregates (sum, avg, min, max) based on metric type
    4. Creates or updates DailyAggregate record

Usage:
    >>> from app.services.aggregation import AggregationService
    >>> service = AggregationService(db, user_id)
    >>> aggregate = await service.aggregate_day(date.today())
"""

from datetime import date, datetime, timedelta
from uuid import UUID

from sqlalchemy import and_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import DailyAggregate, HealthMetric


class AggregationService:
    """
    Service for aggregating raw health metrics into daily summaries.

    Computes various statistics from HealthMetric records and stores
    them in DailyAggregate records for efficient retrieval.

    Attributes:
        db: AsyncSession for database operations.
        user_id: UUID of the user whose data to aggregate.
    """

    def __init__(self, db: AsyncSession, user_id: UUID):
        """
        Initialize the aggregation service.

        Args:
            db: AsyncSession for database operations.
            user_id: UUID of the user whose data to aggregate.
        """
        self.db = db
        self.user_id = user_id

    async def aggregate_day(self, target_date: date) -> DailyAggregate | None:
        """
        Aggregate all metrics for a specific day.

        Fetches all HealthMetric records for the given date and computes
        aggregates by metric type. Creates a new DailyAggregate or updates
        an existing one.

        Args:
            target_date: The date to aggregate.

        Returns:
            DailyAggregate with computed values, or None if no metrics exist.
        """
        start_of_day = datetime.combine(target_date, datetime.min.time())
        end_of_day = datetime.combine(target_date, datetime.max.time())

        # Get all metrics for the day
        query = select(HealthMetric).where(
            and_(
                HealthMetric.user_id == self.user_id,
                HealthMetric.recorded_at >= start_of_day,
                HealthMetric.recorded_at <= end_of_day,
            )
        )

        result = await self.db.execute(query)
        metrics = list(result.scalars().all())

        if not metrics:
            return None

        # Group metrics by type
        metrics_by_type = {}
        sources_used = set()

        for metric in metrics:
            if metric.metric_type not in metrics_by_type:
                metrics_by_type[metric.metric_type] = []
            metrics_by_type[metric.metric_type].append(metric.value)
            sources_used.add(metric.source)

        # Create or update daily aggregate
        existing = await self._get_existing_aggregate(target_date)

        aggregate = existing or DailyAggregate(
            user_id=self.user_id,
            date=start_of_day,
        )

        # Aggregate each metric type
        aggregate.total_steps = self._sum_metric(metrics_by_type, "steps")
        aggregate.avg_heart_rate = self._avg_metric(metrics_by_type, "heart_rate")
        aggregate.min_heart_rate = self._min_metric(metrics_by_type, "heart_rate")
        aggregate.max_heart_rate = self._max_metric(metrics_by_type, "heart_rate")
        aggregate.total_sleep_minutes = self._sum_metric(metrics_by_type, "sleep_minutes")
        aggregate.deep_sleep_minutes = self._sum_metric(metrics_by_type, "deep_sleep")
        aggregate.rem_sleep_minutes = self._sum_metric(metrics_by_type, "rem_sleep")
        aggregate.light_sleep_minutes = self._sum_metric(metrics_by_type, "light_sleep")
        aggregate.calories_burned = self._sum_metric(metrics_by_type, "calories")
        aggregate.active_minutes = self._sum_metric(metrics_by_type, "active_minutes")
        aggregate.weight = self._latest_metric(metrics_by_type, "weight")
        aggregate.body_fat_percentage = self._latest_metric(metrics_by_type, "body_fat")
        aggregate.hrv = self._avg_metric(metrics_by_type, "hrv")
        aggregate.spo2 = self._avg_metric(metrics_by_type, "spo2")
        aggregate.stress_score = self._avg_metric(metrics_by_type, "stress")
        aggregate.sources_used = list(sources_used)

        if not existing:
            self.db.add(aggregate)

        await self.db.commit()
        await self.db.refresh(aggregate)

        return aggregate

    async def aggregate_range(
        self,
        start_date: date,
        end_date: date,
    ) -> list[DailyAggregate]:
        """
        Aggregate metrics for a date range.

        Iterates through each day in the range and creates aggregates.

        Args:
            start_date: First date to aggregate (inclusive).
            end_date: Last date to aggregate (inclusive).

        Returns:
            List of DailyAggregate objects for days with data.
        """
        aggregates = []
        current_date = start_date

        while current_date <= end_date:
            aggregate = await self.aggregate_day(current_date)
            if aggregate:
                aggregates.append(aggregate)
            current_date += timedelta(days=1)

        return aggregates

    async def aggregate_missing_days(self, days: int = 30) -> list[DailyAggregate]:
        """
        Find and aggregate days that are missing aggregates.

        Scans the specified number of days and creates aggregates for any
        days that have raw metrics but no DailyAggregate record.

        Args:
            days: Number of days to scan backwards from today (default 30).

        Returns:
            List of newly created DailyAggregate objects.
        """
        end_date = date.today()
        start_date = end_date - timedelta(days=days)

        # Get existing aggregates
        query = select(DailyAggregate.date).where(
            and_(
                DailyAggregate.user_id == self.user_id,
                DailyAggregate.date >= datetime.combine(start_date, datetime.min.time()),
            )
        )

        result = await self.db.execute(query)
        existing_dates = {row[0].date() for row in result.all()}

        # Find missing dates
        aggregates = []
        current_date = start_date

        while current_date <= end_date:
            if current_date not in existing_dates:
                aggregate = await self.aggregate_day(current_date)
                if aggregate:
                    aggregates.append(aggregate)
            current_date += timedelta(days=1)

        return aggregates

    # =========================================================================
    # Private Helper Methods
    # =========================================================================

    async def _get_existing_aggregate(self, target_date: date) -> DailyAggregate | None:
        """
        Get existing aggregate for a date if it exists.

        Args:
            target_date: The date to look up.

        Returns:
            Existing DailyAggregate or None.
        """
        start_of_day = datetime.combine(target_date, datetime.min.time())
        end_of_day = datetime.combine(target_date, datetime.max.time())

        query = select(DailyAggregate).where(
            and_(
                DailyAggregate.user_id == self.user_id,
                DailyAggregate.date >= start_of_day,
                DailyAggregate.date <= end_of_day,
            )
        )

        result = await self.db.execute(query)
        return result.scalar_one_or_none()

    def _sum_metric(self, metrics: dict, metric_type: str) -> int | None:
        """Sum values for a metric type (for cumulative metrics like steps)."""
        values = metrics.get(metric_type, [])
        return int(sum(values)) if values else None

    def _avg_metric(self, metrics: dict, metric_type: str) -> float | None:
        """Average values for a metric type (for continuous metrics like HR)."""
        values = metrics.get(metric_type, [])
        return sum(values) / len(values) if values else None

    def _min_metric(self, metrics: dict, metric_type: str) -> float | None:
        """Get minimum value for a metric type."""
        values = metrics.get(metric_type, [])
        return min(values) if values else None

    def _max_metric(self, metrics: dict, metric_type: str) -> float | None:
        """Get maximum value for a metric type."""
        values = metrics.get(metric_type, [])
        return max(values) if values else None

    def _latest_metric(self, metrics: dict, metric_type: str) -> float | None:
        """Get the latest (last) value for a metric type (for point-in-time metrics like weight)."""
        values = metrics.get(metric_type, [])
        return values[-1] if values else None
