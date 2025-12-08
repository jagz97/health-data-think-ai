"""
Source Factory - Registry pattern for creating data sources.

Provides:
- Registration of source types
- Factory methods for creating sources from config
- Schema inference utilities
- Built-in presets for common sources
"""

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Type, Union
from enum import Enum
import json

try:
    import yaml

    YAML_AVAILABLE = True
except ImportError:
    YAML_AVAILABLE = False


from .ingest import SimpleDataSource
from .generic_source import (
    GenericFileSource,
    GenericFileConfig,
    FileFormat,
    apple_health_csv_preset,
    mfp_diary_preset,
    garmin_json_preset,
    fitbit_json_preset,
)
from .readers import (
    FormatReader,
    CSVReader,
    TSVReader,
    JSONReader,
    NDJSONReader,
    XMLReader,
    ReaderConfig,
)


class SourceType(Enum):
    """Built-in source types."""

    # File sources
    CSV = "csv"
    TSV = "tsv"
    JSON = "json"
    NDJSON = "ndjson"
    XML = "xml"
    GENERIC_FILE = "file"

    # Pre-configured file sources
    APPLE_HEALTH = "apple_health"
    MYFITNESSPAL = "myfitnesspal"
    GARMIN = "garmin"
    FITBIT = "fitbit"


@dataclass
class SourceDefinition:
    """
    Definition for a registered source type.

    Attributes:
        source_class: The class to instantiate
        config_class: The config class for this source
        preset_factory: Optional factory function for preset config
        description: Human-readable description
    """

    source_class: Type[SimpleDataSource]
    config_class: Type[Any]  # GenericFileConfig
    preset_factory: Optional[Callable[..., Any]] = None
    description: str = ""


