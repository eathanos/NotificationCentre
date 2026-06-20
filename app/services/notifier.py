"""Notifier service: dispatches notifications to Telegram and records state.

Builds inline keyboards from ``choices``. Callback data is kept compact —
``"r:<tracking_id>:<choice_index>"`` — which fits comfortably inside Telegram's
64-byte callback_data limit (tracking_id is a 32-char uuid hex). The choice
*label* is looked up from the persisted record at click time, so long labels
never bloat callback_data.
"""

from __future__ import annotations

from telegram import InlineKeyboardButton, InlineKeyboardMarkup
from telegram.constants import ParseMode

from app.db import session_scope
from app.logging_config import get_logger
from app.models import NotificationStatus
from app.schemas import NotifyRequest
from app.services import tracking
from app.telegram_safe import safe_message

logger = get_logger(__name__)

CALLBACK_PREFIX = "r"


def build_callback_data(tracking_id: str, choice_index: int) -> str:
    return f"{CALLBACK_PREFIX}:{tracking_id}:{choice_index}"


def parse_callback_data(data: str) -> tuple[str, int] | None:
    """Parse ``r:<tracking_id>:<index>`` -> (tracking_id, index) or None."""
    parts = data.split(":")
    if len(parts) != 3 or parts[0] != CALLBACK_PREFIX:
        return None
    try:
        return parts[1], int(parts[2])
    except ValueError:
        return None


def _build_keyboard(tracking_id: str, choices: list[str]) -> InlineKeyboardMarkup:
    buttons = [
        [InlineKeyboardButton(text=label, callback_data=build_callback_data(tracking_id, idx))]
        for idx, label in enumerate(choices)
    ]
    return InlineKeyboardMarkup(buttons)


async def send_notification(request: NotifyRequest) -> tuple[str, NotificationStatus]:
    """Send a notification to Telegram and persist its tracking record.

    Returns ``(tracking_id, status)``. Raises on Telegram send failure so the
    API can surface a clean error.
    """
    from app.bot.application import get_application

    bot = get_application().bot

    tracking_id = tracking.new_tracking_id()
    chat_id = request.user_id
    webhook_url = str(request.webhook_url) if request.webhook_url else None

    # A response is expected only if there are buttons or a webhook to report to.
    expecting_response = bool(request.choices) or webhook_url is not None
    status = (
        NotificationStatus.AWAITING_RESPONSE
        if expecting_response
        else NotificationStatus.SENT
    )

    reply_markup = (
        _build_keyboard(tracking_id, request.choices) if request.choices else None
    )

    # Persist the record first (within a transaction), then send, then store the
    # message_id. If sending fails the transaction is rolled back by session_scope.
    async with session_scope() as session:
        await tracking.create_record(
            session,
            tracking_id=tracking_id,
            chat_id=chat_id,
            payload_text=request.message,
            choices=request.choices,
            webhook_url=webhook_url,
            status=status,
        )

        sent = await bot.send_message(
            chat_id=int(chat_id),
            text=safe_message(request.message),
            parse_mode=ParseMode.HTML,
            reply_markup=reply_markup,
        )

        await tracking.set_message_id(
            session, tracking_id=tracking_id, telegram_message_id=sent.message_id
        )

    logger.info(
        "Notification sent tracking_id=%s chat_id=%s message_id=%s status=%s",
        tracking_id,
        chat_id,
        sent.message_id,
        status.value,
    )
    return tracking_id, status
