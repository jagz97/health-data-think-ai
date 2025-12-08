"""
JSON Reader - Handles JSON and NDJSON (newline-delimited JSON) files.

Supports:
- Standard JSON (array of objects or single object)
- NDJSON/JSONL (one JSON object per line)
- Nested data extraction via JSONPath
"""

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Generator, Dict, List, Optional

from .base import FormatReader, ReaderConfig


@dataclass
class JSONReaderConfig(ReaderConfig):
    """JSON-specific configuration."""

    # Path to records array (JSONPath-like syntax)
    # Examples: "data", "response.results", "meals[*].dishes"
    records_path: str | None = None

    # If the file is a single object, wrap it in a list
    wrap_single: bool = True

    # For NDJSON: skip empty lines
    skip_empty_lines: bool = True


class JSONReader(FormatReader):
    """
    Reader for JSON files.

    Handles both array-of-objects and nested structures.

    Examples:
        # Simple array of objects
        # [{"name": "a", "value": 1}, {"name": "b", "value": 2}]
        reader = JSONReader("data.json")

        # Nested array
        # {"response": {"data": [{"name": "a"}, {"name": "b"}]}}
        config = JSONReaderConfig(records_path="response.data")
        reader = JSONReader("nested.json", config)

        # Deeply nested with array expansion
        # {"meals": [{"dishes": [{"name": "a"}, {"name": "b"}]}]}
        config = JSONReaderConfig(records_path="meals[*].dishes[*]")
        reader = JSONReader("nested.json", config)
    """

    def __init__(
        self,
        file_path: str | Path,
        config: JSONReaderConfig | None = None,
    ):
        super().__init__(file_path, config or JSONReaderConfig())
        self.json_config: JSONReaderConfig = self.config  # type: ignore

    def read_rows(self) -> Generator[Dict[str, Any], None, None]:
        """
        Read JSON file and yield dictionaries.

        Yields:
            Dict for each record
        """
        if not self.file_path.exists():
            raise FileNotFoundError(f"File not found: {self.file_path}")

        with open(self.file_path, "r", encoding=self.config.encoding) as f:
            try:
                data = json.load(f)
            except json.JSONDecodeError as e:
                self._log_error(f"Invalid JSON: {e}")
                if not self.config.skip_errors:
                    raise
                return

        # Extract records from path if specified
        records = self._extract_records(data)

        # Yield each record
        for record in records:
            if self.config.max_rows and self._row_count >= self.config.max_rows:
                break

            if isinstance(record, dict):
                yield record
                self._row_count += 1
            elif self.config.skip_errors:
                self._log_error(f"Skipping non-dict record: {type(record)}")
            else:
                raise TypeError(f"Expected dict, got {type(record)}")

    def _extract_records(self, data: Any) -> List[Dict[str, Any]]:
        """
        Extract records from data using records_path.

        Args:
            data: Parsed JSON data

        Returns:
            List of record dictionaries
        """
        if self.json_config.records_path:
            data = self._navigate_path(data, self.json_config.records_path)

        # Ensure we have a list
        if isinstance(data, dict):
            if self.json_config.wrap_single:
                return [data]
            else:
                self._log_error("Expected array, got object")
                return []
        elif isinstance(data, list):
            return data
        else:
            self._log_error(f"Expected array or object, got {type(data)}")
            return []

    def _navigate_path(self, data: Any, path: str) -> Any:
        """
        Navigate to a nested path in JSON data.

        Supports:
        - Dot notation: "response.data"
        - Array expansion: "items[*]" or "items[*].values[*]"
        - Array indexing: "items[0]"

        Args:
            data: JSON data to navigate
            path: Path string

        Returns:
            Data at the specified path
        """
        if not path:
            return data

        parts = self._parse_path(path)
        return self._navigate_parts(data, parts)

    def _parse_path(self, path: str) -> List[str]:
        """Parse path string into parts."""
        import re

        # Split on dots, but handle brackets specially
        # "a.b[*].c" -> ["a", "b", "[*]", "c"]
        parts = []
        current = ""

        for char in path:
            if char == ".":
                if current:
                    parts.append(current)
                    current = ""
            elif char == "[":
                if current:
                    parts.append(current)
                    current = ""
                current = "["
            elif char == "]":
                current += "]"
                parts.append(current)
                current = ""
            else:
                current += char

        if current:
            parts.append(current)

        return parts

    def _navigate_parts(self, data: Any, parts: List[str]) -> Any:
        """Navigate data using parsed path parts."""
        if not parts:
            return data

        part = parts[0]
        remaining = parts[1:]

        # Array expansion: [*]
        if part == "[*]":
            if not isinstance(data, list):
                return []
            # Recursively navigate each item and flatten
            results = []
            for item in data:
                result = self._navigate_parts(item, remaining)
                if isinstance(result, list):
                    results.extend(result)
                else:
                    results.append(result)
            return results

        # Array indexing: [0], [1], etc.
        if part.startswith("[") and part.endswith("]"):
            try:
                index = int(part[1:-1])
                if isinstance(data, list) and 0 <= index < len(data):
                    return self._navigate_parts(data[index], remaining)
                return None
            except ValueError:
                pass

        # Object key
        if isinstance(data, dict) and part in data:
            return self._navigate_parts(data[part], remaining)

        return None


class NDJSONReader(FormatReader):
    """
    Reader for NDJSON (Newline Delimited JSON) files.

    Each line is a separate JSON object.

    Examples:
        # File contents:
        # {"name": "a", "value": 1}
        # {"name": "b", "value": 2}
        reader = NDJSONReader("data.ndjson")
    """

    def __init__(
        self,
        file_path: str | Path,
        config: JSONReaderConfig | None = None,
    ):
        super().__init__(file_path, config or JSONReaderConfig())
        self.json_config: JSONReaderConfig = self.config  # type: ignore

    def read_rows(self) -> Generator[Dict[str, Any], None, None]:
        """
        Read NDJSON file and yield dictionaries.

        Yields:
            Dict for each line
        """
        if not self.file_path.exists():
            raise FileNotFoundError(f"File not found: {self.file_path}")

        with open(self.file_path, "r", encoding=self.config.encoding) as f:
            for line_num, line in enumerate(f):
                # Skip configured rows
                if line_num < self.config.skip_rows:
                    continue

                if self.config.max_rows and self._row_count >= self.config.max_rows:
                    break

                # Skip empty lines if configured
                line = line.strip()
                if not line:
                    if self.json_config.skip_empty_lines:
                        continue

                try:
                    data = json.loads(line)

                    if isinstance(data, dict):
                        yield data
                        self._row_count += 1
                    elif self.config.skip_errors:
                        self._log_error(f"Line {line_num}: Expected object, got {type(data)}")
                    else:
                        raise TypeError(f"Line {line_num}: Expected object, got {type(data)}")

                except json.JSONDecodeError as e:
                    self._log_error(f"Line {line_num}: {e}")
                    if not self.config.skip_errors:
                        raise