class SourceFactory:
    """
    Factory for creating data sources.

    Supports:
    - Built-in source types
    - Custom source registration
    - Config-based source creation
    - Schema inference

    Example:
        # Using built-in preset
        source = SourceFactory.create_preset(
            SourceType.APPLE_HEALTH,
            file_path="/path/to/data.csv",
        )

        # Using config
        config = GenericFileConfig(
            source_type="csv",
            file_path="/path/to/data.csv",
            column_map={"Type": "metric_type", "Value": "metric_value"},
        )
        source = SourceFactory.create_from_config(config)

        # From YAML definition
        source = SourceFactory.create_from_yaml("/path/to/source.yaml")
    """

    _registry: Dict[str, SourceDefinition] = {}

    @classmethod
    def register(
        cls,
        source_type: str,
        source_class: Type[SimpleDataSource],
        config_class: Type[Any],
        preset_factory: Optional[Callable[..., Any]] = None,
        description: str = "",
    ) -> None:
        """
        Register a new source type.

        Args:
            source_type: Unique identifier for this source
            source_class: Class to instantiate
            config_class: Config class for this source
            preset_factory: Optional preset factory
            description: Human-readable description
        """
        cls._registry[source_type.lower()] = SourceDefinition(
            source_class=source_class,
            config_class=config_class,
            preset_factory=preset_factory,
            description=description,
        )

    @classmethod
    def unregister(cls, source_type: str) -> None:
        """Unregister a source type."""
        cls._registry.pop(source_type.lower(), None)

    @classmethod
    def list_sources(cls) -> List[Dict[str, str]]:
        """List all registered source types."""
        return [
            {
                "type": source_type,
                "description": definition.description,
                "config_class": definition.config_class.__name__,
            }
            for source_type, definition in cls._registry.items()
        ]

    @classmethod
    def create(
        cls,
        source_type: Union[str, SourceType],
        **kwargs: Any,
    ) -> SimpleDataSource:
        """
        Create a source from type and kwargs.

        Args:
            source_type: Source type identifier
            **kwargs: Arguments passed to config

        Returns:
            Configured data source
        """
        if isinstance(source_type, SourceType):
            source_type = source_type.value

        source_type = source_type.lower()

        if source_type not in cls._registry:
            raise ValueError(
                f"Unknown source type: {source_type}. Available: {list(cls._registry.keys())}"
            )

        definition = cls._registry[source_type]

        # Create config from kwargs
        config = definition.config_class(**kwargs)

        # Create and return source
        return definition.source_class(config)

    @classmethod
    def create_preset(
        cls,
        source_type: Union[str, SourceType],
        **kwargs: Any,
    ) -> SimpleDataSource:
        """
        Create a source using preset configuration.

        Args:
            source_type: Source type with preset
            **kwargs: Arguments for preset factory

        Returns:
            Configured data source
        """
        if isinstance(source_type, SourceType):
            source_type = source_type.value

        source_type = source_type.lower()

        if source_type not in cls._registry:
            raise ValueError(f"Unknown source type: {source_type}")

        definition = cls._registry[source_type]

        if not definition.preset_factory:
            raise ValueError(f"Source type '{source_type}' has no preset. Use create() instead.")

        # Create preset config
        config = definition.preset_factory(**kwargs)

        # Create and return source
        return definition.source_class(config)

    @classmethod
    def create_from_config(
        cls,
        config: Any,
    ) -> SimpleDataSource:
        """
        Create a source from a config object.

        Args:
            config: Source configuration (GenericFileConfig)

        Returns:
            Configured data source
        """
        # Determine source type from config
        source_type = getattr(config, "source_type", "").lower()

        if not source_type:
            # Infer from config class
            if isinstance(config, GenericFileConfig):
                return GenericFileSource(config)
            else:
                raise ValueError(
                    "Cannot determine source type from config. "
                    "Set source_type or use a known config class."
                )

        if source_type in cls._registry:
            definition = cls._registry[source_type]
            return definition.source_class(config)

        # Fallback to generic file source
        if isinstance(config, GenericFileConfig):
            return GenericFileSource(config)

        raise ValueError(f"Cannot create source for config type: {type(config)}")

    @classmethod
    def create_from_dict(
        cls,
        config_dict: Dict[str, Any],
    ) -> SimpleDataSource:
        """
        Create a source from a dictionary configuration.

        Args:
            config_dict: Dictionary with source configuration

        Returns:
            Configured data source
        """
        source_type = config_dict.pop("type", config_dict.pop("source_type", None))

        if not source_type:
            raise ValueError("Config must include 'type' or 'source_type' key")

        if "file_format" in config_dict and isinstance(config_dict["file_format"], str):
            config_dict["file_format"] = FileFormat(config_dict["file_format"])

        return cls.create(source_type, **config_dict)

    @classmethod
    def create_from_yaml(
        cls,
        yaml_path: Union[str, Path],
    ) -> SimpleDataSource:
        """
        Create a source from a YAML configuration file.

        Args:
            yaml_path: Path to YAML file

        Returns:
            Configured data source
        """
        if not YAML_AVAILABLE:
            raise ImportError(
                "PyYAML is required for YAML config files. Install with: pip install pyyaml"
            )

        with open(yaml_path, "r") as f:
            config_dict = yaml.safe_load(f)

        return cls.create_from_dict(config_dict)

    @classmethod
    def create_from_json(
        cls,
        json_path: Union[str, Path],
    ) -> SimpleDataSource:
        """
        Create a source from a JSON configuration file.

        Args:
            json_path: Path to JSON file

        Returns:
            Configured data source
        """
        with open(json_path, "r") as f:
            config_dict = json.load(f)

        return cls.create_from_dict(config_dict)

    @classmethod
    def infer_schema(
        cls,
        file_path: Union[str, Path],
        sample_size: int = 100,
    ) -> Dict[str, Any]:
        """
        Infer schema from a data file.

        Args:
            file_path: Path to data file
            sample_size: Number of rows to sample

        Returns:
            Inferred schema with field names and types
        """
        file_path = Path(file_path)
        suffix = file_path.suffix.lower()

        # Create appropriate reader
        reader: FormatReader
        config = ReaderConfig(
            file_path=str(file_path),
            max_rows=sample_size,
        )

        if suffix == ".csv":
            reader = CSVReader(file_path, config)
        elif suffix == ".tsv":
            reader = TSVReader(file_path, config)
        elif suffix in (".json",):
            reader = JSONReader(file_path, config)
        elif suffix in (".jsonl", ".ndjson"):
            reader = NDJSONReader(file_path, config)
        elif suffix == ".xml":
            reader = XMLReader(file_path)
        else:
            raise ValueError(f"Cannot infer schema for file type: {suffix}")

        # Use reader's schema inference
        return reader.infer_schema(sample_size)

    @classmethod
    def generate_config(
        cls,
        file_path: Union[str, Path],
        source_name: str = "data",
        target_fields: Optional[Dict[str, str]] = None,
    ) -> GenericFileConfig:
        """
        Generate a config for a file with optional field mapping.

        Args:
            file_path: Path to data file
            source_name: Name for the source
            target_fields: Optional mapping of detected -> target field names

        Returns:
            GenericFileConfig ready to use
        """
        file_path = Path(file_path)

        # Detect format
        suffix = file_path.suffix.lower()
        format_map = {
            ".csv": FileFormat.CSV,
            ".tsv": FileFormat.TSV,
            ".json": FileFormat.JSON,
            ".jsonl": FileFormat.NDJSON,
            ".ndjson": FileFormat.NDJSON,
            ".xml": FileFormat.XML,
        }
        file_format = format_map.get(suffix, FileFormat.AUTO)

        # Infer schema
        schema = cls.infer_schema(file_path)

        # Build column map
        column_map: Dict[str, str] = {}
        type_map: Dict[str, str] = {}

        for field_name, field_info in schema.get("fields", {}).items():
            # Use provided mapping or pass through
            target = (target_fields or {}).get(field_name, field_name)
            column_map[field_name] = target

            # Map inferred type
            inferred_type = field_info.get("inferred_type", "string")
            type_map[target] = inferred_type

        return GenericFileConfig(
            source_type=source_name,
            file_path=str(file_path),
            file_format=file_format,
            column_map=column_map,
            type_map=type_map,
        )


