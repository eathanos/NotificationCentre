"""Entrypoint for the standalone MCP server process.

Usage:
    python run_mcp.py

Transport is selected via MCP_TRANSPORT (stdio | sse | streamable-http).
This process talks to the Core API over HTTP only — it does not import the Core
runtime (FastAPI/Telegram), preserving the isolation boundary.
"""

from __future__ import annotations

from app.logging_config import configure_logging
from mcp_server.server import run


def main() -> None:
    configure_logging()
    run()


if __name__ == "__main__":
    main()
