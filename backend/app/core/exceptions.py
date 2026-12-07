"""Structured application exceptions and FastAPI error handlers."""

from typing import Any
from uuid import uuid4

from fastapi import FastAPI, Request, status
from fastapi.responses import JSONResponse


class SahaaAppError(Exception):
    """Base application error serialized into the standard API error envelope."""

    def __init__(
        self,
        *,
        status_code: int,
        code: str,
        message: str,
        details: dict[str, Any] | None = None,
    ) -> None:
        super().__init__(message)
        self.status_code = status_code
        self.code = code
        self.message = message
        self.details = details or {}


class AuthenticationError(SahaaAppError):
    """Raised when caller identity cannot be verified."""

    def __init__(
        self,
        code: str = "AUTH_MISSING",
        message: str = "Authentication credentials are missing or invalid.",
        details: dict[str, Any] | None = None,
    ) -> None:
        super().__init__(
            status_code=status.HTTP_401_UNAUTHORIZED,
            code=code,
            message=message,
            details=details,
        )


class ForbiddenError(SahaaAppError):
    """Raised when a user attempts to access or modify another user's resource."""

    def __init__(
        self,
        code: str = "FORBIDDEN",
        message: str = "You do not have permission to access this resource.",
        details: dict[str, Any] | None = None,
    ) -> None:
        super().__init__(
            status_code=status.HTTP_403_FORBIDDEN,
            code=code,
            message=message,
            details=details,
        )


class NotFoundError(SahaaAppError):
    """Raised when a requested resource does not exist."""

    def __init__(
        self,
        code: str = "NOT_FOUND",
        message: str = "The requested resource was not found.",
        details: dict[str, Any] | None = None,
    ) -> None:
        super().__init__(
            status_code=status.HTTP_404_NOT_FOUND,
            code=code,
            message=message,
            details=details,
        )


class ConflictError(SahaaAppError):
    """Raised when an operation violates a resource state invariant."""

    def __init__(
        self,
        code: str = "STATE_CONFLICT",
        message: str = "The operation cannot be completed in the current state.",
        details: dict[str, Any] | None = None,
    ) -> None:
        super().__init__(
            status_code=status.HTTP_409_CONFLICT,
            code=code,
            message=message,
            details=details,
        )


class ValidationAppError(SahaaAppError):
    """Raised for domain validation failures (e.g., ungrounded memory candidates)."""

    def __init__(
        self,
        code: str = "VALIDATION_ERROR",
        message: str = "Request failed domain validation.",
        details: dict[str, Any] | None = None,
    ) -> None:
        super().__init__(
            status_code=status.HTTP_400_BAD_REQUEST,
            code=code,
            message=message,
            details=details,
        )


def register_exception_handlers(app: FastAPI) -> None:
    """Register global exception handlers on the FastAPI application."""

    @app.exception_handler(SahaaAppError)
    async def sahaa_error_handler(request: Request, exc: SahaaAppError) -> JSONResponse:
        request_id = request.headers.get("X-Request-ID") or f"req_{uuid4().hex[:12]}"
        return JSONResponse(
            status_code=exc.status_code,
            content={
                "error": {
                    "code": exc.code,
                    "message": exc.message,
                    "details": exc.details,
                    "request_id": request_id,
                }
            },
        )
