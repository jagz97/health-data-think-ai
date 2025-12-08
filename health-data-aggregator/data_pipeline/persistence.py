"""
Database Persistence Adapter

Provides functionality to persist HealthRecord objects to the database.
This bridges the gap between data_pipeline records and SQLAlchemy models.
"""

import logging
from datetime import datetime, timezone
from typing import List, Optional
from uuid import UUID

from .sources.base import HealthRecord

logger = logging.getLogger(__name__)


class DatabaseSink:
    """
    Adapter to persist HealthRecord objects to a SQLAlchemy database.

    This class handles the conversion from data_pipeline HealthRecord dataclass
    to SQLAlchemy HealthMetric ORM models and provides batch insert functionality.
    """

    def __init__(self, batch_size: int = 1000):
        """
        Initialize the database sink.

        Args:
            batch_size: Number of records to insert per batch
        """
        self.batch_size = batch_size
        self._total_inserted = 0
        self._total_skipped = 0

    async def persist_records(
        self,
        records: List[HealthRecord],
        db_session,  # AsyncSession - import avoided for modularity
        user_id: UUID,
        health_metric_class,  # HealthMetric model class
    ) -> int:
        """
        Persist a list of HealthRecord objects to the database.

        Args:
            records: List of HealthRecord objects from data_pipeline
            db_session: SQLAlchemy AsyncSession
            user_id: UUID of the user to associate records with
            health_metric_class: The HealthMetric model class

        Returns:
            Number of records successfully inserted
        """
        batch = []
        count = 0

        for record in records:
            metric = self._convert_to_model(record, user_id, health_metric_class)
            batch.append(metric)
            count += 1

            if len(batch) >= self.batch_size:
                db_session.add_all(batch)
                await db_session.commit()
                logger.info(f"Inserted {count:,} records...")
                batch = []

        # Insert remaining records
        if batch:
            db_session.add_all(batch)
            await db_session.commit()

        self._total_inserted = count
        logger.info(f"Persistence complete: {count:,} records inserted")
        return count

    async def persist_records_streaming(
        self,
        record_generator,  # AsyncGenerator[HealthRecord, None]
        db_session,  # AsyncSession
        user_id: UUID,
        health_metric_class,  # HealthMetric model class
    ) -> int:
        """
        Persist records from an async generator with streaming batch inserts.

        This is more memory-efficient for large datasets as it doesn't
        require loading all records into memory first.

        Args:
            record_generator: Async generator yielding HealthRecord objects
            db_session: SQLAlchemy AsyncSession
            user_id: UUID of the user to associate records with
            health_metric_class: The HealthMetric model class

        Returns:
            Number of records successfully inserted
        """
        batch = []
        count = 0

        async for record in record_generator:
            metric = self._convert_to_model(record, user_id, health_metric_class)
            batch.append(metric)
            count += 1

            if len(batch) >= self.batch_size:
                db_session.add_all(batch)
                await db_session.commit()
                logger.info(f"Inserted {count:,} records...")
                batch = []

        # Insert remaining records
        if batch:
            db_session.add_all(batch)
            await db_session.commit()

        self._total_inserted = count
        logger.info(f"Streaming persistence complete: {count:,} records inserted")
        return count

    def _convert_to_model(
        self,
        record: HealthRecord,
        user_id: UUID,
        health_metric_class,
    ):
        """
        Convert a HealthRecord dataclass to a HealthMetric ORM model.

        Args:
            record: HealthRecord from data_pipeline
            user_id: UUID of the user
            health_metric_class: The HealthMetric model class

        Returns:
            HealthMetric model instance
        """
        return health_metric_class(
            user_id=user_id,
            source=record.source,
            metric_type=record.metric_type,
            value=record.value,
            unit=record.unit,
            recorded_at=record.recorded_at,
            extra_data=record.metadata,
        )

    @property
    def total_inserted(self) -> int:
        """Get total records inserted in last operation."""
        return self._total_inserted

    @property
    def total_skipped(self) -> int:
        """Get total records skipped in last operation."""
        return self._total_skipped


def convert_health_record_to_dict(record: HealthRecord, user_id: str) -> dict:
    """
    Convert a HealthRecord to a dictionary suitable for database insertion.

    This is a utility function for cases where you need the raw dict
    rather than an ORM model.

    Args:
        record: HealthRecord from data_pipeline
        user_id: User identifier as string

    Returns:
        Dictionary with database-ready values
    """
    return {
        "user_id": user_id,
        "source": record.source,
        "metric_type": record.metric_type,
        "value": record.value,
        "unit": record.unit,
        "recorded_at": record.recorded_at,
        "extra_data": record.metadata,
    }
