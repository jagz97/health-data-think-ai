"""
Data Ingestion Pipeline

Handles ingestion of health data from various sources including
CSV files, APIs, and streaming sources.

This module uses HealthRecord from sources/base.py as the canonical
record type to avoid duplication.
"""

import asyncio
import csv
import json
from abc import ABC, abstractmethod
from dataclasses import asdict
from datetime import datetime
from pathlib import Path
from typing import Any, Callable, Dict, Generator, List, Optional, TYPE_CHECKING

from .sources.base import DataSource, HealthRecord

if TYPE_CHECKING:
    from .validate import DataValidator
    from .transform import DataTransformer

# Backwards compatibility alias
IngestedRecord = HealthRecord


class SimpleDataSource(ABC):
    """
    Simple synchronous data source interface.

    For async sources with more features, use DataSource from sources/base.py.
    This class is for simple file-based ingestion.
    """

    @abstractmethod
    def connect(self) -> None:
        """Establish connection to data source."""
        pass

    @abstractmethod
    def read(self) -> Generator[HealthRecord, None, None]:
        """Read records from data source."""
        pass

    @abstractmethod
    def close(self) -> None:
        """Close connection to data source."""
        pass


class DataSourceAdapter(SimpleDataSource):
    """
    Adapter that wraps async DataSource to work with sync SimpleDataSource interface.

    This allows format-specific sources (MFPDiarySource, GenericFileSource)
    to be used with the unified DataIngestionPipeline.
    """

    def __init__(self, async_source: DataSource, user_id: str = "pipeline-user"):
        """
        Initialize adapter with an async DataSource.

        Args:
            async_source: An async DataSource instance (e.g., GenericFileSource, MFPDiarySource)
            user_id: Default user ID to use when fetching data
        """
        self._async_source = async_source
        self._user_id = user_id
        self._records: List[HealthRecord] = []
        self._connected = False

    def connect(self) -> None:
        """Connect the underlying async source synchronously."""
        # Set user_id on source if it has the attribute (MFPDiarySource, GenericFileSource)
        if hasattr(self._async_source, "user_id") and self._async_source.user_id is None:
            self._async_source.user_id = self._user_id

        # If we have a sync read method, we don't need to call async connect
        # Just mark as connected and let read() handle it
        if hasattr(self._async_source, "read_all_sync"):
            self._connected = True
            return

        # For sources without sync methods, try to run async connect
        # Handle case where we're already inside an event loop
        try:
            loop = asyncio.get_running_loop()
            # Already in an event loop - can't use run_until_complete
            # For now, just mark as connected and hope read_all_sync exists
            self._connected = True
        except RuntimeError:
            # No running loop, safe to create one
            loop = asyncio.new_event_loop()
            try:
                loop.run_until_complete(self._async_source.connect())
                self._connected = True
            finally:
                loop.close()

    def read(self) -> Generator[HealthRecord, None, None]:
        """Read records from the async source synchronously."""
        if not self._connected:
            raise RuntimeError("Data source not connected")

        # Try to use sync method if available (GenericFileSource, MFPDiarySource)
        if hasattr(self._async_source, "read_all_sync"):
            self._records = self._async_source.read_all_sync(user_id=self._user_id)
            yield from self._records
            return

        # Otherwise try async fetch_data - but only if no event loop is running
        try:
            asyncio.get_running_loop()
            # Already in an event loop - can't use run_until_complete
            raise RuntimeError(
                "Cannot use async fetch_data inside running event loop. "
                "Ensure the source has a read_all_sync method."
            )
        except RuntimeError as e:
            if "no running event loop" not in str(e).lower():
                raise

        # No running loop, safe to create one
        loop = asyncio.new_event_loop()
        try:
            # Collect all records from async iterator
            async def collect_records():
                records = []
                async for record in self._async_source.fetch_data():
                    records.append(record)
                return records

            self._records = loop.run_until_complete(collect_records())
            yield from self._records
        finally:
            loop.close()

    def close(self) -> None:
        """Disconnect the underlying async source."""
        if not self._connected:
            return

        self._connected = False
        self._records = []

        # Try to disconnect - but only if no event loop is running
        try:
            asyncio.get_running_loop()
            # Already in an event loop - skip async disconnect
            # The source will be garbage collected anyway
            return
        except RuntimeError:
            pass

        # No running loop, safe to create one for cleanup
        loop = asyncio.new_event_loop()
        try:
            loop.run_until_complete(self._async_source.disconnect())
        except Exception:
            # Ignore disconnect errors
            pass
        finally:
            loop.close()


