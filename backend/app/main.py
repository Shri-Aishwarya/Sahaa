"""FastAPI application factory, startup schema initialization, and root endpoint."""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import Depends, FastAPI
from fastapi.middleware.cors import CORSMiddleware

from .api.deps import build_storage_bundle
from .api.v1.router import api_router
from .core.auth import ensure_auth_mode_allowed
from .core.config import Settings, get_settings
from .core.exceptions import register_exception_handlers
from .services.ai_provider import build_ai_provider
from .services.speech_to_text import build_speech_to_text
from .db.sqlite import SQLiteDatabase


def create_app(settings_override: Settings | None = None) -> FastAPI:
    """Create and configure the FastAPI application."""
    settings = settings_override or get_settings()
    ensure_auth_mode_allowed(settings)

    @asynccontextmanager
    async def lifespan(application: FastAPI) -> AsyncIterator[None]:
        db: SQLiteDatabase | None = getattr(application.state, "db", None)
        if db is not None:
            db.initialize()
        try:
            yield
        finally:
            if db is not None:
                db.close()

    application = FastAPI(
        title=settings.app_title,
        description=settings.app_description,
        version=settings.app_version,
        debug=settings.debug,
        lifespan=lifespan,
    )

    bundle = build_storage_bundle(settings)
    application.state.db = bundle.db
    application.state.user_repo = bundle.user_repo
    application.state.memory_repo = bundle.memory_repo
    application.state.transaction_factory = bundle.transaction_factory
    application.state.conversation_repo = bundle.conversation_repo
    application.state.ai_provider = build_ai_provider(settings)
    application.state.speech_to_text = build_speech_to_text(settings)

    register_exception_handlers(application)

    if settings.cors_allowed_origins:
        application.add_middleware(
            CORSMiddleware,
            allow_origins=settings.cors_allowed_origins,
            allow_credentials=False,
            allow_methods=["GET", "POST", "PATCH", "DELETE"],
            allow_headers=["Content-Type", "X-Dev-User-Id", "X-Request-ID"],
        )

    if settings_override is not None:
        application.dependency_overrides[get_settings] = lambda: settings_override

    @application.get("/", tags=["root"])
    async def root(
        current_settings: Settings = Depends(get_settings),
    ) -> dict[str, str]:
        """Return basic service welcome metadata."""
        return {
            "message": "Welcome to Sahaa!",
            "project": current_settings.project_name,
            "status": "running",
        }

    application.include_router(api_router, prefix=settings.api_v1_prefix)
    return application


app = create_app()
