"""User profile endpoints for API v1."""

from fastapi import APIRouter, Depends, Response, status

from ....core.auth import get_current_user_id
from ....models.user import (
    UserBootstrapRequest,
    UserProfile,
    UserProfileUpdateRequest,
)
from ....services.user_service import UserService
from ...deps import get_user_service

router = APIRouter()


@router.post("/bootstrap", response_model=UserProfile)
async def bootstrap_user(
    payload: UserBootstrapRequest,
    response: Response,
    uid: str = Depends(get_current_user_id),
    user_service: UserService = Depends(get_user_service),
) -> UserProfile:
    """Initialize or fetch the authenticated user's profile."""
    profile, created = user_service.bootstrap_user(uid, payload)
    response.status_code = status.HTTP_201_CREATED if created else status.HTTP_200_OK
    return profile


@router.get("/me", response_model=UserProfile)
async def get_my_profile(
    uid: str = Depends(get_current_user_id),
    user_service: UserService = Depends(get_user_service),
) -> UserProfile:
    """Return the authenticated user's profile."""
    return user_service.get_profile(uid)


@router.patch("/me", response_model=UserProfile)
async def update_my_profile(
    payload: UserProfileUpdateRequest,
    uid: str = Depends(get_current_user_id),
    user_service: UserService = Depends(get_user_service),
) -> UserProfile:
    """Update preferences for the authenticated user."""
    return user_service.update_profile(uid, payload)


@router.delete("/me", status_code=status.HTTP_204_NO_CONTENT)
async def delete_my_profile(
    uid: str = Depends(get_current_user_id),
    user_service: UserService = Depends(get_user_service),
) -> None:
    """Delete the authenticated user's profile and owned memories."""
    user_service.delete_profile(uid)