class CSVDataSource(SimpleDataSource):
    """CSV file data source."""

    def __init__(self, filepath: str):
        self.filepath = Path(filepath)
        self._file = None
        self._reader = None

    def connect(self) -> None:
        if not self.filepath.exists():
            raise FileNotFoundError(f"CSV file not found: {self.filepath}")
        self._file = open(self.filepath, "r", newline="")
        self._reader = csv.DictReader(self._file)

    def read(self) -> Generator[HealthRecord, None, None]:
        if self._reader is None:
            raise RuntimeError("Data source not connected")

        for row in self._reader:
            try:
                record = HealthRecord(
                    user_id=row["user_id"],
                    metric_type=row["metric_type"],
                    value=float(row["value"]),
                    unit=row["unit"],
                    source=row.get("source", "csv_import"),
                    recorded_at=datetime.fromisoformat(row["recorded_at"]),
                    metadata=json.loads(row.get("metadata", "{}")),
                )
                yield record
            except (KeyError, ValueError) as e:
                print(f"Skipping invalid row: {e}")
                continue

    def close(self) -> None:
        if self._file:
            self._file.close()


class JSONDataSource(SimpleDataSource):
    """JSON file data source."""

    def __init__(self, filepath: str):
        self.filepath = Path(filepath)
        self._data = None

    def connect(self) -> None:
        if not self.filepath.exists():
            raise FileNotFoundError(f"JSON file not found: {self.filepath}")
        with open(self.filepath, "r") as f:
            self._data = json.load(f)

    def read(self) -> Generator[HealthRecord, None, None]:
        if self._data is None:
            raise RuntimeError("Data source not connected")

        records = self._data if isinstance(self._data, list) else self._data.get("records", [])

        for item in records:
            try:
                record = HealthRecord(
                    user_id=item["user_id"],
                    metric_type=item["metric_type"],
                    value=float(item["value"]),
                    unit=item["unit"],
                    source=item.get("source", "json_import"),
                    recorded_at=datetime.fromisoformat(item["recorded_at"]),
                    metadata=item.get("metadata", {}),
                )
                yield record
            except (KeyError, ValueError) as e:
                print(f"Skipping invalid record: {e}")
                continue

    def close(self) -> None:
        self._data = None


