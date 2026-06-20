"""API key authentication for the Core HTTP API (PRD §4.4).

Every /api/v1 route depends on ``require_api_key``. A missing or incorrect
``X-API-Key`` header yields a 401. Comparison is constant-time.
"""

from __future__ import annotations

import secrets

from fastapi import Header, HTTPException, status

from app.config import get_settings

_API_KEY_HEADER = "X-API-Key"


async def require_api_key(
    x_api_key: str | None = Header(default=None, alias=_API_KEY_HEADER),
) -> None:
    """FastAPI dependency enforcing X-API-Key. Raises 401 on failure."""
    expected = get_settings().api_key
    if not expected:
        # Misconfiguration: refuse all requests rather than allow open access.
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="API key is not configured on the server.",
        )
    if not x_api_key or not secrets.compare_digest(x_api_key, expected):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or missing API key.",
            headers={"WWW-Authenticate": _API_KEY_HEADER},
        )
