"""
Data Validation Module

Provides validation rules and checks for health data quality.
"""

from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from typing import Any, Callable, Dict, List, Optional, Tuple
from enum import Enum


class ValidationSeverity(Enum):
    """Severity levels for validation issues."""

    ERROR = "error"
    WARNING = "warning"
    INFO = "info"


@dataclass
class ValidationResult:
    """Result of a validation check."""

    is_valid: bool
    field: str
    message: str
    severity: ValidationSeverity
    value: Any = None
    rule: str = ""


@dataclass
class ValidationReport:
    """Complete validation report for a dataset."""

    total_records: int
    valid_records: int
    invalid_records: int
    errors: List[ValidationResult] = field(default_factory=list)
    warnings: List[ValidationResult] = field(default_factory=list)
    info: List[ValidationResult] = field(default_factory=list)

    @property
    def is_valid(self) -> bool:
        return len(self.errors) == 0

    @property
    def error_rate(self) -> float:
        if self.total_records == 0:
            return 0.0
        return self.invalid_records / self.total_records

    def to_dict(self) -> Dict[str, Any]:
        return {
            "total_records": self.total_records,
            "valid_records": self.valid_records,
            "invalid_records": self.invalid_records,
            "error_count": len(self.errors),
            "warning_count": len(self.warnings),
            "error_rate": round(self.error_rate * 100, 2),
            "is_valid": self.is_valid,
        }


class DataValidator:
    """Main data validation class."""

    # Valid metric types (includes Apple Health types)
    VALID_METRIC_TYPES = {
        # Core types
        "steps",
        "heart_rate",
        "calories",
        "sleep",
        "weight",
        "distance",
        "active_minutes",
        "water",
        "blood_pressure_systolic",
        "blood_pressure_diastolic",
        "blood_oxygen",
        "body_temperature",
        # Apple Health types
        "height",
        "hrv",
        "resting_calories",
        "resting_heart_rate",
        "floors",
        "bmi",
        "body_fat",
        "spo2",
        "respiratory_rate",
        "blood_glucose",
        "stand_hours",
        "mindfulness",
        # Nutrition types (MyFitnessPal)
        "carbohydrates",
        "fat",
        "protein",
        "sodium",
        "sugar",
    }

    # Valid ranges for metrics
    METRIC_RANGES: Dict[str, Tuple[float, float]] = {
        "steps": (0, 100000),
        "heart_rate": (30, 250),
        "calories": (0, 10000),
        "resting_calories": (0, 5000),
        "sleep": (0, 24),
        "weight": (20, 500),  # kg
        "height": (50, 300),  # cm
        "distance": (0, 500),  # km
        "active_minutes": (0, 1440),
        "water": (0, 10000),  # ml
        "blood_pressure_systolic": (60, 250),
        "blood_pressure_diastolic": (30, 150),
        "blood_oxygen": (50, 100),
        "spo2": (50, 100),
        "body_temperature": (30, 45),  # Celsius
        "hrv": (0, 300),  # ms
        "resting_heart_rate": (30, 150),
        "floors": (0, 500),
        "bmi": (10, 60),
        "body_fat": (0, 100),  # percent
        "respiratory_rate": (5, 60),  # breaths per minute
        "blood_glucose": (20, 600),  # mg/dL
        "stand_hours": (0, 1),  # binary
        "mindfulness": (0, 1440),  # minutes
        # Nutrition metrics
        "carbohydrates": (0, 1000),  # grams
        "fat": (0, 500),  # grams
        "protein": (0, 500),  # grams
        "sodium": (0, 10000),  # mg
        "sugar": (0, 500),  # grams
    }

    def __init__(self):
        self.custom_validators: List[Callable] = []

    def add_validator(self, validator_fn: Callable) -> "DataValidator":
        """Add a custom validation function."""
        self.custom_validators.append(validator_fn)
        return self

    def validate_record(self, record: Dict[str, Any]) -> List[ValidationResult]:
        """Validate a single record."""
        results = []

        # Required fields check
        required_fields = ["user_id", "metric_type", "value", "recorded_at"]
        for field in required_fields:
            if field not in record or record[field] is None:
                results.append(
                    ValidationResult(
                        is_valid=False,
                        field=field,
                        message=f"Required field '{field}' is missing",
                        severity=ValidationSeverity.ERROR,
                        rule="required_field",
                    )
                )

        # If required fields are missing, skip other validations
        if any(not r.is_valid for r in results):
            return results

        # Metric type validation
        metric_type = record.get("metric_type", "").lower()
        if metric_type not in self.VALID_METRIC_TYPES:
            results.append(
                ValidationResult(
                    is_valid=False,
                    field="metric_type",
                    message=f"Invalid metric type: '{metric_type}'",
                    severity=ValidationSeverity.ERROR,
                    value=metric_type,
                    rule="valid_metric_type",
                )
            )

        # Value validation
        value = record.get("value")
        try:
            value = float(value)

            # Range check
            if metric_type in self.METRIC_RANGES:
                min_val, max_val = self.METRIC_RANGES[metric_type]
                if not min_val <= value <= max_val:
                    results.append(
                        ValidationResult(
                            is_valid=False,
                            field="value",
                            message=f"Value {value} outside valid range [{min_val}, {max_val}] for {metric_type}",
                            severity=ValidationSeverity.ERROR,
                            value=value,
                            rule="value_range",
                        )
                    )

            # Negative value check
            if value < 0:
                results.append(
                    ValidationResult(
                        is_valid=False,
                        field="value",
                        message="Value cannot be negative",
                        severity=ValidationSeverity.ERROR,
                        value=value,
                        rule="non_negative",
                    )
                )

        except (TypeError, ValueError):
            results.append(
                ValidationResult(
                    is_valid=False,
                    field="value",
                    message=f"Invalid value format: {value}",
                    severity=ValidationSeverity.ERROR,
                    value=value,
                    rule="numeric_value",
                )
            )

        # Date validation
        recorded_at = record.get("recorded_at")
        try:
            if isinstance(recorded_at, str):
                recorded_at = datetime.fromisoformat(recorded_at.replace("Z", "+00:00"))

            # Ensure timezone-aware comparison
            now = datetime.now(timezone.utc)

            # Future date check
            if recorded_at > now + timedelta(hours=24):
                results.append(
                    ValidationResult(
                        is_valid=False,
                        field="recorded_at",
                        message="Date cannot be in the future",
                        severity=ValidationSeverity.ERROR,
                        value=str(recorded_at),
                        rule="no_future_date",
                    )
                )

            # Very old date check (warning only, not error)
            if recorded_at < now - timedelta(days=365 * 10):
                results.append(
                    ValidationResult(
                        is_valid=True,
                        field="recorded_at",
                        message="Date is more than 10 years old",
                        severity=ValidationSeverity.WARNING,
                        value=str(recorded_at),
                        rule="old_date",
                    )
                )

        except (TypeError, ValueError) as e:
            results.append(
                ValidationResult(
                    is_valid=False,
                    field="recorded_at",
                    message=f"Invalid date format: {e}",
                    severity=ValidationSeverity.ERROR,
                    value=str(recorded_at),
                    rule="valid_date",
                )
            )

        # Run custom validators
        for validator in self.custom_validators:
            custom_results = validator(record)
            if custom_results:
                results.extend(custom_results)

        return results

    def validate_dataset(self, records: List[Dict[str, Any]]) -> ValidationReport:
        """Validate an entire dataset."""
        report = ValidationReport(
            total_records=len(records),
            valid_records=0,
            invalid_records=0,
        )

        for record in records:
            results = self.validate_record(record)

            has_error = False
            for result in results:
                if result.severity == ValidationSeverity.ERROR:
                    report.errors.append(result)
                    has_error = True
                elif result.severity == ValidationSeverity.WARNING:
                    report.warnings.append(result)
                else:
                    report.info.append(result)

            if has_error:
                report.invalid_records += 1
            else:
                report.valid_records += 1

        return report

    def filter_valid(self, records: List[Dict[str, Any]]) -> Tuple[List[Dict], List[Dict]]:
        """
        Filter records into valid and invalid sets.

        Returns:
            Tuple of (valid_records, invalid_records)
        """
        valid = []
        invalid = []

        for record in records:
            results = self.validate_record(record)
            has_error = any(r.severity == ValidationSeverity.ERROR for r in results)

            if has_error:
                invalid.append(record)
            else:
                valid.append(record)

        return valid, invalid


