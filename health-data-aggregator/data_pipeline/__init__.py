"""
Data Pipeline Package

This package contains data ingestion, transformation, and validation pipelines
for processing health data from various sources.

Key Components:
- FormatReaders: CSV, TSV, JSON, NDJSON, XML file parsing
- FieldMapper: Declarative field mapping and type conversion
- GenericFileSource: Config-driven file ingestion
- SourceFactory: Registry pattern for creating sources
"""

from .generate_demo_data import generate_demo_data
from .ingest import DataIngestionPipeline, SimpleDataSource, IngestedRecord, DataSourceAdapter
from .transform import DataTransformer
from .validate import DataValidator, ValidationReport, ValidationResult
from .schedule import PipelineScheduler
from .persistence import DatabaseSink, convert_health_record_to_dict
from .sources.base import DataSource, HealthRecord, SourceConfig
from .sources.mfp_diary import MFPDiarySource

# Generic pipeline components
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
from .mapping import (
    FieldMapper,
    MappingConfig,
    FieldMapping,
    DataType,
    create_health_record_mapping,
    create_simple_mapping,
)
from .generic_source import (
    GenericFileSource,
    GenericFileConfig,
    FileFormat,
    apple_health_csv_preset,
    mfp_diary_preset,
    garmin_json_preset,
    fitbit_json_preset,
)
from .source_factory import SourceFactory, SourceType, SourceDefinition

__all__ = [
    # Data generation
    "generate_demo_data",
    # Pipeline components
    "DataIngestionPipeline",
    "SimpleDataSource",
    "DataSourceAdapter",
    "DataTransformer",
    "DataValidator",
    "ValidationReport",
    "ValidationResult",
    "PipelineScheduler",
    # Persistence
    "DatabaseSink",
    "convert_health_record_to_dict",
    # Core types
    "DataSource",
    "HealthRecord",
    "SourceConfig",
    "IngestedRecord",  # Alias for HealthRecord (backwards compatibility)
    # Legacy Sources (MFP still needed for fetch_food_diaries)
    "MFPDiarySource",
    # Format Readers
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
    # Field Mapping
    "FieldMapper",
    "MappingConfig",
    "FieldMapping",
    "DataType",
    "create_health_record_mapping",
    "create_simple_mapping",
    # Generic Sources
    "GenericFileSource",
    "GenericFileConfig",
    "FileFormat",
    # Presets
    "apple_health_csv_preset",
    "mfp_diary_preset",
    "garmin_json_preset",
    "fitbit_json_preset",
    # Factory
    "SourceFactory",
    "SourceType",
    "SourceDefinition",
]
