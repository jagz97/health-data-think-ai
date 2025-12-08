"""
Field Mapping - Declarative configuration for converting raw data to HealthRecord.

Provides:
- Column/field renaming
- Type conversion with parsers
- Date/time parsing with multiple format support
- Value transformations
- Conditional mappings
"""

from dataclasses import dataclass, field
from datetime import datetime, date, time
from decimal import Decimal
from typing import Any, Callable, Dict, List, Optional, Union
import re
from enum import Enum


class DataType(Enum):
    """Supported data types for field mapping."""

    STRING = "string"
    INTEGER = "integer"
    FLOAT = "float"
    DECIMAL = "decimal"
    BOOLEAN = "boolean"
    DATE = "date"
    DATETIME = "datetime"
    TIME = "time"
    JSON = "json"
    LIST = "list"


@dataclass
class FieldMapping:
    """
    Mapping configuration for a single field.

    Attributes:
        source: Source field name (supports dot notation for nested: "data.value")
        target: Target field name in output
        data_type: Target data type for conversion
        required: Whether field is required (error if missing)
        default: Default value if source is missing/empty
        date_formats: List of date/time formats to try (for date/datetime/time types)
        value_map: Static value mapping (e.g., {"M": "male", "F": "female"})
        transform: Custom transform function
        pattern: Regex pattern to extract value from string
        multiplier: Numeric multiplier (e.g., for unit conversion)
        strip_chars: Characters to strip from string values
    """

    source: str
    target: str
    data_type: DataType = DataType.STRING
    required: bool = False
    default: Any = None
    date_formats: List[str] = field(default_factory=list)
    value_map: Dict[str, Any] = field(default_factory=dict)
    transform: Optional[Callable[[Any], Any]] = None
    pattern: Optional[str] = None
    multiplier: Optional[float] = None
    strip_chars: Optional[str] = None


@dataclass
class MappingConfig:
    """
    Complete mapping configuration for a data source.

    Attributes:
        fields: List of field mappings
        source_name: Name for logging/debugging
        skip_unknown: Whether to skip fields not in mapping (vs include as-is)
        default_date_formats: Default date formats to try
        strict: Raise error on mapping failures vs skip record
    """

    fields: List[FieldMapping]
    source_name: str = "unknown"
    skip_unknown: bool = True
    default_date_formats: List[str] = field(
        default_factory=lambda: [
            "%Y-%m-%d %H:%M:%S %z",
            "%Y-%m-%d %H:%M:%S",
            "%Y-%m-%dT%H:%M:%S.%f%z",
            "%Y-%m-%dT%H:%M:%S%z",
            "%Y-%m-%dT%H:%M:%S.%f",
            "%Y-%m-%dT%H:%M:%S",
            "%Y-%m-%d",
            "%m/%d/%Y",
            "%d/%m/%Y",
            "%Y/%m/%d",
        ]
    )
    strict: bool = False


