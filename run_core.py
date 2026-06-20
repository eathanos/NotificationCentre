"""Entrypoint for the Core process: FastAPI HTTP API + Telegram bot (polling).

Usage:
    python run_core.py
"""

from __future__ import annotations

import uvicorn

from app.config import get_settings
from app.logging_config import configure_logging


def main() -> None:
    configure_logging()
    settings = get_settings()
    uvicorn.run(
        "app.main:app",
        host=settings.core_host,
        port=settings.core_port,
        # Single worker: the in-process bot + rate limiter are not multi-worker safe.
        workers=1,
        reload=False,
    )


if __name__ == "__main__":
    main()
