"""
CSV/TSV Reader - Handles delimited text files.

Supports:
- CSV (comma-separated)
- TSV (tab-separated)
- Custom delimiters
- With or without headers
- Automatic delimiter detection
"""

import csv
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Generator, Dict, List, Optional

from .base import FormatReader, ReaderConfig


@dataclass
class CSVReaderConfig(ReaderConfig):
    """CSV-specific configuration."""

    delimiter: str = ","
    quotechar: str = '"'
    has_header: bool = True
    column_names: List[str] | None = None  # Override/provide column names
    auto_detect_delimiter: bool = False


class CSVReader(FormatReader):
    """
    Reader for CSV and delimited text files.

    Examples:
        # Basic CSV with header
        reader = CSVReader("data.csv")
        for row in reader.read_rows():
            print(row)

        # TSV without header
        config = CSVReaderConfig(delimiter="\\t", has_header=False, column_names=["a", "b", "c"])
        reader = CSVReader("data.tsv", config)

        # Auto-detect delimiter
        config = CSVReaderConfig(auto_detect_delimiter=True)
        reader = CSVReader("unknown.txt", config)
    """

    def __init__(
        self,
        file_path: str | Path,
        config: CSVReaderConfig | None = None,
    ):
        super().__init__(file_path, config or CSVReaderConfig())
        self.csv_config: CSVReaderConfig = self.config  # type: ignore

    def read_rows(self) -> Generator[Dict[str, Any], None, None]:
        """
        Read CSV file and yield dictionaries.

        Yields:
            Dict with column names as keys
        """
        if not self.file_path.exists():
            raise FileNotFoundError(f"File not found: {self.file_path}")

        # Auto-detect delimiter if requested
        delimiter = self.csv_config.delimiter
        if self.csv_config.auto_detect_delimiter:
            delimiter = self.sniff_delimiter(self.file_path)

        with open(self.file_path, "r", encoding=self.config.encoding) as f:
            # Skip initial rows if configured
            for _ in range(self.config.skip_rows):
                next(f, None)

            if self.csv_config.has_header:
                reader = csv.DictReader(
                    f,
                    delimiter=delimiter,
                    quotechar=self.csv_config.quotechar,
                )
                # Override column names if provided
                if self.csv_config.column_names:
                    reader.fieldnames = self.csv_config.column_names
            else:
                # No header - use provided names or generate
                csv_reader = csv.reader(
                    f,
                    delimiter=delimiter,
                    quotechar=self.csv_config.quotechar,
                )

                # Determine column names
                if self.csv_config.column_names:
                    fieldnames = self.csv_config.column_names
                else:
                    # Generate col_0, col_1, etc.
                    first_row = next(csv_reader, None)
                    if first_row is None:
                        return
                    fieldnames = [f"col_{i}" for i in range(len(first_row))]
                    # Yield the first row since we consumed it
                    yield dict(zip(fieldnames, first_row))
                    self._row_count += 1

                # Continue with remaining rows
                for row in csv_reader:
                    if self.config.max_rows and self._row_count >= self.config.max_rows:
                        break

                    try:
                        yield dict(zip(fieldnames, row))
                        self._row_count += 1
                    except Exception as e:
                        self._log_error(f"Row {self._row_count}: {e}")
                        if not self.config.skip_errors:
                            raise
                return

            # Process DictReader
            for row in reader:
                if self.config.max_rows and self._row_count >= self.config.max_rows:
                    break

                try:
                    yield dict(row)
                    self._row_count += 1
                except Exception as e:
                    self._log_error(f"Row {self._row_count}: {e}")
                    if not self.config.skip_errors:
                        raise


class TSVReader(CSVReader):
    """
    Convenience class for TSV files.

    Same as CSVReader with delimiter='\\t'.
    """

    def __init__(
        self,
        file_path: str | Path,
        config: CSVReaderConfig | None = None,
    ):
        if config is None:
            config = CSVReaderConfig(delimiter="\t")
        else:
            config.delimiter = "\t"
        super().__init__(file_path, config)
