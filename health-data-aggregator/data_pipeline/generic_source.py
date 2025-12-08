"""
Generic File Source - Config-driven file ingestion with format auto-detection.

Combines FormatReader + FieldMapper for flexible data ingestion.
"""

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, AsyncGenerator, Dict, Generator, List, Optional, Union
from enum import Enum
import asyncio

from .ingest import SimpleDataSource
from .sources.base import HealthRecord
from .readers import (
    FormatReader,
    ReaderConfig,
    CSVReader,
    CSVReaderConfig,
    TSVReader,
    JSONReader,
    JSONReaderConfig,
    NDJSONReader,
    XMLReader,
    XMLStreamReader,
    XMLReaderConfig,
)
from .mapping import FieldMapper, MappingConfig, FieldMapping, DataType


class FileFormat(Enum):
    """Supported file formats."""

    CSV = "csv"
    TSV = "tsv"
    JSON = "json"
    NDJSON = "ndjson"
    XML = "xml"
    AUTO = "auto"  # Auto-detect from extension


@dataclass
class GenericFileConfig:
    """
    Configuration for generic file source.

    Standalone config class for flexible file ingestion.
    """

    # Source identification
    source_type: str = "file"

    # File settings
    file_path: Optional[str] = None
    file_format: FileFormat = FileFormat.AUTO
    encoding: str = "utf-8"
    skip_rows: int = 0
    max_rows: Optional[int] = None

    # CSV/TSV settings
    delimiter: Optional[str] = None  # Auto-detect if None
    has_header: bool = True
    quote_char: str = '"'
    column_names: Optional[List[str]] = None  # Column names for headerless files

    # JSON settings
    records_path: Optional[str] = None  # JSONPath-like path to records

    # XML settings
    records_xpath: str = ".//*"  # XPath to record elements
    include_attributes: bool = True

    # Field mapping
    column_map: Dict[str, str] = field(default_factory=dict)
    type_map: Dict[str, str] = field(default_factory=dict)  # target -> DataType name
    value_transforms: Dict[str, Dict[str, str]] = field(default_factory=dict)  # target -> value_map
    date_formats: List[str] = field(default_factory=list)

    # Validation
    required_fields: List[str] = field(default_factory=list)
    skip_on_error: bool = True


