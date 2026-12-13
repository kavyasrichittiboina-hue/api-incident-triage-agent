"""FastAPI application factory and entry point."""

from __future__ import annotations

import logging

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.health import router as health_router
from app.api.investigations import router as investigations_router
from app.core.config import Settings, get_settings
from app.core.logging import configure_logging

logger = logging.getLogger(__name__)


def create_app(settings: Settings | None = None) -> FastAPI:
    """Build and configure the FastAPI application instance."""
    resolved_settings = settings or get_settings()
    configure_logging(resolved_settings.LOG_LEVEL)

    app = FastAPI(
        title=resolved_settings.APP_NAME,
        version="0.1.0",
        debug=resolved_settings.APP_DEBUG,
        docs_url="/docs" if resolved_settings.APP_ENV != "production" else None,
        redoc_url="/redoc" if resolved_settings.APP_ENV != "production" else None,
    )
    app.state.settings = resolved_settings

    if resolved_settings.CORS_ALLOWED_ORIGINS or resolved_settings.CORS_ALLOWED_ORIGIN_REGEX:
        app.add_middleware(
            CORSMiddleware,
            allow_origins=resolved_settings.CORS_ALLOWED_ORIGINS,
            allow_origin_regex=resolved_settings.CORS_ALLOWED_ORIGIN_REGEX,
            allow_credentials=False,
            allow_methods=["GET", "POST", "OPTIONS"],
            allow_headers=["Authorization", "Content-Type", "X-Investigation-Token"],
        )

    app.include_router(health_router)
    app.include_router(investigations_router)
    logger.info(
        "Initialized %s in %s mode",
        resolved_settings.APP_NAME,
        resolved_settings.APP_ENV,
    )
    return app


def get_app() -> FastAPI:
    """Factory entry point for ASGI servers (`uvicorn app.main:get_app --factory`)."""
    return create_app()
