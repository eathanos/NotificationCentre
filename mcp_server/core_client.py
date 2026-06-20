"""Thin HTTP client the MCP server uses to reach the Core API.

This preserves the isolation boundary (PRD §3 Feature 3): the MCP process never
imports the Core runtime — it only speaks HTTP to the Core REST API, carrying
the shared ``X-API-Key``.
"""

from __future__ import annotations

import httpx

from app.config import get_settings


class CoreClientError(RuntimeError):
    """Raised when the Core API call fails."""


def _headers() -> dict[str, str]:
    return {"X-API-Key": get_settings().api_key}


def _base_url() -> str:
    return get_settings().mcp_core_base_url.rstrip("/")


def _timeout() -> float:
    return get_settings().http_timeout_seconds


async def send_notification(
    user_id: str, message: str, choices: list[str] | None
) -> dict:
    payload: dict = {"user_id": user_id, "message": message}
    if choices:
        payload["choices"] = choices
    return await _post("/api/v1/notify", payload)


async def get_feedback(tracking_id: str) -> dict:
    return await _get(f"/api/v1/notifications/{tracking_id}")


async def get_logs(user_id: str, limit: int) -> list[dict]:
    result = await _get("/api/v1/notifications", params={"user_id": user_id, "limit": limit})
    return result if isinstance(result, list) else []


async def _post(path: str, json: dict) -> dict:
    async with httpx.AsyncClient(timeout=_timeout()) as client:
        try:
            resp = await client.post(_base_url() + path, json=json, headers=_headers())
            resp.raise_for_status()
        except httpx.HTTPStatusError as exc:
            raise CoreClientError(
                f"Core API returned {exc.response.status_code}: {exc.response.text}"
            ) from exc
        except httpx.HTTPError as exc:
            raise CoreClientError(f"Core API request failed: {type(exc).__name__}") from exc
    return resp.json()


async def _get(path: str, params: dict | None = None):
    async with httpx.AsyncClient(timeout=_timeout()) as client:
        try:
            resp = await client.get(_base_url() + path, params=params, headers=_headers())
            resp.raise_for_status()
        except httpx.HTTPStatusError as exc:
            raise CoreClientError(
                f"Core API returned {exc.response.status_code}: {exc.response.text}"
            ) from exc
        except httpx.HTTPError as exc:
            raise CoreClientError(f"Core API request failed: {type(exc).__name__}") from exc
    return resp.json()