class GenericFileSource(SimpleDataSource):
    """
    Generic file data source with format auto-detection.

    Supports CSV, TSV, JSON, NDJSON, and XML files.
    Uses declarative configuration for field mapping.

    Example:
        # Simple CSV ingestion
        config = GenericFileConfig(
            source_type="csv_data",
            file_path="/path/to/data.csv",
            column_map={
                "Type": "metric_type",
                "Value": "metric_value",
                "Date": "recorded_at",
            },
            type_map={
                "metric_value": "float",
                "recorded_at": "datetime",
            },
        )
        source = GenericFileSource(config)

        async for record in source.fetch_data():
            print(record)

        # JSON with nested records
        config = GenericFileConfig(
            source_type="api_export",
            file_path="/path/to/export.json",
            file_format=FileFormat.JSON,
            records_path="data.records",
            column_map={...},
        )
    """

    def __init__(self, config: GenericFileConfig):
        self.config = config
        self.reader: Optional[FormatReader] = None
        self.mapper: Optional[FieldMapper] = None
        self._file_path: Optional[Path] = None

    def connect(self) -> None:
        """Initialize reader and mapper."""
        if not self.config.file_path:
            raise ValueError("file_path is required")

        self._file_path = Path(self.config.file_path)
        if not self._file_path.exists():
            raise FileNotFoundError(f"File not found: {self._file_path}")

        # Create reader
        self.reader = self._create_reader()

        # Create mapper
        self.mapper = self._create_mapper()

    def disconnect(self) -> None:
        """Close reader."""
        if self.reader:
            self.reader.close()
            self.reader = None
        self.mapper = None

    def close(self) -> None:
        """Alias for disconnect - required by SimpleDataSource interface."""
        self.disconnect()

    def read(self) -> Generator[HealthRecord, None, None]:
        """Alias for fetch_data - required by SimpleDataSource interface."""
        return self.fetch_data()

    def read_all_sync(self, user_id: str | None = None) -> List[HealthRecord]:
        """
        Synchronous read method for DataSourceAdapter compatibility.

        Args:
            user_id: User ID to assign to records (optional)

        Returns:
            List of all HealthRecord objects
        """
        if not self.reader or not self.mapper:
            self.connect()

        records = list(self.fetch_data())

        # Update user_id if provided
        if user_id:
            for record in records:
                record.user_id = user_id

        return records

    def fetch_data(self) -> Generator[HealthRecord, None, None]:
        """
        Fetch and map data from file.

        Yields:
            HealthRecord objects
        """
        if not self.reader or not self.mapper:
            self.connect()

        assert self.reader is not None
        assert self.mapper is not None

        for raw_row in self.reader.read_rows():
            try:
                mapped = self.mapper.map_record(raw_row)
                if mapped is None:
                    continue

                # Convert to HealthRecord
                record = self._to_health_record(mapped)
                if record:
                    yield record

            except Exception as e:
                if not self.config.skip_on_error:
                    raise
                # Log and continue on error

    async def fetch_data_async(self) -> AsyncGenerator[HealthRecord, None]:
        """
        Async version of fetch_data.

        Note: File I/O is synchronous, this just wraps for interface compatibility.
        """
        # Run sync generator in thread pool for true async behavior
        loop = asyncio.get_running_loop()

        def read_all() -> List[HealthRecord]:
            return list(self.fetch_data())

        records = await loop.run_in_executor(None, read_all)
        for record in records:
            yield record

    def _create_reader(self) -> FormatReader:
        """Create appropriate reader based on format."""
        assert self._file_path is not None

        file_format = self._detect_format()

        if file_format == FileFormat.CSV:
            reader_config = CSVReaderConfig(
                encoding=self.config.encoding,
                has_header=self.config.has_header,
                delimiter=self.config.delimiter or ",",
                column_names=self.config.column_names,
                max_rows=self.config.max_rows,
                skip_errors=self.config.skip_on_error,
            )
            return CSVReader(self._file_path, reader_config)

        elif file_format == FileFormat.TSV:
            reader_config = CSVReaderConfig(
                encoding=self.config.encoding,
                has_header=self.config.has_header,
                delimiter="\t",
                column_names=self.config.column_names,
                max_rows=self.config.max_rows,
                skip_errors=self.config.skip_on_error,
            )
            return TSVReader(self._file_path, reader_config)

        elif file_format == FileFormat.JSON:
            reader_config = JSONReaderConfig(
                encoding=self.config.encoding,
                records_path=self.config.records_path,
                max_rows=self.config.max_rows,
                skip_errors=self.config.skip_on_error,
            )
            return JSONReader(self._file_path, reader_config)

        elif file_format == FileFormat.NDJSON:
            reader_config = ReaderConfig(
                encoding=self.config.encoding,
                max_rows=self.config.max_rows,
                skip_errors=self.config.skip_on_error,
            )
            return NDJSONReader(self._file_path, reader_config)

        elif file_format == FileFormat.XML:
            xml_config = XMLReaderConfig(
                encoding=self.config.encoding,
                records_xpath=self.config.records_xpath,
                include_attributes=self.config.include_attributes,
                max_rows=self.config.max_rows,
                skip_errors=self.config.skip_on_error,
            )
            return XMLReader(self._file_path, xml_config)

        else:
            raise ValueError(f"Unsupported file format: {file_format}")

    def _detect_format(self) -> FileFormat:
        """Detect file format from extension or config."""
        if self.config.file_format != FileFormat.AUTO:
            return self.config.file_format

        assert self._file_path is not None
        suffix = self._file_path.suffix.lower()

        format_map = {
            ".csv": FileFormat.CSV,
            ".tsv": FileFormat.TSV,
            ".json": FileFormat.JSON,
            ".ndjson": FileFormat.NDJSON,
            ".jsonl": FileFormat.NDJSON,
            ".xml": FileFormat.XML,
        }

        return format_map.get(suffix, FileFormat.CSV)

    def _create_mapper(self) -> FieldMapper:
        """Create field mapper from config."""
        fields: List[FieldMapping] = []

        # Build field mappings from column_map
        for source, target in self.config.column_map.items():
            # Determine data type
            type_str = self.config.type_map.get(target, "string")
            try:
                data_type = DataType(type_str.lower())
            except ValueError:
                data_type = DataType.STRING

            # Check if required
            required = target in self.config.required_fields

            # Get value transform map if defined for this target
            value_map = self.config.value_transforms.get(target, {})

            fields.append(
                FieldMapping(
                    source=source,
                    target=target,
                    data_type=data_type,
                    required=required,
                    date_formats=self.config.date_formats,
                    value_map=value_map,
                )
            )

        # If no explicit mapping, pass through all fields
        if not fields:
            return FieldMapper(
                MappingConfig(
                    fields=[],
                    source_name=self.config.source_type,
                    skip_unknown=False,  # Include all fields
                )
            )

        return FieldMapper(
            MappingConfig(
                fields=fields,
                source_name=self.config.source_type,
                strict=not self.config.skip_on_error,
            )
        )

    def _to_health_record(self, mapped: Dict[str, Any]) -> Optional[HealthRecord]:
        """Convert mapped dict to HealthRecord."""
        from datetime import datetime, date

        recorded_at = mapped.get("recorded_at")
        if recorded_at is None:
            recorded_at = datetime.now()

        metric_type = mapped.get("metric_type")

        # Skip if metric_type is None or empty
        if not metric_type:
            return None

        # Skip unmapped Apple Health types (those still starting with HK)
        if metric_type.startswith("HK"):
            return None

        # Serialize metadata - convert datetime objects to ISO strings for JSON storage
        serialized_metadata = {}
        for key, value in mapped.items():
            if isinstance(value, datetime):
                serialized_metadata[key] = value.isoformat()
            elif isinstance(value, date):
                serialized_metadata[key] = value.isoformat()
            else:
                serialized_metadata[key] = value

        return HealthRecord(
            user_id=mapped.get("user_id", "default"),
            metric_type=metric_type,
            value=float(mapped.get("metric_value", 0.0) or 0.0),
            unit=mapped.get("unit", ""),
            recorded_at=recorded_at,
            source=self.config.source_type,
            metadata=serialized_metadata,
        )


