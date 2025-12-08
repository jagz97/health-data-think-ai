"""
Summary Generator Service for RAG Pipeline.

Transforms raw health data and anomalies into human-readable text
optimized for semantic search and retrieval-augmented generation.

Key features:
- Rich, detailed summaries for better embedding quality
- Consistent formatting for semantic similarity
- Contextual information for accurate retrieval
- Multiple summary types for different query patterns
"""

from datetime import date, datetime, timedelta, timezone
from typing import Any, Dict, List, Optional, Union
from uuid import UUID

from sqlalchemy import and_, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import (
    ActivityAnomaly,
    CalorieAnomaly,
    FoodDiary,
    FoodItem,
    HealthMetric,
    HeartRateAnomaly,
    RecoveryAnomaly,
    SleepAnomaly,
)


class SummaryGenerator:
    """
    Generates human-readable summaries from health data for RAG indexing.

    These summaries are optimized for:
    1. Semantic search - natural language that matches user queries
    2. Context retrieval - includes relevant details for LLM responses
    3. Temporal awareness - dates and time references for time-based queries
    """

    def __init__(self, db: AsyncSession, user_id: UUID):
        self.db = db
        self.user_id = user_id

    # =========================================================================
    # Anomaly Summaries
    # =========================================================================

    def generate_anomaly_summary(
        self,
        anomaly: HeartRateAnomaly | CalorieAnomaly | ActivityAnomaly | SleepAnomaly | RecoveryAnomaly,
    ) -> str:
        """
        Generate a rich, human-readable summary for any domain anomaly.

        Returns text optimized for embedding and semantic search.
        """
        domain = self._get_anomaly_domain(anomaly)

        if domain == "heart_rate":
            return self._summarize_heart_rate_anomaly(anomaly)
        elif domain == "calorie":
            return self._summarize_calorie_anomaly(anomaly)
        elif domain == "activity":
            return self._summarize_activity_anomaly(anomaly)
        elif domain == "sleep":
            return self._summarize_sleep_anomaly(anomaly)
        elif domain == "recovery":
            return self._summarize_recovery_anomaly(anomaly)
        else:
            return self._summarize_generic_anomaly(anomaly)

    def _get_anomaly_domain(self, anomaly) -> str:
        """Determine the domain of an anomaly based on its type."""
        if isinstance(anomaly, HeartRateAnomaly):
            return "heart_rate"
        elif isinstance(anomaly, CalorieAnomaly):
            return "calorie"
        elif isinstance(anomaly, ActivityAnomaly):
            return "activity"
        elif isinstance(anomaly, SleepAnomaly):
            return "sleep"
        elif isinstance(anomaly, RecoveryAnomaly):
            return "recovery"
        return "unknown"

    def _summarize_heart_rate_anomaly(self, anomaly: HeartRateAnomaly) -> str:
        """Generate rich summary for heart rate anomalies."""
        date_str = self._format_date(anomaly.detected_at)
        time_str = self._format_time(anomaly.detected_at)
        severity_text = self._severity_text(anomaly.severity)

        # Base context
        context = anomaly.context or {}
        baseline = context.get("baseline_mean", anomaly.expected_value or 0)
        deviation_pct = context.get("deviation_percent", 0)

        if anomaly.anomaly_type == "hr_spike":
            summary = (
                f"Heart rate spike detected on {date_str} at {time_str}. "
                f"Your heart rate reached {int(anomaly.value)} bpm, which is {abs(deviation_pct):.0f}% above "
                f"your typical resting heart rate of {int(baseline)} bpm. "
                f"This is a {severity_text} severity event. "
            )
            if anomaly.duration_minutes:
                summary += f"The elevated heart rate lasted approximately {anomaly.duration_minutes} minutes. "
            if anomaly.recovery_time_minutes:
                summary += (
                    f"It took {anomaly.recovery_time_minutes} minutes to return to baseline. "
                )

        elif anomaly.anomaly_type == "hr_drop":
            summary = (
                f"Unusually low heart rate detected on {date_str} at {time_str}. "
                f"Your heart rate dropped to {int(anomaly.value)} bpm, which is {abs(deviation_pct):.0f}% below "
                f"your typical heart rate of {int(baseline)} bpm. "
                f"This is a {severity_text} severity event. "
            )

        elif anomaly.anomaly_type == "elevated_day":
            summary = (
                f"Elevated heart rate day on {date_str}. "
                f"Your average heart rate was {int(anomaly.value)} bpm, "
                f"which is {abs(deviation_pct):.0f}% higher than your typical daily average of {int(baseline)} bpm. "
                f"This sustained elevation throughout the day is a {severity_text} severity pattern. "
                f"Possible causes include stress, dehydration, illness, or increased physical activity. "
            )

        elif anomaly.anomaly_type == "depressed_day":
            summary = (
                f"Lower than usual heart rate on {date_str}. "
                f"Your average heart rate was {int(anomaly.value)} bpm, "
                f"which is {abs(deviation_pct):.0f}% lower than your typical daily average of {int(baseline)} bpm. "
                f"This could indicate improved cardiovascular fitness, or may warrant attention if unexpected. "
            )

        elif anomaly.anomaly_type in ("hrv_low", "hrv_drop"):
            summary = (
                f"Heart rate variability concern on {date_str}. "
                f"Your HRV measured {anomaly.value:.1f}ms, which is below your typical range. "
                f"Low HRV can indicate stress, fatigue, or incomplete recovery. "
                f"Consider prioritizing rest and stress management. "
            )

        else:
            summary = (
                f"Heart rate anomaly ({anomaly.anomaly_type}) detected on {date_str}. "
                f"Value: {anomaly.value} bpm, expected: {baseline} bpm. "
                f"Severity: {severity_text}. "
            )

        # Add any existing description as additional context
        if anomaly.description and anomaly.description not in summary:
            summary += f"Additional details: {anomaly.description}"

        return summary.strip()

    def _summarize_calorie_anomaly(self, anomaly: CalorieAnomaly) -> str:
        """Generate rich summary for calorie/nutrition anomalies."""
        date_str = self._format_date(anomaly.detected_at)
        severity_text = self._severity_text(anomaly.severity)

        if anomaly.anomaly_type == "deficit":
            deficit = anomaly.deficit_calories or (
                anomaly.expected_value - anomaly.value if anomaly.expected_value else 0
            )
            summary = (
                f"Calorie deficit on {date_str}. "
                f"You consumed {int(anomaly.calories_consumed or anomaly.value)} calories, "
                f"which is {int(deficit)} calories below your goal of {int(anomaly.calories_goal or anomaly.expected_value)} calories. "
                f"This is a {severity_text} severity deficit. "
            )
            if deficit > 500:
                summary += "Significant calorie deficits can impact energy levels, metabolism, and recovery. "

        elif anomaly.anomaly_type == "surplus":
            surplus = (
                abs(anomaly.deficit_calories or 0)
                if anomaly.deficit_calories
                else (anomaly.value - anomaly.expected_value if anomaly.expected_value else 0)
            )
            summary = (
                f"Calorie surplus on {date_str}. "
                f"You consumed {int(anomaly.calories_consumed or anomaly.value)} calories, "
                f"which is {int(surplus)} calories above your goal of {int(anomaly.calories_goal or anomaly.expected_value)} calories. "
            )

        elif anomaly.anomaly_type == "streak_deficit":
            summary = (
                f"Extended calorie deficit pattern ending on {date_str}. "
                f"You had a {anomaly.streak_days}-day streak of calorie deficits, "
                f"totaling {int(anomaly.cumulative_deficit or anomaly.value)} calories below your goals. "
                f"Prolonged deficits can affect energy, mood, and metabolic health. "
            )

        elif anomaly.anomaly_type == "sugar_high":
            summary = (
                f"High sugar intake on {date_str}. "
                f"You consumed {int(anomaly.sugar_grams or anomaly.value)}g of sugar, "
                f"which exceeds the recommended daily limit. "
                f"The American Heart Association recommends less than 25g for women and 36g for men. "
                f"High sugar intake can affect energy levels, blood sugar stability, and long-term health. "
            )

        elif anomaly.anomaly_type == "sodium_high":
            summary = (
                f"High sodium intake on {date_str}. "
                f"You consumed {int(anomaly.sodium_mg or anomaly.value)}mg of sodium, "
                f"which is {int((anomaly.sodium_mg or anomaly.value) - 2300)}mg over the recommended 2,300mg daily limit. "
                f"Excess sodium can affect blood pressure and hydration. "
            )

        elif anomaly.anomaly_type == "low_protein":
            summary = (
                f"Low protein intake on {date_str}. "
                f"Only {anomaly.protein_percent or 0:.1f}% of your calories came from protein "
                f"({int(anomaly.protein_grams or 0)}g total). "
                f"For muscle maintenance and satiety, aim for 20-30% of calories from protein. "
            )

        elif anomaly.anomaly_type == "high_fat":
            summary = (
                f"High fat intake on {date_str}. "
                f"{anomaly.fat_percent or 0:.1f}% of your calories came from fat ({int(anomaly.fat_grams or 0)}g). "
                f"Consider balancing with more lean proteins and complex carbohydrates. "
            )

        elif anomaly.anomaly_type == "high_carbs":
            summary = (
                f"High carbohydrate intake on {date_str}. "
                f"{anomaly.carbs_percent or 0:.1f}% of your calories came from carbs ({int(anomaly.carbs_grams or 0)}g). "
                f"Consider the quality of carbs consumed and balance with protein and healthy fats. "
            )

        else:
            summary = (
                f"Nutrition anomaly ({anomaly.anomaly_type}) on {date_str}. "
                f"Value: {anomaly.value}, severity: {severity_text}. "
            )

        if anomaly.description and anomaly.description not in summary:
            summary += f"Details: {anomaly.description}"

        return summary.strip()

    def _summarize_activity_anomaly(self, anomaly: ActivityAnomaly) -> str:
        """Generate rich summary for activity anomalies."""
        date_str = self._format_date(anomaly.detected_at)
        severity_text = self._severity_text(anomaly.severity)

        if anomaly.anomaly_type == "steps_low":
            summary = (
                f"Low activity day on {date_str}. "
                f"You took only {int(anomaly.steps_count or anomaly.value)} steps, "
                f"which is {int(anomaly.steps_deficit or 0)} steps below your goal of {int(anomaly.steps_goal or anomaly.expected_value)} steps. "
                f"This is a {severity_text} severity activity deficit. "
            )
            if anomaly.inactive_streak_days and anomaly.inactive_streak_days > 1:
                summary += f"This is day {anomaly.inactive_streak_days} of reduced activity. "

        elif anomaly.anomaly_type == "steps_high":
            summary = (
                f"Exceptional activity day on {date_str}! "
                f"You took {int(anomaly.steps_count or anomaly.value)} steps, "
                f"which is {abs(int(anomaly.steps_deficit or 0))} steps above your typical activity. "
                f"Great job staying active! "
            )
            if anomaly.distance_meters:
                km = anomaly.distance_meters / 1000
                summary += f"You covered approximately {km:.1f} km. "
            if anomaly.calories_burned:
                summary += (
                    f"You burned an estimated {anomaly.calories_burned} calories from activity. "
                )

        elif anomaly.anomaly_type == "inactive_day":
            summary = (
                f"Inactive day on {date_str}. "
                f"Your activity level was significantly below your usual baseline. "
                f"Consider incorporating light movement to maintain consistency. "
            )

        elif anomaly.anomaly_type == "overtraining":
            summary = (
                f"Potential overtraining detected on {date_str}. "
                f"Your activity intensity or duration was unusually high. "
                f"Consider allowing adequate recovery time to prevent injury. "
            )

        else:
            summary = (
                f"Activity anomaly ({anomaly.anomaly_type}) on {date_str}. "
                f"Steps: {int(anomaly.value)}, severity: {severity_text}. "
            )

        if anomaly.description and anomaly.description not in summary:
            summary += f"Details: {anomaly.description}"

        return summary.strip()

    def _summarize_sleep_anomaly(self, anomaly: SleepAnomaly) -> str:
        """Generate rich summary for sleep anomalies."""
        date_str = self._format_date(anomaly.detected_at)
        severity_text = self._severity_text(anomaly.severity)

        if anomaly.anomaly_type == "duration_deficit":
            deficit_hours = (anomaly.deficit_minutes or 0) / 60
            total_hours = (anomaly.total_sleep_minutes or 0) / 60
            summary = (
                f"Sleep deficit on the night of {date_str}. "
                f"You slept only {total_hours:.1f} hours, which is {deficit_hours:.1f} hours below "
                f"your target of {(anomaly.target_sleep_minutes or 480) / 60:.1f} hours. "
                f"This is a {severity_text} severity sleep deficit. "
                f"Sleep deficits can impact cognitive function, mood, and recovery. "
            )

        elif anomaly.anomaly_type == "quality_low":
            summary = (
                f"Poor sleep quality on the night of {date_str}. "
                f"Your sleep efficiency was {anomaly.sleep_efficiency:.0f}%, "
                f"indicating fragmented or restless sleep. "
            )
            if anomaly.times_awakened:
                summary += f"You woke up {anomaly.times_awakened} times during the night. "

        elif anomaly.anomaly_type == "stage_imbalance":
            summary = f"Sleep stage imbalance on the night of {date_str}. "
            if anomaly.deep_sleep_minutes:
                summary += f"Deep sleep: {anomaly.deep_sleep_minutes} minutes. "
            if anomaly.rem_sleep_minutes:
                summary += f"REM sleep: {anomaly.rem_sleep_minutes} minutes. "
            summary += "Balanced sleep stages are important for physical and mental recovery. "

        else:
            summary = (
                f"Sleep anomaly ({anomaly.anomaly_type}) on {date_str}. Severity: {severity_text}. "
            )

        if anomaly.description and anomaly.description not in summary:
            summary += f"Details: {anomaly.description}"

        return summary.strip()

    def _summarize_recovery_anomaly(self, anomaly: RecoveryAnomaly) -> str:
        """Generate rich summary for recovery anomalies."""
        date_str = self._format_date(anomaly.detected_at)
        severity_text = self._severity_text(anomaly.severity)

        summary = (
            f"Recovery concern on {date_str}. "
            f"Your recovery indicators suggest {severity_text} level attention may be needed. "
        )

        if anomaly.description:
            summary += f"Details: {anomaly.description}"

        return summary.strip()

    def _summarize_generic_anomaly(self, anomaly) -> str:
        """Fallback summary for unknown anomaly types."""
        date_str = self._format_date(anomaly.detected_at)
        return (
            f"Health anomaly detected on {date_str}. "
            f"Type: {getattr(anomaly, 'anomaly_type', 'unknown')}, "
            f"Value: {getattr(anomaly, 'value', 'N/A')}, "
            f"Severity: {getattr(anomaly, 'severity', 'unknown')}. "
            f"{getattr(anomaly, 'description', '')}"
        ).strip()

    # =========================================================================
    # Daily Health Summary
    # =========================================================================

    async def generate_daily_health_summary(self, target_date: date) -> str:
        """
        Generate a comprehensive summary of health data for a specific day.

        Combines metrics, anomalies, and nutrition into a coherent narrative.
        """
        date_str = target_date.strftime("%B %d, %Y")
        weekday = target_date.strftime("%A")

        sections = []
        sections.append(f"Health summary for {weekday}, {date_str}.")

        # Get heart rate data
        hr_summary = await self._get_daily_heart_rate_summary(target_date)
        if hr_summary:
            sections.append(hr_summary)

        # Get activity data
        activity_summary = await self._get_daily_activity_summary(target_date)
        if activity_summary:
            sections.append(activity_summary)

        # Get nutrition data
        nutrition_summary = await self._get_daily_nutrition_summary(target_date)
        if nutrition_summary:
            sections.append(nutrition_summary)

        # Get anomalies for this day
        anomaly_summary = await self._get_daily_anomaly_summary(target_date)
        if anomaly_summary:
            sections.append(anomaly_summary)

        if len(sections) == 1:
            sections.append("No health data recorded for this day.")

        return " ".join(sections)

    async def _get_daily_heart_rate_summary(self, target_date: date) -> Optional[str]:
        """Get heart rate summary for a specific day."""
        start_dt = datetime.combine(target_date, datetime.min.time()).replace(tzinfo=timezone.utc)
        end_dt = datetime.combine(target_date, datetime.max.time()).replace(tzinfo=timezone.utc)

        query = select(
            func.avg(HealthMetric.value).label("avg_hr"),
            func.min(HealthMetric.value).label("min_hr"),
            func.max(HealthMetric.value).label("max_hr"),
            func.count(HealthMetric.id).label("readings"),
        ).where(
            and_(
                HealthMetric.user_id == self.user_id,
                HealthMetric.metric_type == "heart_rate",
                HealthMetric.recorded_at >= start_dt,
                HealthMetric.recorded_at <= end_dt,
            )
        )

        result = await self.db.execute(query)
        row = result.first()

        if row and row.readings and row.readings > 0:
            return (
                f"Heart rate: averaged {row.avg_hr:.0f} bpm across {row.readings} readings, "
                f"ranging from {row.min_hr:.0f} to {row.max_hr:.0f} bpm."
            )
        return None

    async def _get_daily_activity_summary(self, target_date: date) -> Optional[str]:
        """Get activity summary for a specific day."""
        start_dt = datetime.combine(target_date, datetime.min.time()).replace(tzinfo=timezone.utc)
        end_dt = datetime.combine(target_date, datetime.max.time()).replace(tzinfo=timezone.utc)

        # Get steps
        steps_query = select(func.sum(HealthMetric.value)).where(
            and_(
                HealthMetric.user_id == self.user_id,
                HealthMetric.metric_type == "steps",
                HealthMetric.recorded_at >= start_dt,
                HealthMetric.recorded_at <= end_dt,
            )
        )

        result = await self.db.execute(steps_query)
        steps = result.scalar()

        # Get calories burned
        calories_query = select(func.sum(HealthMetric.value)).where(
            and_(
                HealthMetric.user_id == self.user_id,
                HealthMetric.metric_type == "calories",
                HealthMetric.recorded_at >= start_dt,
                HealthMetric.recorded_at <= end_dt,
            )
        )

        result = await self.db.execute(calories_query)
        calories_burned = result.scalar()

        parts = []
        if steps:
            parts.append(f"{int(steps):,} steps")
        if calories_burned:
            parts.append(f"{int(calories_burned):,} calories burned")

        if parts:
            return f"Activity: {', '.join(parts)}."
        return None

    async def _get_daily_nutrition_summary(self, target_date: date) -> Optional[str]:
        """Get nutrition summary for a specific day."""
        from sqlalchemy import Date, cast

        query = select(FoodDiary).where(
            and_(
                FoodDiary.user_id == self.user_id,
                cast(FoodDiary.date, Date) == target_date,
            )
        )

        result = await self.db.execute(query)
        diary = result.scalar_one_or_none()

        if diary:
            parts = []
            if diary.total_calories:
                parts.append(f"{int(diary.total_calories):,} calories consumed")
            if diary.total_protein:
                parts.append(f"{int(diary.total_protein)}g protein")
            if diary.total_carbohydrates:
                parts.append(f"{int(diary.total_carbohydrates)}g carbs")
            if diary.total_fat:
                parts.append(f"{int(diary.total_fat)}g fat")

            if parts:
                return f"Nutrition: {', '.join(parts)}."
        return None

    async def _get_daily_anomaly_summary(self, target_date: date) -> Optional[str]:
        """Get anomaly summary for a specific day."""
        start_dt = datetime.combine(target_date, datetime.min.time()).replace(tzinfo=timezone.utc)
        end_dt = datetime.combine(target_date, datetime.max.time()).replace(tzinfo=timezone.utc)

        anomaly_counts = {}

        # Check each anomaly table
        for model, name in [
            (HeartRateAnomaly, "heart rate"),
            (CalorieAnomaly, "nutrition"),
            (ActivityAnomaly, "activity"),
            (SleepAnomaly, "sleep"),
            (RecoveryAnomaly, "recovery"),
        ]:
            query = select(func.count(model.id)).where(
                and_(
                    model.user_id == self.user_id,
                    model.detected_at >= start_dt,
                    model.detected_at <= end_dt,
                )
            )
            result = await self.db.execute(query)
            count = result.scalar() or 0
            if count > 0:
                anomaly_counts[name] = count

        if anomaly_counts:
            parts = [f"{count} {name}" for name, count in anomaly_counts.items()]
            total = sum(anomaly_counts.values())
            return f"Anomalies detected: {total} total ({', '.join(parts)})."
        return None

    # =========================================================================
    # Pattern Summary
    # =========================================================================

    async def generate_pattern_summary(
        self,
        anomalies: List[
            Union[HeartRateAnomaly, CalorieAnomaly, ActivityAnomaly, SleepAnomaly, RecoveryAnomaly]
        ],
    ) -> str:
        """
        Generate a summary describing patterns across multiple anomalies.

        Useful for identifying trends and recurring issues.
        """
        if not anomalies:
            return "No anomalies to analyze for patterns."

        # Group by type
        by_type: Dict[str, List] = {}
        for a in anomalies:
            atype = a.anomaly_type
            if atype not in by_type:
                by_type[atype] = []
            by_type[atype].append(a)

        # Group by severity
        by_severity: Dict[str, int] = {"high": 0, "medium": 0, "low": 0}
        for a in anomalies:
            by_severity[a.severity] = by_severity.get(a.severity, 0) + 1

        # Determine date range
        dates = [a.detected_at for a in anomalies if a.detected_at]
        if dates:
            start_date = min(dates)
            end_date = max(dates)
            date_range = (end_date - start_date).days + 1
        else:
            date_range = 0
            start_date = end_date = None

        # Build summary
        parts = []

        # Overall stats
        if start_date and end_date:
            parts.append(
                f"Pattern analysis for {len(anomalies)} anomalies detected "
                f"between {self._format_date(start_date)} and {self._format_date(end_date)} "
                f"({date_range} days)."
            )

        # Severity breakdown
        if by_severity["high"] > 0:
            parts.append(f"High severity events: {by_severity['high']}.")

        # Most common types
        if by_type:
            most_common = sorted(by_type.items(), key=lambda x: len(x[1]), reverse=True)[:3]
            type_summary = ", ".join([f"{t} ({len(items)})" for t, items in most_common])
            parts.append(f"Most frequent issues: {type_summary}.")

        # Streak detection
        consecutive = self._detect_consecutive_days(anomalies)
        if consecutive:
            parts.append(consecutive)

        return " ".join(parts)

    def _detect_consecutive_days(self, anomalies: List) -> Optional[str]:
        """Detect if anomalies occurred on consecutive days."""
        dates = sorted(set(a.detected_at.date() for a in anomalies if a.detected_at))

        if len(dates) < 3:
            return None

        # Find longest streak
        max_streak = 1
        current_streak = 1

        for i in range(1, len(dates)):
            if (dates[i] - dates[i - 1]).days == 1:
                current_streak += 1
                max_streak = max(max_streak, current_streak)
            else:
                current_streak = 1

        if max_streak >= 3:
            return f"Notable pattern: anomalies occurred on {max_streak} consecutive days."
        return None

    # =========================================================================
    # Correlation Summary
    # =========================================================================

    async def generate_correlation_summary(
        self,
        metric1: str,
        metric2: str,
        correlation_coefficient: float,
        sample_size: int,
        days_analyzed: int,
    ) -> str:
        """
        Generate a human-readable summary of a correlation between two metrics.
        """
        # Determine strength
        abs_corr = abs(correlation_coefficient)
        if abs_corr >= 0.7:
            strength = "strong"
        elif abs_corr >= 0.4:
            strength = "moderate"
        else:
            strength = "weak"

        # Determine direction
        if correlation_coefficient > 0:
            direction = "positive"
            relationship = "increase together"
        else:
            direction = "negative"
            relationship = "move in opposite directions"

        # Format metric names
        m1_name = self._format_metric_name(metric1)
        m2_name = self._format_metric_name(metric2)

        summary = (
            f"Correlation discovered between {m1_name} and {m2_name}. "
            f"There is a {strength} {direction} correlation (r={correlation_coefficient:.2f}) "
            f"based on {sample_size} data points over {days_analyzed} days. "
            f"This means these metrics tend to {relationship}. "
        )

        # Add interpretation based on specific metrics
        interpretation = self._get_correlation_interpretation(
            metric1, metric2, correlation_coefficient
        )
        if interpretation:
            summary += interpretation

        return summary

    def _get_correlation_interpretation(self, m1: str, m2: str, corr: float) -> Optional[str]:
        """Get domain-specific interpretation of a correlation."""
        metrics = {m1.lower(), m2.lower()}

        if {"heart_rate", "sleep"}.issubset(metrics) and corr < 0:
            return "Poor sleep often correlates with elevated heart rate, which may indicate incomplete recovery. "
        if {"steps", "calories"}.issubset(metrics) and corr > 0:
            return "Higher activity naturally leads to increased calorie burn. "
        if {"heart_rate", "activity"}.issubset(metrics) and corr > 0:
            return "Increased activity naturally elevates heart rate. Consider rest days for recovery. "

        return None

    # =========================================================================
    # Utility Methods
    # =========================================================================

    def _format_date(self, dt: datetime) -> str:
        """Format datetime to readable date string."""
        if dt is None:
            return "unknown date"
        return dt.strftime("%B %d, %Y")  # e.g., "December 4, 2025"

    def _format_time(self, dt: datetime) -> str:
        """Format datetime to readable time string."""
        if dt is None:
            return "unknown time"
        return dt.strftime("%I:%M %p")  # e.g., "5:04 PM"

    def _severity_text(self, severity: str) -> str:
        """Convert severity code to readable text."""
        mapping = {
            "low": "low",
            "medium": "moderate",
            "high": "high",
        }
        return mapping.get(severity, severity)

    def _format_metric_name(self, metric: str) -> str:
        """Format metric name for readability."""
        replacements = {
            "heart_rate": "heart rate",
            "hrv": "heart rate variability",
            "steps": "step count",
            "calories": "calorie intake",
            "sleep": "sleep duration",
            "active_minutes": "active minutes",
        }
        return replacements.get(metric.lower(), metric.replace("_", " "))
