"""
Domain-Specific Anomaly Detector

Detects anomalies in health data and populates domain-specific anomaly tables:
- heart_rate_anomalies
- sleep_anomalies
- calorie_anomalies
- activity_anomalies
- recovery_anomalies

Each domain has specialized detection logic and rich domain-specific fields.
"""

import statistics
from datetime import datetime, timedelta, timezone
from typing import Optional
from uuid import UUID

from sqlalchemy import and_, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import (
    ActivityAnomaly,
    CalorieAnomaly,
    FoodDiary,
    HealthMetric,
    HeartRateAnomaly,
    RecoveryAnomaly,
    SleepAnomaly,
)


class DomainAnomalyDetector:
    """
    Detects and creates domain-specific anomalies from health data.

    Each domain (heart rate, sleep, calories, activity, recovery) has
    specialized detection logic that creates rich, domain-specific
    anomaly records suitable for RAG summarization.
    """

    # Minimum data requirements
    MIN_READINGS_FOR_BASELINE = 50
    MIN_DAYS_FOR_BASELINE = 3

    # Z-score thresholds for severity
    SEVERITY_THRESHOLDS = {
        "low": 2.0,
        "medium": 2.5,
        "high": 3.0,
    }

    def __init__(self, db: AsyncSession, user_id: UUID):
        self.db = db
        self.user_id = user_id

    async def detect_all_domain_anomalies(self) -> dict:
        """
        Run all domain-specific anomaly detections.

        Returns summary of detected anomalies per domain.
        """
        results = {
            "heart_rate": await self.detect_heart_rate_anomalies(),
            "activity": await self.detect_activity_anomalies(),
            "calorie": await self.detect_calorie_anomalies(),
            # sleep and recovery would need additional data sources
        }

        return results

    # =========================================================================
    # Heart Rate Anomaly Detection
    # =========================================================================

    async def detect_heart_rate_anomalies(self) -> list[HeartRateAnomaly]:
        """
        Detect heart rate anomalies including:
        - HR spikes (individual readings far above baseline)
        - HR drops (individual readings far below baseline)
        - Resting HR elevated (morning resting HR above normal)
        - Elevated daily pattern (whole day above normal)
        """
        anomalies = []

        # Get heart rate data from last 14 days
        cutoff = datetime.now(timezone.utc) - timedelta(days=14)

        result = await self.db.execute(
            select(HealthMetric)
            .where(
                and_(
                    HealthMetric.user_id == self.user_id,
                    HealthMetric.metric_type == "heart_rate",
                    HealthMetric.recorded_at >= cutoff,
                )
            )
            .order_by(HealthMetric.recorded_at)
        )
        readings = result.scalars().all()

        if len(readings) < self.MIN_READINGS_FOR_BASELINE:
            return anomalies

        # Calculate baseline statistics
        values = [r.value for r in readings]
        baseline_mean = statistics.mean(values)
        baseline_std = statistics.stdev(values) if len(values) > 1 else 10.0

        # Avoid division by zero
        if baseline_std < 1.0:
            baseline_std = 1.0

        # Detect individual reading anomalies
        for reading in readings:
            z_score = (reading.value - baseline_mean) / baseline_std
            abs_z = abs(z_score)

            if abs_z >= self.SEVERITY_THRESHOLDS["low"]:
                severity = self._get_severity(abs_z)
                anomaly_type = "hr_spike" if z_score > 0 else "hr_drop"

                percent_deviation = abs((reading.value - baseline_mean) / baseline_mean) * 100

                anomaly = HeartRateAnomaly(
                    user_id=self.user_id,
                    anomaly_type=anomaly_type,
                    value=reading.value,
                    expected_value=baseline_mean,
                    z_score=z_score,
                    severity=severity,
                    detected_at=reading.recorded_at,
                    hr_type="active",
                    peak_value=reading.value if z_score > 0 else None,
                    trough_value=reading.value if z_score < 0 else None,
                    description=self._generate_hr_description(
                        anomaly_type,
                        reading.value,
                        baseline_mean,
                        percent_deviation,
                        reading.recorded_at,
                    ),
                    context={
                        "baseline_mean": round(baseline_mean, 1),
                        "baseline_std": round(baseline_std, 1),
                        "percent_deviation": round(percent_deviation, 1),
                        "direction": "above" if z_score > 0 else "below",
                        "reading_time": reading.recorded_at.strftime("%H:%M"),
                    },
                )
                anomalies.append(anomaly)

        # Detect daily pattern anomalies
        daily_anomalies = await self._detect_daily_hr_patterns(
            readings, baseline_mean, baseline_std
        )
        anomalies.extend(daily_anomalies)

        # Save all anomalies
        for anomaly in anomalies:
            self.db.add(anomaly)

        await self.db.commit()

        return anomalies

    async def _detect_daily_hr_patterns(
        self, readings: list[HealthMetric], baseline_mean: float, baseline_std: float
    ) -> list[HeartRateAnomaly]:
        """Detect days with abnormal heart rate patterns."""
        anomalies = []

        # Group readings by date
        daily_readings = {}
        for r in readings:
            date_key = r.recorded_at.date()
            if date_key not in daily_readings:
                daily_readings[date_key] = []
            daily_readings[date_key].append(r.value)

        # Need at least 10 readings per day for pattern detection
        for date, day_values in daily_readings.items():
            if len(day_values) < 10:
                continue

            day_mean = statistics.mean(day_values)
            day_std = statistics.stdev(day_values) if len(day_values) > 1 else 0

            # Calculate z-score for the daily average
            # Use SEM (standard error of mean) for daily average comparison
            sem = baseline_std / (len(day_values) ** 0.5)
            if sem < 0.5:
                sem = 0.5

            z_score = (day_mean - baseline_mean) / sem
            abs_z = abs(z_score)

            if abs_z >= 1.5:  # Lower threshold for daily patterns
                severity = "high" if abs_z >= 2.5 else "medium" if abs_z >= 2.0 else "low"
                anomaly_type = "elevated_day" if z_score > 0 else "depressed_day"

                percent_deviation = abs((day_mean - baseline_mean) / baseline_mean) * 100

                anomaly = HeartRateAnomaly(
                    user_id=self.user_id,
                    anomaly_type=anomaly_type,
                    value=day_mean,
                    expected_value=baseline_mean,
                    z_score=z_score,
                    severity=severity,
                    detected_at=datetime.combine(date, datetime.min.time()).replace(
                        tzinfo=timezone.utc
                    ),
                    hr_type="daily_average",
                    peak_value=max(day_values),
                    trough_value=min(day_values),
                    description=self._generate_daily_hr_description(
                        anomaly_type,
                        day_mean,
                        baseline_mean,
                        percent_deviation,
                        date,
                        len(day_values),
                    ),
                    context={
                        "baseline_mean": round(baseline_mean, 1),
                        "baseline_std": round(baseline_std, 1),
                        "day_mean": round(day_mean, 1),
                        "day_std": round(day_std, 1),
                        "day_min": min(day_values),
                        "day_max": max(day_values),
                        "reading_count": len(day_values),
                        "percent_deviation": round(percent_deviation, 1),
                        "direction": "above" if z_score > 0 else "below",
                    },
                )
                anomalies.append(anomaly)

        return anomalies

    # =========================================================================
    # Activity Anomaly Detection
    # =========================================================================

    async def detect_activity_anomalies(self) -> list[ActivityAnomaly]:
        """
        Detect activity anomalies including:
        - Low step days
        - Inactive streaks
        - High activity days
        """
        anomalies = []

        # Get step data aggregated by day
        cutoff = datetime.now(timezone.utc) - timedelta(days=30)

        result = await self.db.execute(
            select(
                func.date(HealthMetric.recorded_at).label("date"),
                func.sum(HealthMetric.value).label("total_steps"),
            )
            .where(
                and_(
                    HealthMetric.user_id == self.user_id,
                    HealthMetric.metric_type == "steps",
                    HealthMetric.recorded_at >= cutoff,
                )
            )
            .group_by(func.date(HealthMetric.recorded_at))
            .order_by(func.date(HealthMetric.recorded_at))
        )
        daily_steps = result.all()

        if len(daily_steps) < 7:
            return anomalies

        # Calculate baseline
        step_values = [d.total_steps for d in daily_steps]
        baseline_mean = statistics.mean(step_values)
        baseline_std = statistics.stdev(step_values) if len(step_values) > 1 else 1000

        if baseline_std < 100:
            baseline_std = 100

        # Detect daily anomalies
        for day_data in daily_steps:
            steps = day_data.total_steps
            z_score = (steps - baseline_mean) / baseline_std
            abs_z = abs(z_score)

            if abs_z >= self.SEVERITY_THRESHOLDS["low"]:
                severity = self._get_severity(abs_z)

                if z_score < 0:
                    anomaly_type = "steps_low"
                    description = f"Only {int(steps):,} steps on {day_data.date} - {abs(round((steps - baseline_mean) / baseline_mean * 100))}% below your average of {int(baseline_mean):,}."
                else:
                    anomaly_type = "steps_high"
                    description = f"Great day! {int(steps):,} steps on {day_data.date} - {round((steps - baseline_mean) / baseline_mean * 100)}% above your average of {int(baseline_mean):,}."

                anomaly = ActivityAnomaly(
                    user_id=self.user_id,
                    anomaly_type=anomaly_type,
                    value=steps,
                    expected_value=baseline_mean,
                    z_score=z_score,
                    severity=severity,
                    detected_at=datetime.combine(day_data.date, datetime.min.time()).replace(
                        tzinfo=timezone.utc
                    ),
                    steps_count=int(steps),
                    steps_goal=10000,  # Default goal
                    steps_deficit=int(10000 - steps),
                    description=description,
                    context={
                        "baseline_mean": round(baseline_mean, 0),
                        "baseline_std": round(baseline_std, 0),
                        "percent_deviation": round(
                            abs((steps - baseline_mean) / baseline_mean * 100), 1
                        ),
                        "direction": "below" if z_score < 0 else "above",
                    },
                )
                anomalies.append(anomaly)

        # Detect inactive streaks
        streak_anomalies = self._detect_inactive_streaks(daily_steps, baseline_mean)
        anomalies.extend(streak_anomalies)

        # Save all anomalies
        for anomaly in anomalies:
            self.db.add(anomaly)

        await self.db.commit()

        return anomalies

    def _detect_inactive_streaks(
        self, daily_steps: list, baseline_mean: float
    ) -> list[ActivityAnomaly]:
        """Detect consecutive days of low activity."""
        anomalies = []

        # Define "low" as less than 50% of baseline
        low_threshold = baseline_mean * 0.5

        streak_start = None
        streak_days = 0

        for i, day_data in enumerate(daily_steps):
            if day_data.total_steps < low_threshold:
                if streak_start is None:
                    streak_start = day_data.date
                streak_days += 1
            else:
                # Streak ended
                if streak_days >= 3:
                    anomaly = ActivityAnomaly(
                        user_id=self.user_id,
                        anomaly_type="inactive_streak",
                        value=streak_days,
                        expected_value=0,
                        z_score=streak_days,  # Use streak length as "z-score"
                        severity="high"
                        if streak_days >= 5
                        else "medium"
                        if streak_days >= 4
                        else "low",
                        detected_at=datetime.combine(streak_start, datetime.min.time()).replace(
                            tzinfo=timezone.utc
                        ),
                        inactive_streak_days=streak_days,
                        description=f"{streak_days}-day low activity streak starting {streak_start}. Steps were below {int(low_threshold):,} (50% of your average) each day.",
                        context={
                            "streak_start": str(streak_start),
                            "streak_end": str(daily_steps[i - 1].date if i > 0 else streak_start),
                            "low_threshold": int(low_threshold),
                            "baseline_mean": round(baseline_mean, 0),
                        },
                    )
                    anomalies.append(anomaly)

                streak_start = None
                streak_days = 0

        return anomalies

    # =========================================================================
    # Calorie Anomaly Detection
    # =========================================================================

    async def detect_calorie_anomalies(self) -> list[CalorieAnomaly]:
        """
        Detect calorie and nutrition anomalies including:
        - Daily calorie deficits
        - Calorie surplus
        - Streak deficits
        - Macro imbalances (low protein, high fat, carb heavy)
        - Sodium spikes
        - High sugar days
        """
        anomalies = []

        # Clear existing calorie anomalies for this user
        from sqlalchemy import delete

        await self.db.execute(delete(CalorieAnomaly).where(CalorieAnomaly.user_id == self.user_id))

        # Get food diary data
        cutoff = datetime.now(timezone.utc) - timedelta(days=30)

        result = await self.db.execute(
            select(FoodDiary)
            .where(and_(FoodDiary.user_id == self.user_id, FoodDiary.date >= cutoff))
            .order_by(FoodDiary.date)
        )
        diaries = result.scalars().all()

        if len(diaries) < 3:
            return anomalies

        # Calculate baseline from goals or averages
        calories_list = [d.total_calories for d in diaries if d.total_calories]
        if not calories_list:
            return anomalies

        baseline_calories = statistics.mean(calories_list)
        calories_std = statistics.stdev(calories_list) if len(calories_list) > 1 else 200

        if calories_std < 50:
            calories_std = 50

        # Track deficit streak
        deficit_streak = 0
        deficit_streak_start = None
        cumulative_deficit = 0

        for diary in diaries:
            if not diary.total_calories:
                continue

            # Check if user has a goal
            goal = diary.goal_calories or baseline_calories
            deficit = goal - diary.total_calories

            # Detect daily calorie anomalies
            z_score = (diary.total_calories - baseline_calories) / calories_std
            abs_z = abs(z_score)

            if abs_z >= self.SEVERITY_THRESHOLDS["low"]:
                severity = self._get_severity(abs_z)

                if z_score < 0:
                    anomaly_type = "deficit"
                    description = f"Calorie deficit of {int(abs(deficit)):,} kcal on {diary.date.date()}. Consumed {int(diary.total_calories):,} vs goal of {int(goal):,}."
                else:
                    anomaly_type = "surplus"
                    description = f"Calorie surplus of {int(abs(deficit)):,} kcal on {diary.date.date()}. Consumed {int(diary.total_calories):,} vs goal of {int(goal):,}."

                # Calculate macro percentages
                total_macro_cals = (
                    (diary.total_protein or 0) * 4
                    + (diary.total_carbohydrates or 0) * 4
                    + (diary.total_fat or 0) * 9
                )

                protein_pct = (
                    ((diary.total_protein or 0) * 4 / total_macro_cals * 100)
                    if total_macro_cals > 0
                    else 0
                )
                carbs_pct = (
                    ((diary.total_carbohydrates or 0) * 4 / total_macro_cals * 100)
                    if total_macro_cals > 0
                    else 0
                )
                fat_pct = (
                    ((diary.total_fat or 0) * 9 / total_macro_cals * 100)
                    if total_macro_cals > 0
                    else 0
                )

                anomaly = CalorieAnomaly(
                    user_id=self.user_id,
                    anomaly_type=anomaly_type,
                    value=diary.total_calories,
                    expected_value=goal,
                    z_score=z_score,
                    severity=severity,
                    detected_at=diary.date,
                    calories_consumed=int(diary.total_calories),
                    calories_goal=int(goal),
                    deficit_calories=int(deficit),
                    protein_grams=diary.total_protein,
                    carbs_grams=diary.total_carbohydrates,
                    fat_grams=diary.total_fat,
                    sugar_grams=diary.total_sugar,
                    sodium_mg=diary.total_sodium,
                    protein_percent=round(protein_pct, 1),
                    carbs_percent=round(carbs_pct, 1),
                    fat_percent=round(fat_pct, 1),
                    description=description,
                    food_diary_id=diary.id,
                    context={
                        "baseline_calories": round(baseline_calories, 0),
                        "goal_calories": int(goal),
                        "percent_of_goal": round(diary.total_calories / goal * 100, 1)
                        if goal > 0
                        else 0,
                    },
                )
                anomalies.append(anomaly)

            # =========================================================================
            # Macro Imbalance Detection
            # =========================================================================
            # Calculate macro percentages for all days (not just calorie anomaly days)
            total_macro_cals = (
                (diary.total_protein or 0) * 4
                + (diary.total_carbohydrates or 0) * 4
                + (diary.total_fat or 0) * 9
            )

            if total_macro_cals > 0:
                protein_pct = (diary.total_protein or 0) * 4 / total_macro_cals * 100
                carbs_pct = (diary.total_carbohydrates or 0) * 4 / total_macro_cals * 100
                fat_pct = (diary.total_fat or 0) * 9 / total_macro_cals * 100

                # Low Protein Detection (< 15% is too low for muscle maintenance)
                if protein_pct < 15:
                    anomalies.append(
                        CalorieAnomaly(
                            user_id=self.user_id,
                            anomaly_type="low_protein",
                            value=protein_pct,
                            expected_value=20.0,  # Recommended minimum
                            z_score=(15 - protein_pct) / 5,  # Normalized score
                            severity="high"
                            if protein_pct < 10
                            else "medium"
                            if protein_pct < 12
                            else "low",
                            detected_at=diary.date,
                            calories_consumed=int(diary.total_calories)
                            if diary.total_calories
                            else None,
                            protein_grams=diary.total_protein,
                            carbs_grams=diary.total_carbohydrates,
                            fat_grams=diary.total_fat,
                            protein_percent=round(protein_pct, 1),
                            carbs_percent=round(carbs_pct, 1),
                            fat_percent=round(fat_pct, 1),
                            imbalanced_macro="protein",
                            description=f"Low protein day on {diary.date.date()}: only {round(protein_pct, 1)}% of calories from protein ({int(diary.total_protein or 0)}g). Aim for 20-30% for muscle maintenance.",
                            food_diary_id=diary.id,
                            context={
                                "protein_grams": diary.total_protein,
                                "recommended_percent": 20,
                                "deficit_percent": round(20 - protein_pct, 1),
                            },
                        )
                    )

                # High Fat Detection (> 40% may be excessive unless keto)
                if fat_pct > 40:
                    anomalies.append(
                        CalorieAnomaly(
                            user_id=self.user_id,
                            anomaly_type="high_fat",
                            value=fat_pct,
                            expected_value=30.0,  # Recommended max
                            z_score=(fat_pct - 40) / 10,  # Normalized score
                            severity="high"
                            if fat_pct > 50
                            else "medium"
                            if fat_pct > 45
                            else "low",
                            detected_at=diary.date,
                            calories_consumed=int(diary.total_calories)
                            if diary.total_calories
                            else None,
                            protein_grams=diary.total_protein,
                            carbs_grams=diary.total_carbohydrates,
                            fat_grams=diary.total_fat,
                            protein_percent=round(protein_pct, 1),
                            carbs_percent=round(carbs_pct, 1),
                            fat_percent=round(fat_pct, 1),
                            imbalanced_macro="fat",
                            description=f"High fat day on {diary.date.date()}: {round(fat_pct, 1)}% of calories from fat ({int(diary.total_fat or 0)}g). Consider balancing with more protein and complex carbs.",
                            food_diary_id=diary.id,
                            context={
                                "fat_grams": diary.total_fat,
                                "recommended_max_percent": 35,
                                "excess_percent": round(fat_pct - 35, 1),
                            },
                        )
                    )

                # High Carb Detection (> 65% may cause energy spikes/crashes)
                if carbs_pct > 65:
                    anomalies.append(
                        CalorieAnomaly(
                            user_id=self.user_id,
                            anomaly_type="high_carbs",
                            value=carbs_pct,
                            expected_value=50.0,  # Balanced target
                            z_score=(carbs_pct - 65) / 10,
                            severity="high"
                            if carbs_pct > 75
                            else "medium"
                            if carbs_pct > 70
                            else "low",
                            detected_at=diary.date,
                            calories_consumed=int(diary.total_calories)
                            if diary.total_calories
                            else None,
                            protein_grams=diary.total_protein,
                            carbs_grams=diary.total_carbohydrates,
                            fat_grams=diary.total_fat,
                            protein_percent=round(protein_pct, 1),
                            carbs_percent=round(carbs_pct, 1),
                            fat_percent=round(fat_pct, 1),
                            imbalanced_macro="carbs",
                            description=f"Carb-heavy day on {diary.date.date()}: {round(carbs_pct, 1)}% of calories from carbs ({int(diary.total_carbohydrates or 0)}g). This may cause energy fluctuations.",
                            food_diary_id=diary.id,
                            context={
                                "carbs_grams": diary.total_carbohydrates,
                                "recommended_max_percent": 55,
                                "excess_percent": round(carbs_pct - 55, 1),
                            },
                        )
                    )

            # =========================================================================
            # Sodium Spike Detection (> 2300mg is FDA recommended limit)
            # =========================================================================
            if diary.total_sodium and diary.total_sodium > 2300:
                severity = (
                    "high"
                    if diary.total_sodium > 3500
                    else "medium"
                    if diary.total_sodium > 2800
                    else "low"
                )
                excess = diary.total_sodium - 2300
                anomalies.append(
                    CalorieAnomaly(
                        user_id=self.user_id,
                        anomaly_type="sodium_high",
                        value=diary.total_sodium,
                        expected_value=2300.0,
                        z_score=(diary.total_sodium - 2300) / 500,
                        severity=severity,
                        detected_at=diary.date,
                        calories_consumed=int(diary.total_calories)
                        if diary.total_calories
                        else None,
                        sodium_mg=diary.total_sodium,
                        description=f"High sodium intake on {diary.date.date()}: {int(diary.total_sodium)}mg ({int(excess)}mg over recommended 2,300mg limit). May affect blood pressure and hydration.",
                        food_diary_id=diary.id,
                        context={
                            "sodium_mg": diary.total_sodium,
                            "recommended_max": 2300,
                            "excess_mg": int(excess),
                            "percent_over": round(excess / 2300 * 100, 1),
                        },
                    )
                )

            # =========================================================================
            # High Sugar Detection (> 50g added sugar is excessive)
            # =========================================================================
            if diary.total_sugar and diary.total_sugar > 50:
                severity = (
                    "high"
                    if diary.total_sugar > 100
                    else "medium"
                    if diary.total_sugar > 75
                    else "low"
                )
                anomalies.append(
                    CalorieAnomaly(
                        user_id=self.user_id,
                        anomaly_type="sugar_high",
                        value=diary.total_sugar,
                        expected_value=25.0,  # AHA recommended limit
                        z_score=(diary.total_sugar - 50) / 25,
                        severity=severity,
                        detected_at=diary.date,
                        calories_consumed=int(diary.total_calories)
                        if diary.total_calories
                        else None,
                        sugar_grams=diary.total_sugar,
                        description=f"High sugar intake on {diary.date.date()}: {int(diary.total_sugar)}g. AHA recommends <25g for women, <36g for men. High sugar can affect energy and metabolism.",
                        food_diary_id=diary.id,
                        context={
                            "sugar_grams": diary.total_sugar,
                            "recommended_max": 36,  # Men's limit
                            "excess_grams": int(diary.total_sugar - 36),
                        },
                    )
                )

            # Track deficit streaks
            if deficit > 200:  # More than 200 cal deficit
                if deficit_streak == 0:
                    deficit_streak_start = diary.date
                deficit_streak += 1
                cumulative_deficit += deficit
            else:
                if deficit_streak >= 3:
                    # Record streak anomaly
                    streak_anomaly = CalorieAnomaly(
                        user_id=self.user_id,
                        anomaly_type="streak_deficit",
                        value=cumulative_deficit,
                        expected_value=0,
                        z_score=deficit_streak,
                        severity="high" if deficit_streak >= 5 else "medium",
                        detected_at=deficit_streak_start,
                        streak_days=deficit_streak,
                        cumulative_deficit=int(cumulative_deficit),
                        description=f"{deficit_streak}-day calorie deficit streak totaling {int(cumulative_deficit):,} kcal. Consider if this is intentional for your goals.",
                        context={
                            "streak_start": str(deficit_streak_start.date()),
                            "avg_daily_deficit": round(cumulative_deficit / deficit_streak, 0),
                        },
                    )
                    anomalies.append(streak_anomaly)

                deficit_streak = 0
                cumulative_deficit = 0
                deficit_streak_start = None

        # Save all anomalies
        for anomaly in anomalies:
            self.db.add(anomaly)

        await self.db.commit()

        return anomalies

    # =========================================================================
    # Helper Methods
    # =========================================================================

    def _get_severity(self, abs_z_score: float) -> str:
        """Determine severity based on z-score magnitude."""
        if abs_z_score >= self.SEVERITY_THRESHOLDS["high"]:
            return "high"
        elif abs_z_score >= self.SEVERITY_THRESHOLDS["medium"]:
            return "medium"
        else:
            return "low"

    def _generate_hr_description(
        self,
        anomaly_type: str,
        value: float,
        baseline: float,
        percent_dev: float,
        timestamp: datetime,
    ) -> str:
        """Generate human-readable description for HR anomaly."""
        time_str = timestamp.strftime("%H:%M")
        direction = "above" if "spike" in anomaly_type else "below"

        return (
            f"Heart rate {anomaly_type.replace('_', ' ')} of {int(value)} bpm at {time_str} - "
            f"{round(percent_dev)}% {direction} your typical {int(baseline)} bpm."
        )

    def _generate_daily_hr_description(
        self,
        anomaly_type: str,
        day_mean: float,
        baseline: float,
        percent_dev: float,
        date,
        reading_count: int,
    ) -> str:
        """Generate description for daily HR pattern anomaly."""
        direction = "above" if "elevated" in anomaly_type else "below"
        date_str = date.strftime("%b %d") if hasattr(date, "strftime") else str(date)

        return (
            f"Your heart rate on {date_str} averaged {int(day_mean)} bpm "
            f"across {reading_count} readings - {round(percent_dev)}% {direction} "
            f"your typical {int(baseline)} bpm."
        )
