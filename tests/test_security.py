"""Tests for X-API-Key authentication (PRD §4.4)."""

from __future__ import annotations

import pytest
from fastapi import HTTPException

from app.security import require_api_key


async def test_missing_key_raises_401():
    with pytest.raises(HTTPException) as exc:
        await require_api_key(x_api_key=None)
    assert exc.value.status_code == 401


async def test_wrong_key_raises_401():
    with pytest.raises(HTTPException) as exc:
        await require_api_key(x_api_key="not-the-key")
    assert exc.value.status_code == 401


async def test_correct_key_passes():
    # API_KEY is set to "test-api-key" in conftest.
    await require_api_key(x_api_key="test-api-key")  # should not raise
