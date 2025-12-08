"""
Data Transformation Module

Handles data normalization, aggregation, and feature engineering
for health metrics.
"""

from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any, Callable, Dict, List, Optional
from collections import defaultdict
import statistics


@dataclass
class TransformedRecord:
    """Represents a transformed health record."""

    user_id: str
    metric_type: str
    value: float
    unit: str
    source: str
    recorded_at: datetime
    original_value: float
    transformations_applied: List[str]
    metadata: Optional[Dict[str, Any]] = None


class DataTransformer:
    """Main data transformation class."""

    # Standard units for normalization across all sources (US units)
    STANDARD_UNITS: Dict[str, str] = {
        # Body measurements
        "weight": "lb",
        "body_mass": "lb",
        "height": "in",
        "bmi": "lb/in²",
        "body_fat_percentage": "%",
        "lean_body_mass": "lb",
        "waist_circumference": "in",
        # Vitals
        "heart_rate": "bpm",
        "resting_heart_rate": "bpm",
        "walking_heart_rate_average": "bpm",
        "heart_rate_variability": "ms",
        "blood_pressure_systolic": "mmHg",
        "blood_pressure_diastolic": "mmHg",
        "respiratory_rate": "breaths/min",
        "blood_oxygen": "%",
        "body_temperature": "fahrenheit",
        # Activity
        "steps": "count",
        "step_count": "count",
        "distance": "mi",
        "distance_walking_running": "mi",
        "active_energy": "kcal",
        "active_energy_burned": "kcal",
        "basal_energy_burned": "kcal",
        "exercise_time": "min",
        "stand_time": "min",
        "flights_climbed": "count",
        "cycling_distance": "mi",
        "swimming_distance": "yd",
        "walking_speed": "mph",
        "running_speed": "mph",
        # Sleep
        "sleep_analysis": "hours",
        "sleep_duration": "hours",
        "time_in_bed": "hours",
        "deep_sleep": "hours",
        "rem_sleep": "hours",
        "light_sleep": "hours",
        "awake_time": "min",
        # Nutrition
        "calories": "kcal",
        "dietary_energy": "kcal",
        "protein": "g",
        "carbohydrates": "g",
        "fat": "g",
        "fiber": "g",
        "sugar": "g",
        "water": "oz",
        "caffeine": "mg",
        # Blood glucose
        "blood_glucose": "mg/dL",
        # Audio
        "headphone_audio_exposure": "dB",
        "environmental_audio_exposure": "dB",
        # Mindfulness
        "mindful_minutes": "min",
    }

    def __init__(self):
        self.transformations: List[Callable] = []
        self.unit_conversions: Dict[str, Dict[str, Callable]] = {
            # Weight conversions (to lb)
            "weight": {
                "kg_to_lb": lambda x: x * 2.20462,
                "g_to_lb": lambda x: x / 453.592,
                "oz_to_lb": lambda x: x / 16,
                "stone_to_lb": lambda x: x * 14,
            },
            "body_mass": {
                "kg_to_lb": lambda x: x * 2.20462,
            },
            "lean_body_mass": {
                "kg_to_lb": lambda x: x * 2.20462,
            },
            # Height conversions (to inches)
            "height": {
                "cm_to_in": lambda x: x / 2.54,
                "m_to_in": lambda x: x * 39.3701,
                "ft_to_in": lambda x: x * 12,
            },
            "waist_circumference": {
                "cm_to_in": lambda x: x / 2.54,
                "m_to_in": lambda x: x * 39.3701,
            },
            # Distance conversions (to miles)
            "distance": {
                "km_to_mi": lambda x: x * 0.621371,
                "m_to_mi": lambda x: x * 0.000621371,
                "ft_to_mi": lambda x: x / 5280,
                "yd_to_mi": lambda x: x / 1760,
            },
            "distance_walking_running": {
                "km_to_mi": lambda x: x * 0.621371,
                "m_to_mi": lambda x: x * 0.000621371,
            },
            "cycling_distance": {
                "km_to_mi": lambda x: x * 0.621371,
                "m_to_mi": lambda x: x * 0.000621371,
            },
            # Swimming distance (to yards)
            "swimming_distance": {
                "m_to_yd": lambda x: x * 1.09361,
                "km_to_yd": lambda x: x * 1093.61,
                "ft_to_yd": lambda x: x / 3,
            },
            # Speed conversions (to mph)
            "walking_speed": {
                "km/h_to_mph": lambda x: x * 0.621371,
                "m/s_to_mph": lambda x: x * 2.23694,
            },
            "running_speed": {
                "km/h_to_mph": lambda x: x * 0.621371,
                "m/s_to_mph": lambda x: x * 2.23694,
            },
            # Temperature conversions (to fahrenheit)
            "body_temperature": {
                "celsius_to_fahrenheit": lambda x: x * 9 / 5 + 32,
                "c_to_fahrenheit": lambda x: x * 9 / 5 + 32,
                "k_to_fahrenheit": lambda x: (x - 273.15) * 9 / 5 + 32,
            },
            # Blood glucose conversions (to mg/dL - already US standard)
            "blood_glucose": {
                "mmol/l_to_mg/dl": lambda x: x * 18.0182,
                "mmol/L_to_mg/dL": lambda x: x * 18.0182,
            },
            # Energy/calories conversions (to kcal)
            "active_energy": {
                "kj_to_kcal": lambda x: x / 4.184,
                "cal_to_kcal": lambda x: x / 1000,
                "j_to_kcal": lambda x: x / 4184,
            },
            "active_energy_burned": {
                "kj_to_kcal": lambda x: x / 4.184,
                "cal_to_kcal": lambda x: x / 1000,
            },
            "basal_energy_burned": {
                "kj_to_kcal": lambda x: x / 4.184,
                "cal_to_kcal": lambda x: x / 1000,
            },
            "dietary_energy": {
                "kj_to_kcal": lambda x: x / 4.184,
                "cal_to_kcal": lambda x: x / 1000,
            },
            "calories": {
                "kj_to_kcal": lambda x: x / 4.184,
                "cal_to_kcal": lambda x: x / 1000,
            },
            # Sleep time conversions (to hours)
            "sleep_analysis": {
                "min_to_hours": lambda x: x / 60,
                "sec_to_hours": lambda x: x / 3600,
                "s_to_hours": lambda x: x / 3600,
            },
            "sleep_duration": {
                "min_to_hours": lambda x: x / 60,
                "sec_to_hours": lambda x: x / 3600,
            },
            "time_in_bed": {
                "min_to_hours": lambda x: x / 60,
                "sec_to_hours": lambda x: x / 3600,
            },
            "deep_sleep": {
                "min_to_hours": lambda x: x / 60,
                "sec_to_hours": lambda x: x / 3600,
            },
            "rem_sleep": {
                "min_to_hours": lambda x: x / 60,
                "sec_to_hours": lambda x: x / 3600,
            },
            "light_sleep": {
                "min_to_hours": lambda x: x / 60,
                "sec_to_hours": lambda x: x / 3600,
            },
            # Time conversions (general)
            "exercise_time": {
                "sec_to_min": lambda x: x / 60,
                "hours_to_min": lambda x: x * 60,
            },
            "stand_time": {
                "sec_to_min": lambda x: x / 60,
                "hours_to_min": lambda x: x * 60,
            },
            "awake_time": {
                "sec_to_min": lambda x: x / 60,
                "hours_to_min": lambda x: x * 60,
            },
            # Heart rate (standardize naming)
            "heart_rate": {
                "count/min_to_bpm": lambda x: x,
            },
            "resting_heart_rate": {
                "count/min_to_bpm": lambda x: x,
            },
            # Water/fluid conversions (to oz)
            "water": {
                "ml_to_oz": lambda x: x / 29.5735,
                "l_to_oz": lambda x: x * 33.814,
                "cup_to_oz": lambda x: x * 8,
            },
            # Nutrition weight conversions (to g - standard in US too)
            "protein": {
                "oz_to_g": lambda x: x * 28.3495,
                "mg_to_g": lambda x: x / 1000,
            },
            "carbohydrates": {
                "oz_to_g": lambda x: x * 28.3495,
                "mg_to_g": lambda x: x / 1000,
            },
            "fat": {
                "oz_to_g": lambda x: x * 28.3495,
                "mg_to_g": lambda x: x / 1000,
            },
            "fiber": {
                "mg_to_g": lambda x: x / 1000,
            },
            "sugar": {
                "mg_to_g": lambda x: x / 1000,
            },
            "caffeine": {
                "g_to_mg": lambda x: x * 1000,
            },
        }

    def add_transformation(self, transform_fn: Callable) -> "DataTransformer":
        """Add a custom transformation function."""
        self.transformations.append(transform_fn)
        return self

    def normalize_units(self, records: List[Dict], target_units: Dict[str, str]) -> List[Dict]:
        """
        Normalize units across records.

        Args:
            records: List of record dictionaries
            target_units: Mapping of metric_type to target unit

        Returns:
            List of records with normalized units
        """
        normalized = []

        for record in records:
            metric_type = record.get("metric_type")
            current_unit = record.get("unit", "").lower()
            target_unit = target_units.get(metric_type, current_unit)

            if current_unit != target_unit:
                conversion_key = f"{current_unit}_to_{target_unit}"
                if metric_type in self.unit_conversions:
                    converter = self.unit_conversions[metric_type].get(conversion_key)
                    if converter:
                        record = record.copy()
                        record["value"] = converter(record["value"])
                        record["unit"] = target_unit

            normalized.append(record)

        return normalized

    def aggregate_daily(self, records: List[Dict], aggregation_type: str = "sum") -> List[Dict]:
        """
        Aggregate records by day.

        Args:
            records: List of record dictionaries
            aggregation_type: 'sum', 'mean', 'min', 'max', 'count'

        Returns:
            List of daily aggregated records
        """
        # Group by user, metric_type, and date
        groups = defaultdict(list)

        for record in records:
            recorded_at = record.get("recorded_at")
            if isinstance(recorded_at, str):
                recorded_at = datetime.fromisoformat(recorded_at)

            date_key = recorded_at.date()
            group_key = (record["user_id"], record["metric_type"], date_key)
            groups[group_key].append(record["value"])

        # Aggregate each group
        aggregated = []
        for (user_id, metric_type, date), values in groups.items():
            if aggregation_type == "sum":
                agg_value = sum(values)
            elif aggregation_type == "mean":
                agg_value = statistics.mean(values)
            elif aggregation_type == "min":
                agg_value = min(values)
            elif aggregation_type == "max":
                agg_value = max(values)
            elif aggregation_type == "count":
                agg_value = len(values)
            else:
                agg_value = sum(values)

            aggregated.append(
                {
                    "user_id": user_id,
                    "metric_type": metric_type,
                    "value": agg_value,
                    "date": date.isoformat(),
                    "aggregation": aggregation_type,
                    "record_count": len(values),
                }
            )

        return sorted(aggregated, key=lambda x: (x["user_id"], x["metric_type"], x["date"]))

    def calculate_moving_average(self, records: List[Dict], window_days: int = 7) -> List[Dict]:
        """Calculate moving average for records."""
        # Sort by date
        sorted_records = sorted(
            records,
            key=lambda x: datetime.fromisoformat(x["recorded_at"])
            if isinstance(x["recorded_at"], str)
            else x["recorded_at"],
        )

        result = []
        for i, record in enumerate(sorted_records):
            # Get records within window
            current_date = (
                datetime.fromisoformat(record["recorded_at"])
                if isinstance(record["recorded_at"], str)
                else record["recorded_at"]
            )
            window_start = current_date - timedelta(days=window_days)

            window_values = []
            for j in range(max(0, i - window_days * 2), i + 1):
                r_date = (
                    datetime.fromisoformat(sorted_records[j]["recorded_at"])
                    if isinstance(sorted_records[j]["recorded_at"], str)
                    else sorted_records[j]["recorded_at"]
                )
                if window_start <= r_date <= current_date:
                    window_values.append(sorted_records[j]["value"])

            moving_avg = statistics.mean(window_values) if window_values else record["value"]

            result_record = record.copy()
            result_record["moving_average"] = round(moving_avg, 2)
            result_record["window_size"] = len(window_values)
            result.append(result_record)

        return result

    def detect_outliers(self, records: List[Dict], std_threshold: float = 3.0) -> List[Dict]:
        """Mark outliers in the dataset using Z-score method."""
        if len(records) < 3:
            return records

        values = [r["value"] for r in records]
        mean_val = statistics.mean(values)
        std_val = statistics.stdev(values) if len(values) > 1 else 0

        result = []
        for record in records:
            record_copy = record.copy()
            if std_val > 0:
                z_score = abs(record["value"] - mean_val) / std_val
                record_copy["is_outlier"] = z_score > std_threshold
                record_copy["z_score"] = round(z_score, 2)
            else:
                record_copy["is_outlier"] = False
                record_copy["z_score"] = 0
            result.append(record_copy)

        return result

    def transform(self, records: List[Dict]) -> List[Dict]:
        """Apply all registered transformations."""
        result = records
        for transform_fn in self.transformations:
            result = transform_fn(result)
        return result


