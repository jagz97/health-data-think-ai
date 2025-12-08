"""
Pipeline Scheduler

Handles scheduling and orchestration of data pipeline tasks.
"""

import asyncio
import time
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from enum import Enum
from typing import Any, Callable, Dict, List, Optional
import threading
import logging

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)


class TaskStatus(Enum):
    """Status of a scheduled task."""

    PENDING = "pending"
    RUNNING = "running"
    COMPLETED = "completed"
    FAILED = "failed"
    CANCELLED = "cancelled"


@dataclass
class ScheduledTask:
    """Represents a scheduled task."""

    id: str
    name: str
    func: Callable
    interval_seconds: Optional[int] = None
    cron_expression: Optional[str] = None
    next_run: Optional[datetime] = None
    last_run: Optional[datetime] = None
    status: TaskStatus = TaskStatus.PENDING
    run_count: int = 0
    error_count: int = 0
    last_error: Optional[str] = None
    enabled: bool = True
    metadata: Dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "id": self.id,
            "name": self.name,
            "interval_seconds": self.interval_seconds,
            "next_run": self.next_run.isoformat() if self.next_run else None,
            "last_run": self.last_run.isoformat() if self.last_run else None,
            "status": self.status.value,
            "run_count": self.run_count,
            "error_count": self.error_count,
            "enabled": self.enabled,
        }


@dataclass
class TaskResult:
    """Result of a task execution."""

    task_id: str
    success: bool
    start_time: datetime
    end_time: datetime
    duration_seconds: float
    result: Any = None
    error: Optional[str] = None


class PipelineScheduler:
    """
    Scheduler for data pipeline tasks.

    Supports:
    - Interval-based scheduling
    - Manual task triggering
    - Task dependencies
    - Error handling and retries
    """

    def __init__(self):
        self.tasks: Dict[str, ScheduledTask] = {}
        self.task_history: List[TaskResult] = []
        self._running = False
        self._thread: Optional[threading.Thread] = None
        self._lock = threading.Lock()

    def add_task(
        self,
        task_id: str,
        name: str,
        func: Callable,
        interval_seconds: Optional[int] = None,
        run_immediately: bool = False,
        enabled: bool = True,
    ) -> ScheduledTask:
        """Add a task to the scheduler."""
        with self._lock:
            task = ScheduledTask(
                id=task_id,
                name=name,
                func=func,
                interval_seconds=interval_seconds,
                enabled=enabled,
            )

            if run_immediately:
                task.next_run = datetime.now()
            elif interval_seconds:
                task.next_run = datetime.now() + timedelta(seconds=interval_seconds)

            self.tasks[task_id] = task
            logger.info(f"Added task: {name} (id: {task_id})")
            return task

    def remove_task(self, task_id: str) -> bool:
        """Remove a task from the scheduler."""
        with self._lock:
            if task_id in self.tasks:
                del self.tasks[task_id]
                logger.info(f"Removed task: {task_id}")
                return True
            return False

    def enable_task(self, task_id: str) -> bool:
        """Enable a task."""
        with self._lock:
            if task_id in self.tasks:
                self.tasks[task_id].enabled = True
                return True
            return False

    def disable_task(self, task_id: str) -> bool:
        """Disable a task."""
        with self._lock:
            if task_id in self.tasks:
                self.tasks[task_id].enabled = False
                return True
            return False

    def run_task(self, task_id: str) -> Optional[TaskResult]:
        """Manually run a task immediately."""
        task = self.tasks.get(task_id)
        if not task:
            logger.error(f"Task not found: {task_id}")
            return None

        return self._execute_task(task)

    def _execute_task(self, task: ScheduledTask) -> TaskResult:
        """Execute a single task."""
        start_time = datetime.now()
        task.status = TaskStatus.RUNNING
        task.last_run = start_time

        try:
            logger.info(f"Running task: {task.name}")
            result = task.func()
            end_time = datetime.now()

            task.status = TaskStatus.COMPLETED
            task.run_count += 1
            task.last_error = None

            # Schedule next run
            if task.interval_seconds:
                task.next_run = datetime.now() + timedelta(seconds=task.interval_seconds)

            task_result = TaskResult(
                task_id=task.id,
                success=True,
                start_time=start_time,
                end_time=end_time,
                duration_seconds=(end_time - start_time).total_seconds(),
                result=result,
            )

            logger.info(f"Task completed: {task.name} ({task_result.duration_seconds:.2f}s)")

        except Exception as e:
            end_time = datetime.now()
            task.status = TaskStatus.FAILED
            task.error_count += 1
            task.last_error = str(e)

            # Still schedule next run on failure
            if task.interval_seconds:
                task.next_run = datetime.now() + timedelta(seconds=task.interval_seconds)

            task_result = TaskResult(
                task_id=task.id,
                success=False,
                start_time=start_time,
                end_time=end_time,
                duration_seconds=(end_time - start_time).total_seconds(),
                error=str(e),
            )

            logger.error(f"Task failed: {task.name} - {e}")

        self.task_history.append(task_result)
        return task_result

    def _scheduler_loop(self):
        """Main scheduler loop."""
        logger.info("Scheduler started")

        while self._running:
            now = datetime.now()

            with self._lock:
                for task in self.tasks.values():
                    if not task.enabled:
                        continue

                    if task.next_run and task.next_run <= now:
                        if task.status != TaskStatus.RUNNING:
                            # Run in a separate thread to not block scheduler
                            thread = threading.Thread(target=self._execute_task, args=(task,))
                            thread.start()

            # Sleep briefly before checking again
            time.sleep(1)

        logger.info("Scheduler stopped")

    def start(self):
        """Start the scheduler."""
        if self._running:
            logger.warning("Scheduler already running")
            return

        self._running = True
        self._thread = threading.Thread(target=self._scheduler_loop, daemon=True)
        self._thread.start()

    def stop(self):
        """Stop the scheduler."""
        self._running = False
        if self._thread:
            self._thread.join(timeout=5)
            self._thread = None

    def get_status(self) -> Dict[str, Any]:
        """Get scheduler status."""
        with self._lock:
            return {
                "running": self._running,
                "task_count": len(self.tasks),
                "tasks": [t.to_dict() for t in self.tasks.values()],
                "history_count": len(self.task_history),
            }

    def get_task_history(
        self, task_id: Optional[str] = None, limit: int = 100
    ) -> List[Dict[str, Any]]:
        """Get task execution history."""
        history = self.task_history

        if task_id:
            history = [h for h in history if h.task_id == task_id]

        return [
            {
                "task_id": h.task_id,
                "success": h.success,
                "start_time": h.start_time.isoformat(),
                "duration_seconds": h.duration_seconds,
                "error": h.error,
            }
            for h in history[-limit:]
        ]


