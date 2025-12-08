"""Input validation utilities."""

import re
from datetime import datetime
from typing import Optional

from pydantic import validator

# Email validation regex
EMAIL_REGEX = re.compile(r"^[a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}$")

# Metric type validation
VALID_METRIC_TYPES = {
    "steps",
    "heart_rate",
    "sleep_minutes",
    "deep_sleep",
    "rem_sleep",
    "light_sleep",
    "calories",
    "active_minutes",
    "weight",
    "body_fat",
    "hrv",
    "spo2",
    "stress",
    "blood_pressure_systolic",
    "blood_pressure_diastolic",
    "blood_glucose",
    "body_temperature",
    "respiratory_rate",
}

# Data source types
VALID_DATA_SOURCES = {
    "fitbit",
    "apple_health",
    "google_fit",
    "garmin",
    "oura",
    "withings",
    "myfitnesspal",
    "manual",
}


def validate_email(email: str) -> bool:
    """Validate an email address format."""
    return bool(EMAIL_REGEX.match(email))


def validate_metric_type(metric_type: str) -> bool:
    """Validate a metric type."""
    return metric_type.lower() in VALID_METRIC_TYPES


def validate_data_source(source: str) -> bool:
    """Validate a data source type."""
    return source.lower() in VALID_DATA_SOURCES


def validate_date_range(
    start_date: datetime,
    end_date: datetime,
    max_days: int = 365,
) -> tuple[bool, Optional[str]]:
    """Validate a date range."""
    if start_date > end_date:
        return False, "Start date must be before end date"

    if (end_date - start_date).days > max_days:
        return False, f"Date range cannot exceed {max_days} days"

    if end_date > datetime.utcnow():
        return False, "End date cannot be in the future"

    return True, None


def validate_metric_value(
    metric_type: str,
    value: float,
) -> tuple[bool, Optional[str]]:
    """Validate a metric value based on its type."""
    # Define reasonable ranges for each metric type
    ranges = {
        "steps": (0, 100000),
        "heart_rate": (20, 250),
        "sleep_minutes": (0, 1440),
        "deep_sleep": (0, 720),
        "rem_sleep": (0, 720),
        "light_sleep": (0, 720),
        "calories": (0, 10000),
        "active_minutes": (0, 1440),
        "weight": (20, 500),  # kg
        "body_fat": (1, 70),  # percentage
        "hrv": (0, 300),  # ms
        "spo2": (70, 100),  # percentage
        "stress": (0, 100),
        "blood_pressure_systolic": (60, 250),
        "blood_pressure_diastolic": (30, 150),
        "blood_glucose": (20, 600),  # mg/dL
        "body_temperature": (35, 42),  # Celsius
        "respiratory_rate": (5, 60),  # breaths per minute
    }

    if metric_type not in ranges:
        return True, None  # Unknown metric type, allow

    min_val, max_val = ranges[metric_type]

    if value < min_val or value > max_val:
        return False, f"{metric_type} value must be between {min_val} and {max_val}"

    return True, None


def sanitize_string(value: str, max_length: int = 255) -> str:
    """Sanitize a string input."""
    # Remove leading/trailing whitespace
    value = value.strip()

    # Truncate if too long
    if len(value) > max_length:
        value = value[:max_length]

    # Remove control characters
    value = "".join(char for char in value if ord(char) >= 32 or char in "\n\t")

    return value


def validate_password_strength(password: str) -> tuple[bool, Optional[str]]:
    """Validate password strength."""
    if len(password) < 8:
        return False, "Password must be at least 8 characters long"

    if not re.search(r"[A-Z]", password):
        return False, "Password must contain at least one uppercase letter"

    if not re.search(r"[a-z]", password):
        return False, "Password must contain at least one lowercase letter"

    if not re.search(r"\d", password):
        return False, "Password must contain at least one digit"

    return True, None
