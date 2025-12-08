"""
Base FormatReader - Abstract interface for format-specific readers.

All readers must implement read_rows() which yields raw dictionaries.
"""

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Generator, Dict, List, Optional, Union


@dataclass
class ReaderConfig:
    """Configuration for format readers."""

    # File settings
    encoding: str = "utf-8"
    skip_rows: int = 0  # Skip first N rows (before header)
    max_rows: int | None = None  # Limit rows for testing/sampling

    # Error handling
    skip_errors: bool = True  # Skip malformed rows vs raise
    error_log: List[str] = field(default_factory=list)

    # Format-specific (set by subclass configs)
    options: Dict[str, Any] = field(default_factory=dict)


class FormatReader(ABC):
    """
    Abstract base class for format-specific file readers.

    Each reader handles parsing a specific format (CSV, JSON, XML, etc.)
    and yields raw dictionaries that the FieldMapper will convert to HealthRecords.
    """

    def __init__(
        self,
        file_path: str | Path,
        config: ReaderConfig | None = None,
    ):
        """
        Initialize the reader.

        Args:
            file_path: Path to the file to read
            config: Reader configuration
        """
        self.file_path = Path(file_path)
        self.config = config or ReaderConfig()
        self._row_count = 0
        self._error_count = 0

    @abstractmethod
    def read_rows(self) -> Generator[Dict[str, Any], None, None]:
        """
        Read the file and yield raw dictionaries.

        Each dictionary represents one record with string keys
        and values of any type (string, number, nested dict/list).

        Yields:
            Dict[str, Any]: Raw record data
        """
        pass

    def close(self) -> None:
        """Close any open file handles. Override if needed."""
        pass

    def get_stats(self) -> Dict[str, int]:
        """Get reader statistics."""
        return {
            "rows_read": self._row_count,
            "errors": self._error_count,
        }

    def _log_error(self, message: str) -> None:
        """Log a parsing error."""
        self._error_count += 1
        self.config.error_log.append(message)

    def _should_skip_row(self, row_num: int) -> bool:
        """Check if row should be skipped based on config."""
        if row_num < self.config.skip_rows:
            return True
        if self.config.max_rows and self._row_count >= self.config.max_rows:
            return True
        return False

    @classmethod
    def detect_format(cls, file_path: str | Path) -> str:
        """
        Detect file format from extension.

        Args:
            file_path: Path to file

        Returns:
            Format string: 'csv', 'tsv', 'json', 'ndjson', 'xml'
        """
        path = Path(file_path)
        ext = path.suffix.lower()

        format_map = {
            ".csv": "csv",
            ".tsv": "tsv",
            ".json": "json",
            ".ndjson": "ndjson",
            ".jsonl": "ndjson",
            ".xml": "xml",
        }

        return format_map.get(ext, "csv")  # Default to CSV

    @classmethod
    def sniff_delimiter(cls, file_path: str | Path, sample_size: int = 8192) -> str:
        """
        Attempt to detect CSV/TSV delimiter.

        Args:
            file_path: Path to file
            sample_size: Bytes to sample for detection

        Returns:
            Detected delimiter character
        """
        import csv

        path = Path(file_path)
        with open(path, "r", encoding="utf-8") as f:
            sample = f.read(sample_size)

        try:
            dialect = csv.Sniffer().sniff(sample, delimiters=",\t;|")
            return dialect.delimiter
        except csv.Error:
            # Default to comma if detection fails
            return ","
