"""
Base Data Source - Abstract base class for data sources.
"""

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Dict, Generator, List, Optional


@dataclass
class SourceConfig:
    """Configuration for a data source."""

    name: str
    source_type: str
    credentials: Dict[str, str] = field(default_factory=dict)
    options: Dict[str, Any] = field(default_factory=dict)
    enabled: bool = True
    sync_interval_minutes: int = 60
    last_sync: Optional[datetime] = None


@dataclass
class HealthRecord:
    """A single health record from a source."""

    user_id: str
    metric_type: str
    value: float
    unit: str
    recorded_at: datetime
    source: str
    metadata: Dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "user_id": self.user_id,
            "metric_type": self.metric_type,
            "value": self.value,
            "unit": self.unit,
            "recorded_at": self.recorded_at.isoformat(),
            "source": self.source,
            "metadata": self.metadata,
        }


class DataSource(ABC):
    """
    Abstract base class for health data sources.

    Implement this class to add support for new data sources
    like wearables, health apps, or medical systems.
    """

    def __init__(self, config: SourceConfig):
        self.config = config
        self._connected = False

    @property
    def name(self) -> str:
        return self.config.name

    @property
    def is_connected(self) -> bool:
        return self._connected

    @abstractmethod
    async def connect(self) -> bool:
        """
        Establish connection to the data source.

        Returns:
            True if connection successful
        """
        pass

    @abstractmethod
    async def disconnect(self) -> None:
        """Close connection to the data source."""
        pass

    @abstractmethod
    async def fetch_data(
        self,
        user_id: str,
        start_date: datetime,
        end_date: datetime,
        metric_types: Optional[List[str]] = None,
    ) -> List[HealthRecord]:
        """
        Fetch health data from the source.

        Args:
            user_id: User identifier
            start_date: Start of date range
            end_date: End of date range
            metric_types: Optional filter for specific metric types

        Returns:
            List of health records
        """
        pass

    @abstractmethod
    async def stream_data(
        self, user_id: str, start_date: datetime, end_date: datetime
    ) -> Generator[HealthRecord, None, None]:
        """
        Stream health data from the source.

        Args:
            user_id: User identifier
            start_date: Start of date range
            end_date: End of date range

        Yields:
            Health records one at a time
        """
        pass

    async def test_connection(self) -> Dict[str, Any]:
        """
        Test the connection to the data source.

        Returns:
            Connection test results
        """
        try:
            connected = await self.connect()
            if connected:
                await self.disconnect()
            return {
                "success": connected,
                "source": self.name,
                "message": "Connection successful" if connected else "Connection failed",
            }
        except Exception as e:
            return {"success": False, "source": self.name, "message": str(e)}

    def validate_credentials(self) -> bool:
        """
        Validate that required credentials are present.

        Returns:
            True if credentials are valid
        """
        required = self.get_required_credentials()
        return all(key in self.config.credentials for key in required)

    def get_required_credentials(self) -> List[str]:
        """
        Get list of required credential keys.

        Returns:
            List of required credential names
        """
        return []

    def get_supported_metrics(self) -> List[str]:
        """
        Get list of metric types supported by this source.

        Returns:
            List of supported metric type names
        """
        return []