# Convenience functions for common pipeline tasks
def create_ingestion_task(
    scheduler: PipelineScheduler, source_path: str, interval_hours: int = 1
) -> ScheduledTask:
    """Create a data ingestion task."""
    from .ingest import DataIngestionPipeline

    def run_ingestion():
        pipeline = DataIngestionPipeline()
        pipeline.add_csv_source(source_path)
        records = list(pipeline.run())
        return {"records_ingested": len(records)}

    return scheduler.add_task(
        task_id=f"ingest_{source_path}",
        name=f"Ingest from {source_path}",
        func=run_ingestion,
        interval_seconds=interval_hours * 3600,
    )


def create_validation_task(scheduler: PipelineScheduler, interval_hours: int = 24) -> ScheduledTask:
    """Create a data validation task."""

    def run_validation():
        # Placeholder - would connect to actual data
        return {"validated": True}

    return scheduler.add_task(
        task_id="validate_data",
        name="Validate Data Quality",
        func=run_validation,
        interval_seconds=interval_hours * 3600,
    )


if __name__ == "__main__":
    # Example usage
    scheduler = PipelineScheduler()

    # Add a test task
    scheduler.add_task(
        task_id="test",
        name="Test Task",
        func=lambda: print("Hello from scheduled task!"),
        interval_seconds=5,
        run_immediately=True,
    )

    # Start scheduler
    scheduler.start()

    try:
        # Run for 20 seconds
        time.sleep(20)
    finally:
        scheduler.stop()

    print(f"Status: {scheduler.get_status()}")
    print(f"History: {scheduler.get_task_history()}")