class DataIngestionPipeline:
    """Main data ingestion pipeline with optional validation and transformation."""

    def __init__(self):
        self.sources: List[SimpleDataSource] = []
        self.processed_count = 0
        self.error_count = 0
        self.valid_count = 0
        self.invalid_count = 0
        self._validator: Optional["DataValidator"] = None
        self._transformer: Optional["DataTransformer"] = None
        self._standard_units: Optional[Dict[str, str]] = None

    def add_source(self, source: SimpleDataSource) -> "DataIngestionPipeline":
        """Add a data source to the pipeline."""
        self.sources.append(source)
        return self

    def add_async_source(
        self, async_source: DataSource, user_id: str = "pipeline-user"
    ) -> "DataIngestionPipeline":
        """Add an async DataSource by wrapping it with an adapter."""
        return self.add_source(DataSourceAdapter(async_source, user_id))

    def add_csv_source(self, filepath: str) -> "DataIngestionPipeline":
        """Convenience method to add a CSV source."""
        return self.add_source(CSVDataSource(filepath))

    def add_json_source(self, filepath: str) -> "DataIngestionPipeline":
        """Convenience method to add a JSON source."""
        return self.add_source(JSONDataSource(filepath))

    def with_validator(self, validator: "DataValidator") -> "DataIngestionPipeline":
        """Set the validator for the pipeline. Records failing validation are skipped."""
        self._validator = validator
        return self

    def with_transformer(
        self, transformer: "DataTransformer", standard_units: Optional[Dict[str, str]] = None
    ) -> "DataIngestionPipeline":
        """
        Set the transformer for the pipeline.

        Args:
            transformer: DataTransformer instance
            standard_units: Optional unit mapping. If not provided, uses DataTransformer.STANDARD_UNITS
        """
        self._transformer = transformer
        self._standard_units = standard_units
        return self

    def _validate_record(self, record: HealthRecord) -> bool:
        """Validate a single record. Returns True if valid."""
        if not self._validator:
            return True

        # Convert HealthRecord to dict for validation
        record_dict = asdict(record)
        results = self._validator.validate_record(record_dict)

        # Check if any errors (not just warnings)
        from .validate import ValidationSeverity

        has_errors = any(r.severity == ValidationSeverity.ERROR for r in results)
        return not has_errors

    def _transform_record(self, record: HealthRecord) -> HealthRecord:
        """Transform a single record (unit normalization)."""
        if not self._transformer:
            return record

        # Convert to dict, transform, convert back
        from .transform import DataTransformer

        record_dict = asdict(record)

        # Ensure recorded_at is properly handled
        if isinstance(record_dict.get("recorded_at"), datetime):
            record_dict["recorded_at"] = record_dict["recorded_at"].isoformat()

        units = self._standard_units or DataTransformer.STANDARD_UNITS
        transformed = self._transformer.normalize_units([record_dict], units)

        if transformed:
            t = transformed[0]
            return HealthRecord(
                user_id=t["user_id"],
                metric_type=t["metric_type"],
                value=t["value"],
                unit=t["unit"],
                source=t.get("source", record.source),
                recorded_at=datetime.fromisoformat(t["recorded_at"])
                if isinstance(t["recorded_at"], str)
                else t["recorded_at"],
                metadata=t.get("metadata", {}),
            )
        return record

    def run(self) -> Generator[HealthRecord, None, None]:
        """Run the ingestion pipeline and yield records."""
        for source in self.sources:
            try:
                source.connect()
                for record in source.read():
                    self.processed_count += 1

                    # Validate if validator is set
                    if not self._validate_record(record):
                        self.invalid_count += 1
                        continue

                    self.valid_count += 1

                    # Transform if transformer is set
                    record = self._transform_record(record)

                    yield record
            except Exception as e:
                self.error_count += 1
                print(f"Error processing source: {e}")
            finally:
                source.close()

    def run_batch(self, batch_size: int = 1000) -> Generator[List[HealthRecord], None, None]:
        """Run the pipeline and yield records in batches."""
        batch = []
        for record in self.run():
            batch.append(record)
            if len(batch) >= batch_size:
                yield batch
                batch = []
        if batch:
            yield batch

    def get_stats(self) -> Dict[str, Any]:
        """Get pipeline statistics."""
        return {
            "processed": self.processed_count,
            "valid": self.valid_count,
            "invalid": self.invalid_count,
            "errors": self.error_count,
            "sources": len(self.sources),
        }


def ingest_from_directory(directory: str, pattern: str = "*.csv") -> DataIngestionPipeline:
    """Create a pipeline from all matching files in a directory."""
    pipeline = DataIngestionPipeline()
    dir_path = Path(directory)

    for filepath in dir_path.glob(pattern):
        if filepath.suffix == ".csv":
            pipeline.add_csv_source(str(filepath))
        elif filepath.suffix == ".json":
            pipeline.add_json_source(str(filepath))

    return pipeline


if __name__ == "__main__":
    # Example usage
    pipeline = ingest_from_directory("data")

    for batch in pipeline.run_batch(100):
        print(f"Processing batch of {len(batch)} records")

    print(f"Stats: {pipeline.get_stats()}")