# Preset configurations for common data sources


# Apple Health type to normalized metric type mapping
APPLE_HEALTH_TYPE_MAP: dict[str, str] = {
    # Quantity types
    "HKQuantityTypeIdentifierStepCount": "steps",
    "HKQuantityTypeIdentifierHeartRate": "heart_rate",
    "HKQuantityTypeIdentifierBodyMass": "weight",
    "HKQuantityTypeIdentifierHeight": "height",
    "HKQuantityTypeIdentifierDistanceWalkingRunning": "distance",
    "HKQuantityTypeIdentifierHeartRateVariabilitySDNN": "hrv",
    "HKQuantityTypeIdentifierActiveEnergyBurned": "calories",
    "HKQuantityTypeIdentifierBasalEnergyBurned": "resting_calories",
    "HKQuantityTypeIdentifierAppleExerciseTime": "active_minutes",
    "HKQuantityTypeIdentifierRestingHeartRate": "resting_heart_rate",
    "HKQuantityTypeIdentifierFlightsClimbed": "floors",
    "HKQuantityTypeIdentifierBodyMassIndex": "bmi",
    "HKQuantityTypeIdentifierBodyFatPercentage": "body_fat",
    "HKQuantityTypeIdentifierOxygenSaturation": "spo2",
    "HKQuantityTypeIdentifierRespiratoryRate": "respiratory_rate",
    "HKQuantityTypeIdentifierBloodPressureSystolic": "blood_pressure_systolic",
    "HKQuantityTypeIdentifierBloodPressureDiastolic": "blood_pressure_diastolic",
    "HKQuantityTypeIdentifierBloodGlucose": "blood_glucose",
    # Category types
    "HKCategoryTypeIdentifierSleepAnalysis": "sleep",
    "HKCategoryTypeIdentifierAppleStandHour": "stand_hours",
    "HKCategoryTypeIdentifierMindfulSession": "mindfulness",
}


