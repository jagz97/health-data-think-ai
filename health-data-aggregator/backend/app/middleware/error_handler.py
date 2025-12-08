"""Error handling middleware."""

import traceback
from typing import Callable

from fastapi import Request, Response
from fastapi.responses import JSONResponse

from app.config import settings
from app.middleware.logging import StructuredLogger

logger = StructuredLogger("error_handler")


class AppException(Exception):
    """Base application exception."""

    def __init__(
        self,
        message: str,
        status_code: int = 500,
        error_code: str = "INTERNAL_ERROR",
        details: dict = None,
    ):
        self.message = message
        self.status_code = status_code
        self.error_code = error_code
        self.details = details or {}
        super().__init__(self.message)


class ValidationError(AppException):
    """Validation error exception."""

    def __init__(self, message: str, details: dict = None):
        super().__init__(
            message=message,
            status_code=422,
            error_code="VALIDATION_ERROR",
            details=details,
        )


class NotFoundError(AppException):
    """Resource not found exception."""

    def __init__(self, resource: str, identifier: str = None):
        message = f"{resource} not found"
        if identifier:
            message = f"{resource} with id '{identifier}' not found"
        super().__init__(
            message=message,
            status_code=404,
            error_code="NOT_FOUND",
            details={"resource": resource, "identifier": identifier},
        )


class AuthenticationError(AppException):
    """Authentication error exception."""

    def __init__(self, message: str = "Authentication failed"):
        super().__init__(
            message=message,
            status_code=401,
            error_code="AUTHENTICATION_ERROR",
        )


class AuthorizationError(AppException):
    """Authorization error exception."""

    def __init__(self, message: str = "Not authorized"):
        super().__init__(
            message=message,
            status_code=403,
            error_code="AUTHORIZATION_ERROR",
        )


class RateLimitError(AppException):
    """Rate limit exceeded exception."""

    def __init__(self, retry_after: int = 60):
        super().__init__(
            message="Rate limit exceeded",
            status_code=429,
            error_code="RATE_LIMIT_EXCEEDED",
            details={"retry_after": retry_after},
        )


class ExternalServiceError(AppException):
    """External service error exception."""

    def __init__(self, service: str, message: str = None):
        super().__init__(
            message=message or f"Error communicating with {service}",
            status_code=502,
            error_code="EXTERNAL_SERVICE_ERROR",
            details={"service": service},
        )


async def error_handler_middleware(request: Request, call_next: Callable) -> Response:
    """Global error handling middleware."""
    try:
        return await call_next(request)

    except AppException as e:
        # Log the error
        logger.warning(
            e.message,
            error_code=e.error_code,
            status_code=e.status_code,
            path=request.url.path,
            **e.details,
        )

        return JSONResponse(
            status_code=e.status_code,
            content={
                "error": {
                    "code": e.error_code,
                    "message": e.message,
                    "details": e.details,
                }
            },
        )

    except Exception as e:
        # Log unexpected errors
        logger.error(
            str(e),
            error_type=type(e).__name__,
            path=request.url.path,
            traceback=traceback.format_exc() if settings.DEBUG else None,
        )

        # Return generic error in production
        if settings.DEBUG:
            return JSONResponse(
                status_code=500,
                content={
                    "error": {
                        "code": "INTERNAL_ERROR",
                        "message": str(e),
                        "traceback": traceback.format_exc(),
                    }
                },
            )
        else:
            return JSONResponse(
                status_code=500,
                content={
                    "error": {
                        "code": "INTERNAL_ERROR",
                        "message": "An unexpected error occurred",
                    }
                },
            )
