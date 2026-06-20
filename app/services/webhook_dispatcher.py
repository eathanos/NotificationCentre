"""Outbound webhook delivery with exponential-backoff retries (PRD §4.3).

When a user responds (button click or text reply), the response payload is
POSTed to the originating client's ``webhook_url``. On non-2xx responses or
timeouts we retry up to ``WEBHOOK_MAX_RETRIES`` times with a 2^n second delay.
If all attempts are exhausted, the record is marked DELIVERY_FAILED and the
user is informed in Telegram of the sync failure.
"""

from __future__ import annotations

import asyncio

import httpx

from app.config import get_settings
from app.db import session_scope
from app.logging_config import get_logger
from app.models import NotificationStatus
from app.schemas import WebhookCallback
from app.services import tracking

logger = get_logger(__name__)


async def deliver_response(callback: WebhookCallback, webhook_url: str) -> bool:
    """Attempt delivery with retries. Returns True on success, False if exhausted.

    On exhaustion, marks the record DELIVERY_FAILED and notifies the user.
    """
    settings = get_settings()
    max_retries = settings.webhook_max_retries
    timeout = settings.http_timeout_seconds
    payload = callback.model_dump(mode="json")

    last_error: str = "unknown error"
    # Total attempts = 1 initial + max_retries retries.
    for attempt in range(max_retries + 1):
        try:
            async with httpx.AsyncClient(timeout=timeout) as client:
                resp = await client.post(webhook_url, json=payload)
            if 200 <= resp.status_code < 300:
                logger.info(
                    "Webhook delivered for tracking_id=%s (attempt %d, status %d)",
                    callback.tracking_id,
                    attempt + 1,
                    resp.status_code,
                )
                return True
            last_error = f"HTTP {resp.status_code}"
            logger.warning(
                "Webhook non-2xx for tracking_id=%s: %s (attempt %d/%d)",
                callback.tracking_id,
                last_error,
                attempt + 1,
                max_retries + 1,
            )
        except (httpx.HTTPError, asyncio.TimeoutError) as exc:
            last_error = type(exc).__name__
            logger.warning(
                "Webhook delivery error for tracking_id=%s: %s (attempt %d/%d)",
                callback.tracking_id,
                last_error,
                attempt + 1,
                max_retries + 1,
            )

        # Back off before the next attempt (no sleep after the final attempt).
        if attempt < max_retries:
            delay = 2 ** (attempt + 1)  # 2, 4, 8, ... seconds
            await asyncio.sleep(delay)

    # All attempts exhausted.
    logger.error(
        "Webhook delivery exhausted for tracking_id=%s (last error: %s)",
        callback.tracking_id,
        last_error,
    )
    await _mark_failed_and_notify(callback)
    return False


async def _mark_failed_and_notify(callback: WebhookCallback) -> None:
    async with session_scope() as session:
        await tracking.mark_status(
            session,
            tracking_id=callback.tracking_id,
            status=NotificationStatus.DELIVERY_FAILED,
        )

    # Best-effort user notification; never raise from the failure path.
    try:
        from app.bot.application import get_application

        bot = get_application().bot
        await bot.send_message(
            chat_id=int(callback.user_id),
            text=(
                "⚠️ We received your response, but couldn't sync it back to the "
                "originating system. The team has been notified."
            ),
        )
    except Exception:  # noqa: BLE001 — purely best-effort; do not propagate
        logger.exception("Failed to notify user of DELIVERY_FAILED state.")
