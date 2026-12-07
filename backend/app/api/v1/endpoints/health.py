"""Health check endpoint for API v1."""

from fastapi import APIRouter, Depends

from ....core.config import Settings, get_settings

router = APIRouter()


@router.get("/health")
async def health_check(settings: Settings = Depends(get_settings)) -> dict[str, str]:
    """Return service liveness status."""
    return {
        "status": "ok",
        "service": settings.service_name,
        "version": settings.app_version,
    }
