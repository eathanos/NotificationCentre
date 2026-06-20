"""Tests for webhook delivery + exponential backoff (PRD §4.3)."""

from __future__ import annotations

import httpx
import pytest
import respx

from app.schemas import WebhookCallback
from app.services import webhook_dispatcher
from app.models import ResponseType

WEBHOOK_URL = "https://client.test/webhook"


def _callback() -> WebhookCallback:
    return WebhookCallback(
        tracking_id="abc123",
        user_id="555",
        response_type=ResponseType.BUTTON,
        response_value="Yes",
        original_message="Deploy?",
    )


@pytest.fixture(autouse=True)
def no_sleep(monkeypatch):
    """Make exponential backoff instant during tests."""
    async def _fast_sleep(_seconds):
        return None

    monkeypatch.setattr(webhook_dispatcher.asyncio, "sleep", _fast_sleep)


@respx.mock
async def test_delivers_on_2xx():
    route = respx.post(WEBHOOK_URL).mock(return_value=httpx.Response(200))
    ok = await webhook_dispatcher.deliver_response(_callback(), WEBHOOK_URL)
    assert ok is True
    assert route.call_count == 1


@respx.mock
async def test_retries_then_succeeds():
    route = respx.post(WEBHOOK_URL).mock(
        side_effect=[
            httpx.Response(500),
            httpx.Response(503),
            httpx.Response(200),
        ]
    )
    ok = await webhook_dispatcher.deliver_response(_callback(), WEBHOOK_URL)
    assert ok is True
    assert route.call_count == 3


@respx.mock
async def test_exhausts_retries_and_marks_failed(monkeypatch):
    # Default WEBHOOK_MAX_RETRIES=3 -> 4 total attempts.
    route = respx.post(WEBHOOK_URL).mock(return_value=httpx.Response(500))

    failed_marks = {}

    async def _fake_mark_failed_and_notify(cb):
        failed_marks["called"] = cb.tracking_id

    monkeypatch.setattr(
        webhook_dispatcher, "_mark_failed_and_notify", _fake_mark_failed_and_notify
    )

    ok = await webhook_dispatcher.deliver_response(_callback(), WEBHOOK_URL)
    assert ok is False
    assert route.call_count == 4
    assert failed_marks.get("called") == "abc123"
