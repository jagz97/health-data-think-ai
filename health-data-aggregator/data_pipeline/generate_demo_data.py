"""
Demo Data Generator

Generates synthetic health data for testing and demonstration purposes.
"""

import csv
import random
from datetime import datetime, timedelta
from pathlib import Path
from typing import List, Dict, Any


def generate_demo_data(
    output_dir: str = "data", num_days: int = 90, user_id: str = "demo-user-001"
) -> Dict[str, str]:
    """
    Generate demo health data CSV files.

    Args:
        output_dir: Directory to save generated CSV files
        num_days: Number of days of data to generate
        user_id: User ID for the generated data

    Returns:
        Dictionary mapping metric type to file path
    """
    output_path = Path(output_dir)
    output_path.mkdir(parents=True, exist_ok=True)

    end_date = datetime.now()
    start_date = end_date - timedelta(days=num_days)

    generated_files = {}

    # Generate steps data
    steps_file = output_path / "steps.csv"
    generate_steps_data(steps_file, start_date, end_date, user_id)
    generated_files["steps"] = str(steps_file)

    # Generate heart rate data
    hr_file = output_path / "heart_rate.csv"
    generate_heart_rate_data(hr_file, start_date, end_date, user_id)
    generated_files["heart_rate"] = str(hr_file)

    # Generate sleep data
    sleep_file = output_path / "sleep.csv"
    generate_sleep_data(sleep_file, start_date, end_date, user_id)
    generated_files["sleep"] = str(sleep_file)

    # Generate weight data
    weight_file = output_path / "weight.csv"
    generate_weight_data(weight_file, start_date, end_date, user_id)
    generated_files["weight"] = str(weight_file)

    # Generate calories data
    calories_file = output_path / "calories.csv"
    generate_calories_data(calories_file, start_date, end_date, user_id)
    generated_files["calories"] = str(calories_file)

    print(f"Generated {len(generated_files)} data files in {output_dir}")
    return generated_files


def generate_steps_data(
    filepath: Path, start_date: datetime, end_date: datetime, user_id: str
) -> None:
    """Generate daily steps data."""
    data = []
    current_date = start_date

    # Base steps with weekly pattern
    base_steps = 8000

    while current_date <= end_date:
        # Weekend modifier
        weekend_mod = 0.7 if current_date.weekday() >= 5 else 1.0

        # Add some randomness
        daily_steps = int(
            base_steps * weekend_mod * random.uniform(0.6, 1.4) + random.randint(-1000, 2000)
        )
        daily_steps = max(0, min(25000, daily_steps))

        data.append(
            {
                "user_id": user_id,
                "metric_type": "steps",
                "value": daily_steps,
                "unit": "steps",
                "source": "demo_generator",
                "recorded_at": current_date.isoformat(),
            }
        )

        current_date += timedelta(days=1)

    _write_csv(filepath, data)


def generate_heart_rate_data(
    filepath: Path, start_date: datetime, end_date: datetime, user_id: str
) -> None:
    """Generate heart rate data (multiple readings per day)."""
    data = []
    current_date = start_date

    while current_date <= end_date:
        # Generate 4-8 readings per day
        num_readings = random.randint(4, 8)

        for _ in range(num_readings):
            hour = random.randint(6, 22)
            minute = random.randint(0, 59)
            reading_time = current_date.replace(hour=hour, minute=minute)

            # Resting heart rate with variation
            base_hr = random.randint(60, 80)
            # Activity-based variation
            activity_mod = random.choice([0, 0, 0, 20, 40, 60])  # Mostly resting
            heart_rate = base_hr + activity_mod + random.randint(-5, 10)
            heart_rate = max(50, min(180, heart_rate))

            data.append(
                {
                    "user_id": user_id,
                    "metric_type": "heart_rate",
                    "value": heart_rate,
                    "unit": "bpm",
                    "source": "demo_generator",
                    "recorded_at": reading_time.isoformat(),
                }
            )

        current_date += timedelta(days=1)

    _write_csv(filepath, data)


def generate_sleep_data(
    filepath: Path, start_date: datetime, end_date: datetime, user_id: str
) -> None:
    """Generate sleep duration data."""
    data = []
    current_date = start_date

    while current_date <= end_date:
        # Skip some days randomly (missed tracking)
        if random.random() < 0.05:
            current_date += timedelta(days=1)
            continue

        # Weekend sleep bonus
        weekend_bonus = 1.0 if current_date.weekday() >= 5 else 0

        # Base sleep hours with variation
        sleep_hours = round(7.0 + weekend_bonus + random.uniform(-1.5, 1.5), 1)
        sleep_hours = max(3.0, min(12.0, sleep_hours))

        data.append(
            {
                "user_id": user_id,
                "metric_type": "sleep",
                "value": sleep_hours,
                "unit": "hours",
                "source": "demo_generator",
                "recorded_at": current_date.isoformat(),
            }
        )

        current_date += timedelta(days=1)

    _write_csv(filepath, data)


def generate_weight_data(
    filepath: Path, start_date: datetime, end_date: datetime, user_id: str
) -> None:
    """Generate weight data (weekly measurements)."""
    data = []
    current_date = start_date

    # Starting weight with gradual trend
    base_weight = random.uniform(65, 85)
    trend = random.choice([-0.05, 0, 0.05])  # Slight loss, stable, or gain

    while current_date <= end_date:
        # Measure roughly weekly
        if current_date.weekday() == 0:  # Mondays
            days_elapsed = (current_date - start_date).days
            weight = round(base_weight + (trend * days_elapsed / 7) + random.uniform(-0.5, 0.5), 1)

            data.append(
                {
                    "user_id": user_id,
                    "metric_type": "weight",
                    "value": weight,
                    "unit": "kg",
                    "source": "demo_generator",
                    "recorded_at": current_date.isoformat(),
                }
            )

        current_date += timedelta(days=1)

    _write_csv(filepath, data)


def generate_calories_data(
    filepath: Path, start_date: datetime, end_date: datetime, user_id: str
) -> None:
    """Generate calories burned data."""
    data = []
    current_date = start_date

    while current_date <= end_date:
        # Base metabolic rate + activity
        bmr = random.randint(1500, 2000)
        activity_calories = random.randint(200, 800)

        # Weekend modifier
        weekend_mod = 0.8 if current_date.weekday() >= 5 else 1.0

        total_calories = int((bmr + activity_calories) * weekend_mod)

        data.append(
            {
                "user_id": user_id,
                "metric_type": "calories",
                "value": total_calories,
                "unit": "kcal",
                "source": "demo_generator",
                "recorded_at": current_date.isoformat(),
            }
        )

        current_date += timedelta(days=1)

    _write_csv(filepath, data)


def _write_csv(filepath: Path, data: List[Dict[str, Any]]) -> None:
    """Write data to CSV file."""
    if not data:
        return

    fieldnames = data[0].keys()

    with open(filepath, "w", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(data)


if __name__ == "__main__":
    generate_demo_data()
