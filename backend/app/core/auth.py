"""Authentication dependency for local development without cloud auth."""

from fastapi import Depends
from fastapi.security import APIKeyHeader

from .config import Settings, get_settings
from .exceptions import AuthenticationError

dev_user_header = APIKeyHeader(
    name="X-Dev-User-Id",
    scheme_name="DevUserHeader",
    description="Local development user identifier (replaces Firebase ID token locally).",
    auto_error=False,
)


async def get_current_user_id(
    dev_uid: str | None = Depends(dev_user_header),
    settings: Settings = Depends(get_settings),
) -> str:
    """Resolve and validate the authenticated caller UID.

    In local development (`auth_mode='dev_header'`), requires a non-empty
    `X-Dev-User-Id` header so ownership and access-control tests remain strict.
    """
    if settings.auth_mode != "dev_header":
        raise AuthenticationError(
            code="AUTH_PROVIDER_UNCONFIGURED",
            message="Configured authentication mode is not implemented.",
        )

    if dev_uid is None or not dev_uid.strip():
        raise AuthenticationError(
            code="AUTH_MISSING",
            message="Missing X-Dev-User-Id header for authenticated request.",
        )

    cleaned_uid = dev_uid.strip()
    if len(cleaned_uid) > 128 or any(ch.isspace() for ch in cleaned_uid):
        raise AuthenticationError(
            code="AUTH_INVALID_TOKEN",
            message="User identifier format is invalid.",
        )
    return cleaned_uid
