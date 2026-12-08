"""Authentication dependency for local development without cloud auth.

DEVELOPMENT ONLY. `X-Dev-User-Id` is not authentication: the server trusts
whatever user ID the caller sends, so any caller can act as any user. The app
refuses to start with this mode outside the environments listed in
`DEV_AUTH_ALLOWED_ENVIRONMENTS`. Real identity verification (planned: Firebase
ID tokens) is not implemented.
"""

from fastapi import Depends
from fastapi.security import APIKeyHeader

from .config import Settings, get_settings
from .exceptions import AuthenticationError

DEV_AUTH_ALLOWED_ENVIRONMENTS = frozenset({"development", "test"})

dev_user_header = APIKeyHeader(
    name="X-Dev-User-Id",
    scheme_name="DevUserHeader",
    description=(
        "DEVELOPMENT ONLY. Unverified user identifier trusted as-is; "
        "not a security mechanism."
    ),
    auto_error=False,
)


def ensure_auth_mode_allowed(settings: Settings) -> None:
    """Refuse to build the app with development auth outside development/test."""
    if (
        settings.auth_mode == "dev_header"
        and settings.environment.strip().lower() not in DEV_AUTH_ALLOWED_ENVIRONMENTS
    ):
        raise RuntimeError(
            "SAHAA_AUTH_MODE=dev_header trusts an unverified X-Dev-User-Id header and is "
            f"allowed only when SAHAA_ENVIRONMENT is one of "
            f"{sorted(DEV_AUTH_ALLOWED_ENVIRONMENTS)}; got {settings.environment!r}. "
            "No production authentication mode is implemented yet."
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
