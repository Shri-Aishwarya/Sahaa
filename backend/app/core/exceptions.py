"""Structured application exceptions and FastAPI error handlers."""

from typing import Any
from uuid import uuid4

from fastapi import FastAPI, Request, status
from fastapi.exceptions import RequestValidationError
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


class ServiceUnavailableError(SahaaAppError):
    """Raised when a feature or upstream dependency is disabled or not configured."""

    def __init__(
        self,
        code: str = "SERVICE_UNAVAILABLE",
        message: str = "The service is temporarily unavailable.",
        details: dict[str, Any] | None = None,
    ) -> None:
        super().__init__(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            code=code,
            message=message,
            details=details,
        )


class UpstreamError(SahaaAppError):
    """Raised when an upstream service (e.g. the AI provider) fails."""

    def __init__(
        self,
        code: str = "AI_UPSTREAM_ERROR",
        message: str = "The AI service returned an error.",
        details: dict[str, Any] | None = None,
    ) -> None:
        super().__init__(
            status_code=status.HTTP_502_BAD_GATEWAY,
            code=code,
            message=message,
            details=details,
        )


def _request_id(request: Request) -> str:
    return request.headers.get("X-Request-ID") or f"req_{uuid4().hex[:12]}"


def _error_response(
    request: Request,
    *,
    status_code: int,
    code: str,
    message: str,
    details: dict[str, Any] | None = None,
) -> JSONResponse:
    return JSONResponse(
        status_code=status_code,
        content={
            "error": {
                "code": code,
                "message": message,
                "details": details or {},
                "request_id": _request_id(request),
            }
        },
    )


def _summarize_validation_errors(exc: RequestValidationError) -> list[dict[str, Any]]:
    """Describe each failing field without echoing the submitted value.

    Pydantic's raw error includes the client's `input`, which may be private
    memory text; it is deliberately left out of the response.
    """
    return [
        {
            "loc": [str(part) for part in err.get("loc", ())],
            "message": err.get("msg", "Invalid value."),
            "type": err.get("type", "value_error"),
        }
        for err in exc.errors()
    ]


def register_exception_handlers(app: FastAPI) -> None:
    """Register global exception handlers on the FastAPI application.

    Every error response, including request validation failures and unexpected
    server errors, uses the documented ``{"error": {...}}`` envelope.
    """

    @app.exception_handler(SahaaAppError)
    async def sahaa_error_handler(request: Request, exc: SahaaAppError) -> JSONResponse:
        return _error_response(
            request,
            status_code=exc.status_code,
            code=exc.code,
            message=exc.message,
            details=exc.details,
        )

    @app.exception_handler(RequestValidationError)
    async def request_validation_handler(
        request: Request, exc: RequestValidationError
    ) -> JSONResponse:
        return _error_response(
            request,
            status_code=status.HTTP_400_BAD_REQUEST,
            code="VALIDATION_ERROR",
            message="The request contains invalid or missing fields.",
            details={"errors": _summarize_validation_errors(exc)},
        )

    @app.exception_handler(Exception)
    async def unhandled_error_handler(request: Request, exc: Exception) -> JSONResponse:
        # No exception text is returned: it can contain SQL or stored data.
        return _error_response(
            request,
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            code="INTERNAL_ERROR",
            message="An unexpected server error occurred.",
        )
