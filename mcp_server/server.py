"""Standalone MCP server exposing the Notification Centre as MCP tools.

Runs as an isolated process (PRD §3 Feature 3). Each tool is a thin wrapper over
the Core REST API via ``core_client``. Transport (stdio | sse | streamable-http)
is selected from settings.

Built on the MCP Python SDK's FastMCP (mcp >= 1.2; the SDK is migrating the
class to ``MCPServer`` — this targets the ``FastMCP`` name present in current
releases, verified against mcp 1.28.x at build time).
"""

from __future__ import annotations

from mcp.server.fastmcp import FastMCP

from app.config import get_settings
from app.logging_config import get_logger
from mcp_server import core_client

logger = get_logger(__name__)

settings = get_settings()

mcp = FastMCP(
    "Notification Centre Gateway",
    instructions=(
        "Tools to dispatch Telegram notifications through the Notification Centre "
        "gateway and to query the status of two-way responses."
    ),
    host=settings.mcp_host,
    port=settings.mcp_port,
)


@mcp.tool()
async def send_system_notification(
    user_id: str, message: str, choices: list[str] | None = None
) -> dict:
    """Dispatch a notification to a specific Telegram recipient.

    Args:
        user_id: Target Telegram chat id (as a string).
        message: Notification text (max 4000 characters).
        choices: Optional list of inline-button labels for a quick reply.

    Returns:
        A dict with ``tracking_id`` and ``status`` for later polling.
    """
    try:
        return await core_client.send_notification(user_id, message, choices)
    except core_client.CoreClientError as exc:
        return {"error": str(exc)}


@mcp.tool()
async def poll_user_feedback(tracking_id: str) -> dict:
    """Query the resolution status of a two-way notification lifecycle.

    Args:
        tracking_id: The id returned by ``send_system_notification``.

    Returns:
        The notification record including ``status``, ``response_type`` and
        ``response_value`` (if the user has responded).
    """
    try:
        return await core_client.get_feedback(tracking_id)
    except core_client.CoreClientError as exc:
        return {"error": str(exc)}


@mcp.tool()
async def retrieve_alert_logs(user_id: str, limit: int = 20) -> list[dict]:
    """Retrieve recent notification dispatch logs for a user.

    Args:
        user_id: Telegram chat id (as a string).
        limit: Maximum number of records to return (1-100).

    Returns:
        A list of recent notification records (most recent first).
    """
    try:
        return await core_client.get_logs(user_id, limit)
    except core_client.CoreClientError as exc:
        return [{"error": str(exc)}]


def run() -> None:
    transport = settings.mcp_transport.lower()
    if transport not in {"stdio", "sse", "streamable-http"}:
        raise ValueError(f"Unsupported MCP_TRANSPORT: {settings.mcp_transport}")
    logger.info("Starting MCP server (transport=%s)...", transport)
    mcp.run(transport=transport)