class FieldMapper:
    """
    Converts raw dictionaries to mapped output dictionaries.

    Uses declarative configuration to:
    - Rename fields
    - Convert types
    - Parse dates
    - Apply transformations

    Example:
        config = MappingConfig(
            source_name="apple_health",
            fields=[
                FieldMapping(
                    source="type",
                    target="metric_type",
                    data_type=DataType.STRING,
                ),
                FieldMapping(
                    source="value",
                    target="metric_value",
                    data_type=DataType.FLOAT,
                ),
                FieldMapping(
                    source="startDate",
                    target="recorded_at",
                    data_type=DataType.DATETIME,
                    date_formats=["%Y-%m-%d %H:%M:%S %z"],
                ),
            ],
        )

        mapper = FieldMapper(config)
        result = mapper.map_record({"type": "steps", "value": "1000", "startDate": "2024-01-01 10:00:00 +0000"})
        # {"metric_type": "steps", "metric_value": 1000.0, "recorded_at": datetime(...)}
    """

    def __init__(self, config: MappingConfig):
        self.config = config
        self._field_lookup: Dict[str, FieldMapping] = {fm.source: fm for fm in config.fields}
        self._errors: List[str] = []

    def map_record(self, raw: Dict[str, Any]) -> Optional[Dict[str, Any]]:
        """
        Map a raw dictionary to output format.

        Args:
            raw: Raw dictionary from reader

        Returns:
            Mapped dictionary, or None if mapping failed
        """
        result: Dict[str, Any] = {}
        self._errors = []

        for field_mapping in self.config.fields:
            try:
                value = self._get_source_value(raw, field_mapping.source)

                # Handle missing values
                if value is None or value == "":
                    if field_mapping.required:
                        self._log_error(f"Required field '{field_mapping.source}' is missing")
                        if self.config.strict:
                            return None
                        continue
                    elif field_mapping.default is not None:
                        value = field_mapping.default
                    else:
                        result[field_mapping.target] = None
                        continue

                # Apply transformations in order
                value = self._apply_strip(value, field_mapping)
                value = self._apply_pattern(value, field_mapping)
                value = self._apply_value_map(value, field_mapping)
                value = self._convert_type(value, field_mapping)
                value = self._apply_multiplier(value, field_mapping)
                value = self._apply_transform(value, field_mapping)

                result[field_mapping.target] = value

            except Exception as e:
                self._log_error(
                    f"Error mapping '{field_mapping.source}' -> '{field_mapping.target}': {e}"
                )
                if self.config.strict:
                    return None

        # Include unmapped fields if configured
        if not self.config.skip_unknown:
            mapped_sources = {fm.source for fm in self.config.fields}
            for key, value in raw.items():
                if key not in mapped_sources:
                    result[key] = value

        return result

    def map_records(self, records: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
        """Map multiple records."""
        results = []
        for record in records:
            mapped = self.map_record(record)
            if mapped is not None:
                results.append(mapped)
        return results

    @property
    def errors(self) -> List[str]:
        """Get errors from last mapping operation."""
        return self._errors.copy()

    def _get_source_value(self, raw: Dict[str, Any], source: str) -> Any:
        """
        Get value from raw dict, supporting dot notation for nested access.

        Args:
            raw: Source dictionary
            source: Field path (e.g., "data.value" or "simple_field")

        Returns:
            Value at path, or None if not found
        """
        if "." not in source:
            return raw.get(source)

        # Handle nested access
        parts = source.split(".")
        current = raw
        for part in parts:
            if isinstance(current, dict):
                current = current.get(part)
            elif isinstance(current, list) and part.isdigit():
                idx = int(part)
                current = current[idx] if idx < len(current) else None
            else:
                return None
            if current is None:
                return None
        return current

    def _apply_strip(self, value: Any, mapping: FieldMapping) -> Any:
        """Strip characters from string value."""
        if mapping.strip_chars and isinstance(value, str):
            return value.strip(mapping.strip_chars)
        return value

    def _apply_pattern(self, value: Any, mapping: FieldMapping) -> Any:
        """Apply regex pattern to extract value."""
        if mapping.pattern and isinstance(value, str):
            match = re.search(mapping.pattern, value)
            if match:
                # Return first group if exists, else full match
                return match.group(1) if match.groups() else match.group(0)
        return value

    def _apply_value_map(self, value: Any, mapping: FieldMapping) -> Any:
        """Apply static value mapping."""
        if mapping.value_map and str(value) in mapping.value_map:
            return mapping.value_map[str(value)]
        return value

    def _convert_type(self, value: Any, mapping: FieldMapping) -> Any:
        """Convert value to target type."""
        if value is None:
            return None

        dtype = mapping.data_type

        if dtype == DataType.STRING:
            return str(value)

        elif dtype == DataType.INTEGER:
            if isinstance(value, str):
                # Handle strings like "1,000" or "1.5"
                value = value.replace(",", "")
                if "." in value:
                    return int(float(value))
            return int(value)

        elif dtype == DataType.FLOAT:
            if isinstance(value, str):
                value = value.replace(",", "")
            return float(value)

        elif dtype == DataType.DECIMAL:
            return Decimal(str(value))

        elif dtype == DataType.BOOLEAN:
            if isinstance(value, bool):
                return value
            if isinstance(value, str):
                return value.lower() in ("true", "yes", "1", "on", "t", "y")
            return bool(value)

        elif dtype == DataType.DATE:
            return self._parse_date(value, mapping)

        elif dtype == DataType.DATETIME:
            return self._parse_datetime(value, mapping)

        elif dtype == DataType.TIME:
            return self._parse_time(value, mapping)

        elif dtype == DataType.JSON:
            import json

            if isinstance(value, str):
                return json.loads(value)
            return value

        elif dtype == DataType.LIST:
            if isinstance(value, list):
                return value
            if isinstance(value, str):
                # Try comma-separated
                return [v.strip() for v in value.split(",")]
            return [value]

        return value

    def _parse_date(self, value: Any, mapping: FieldMapping) -> Optional[date]:
        """Parse value as date."""
        if isinstance(value, date):
            return value
        if isinstance(value, datetime):
            return value.date()

        formats = mapping.date_formats or self.config.default_date_formats
        return self._try_parse_formats(str(value), formats, "date")

    def _parse_datetime(self, value: Any, mapping: FieldMapping) -> Optional[datetime]:
        """Parse value as datetime."""
        if isinstance(value, datetime):
            return value
        if isinstance(value, date):
            return datetime.combine(value, time.min)

        formats = mapping.date_formats or self.config.default_date_formats
        return self._try_parse_formats(str(value), formats, "datetime")

    def _parse_time(self, value: Any, mapping: FieldMapping) -> Optional[time]:
        """Parse value as time."""
        if isinstance(value, time):
            return value
        if isinstance(value, datetime):
            return value.time()

        time_formats = ["%H:%M:%S", "%H:%M", "%I:%M:%S %p", "%I:%M %p"]
        formats = mapping.date_formats or time_formats

        result = self._try_parse_formats(str(value), formats, "time")
        if isinstance(result, datetime):
            return result.time()
        return result

    def _try_parse_formats(self, value: str, formats: List[str], type_name: str) -> Any:
        """Try parsing with multiple format strings."""
        for fmt in formats:
            try:
                dt = datetime.strptime(value, fmt)
                if type_name == "date":
                    return dt.date()
                elif type_name == "time":
                    return dt.time()
                return dt
            except ValueError:
                continue

        raise ValueError(f"Could not parse '{value}' as {type_name}")

    def _apply_multiplier(self, value: Any, mapping: FieldMapping) -> Any:
        """Apply numeric multiplier."""
        if mapping.multiplier is not None and isinstance(value, (int, float)):
            return value * mapping.multiplier
        return value

    def _apply_transform(self, value: Any, mapping: FieldMapping) -> Any:
        """Apply custom transform function."""
        if mapping.transform is not None:
            return mapping.transform(value)
        return value

    def _log_error(self, message: str) -> None:
        """Log mapping error."""
        self._errors.append(f"[{self.config.source_name}] {message}")


# Convenience functions for creating common mappings


def create_health_record_mapping(
    metric_field: str,
    value_field: str,
    timestamp_field: str,
    unit_field: Optional[str] = None,
    date_formats: Optional[List[str]] = None,
    source_name: str = "health_data",
) -> MappingConfig:
    """
    Create a standard mapping for health metrics.

    Args:
        metric_field: Source field for metric type
        value_field: Source field for metric value
        timestamp_field: Source field for timestamp
        unit_field: Optional source field for unit
        date_formats: Date formats to try
        source_name: Name for logging

    Returns:
        MappingConfig for health records
    """
    fields = [
        FieldMapping(
            source=metric_field,
            target="metric_type",
            data_type=DataType.STRING,
            required=True,
        ),
        FieldMapping(
            source=value_field,
            target="metric_value",
            data_type=DataType.FLOAT,
            required=True,
        ),
        FieldMapping(
            source=timestamp_field,
            target="recorded_at",
            data_type=DataType.DATETIME,
            required=True,
            date_formats=date_formats or [],
        ),
    ]

    if unit_field:
        fields.append(
            FieldMapping(
                source=unit_field,
                target="unit",
                data_type=DataType.STRING,
            )
        )

    return MappingConfig(
        fields=fields,
        source_name=source_name,
    )


def create_simple_mapping(
    column_map: Dict[str, str],
    type_map: Optional[Dict[str, DataType]] = None,
    source_name: str = "data",
) -> MappingConfig:
    """
    Create a simple column rename mapping.

    Args:
        column_map: Dict of source -> target field names
        type_map: Optional dict of target -> DataType
        source_name: Name for logging

    Returns:
        MappingConfig
    """
    type_map = type_map or {}

    fields = [
        FieldMapping(
            source=source,
            target=target,
            data_type=type_map.get(target, DataType.STRING),
        )
        for source, target in column_map.items()
    ]

    return MappingConfig(
        fields=fields,
        source_name=source_name,
    )
