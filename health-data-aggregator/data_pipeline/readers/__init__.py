"""
Format Readers - Strategy classes for reading different file formats.

Each reader handles format-specific parsing and yields raw dictionaries.
The FieldMapper then converts these dicts to HealthRecord objects.
"""

from .base import FormatReader, ReaderConfig
from .csv_reader import CSVReader, TSVReader, CSVReaderConfig
from .json_reader import JSONReader, NDJSONReader, JSONReaderConfig
from .xml_reader import XMLReader, XMLStreamReader, XMLReaderConfig

__all__ = [
    "FormatReader",
    "ReaderConfig",
    "CSVReader",
    "CSVReaderConfig",
    "TSVReader",
    "JSONReader",
    "JSONReaderConfig",
    "NDJSONReader",
    "XMLReader",
    "XMLStreamReader",
    "XMLReaderConfig",
]
