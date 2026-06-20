"""Core FastAPI application factory.

The FastAPI app and the Telegram bot (long polling) share one asyncio event
loop. The bot is started/stopped within the FastAPI lifespan so a single
``run_core.py`` process runs both. The MCP server is a separate process and is
NOT imported here (isolation boundary, PRD §3 Feature 3).
"""

from __future__ import annotations

from contextlib import asynccontextmanager

from fastapi import FastAPI

from app.api.routes import router
from app.bot.application import build_application
from app.config import get_settings
from app.db import dispose_db, init_db
from app.logging_config import get_logger

logger = get_logger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI):
    settings = get_settings()
    logger.info("Starting Notification Centre Core...")

    await init_db()

    application = build_application()
    # Start the bot + long polling within the running event loop.
    await application.initialize()
    await application.start()
    await application.updater.start_polling(drop_pending_updates=True)
    logger.info("Telegram long polling started (model=%s).", settings.openai_model)

    try:
        yield
    finally:
        logger.info("Shutting down Notification Centre Core...")
        if application.updater.running:
            await application.updater.stop()
        await application.stop()
        await application.shutdown()
        await dispose_db()
        logger.info("Shutdown complete.")


def create_app() -> FastAPI:
    app = FastAPI(
        title="Notification Centre & AI Gateway",
        version="0.1.0",
        lifespan=lifespan,
    )

    @app.middleware("http")
    async def access_log(request, call_next):
        response = await call_next(request)
        # Health checks are noisy; keep them at DEBUG.
        level = "debug" if request.url.path == "/healthz" else "info"
        getattr(logger, level)(
            "HTTP %s %s -> %s", request.method, request.url.path, response.status_code
        )
        return response

    app.include_router(router)
    return app


app = create_app()