def create_daily_aggregates(records: List[Dict]) -> Dict[str, Any]:
    """
    Create comprehensive daily aggregates from health records.

    Returns a dictionary with daily stats for each metric type.
    """
    transformer = DataTransformer()

    # Group records by metric type
    by_metric_type = defaultdict(list)
    for record in records:
        by_metric_type[record["metric_type"]].append(record)

    aggregates = {}

    for metric_type, metric_records in by_metric_type.items():
        # Choose aggregation type based on metric
        if metric_type in ["steps", "calories", "active_minutes", "water"]:
            agg_type = "sum"
        elif metric_type in ["heart_rate", "blood_pressure"]:
            agg_type = "mean"
        elif metric_type == "weight":
            agg_type = "mean"  # Average if multiple measurements
        else:
            agg_type = "mean"

        aggregates[metric_type] = transformer.aggregate_daily(metric_records, agg_type)

    return aggregates


if __name__ == "__main__":
    # Example usage
    sample_records = [
        {
            "user_id": "1",
            "metric_type": "steps",
            "value": 5000,
            "recorded_at": "2024-01-01T10:00:00",
        },
        {
            "user_id": "1",
            "metric_type": "steps",
            "value": 3000,
            "recorded_at": "2024-01-01T15:00:00",
        },
        {
            "user_id": "1",
            "metric_type": "steps",
            "value": 8000,
            "recorded_at": "2024-01-02T10:00:00",
        },
    ]

    transformer = DataTransformer()
    daily = transformer.aggregate_daily(sample_records, "sum")
    print("Daily aggregates:", daily)
