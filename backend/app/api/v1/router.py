"""API v1 router registration."""

from fastapi import APIRouter

from .endpoints import conversations, health, memories, speech, users

api_router = APIRouter()
api_router.include_router(health.router, tags=["health"])
api_router.include_router(users.router, prefix="/users", tags=["users"])
api_router.include_router(memories.router, prefix="/memories", tags=["memories"])
api_router.include_router(conversations.router, prefix="/conversations", tags=["conversations"])
api_router.include_router(speech.router, prefix="/speech", tags=["speech"])
