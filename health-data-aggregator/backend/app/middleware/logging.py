"""Structured logging middleware."""

import json
import logging
import time
from typing import Callable
from uuid import uuid4

from fastapi import Request, Response
from starlette.middleware.base import BaseHTTPMiddleware

from app.config import settings

# Configure logging
logging.basicConfig(
    level=logging.DEBUG if settings.DEBUG else logging.INFO,
    format="%(message)s",
)

logger = logging.getLogger("health_data_aggregator")


class LoggingMiddleware(BaseHTTPMiddleware):
    """Middleware for structured request/response logging."""

    async def dispatch(self, request: Request, call_next: Callable) -> Response:
        """Process and log each request."""
        # Generate request ID
        request_id = str(uuid4())

        # Start timer
        start_time = time.time()

        # Add request ID to state
        request.state.request_id = request_id

        # Log request
        log_dict = {
            "type": "request",
            "request_id": request_id,
            "method": request.method,
            "path": request.url.path,
            "query_params": dict(request.query_params),
            "client_ip": request.client.host if request.client else None,
            "user_agent": request.headers.get("user-agent"),
        }

        logger.info(json.dumps(log_dict))

        # Process request
        try:
            response = await call_next(request)
        except Exception as e:
            # Log exception
            process_time = time.time() - start_time
            error_log = {
                "type": "error",
                "request_id": request_id,
                "method": request.method,
                "path": request.url.path,
                "error": str(e),
                "error_type": type(e).__name__,
                "duration_ms": round(process_time * 1000, 2),
            }
            logger.error(json.dumps(error_log))
            raise

        # Calculate duration
        process_time = time.time() - start_time

        # Log response
        response_log = {
            "type": "response",
            "request_id": request_id,
            "method": request.method,
            "path": request.url.path,
            "status_code": response.status_code,
            "duration_ms": round(process_time * 1000, 2),
        }

        # Log level based on status code
        if response.status_code >= 500:
            logger.error(json.dumps(response_log))
        elif response.status_code >= 400:
            logger.warning(json.dumps(response_log))
        else:
            logger.info(json.dumps(response_log))

        # Add request ID to response headers
        response.headers["X-Request-ID"] = request_id

        return response


def get_logger(name: str) -> logging.Logger:
    """Get a named logger."""
    return logging.getLogger(f"health_data_aggregator.{name}")


class StructuredLogger:
    """Helper class for structured logging."""

    def __init__(self, name: str):
        self.logger = get_logger(name)

    def info(self, message: str, **kwargs):
        """Log info message with structured data."""
        self._log(logging.INFO, message, kwargs)

    def warning(self, message: str, **kwargs):
        """Log warning message with structured data."""
        self._log(logging.WARNING, message, kwargs)

    def error(self, message: str, **kwargs):
        """Log error message with structured data."""
        self._log(logging.ERROR, message, kwargs)

    def debug(self, message: str, **kwargs):
        """Log debug message with structured data."""
        self._log(logging.DEBUG, message, kwargs)

    def _log(self, level: int, message: str, extra: dict):
        """Internal logging method."""
        log_dict = {
            "message": message,
            **extra,
        }
        self.logger.log(level, json.dumps(log_dict))
