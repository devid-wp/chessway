"""FastAPI application entry point."""

import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.v1.router import api_router
from app.core.config import get_settings
from app.core.errors import install_error_handlers
from app.db import models as _models  # noqa: F401  (registers every ORM model)
from app.db.session import engine
from app.modules.analysis.service import get_analysis_manager, shutdown_analysis_manager
from app.modules.chesscom.service import get_import_manager, shutdown_import_manager

logger = logging.getLogger(__name__)


async def _recover_background_work() -> None:
    """Resume interrupted Chess.com imports and close out orphaned analyses.

    Best effort: the backend also starts without a database (`make backend-lite`).
    """
    settings = get_settings()
    try:
        await get_analysis_manager().fail_orphaned()
        if settings.chesscom_resume_on_startup:
            await get_import_manager().resume_interrupted()
    except Exception as exc:
        logger.warning("Skipped background-work recovery: %s", exc)


@asynccontextmanager
async def lifespan(_: FastAPI) -> AsyncIterator[None]:
    if get_settings().environment != "test":
        await _recover_background_work()
    yield
    await shutdown_import_manager()
    await shutdown_analysis_manager()
    await engine.dispose()


def create_app() -> FastAPI:
    settings = get_settings()
    app = FastAPI(
        title=settings.app_name,
        version=settings.app_version,
        debug=settings.debug,
        openapi_url=f"{settings.api_v1_prefix}/openapi.json",
        docs_url=f"{settings.api_v1_prefix}/docs",
        redoc_url=None,
        lifespan=lifespan,
    )
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )
    install_error_handlers(app)
    app.include_router(api_router, prefix=settings.api_v1_prefix)
    return app


app = create_app()
