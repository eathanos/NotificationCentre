"""Telegram bot application factory and shared instance accessor.

The Core process builds a single python-telegram-bot ``Application`` and runs it
in long-polling mode inside the FastAPI lifespan. The notifier service sends
outbound messages through the same ``Bot`` instance.
"""

from __future__ import annotations

from telegram.ext import Application

from app.config import get_settings
from app.logging_config import get_logger

logger = get_logger(__name__)

_application: Application | None = None


def build_application() -> Application:
    """Build the PTB Application and register handlers. Idempotent."""
    global _application
    if _application is not None:
        return _application

    settings = get_settings()
    if not settings.telegram_bot_token:
        raise RuntimeError("TELEGRAM_BOT_TOKEN is not configured.")

    application = Application.builder().token(settings.telegram_bot_token).build()

    # Register handlers (imported here to avoid a circular import at module load).
    from app.bot.handlers import register_handlers

    register_handlers(application)

    _application = application
    logger.info("Telegram application built and handlers registered.")
    return application


def get_application() -> Application:
    """Return the built Application, raising if it hasn't been created yet."""
    if _application is None:
        raise RuntimeError("Telegram application has not been built.")
    return _application