def apple_health_csv_preset(file_path: str) -> GenericFileConfig:
    """
    Preset configuration for Apple Health CSV export.

    Args:
        file_path: Path to Apple Health CSV file

    Returns:
        GenericFileConfig for Apple Health data
    """
    return GenericFileConfig(
        source_type="apple_health",
        file_path=file_path,
        file_format=FileFormat.CSV,
        column_map={
            "type": "metric_type",
            "value": "metric_value",
            "startDate": "recorded_at",
            "endDate": "end_time",
            "unit": "unit",
            "sourceName": "device_source",
        },
        type_map={
            "metric_value": "float",
            "recorded_at": "datetime",
            "end_time": "datetime",
        },
        value_transforms={
            "metric_type": APPLE_HEALTH_TYPE_MAP,  # Transform HK types to simple names
        },
        date_formats=[
            "%Y-%m-%d %H:%M:%S %z",
            "%Y-%m-%d %H:%M:%S",
        ],
        required_fields=["metric_type", "metric_value", "recorded_at"],
    )


def mfp_diary_preset(file_path: str) -> GenericFileConfig:
    """
    Preset configuration for MyFitnessPal diary export.

    Args:
        file_path: Path to MFP TSV file

    Returns:
        GenericFileConfig for MFP data

    Note:
        MFP TSV has no header row. Columns are: id, date, meals, goals
    """
    return GenericFileConfig(
        source_type="myfitnesspal",
        file_path=file_path,
        file_format=FileFormat.TSV,
        has_header=False,  # MFP TSV has no header
        column_names=["id", "date", "meals", "goals"],  # Column names
        column_map={
            "date": "recorded_at",
            "meals": "meals_json",
            "goals": "goals_json",
        },
        type_map={
            "recorded_at": "date",
        },
        date_formats=[
            "%Y-%m-%d",
        ],
        required_fields=["recorded_at"],
    )


def garmin_json_preset(file_path: str) -> GenericFileConfig:
    """
    Preset configuration for Garmin JSON export.

    Args:
        file_path: Path to Garmin JSON file

    Returns:
        GenericFileConfig for Garmin data
    """
    return GenericFileConfig(
        source_type="garmin",
        file_path=file_path,
        file_format=FileFormat.JSON,
        records_path="activities",  # Garmin typically exports activities array
        column_map={
            "activityType": "metric_type",
            "distance": "metric_value",
            "startTimeLocal": "recorded_at",
            "duration": "duration",
            "calories": "calories",
        },
        type_map={
            "metric_value": "float",
            "recorded_at": "datetime",
            "duration": "float",
            "calories": "integer",
        },
    )


def fitbit_json_preset(file_path: str) -> GenericFileConfig:
    """
    Preset configuration for Fitbit JSON export.

    Args:
        file_path: Path to Fitbit JSON file

    Returns:
        GenericFileConfig for Fitbit data
    """
    return GenericFileConfig(
        source_type="fitbit",
        file_path=file_path,
        file_format=FileFormat.JSON,
        column_map={
            "dateTime": "recorded_at",
            "value": "metric_value",
        },
        type_map={
            "recorded_at": "datetime",
            "metric_value": "float",
        },
    )