def _init_registry() -> None:
    """Initialize the default source registry."""

    # File sources
    SourceFactory.register(
        "csv",
        GenericFileSource,
        GenericFileConfig,
        description="Generic CSV file source",
    )

    SourceFactory.register(
        "tsv",
        GenericFileSource,
        GenericFileConfig,
        description="Generic TSV file source",
    )

    SourceFactory.register(
        "json",
        GenericFileSource,
        GenericFileConfig,
        description="Generic JSON file source",
    )

    SourceFactory.register(
        "ndjson",
        GenericFileSource,
        GenericFileConfig,
        description="Newline-delimited JSON file source",
    )

    SourceFactory.register(
        "xml",
        GenericFileSource,
        GenericFileConfig,
        description="Generic XML file source",
    )

    SourceFactory.register(
        "file",
        GenericFileSource,
        GenericFileConfig,
        description="Generic file source with auto-detection",
    )

    # Preset sources
    SourceFactory.register(
        "apple_health",
        GenericFileSource,
        GenericFileConfig,
        preset_factory=apple_health_csv_preset,
        description="Apple Health CSV export",
    )

    SourceFactory.register(
        "myfitnesspal",
        GenericFileSource,
        GenericFileConfig,
        preset_factory=mfp_diary_preset,
        description="MyFitnessPal diary export",
    )

    SourceFactory.register(
        "garmin",
        GenericFileSource,
        GenericFileConfig,
        preset_factory=garmin_json_preset,
        description="Garmin JSON export",
    )

    SourceFactory.register(
        "fitbit_file",
        GenericFileSource,
        GenericFileConfig,
        preset_factory=fitbit_json_preset,
        description="Fitbit JSON file export",
    )


# Initialize registry on import
_init_registry()
