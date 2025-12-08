"""Pearson correlation logic for health metrics."""

from datetime import datetime, timedelta
from uuid import UUID

from scipy import stats
from sqlalchemy import and_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Correlation, DailyAggregate


class CorrelationService:
    """Service for calculating correlations between health metrics."""

    METRIC_COLUMNS = [
        "total_steps",
        "avg_heart_rate",
        "total_sleep_minutes",
        "deep_sleep_minutes",
        "rem_sleep_minutes",
        "calories_burned",
        "active_minutes",
        "weight",
        "hrv",
        "spo2",
        "stress_score",
    ]

    def __init__(self, db: AsyncSession, user_id: UUID):
        self.db = db
        self.user_id = user_id

    async def calculate_all_correlations(
        self,
        days: int = 90,
        min_samples: int = 14,
    ) -> list[Correlation]:
        """Calculate correlations between all metric pairs."""
        # Get daily aggregates
        data = await self._get_aggregate_data(days)

        if len(data) < min_samples:
            return []

        correlations = []

        # Calculate correlations for all pairs
        for i, metric_a in enumerate(self.METRIC_COLUMNS):
            for metric_b in self.METRIC_COLUMNS[i + 1 :]:
                result = await self._calculate_correlation(data, metric_a, metric_b, min_samples)
                if result:
                    correlations.append(result)

        # Save correlations to database
        for corr in correlations:
            self.db.add(corr)

        await self.db.commit()

        return correlations

    async def calculate_specific_correlation(
        self,
        metric_a: str,
        metric_b: str,
        days: int = 90,
    ) -> Correlation | None:
        """Calculate correlation between two specific metrics."""
        data = await self._get_aggregate_data(days)
        return await self._calculate_correlation(data, metric_a, metric_b)

    async def _get_aggregate_data(self, days: int) -> list[DailyAggregate]:
        """Get daily aggregate data for the specified period."""
        start_date = datetime.utcnow() - timedelta(days=days)

        query = (
            select(DailyAggregate)
            .where(
                and_(
                    DailyAggregate.user_id == self.user_id,
                    DailyAggregate.date >= start_date,
                )
            )
            .order_by(DailyAggregate.date)
        )

        result = await self.db.execute(query)
        return list(result.scalars().all())

    async def _calculate_correlation(
        self,
        data: list[DailyAggregate],
        metric_a: str,
        metric_b: str,
        min_samples: int = 14,
    ) -> Correlation | None:
        """Calculate Pearson correlation between two metrics."""
        # Extract values, filtering out None
        values_a = []
        values_b = []

        for row in data:
            val_a = getattr(row, metric_a, None)
            val_b = getattr(row, metric_b, None)

            if val_a is not None and val_b is not None:
                values_a.append(val_a)
                values_b.append(val_b)

        # Need minimum samples
        if len(values_a) < min_samples:
            return None

        # Calculate Pearson correlation
        try:
            r, p_value = stats.pearsonr(values_a, values_b)

            # Skip if not statistically significant
            if p_value > 0.05:
                return None

            # Determine direction and strength
            direction = "positive" if r > 0 else "negative"
            abs_r = abs(r)

            if abs_r >= 0.7:
                strength = "strong"
            elif abs_r >= 0.4:
                strength = "moderate"
            else:
                strength = "weak"

            return Correlation(
                user_id=self.user_id,
                metric_a=metric_a,
                metric_b=metric_b,
                correlation_coefficient=float(r),
                p_value=float(p_value),
                sample_size=len(values_a),
                direction=direction,
                strength=strength,
            )

        except Exception as e:
            print(f"Correlation calculation error: {e}")
            return None

    def interpret_correlation(self, correlation: Correlation) -> str:
        """Generate a human-readable interpretation of a correlation."""
        metric_a = correlation.metric_a.replace("_", " ")
        metric_b = correlation.metric_b.replace("_", " ")
        r = correlation.correlation_coefficient
        strength = correlation.strength
        direction = correlation.direction

        if direction == "positive":
            relationship = "increases together with"
        else:
            relationship = "decreases when"

        interpretation = f"There is a {strength} {direction} correlation (r={r:.2f}) between your {metric_a} and {metric_b}. "
        interpretation += (
            f"This suggests that when your {metric_a} {relationship} your {metric_b}. "
        )

        if correlation.p_value < 0.01:
            interpretation += "This correlation is highly statistically significant."
        else:
            interpretation += "This correlation is statistically significant."

        return interpretation