def create_schema_validator(schema: Dict[str, type]) -> Callable:
    """Create a custom validator based on a schema definition."""

    def validator(record: Dict[str, Any]) -> List[ValidationResult]:
        results = []
        for field, expected_type in schema.items():
            if field in record:
                value = record[field]
                if not isinstance(value, expected_type):
                    results.append(
                        ValidationResult(
                            is_valid=False,
                            field=field,
                            message=f"Expected {expected_type.__name__}, got {type(value).__name__}",
                            severity=ValidationSeverity.ERROR,
                            value=value,
                            rule="schema_type",
                        )
                    )
        return results

    return validator


if __name__ == "__main__":
    # Example usage
    validator = DataValidator()

    sample_records = [
        {
            "user_id": "1",
            "metric_type": "steps",
            "value": 10000,
            "recorded_at": "2024-01-01T10:00:00",
        },
        {
            "user_id": "2",
            "metric_type": "invalid",
            "value": 100,
            "recorded_at": "2024-01-01T10:00:00",
        },
        {
            "user_id": "3",
            "metric_type": "heart_rate",
            "value": 500,
            "recorded_at": "2024-01-01T10:00:00",
        },
        {
            "user_id": "4",
            "metric_type": "weight",
            "value": -10,
            "recorded_at": "2024-01-01T10:00:00",
        },
    ]

    report = validator.validate_dataset(sample_records)
    print(f"Validation Report: {report.to_dict()}")
    print(f"Errors: {len(report.errors)}")
