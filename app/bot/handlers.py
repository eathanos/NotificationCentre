"""Telegram update handlers — the 2-way communication core (PRD Feature 1 & 2).

Handlers:
- /start, /chat, /endchat commands.
- CallbackQueryHandler: a user clicks an inline button -> map to the source
  record -> mark RESPONDED -> dispatch the choice to the client webhook.
- Reply handler: a user uses Telegram's native *Reply* on an alert -> resolve
  the parent message -> mark RESPONDED -> dispatch the raw text to the webhook.
- Chat handler: while /chat mode is active, route text/photos to the AI companion.

Webhook delivery is fired as a background asyncio task so the handler returns
quickly (the dispatcher owns retries/backoff).
"""

from __future__ import annotations

import asyncio

from telegram import Update
from telegram.constants import ParseMode
from telegram.ext import (
    Application,
    CallbackQueryHandler,
    CommandHandler,
    ContextTypes,
    MessageHandler,
    filters,
)

from app.bot import chat as companion
from app.config import get_settings
from app.db import session_scope
from app.logging_config import get_logger
from app.models import NotificationRecord, ResponseType
from app.schemas import WebhookCallback
from app.services import auth, notifier, tracking
from app.services.webhook_dispatcher import deliver_response
from app.telegram_safe import safe_message

logger = get_logger(__name__)

_UNAUTHORIZED_MESSAGE = (
    "🔒 This bot is private. Send /authenticate &lt;password&gt; to gain access."
)


# ── Authorization gate ───────────────────────────────────────────────────────
async def _ensure_authorized(update: Update) -> bool:
    """Return True if the update's chat is authorized; else reject and return False.

    The rejection is best-effort: callback queries get an alert, messages get a
    reply. Any chat not in the allowlist and not previously authenticated is
    blocked from every interaction.
    """
    chat = update.effective_chat
    if chat is None:
        return False
    if await auth.is_authorized(str(chat.id)):
        return True

    logger.info("Blocked unauthorized interaction from chat_id=%s", chat.id)
    if update.callback_query is not None:
        await update.callback_query.answer(
            text="This bot is private. Send /authenticate <password> first.",
            show_alert=True,
        )
    elif update.message is not None:
        await update.message.reply_text(
            _UNAUTHORIZED_MESSAGE, parse_mode=ParseMode.HTML
        )
    return False


# ── Commands ─────────────────────────────────────────────────────────────────
async def cmd_authenticate(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """`/authenticate <password>` — grant this chat access via the passphrase."""
    if update.message is None or update.effective_chat is None:
        return
    chat_id = str(update.effective_chat.id)

    if await auth.is_authorized(chat_id):
        await update.message.reply_text("✅ You're already authenticated.")
        return

    secret = " ".join(context.args) if context.args else ""
    if not secret:
        await update.message.reply_text(
            "Usage: /authenticate <password>", parse_mode=ParseMode.HTML
        )
        return

    if await auth.authenticate(chat_id, secret):
        await update.message.reply_text(
            "✅ Authenticated. You can now use the bot and /chat."
        )
    else:
        await update.message.reply_text("❌ Incorrect password.")


async def cmd_start(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not await _ensure_authorized(update):
        return
    if update.message is None:
        return
    await update.message.reply_text(
        "👋 Welcome to the Notification Centre.\n\n"
        "• You'll receive alerts here and can reply by tapping buttons or using "
        "Telegram's Reply on a message.\n"
        "• Send /chat to talk to the AI companion, /endchat to leave chat mode.\n"
        "• This bot is private; /authenticate is required if you're not the owner."
    )


async def cmd_chat(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not await _ensure_authorized(update):
        return
    if update.message is None or update.effective_chat is None:
        return
    chat_id = str(update.effective_chat.id)
    companion.activate(chat_id)
    logger.info("Chat mode activated for chat_id=%s", chat_id)
    await update.message.reply_text(
        "🤖 Chat mode is on. Send a message or an image. Use /endchat to stop."
    )


async def cmd_endchat(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not await _ensure_authorized(update):
        return
    if update.message is None or update.effective_chat is None:
        return
    chat_id = str(update.effective_chat.id)
    companion.deactivate(chat_id)
    logger.info("Chat mode deactivated for chat_id=%s", chat_id)
    await update.message.reply_text("✅ Chat mode is off.")


# ── Button responses (CallbackQuery) ─────────────────────────────────────────
async def on_callback_query(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    query = update.callback_query
    if query is None or query.data is None:
        return
    if not await _ensure_authorized(update):
        return

    parsed = notifier.parse_callback_data(query.data)
    if parsed is None:
        logger.info("Ignoring unrecognized callback_data: %r", query.data)
        await query.answer()
        return
    tracking_id, choice_index = parsed
    logger.info(
        "Button click received tracking_id=%s choice_index=%s", tracking_id, choice_index
    )

    async with session_scope() as session:
        record = await tracking.get_by_tracking_id(session, tracking_id)
        if record is None or record.choices is None:
            await query.answer(text="This option is no longer available.", show_alert=False)
            return
        if not (0 <= choice_index < len(record.choices)):
            await query.answer(text="Invalid option.", show_alert=False)
            return

        choice_value = record.choices[choice_index]
        await tracking.record_response(
            session,
            tracking_id=tracking_id,
            response_type=ResponseType.BUTTON,
            response_value=choice_value,
        )
        callback, webhook_url = _build_callback(record, ResponseType.BUTTON, choice_value)

    # Acknowledge to the user and reflect the choice in the message.
    await query.answer()
    try:
        await query.edit_message_text(
            text=f"{safe_message(record.payload_text)}\n\n✅ You chose: "
            f"<b>{safe_message(choice_value)}</b>",
            parse_mode=ParseMode.HTML,
        )
    except Exception:  # noqa: BLE001 — editing is best-effort
        logger.debug("Could not edit message after callback (non-fatal).")

    logger.info(
        "Button response recorded tracking_id=%s choice=%r -> RESPONDED", tracking_id, choice_value
    )
    _dispatch_webhook(callback, webhook_url)


# ── Text replies & chat messages ─────────────────────────────────────────────
async def on_message(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Route a non-command message.

    Priority:
    1. Reply to a tracked alert -> 2-way text continuity (always, even in chat mode).
    2. Otherwise, if chat mode is active -> AI companion.
    3. Otherwise ignore (no active context).
    """
    message = update.message
    chat = update.effective_chat
    if message is None or chat is None:
        return
    if not await _ensure_authorized(update):
        return
    chat_id = str(chat.id)

    # 1. Native reply to a tracked alert?
    if message.reply_to_message is not None:
        handled = await _handle_reply_to_alert(chat_id, message)
        if handled:
            return

    # 2. Companion chat mode.
    if companion.is_active(chat_id):
        await _handle_chat_message(chat_id, message, context)
        return

    # 3. No context — gentle hint.
    await message.reply_text("Send /chat to talk to the AI companion, or /start for help.")


async def _handle_reply_to_alert(chat_id: str, message) -> bool:
    parent_id = message.reply_to_message.message_id
    text = message.text or message.caption
    if not text:
        return False

    async with session_scope() as session:
        record = await tracking.get_by_chat_and_message(
            session, chat_id=chat_id, telegram_message_id=parent_id
        )
        if record is None:
            logger.info(
                "Reply to non-tracked message_id=%s in chat_id=%s — ignoring for 2-way",
                parent_id,
                chat_id,
            )
            return False  # not a tracked alert; let other routing handle it
        await tracking.record_response(
            session,
            tracking_id=record.tracking_id,
            response_type=ResponseType.TEXT,
            response_value=text,
        )
        callback, webhook_url = _build_callback(record, ResponseType.TEXT, text)

    logger.info(
        "Text reply received tracking_id=%s (len=%d) -> RESPONDED",
        record.tracking_id,
        len(text),
    )
    await message.reply_text("✅ Your reply has been recorded.")
    _dispatch_webhook(callback, webhook_url)
    return True


async def _handle_chat_message(chat_id: str, message, context: ContextTypes.DEFAULT_TYPE) -> None:
    image_part = None
    text = message.text or message.caption

    if message.photo:
        image_part, error = await _extract_photo(message, context)
        if error:
            await message.reply_text(error)
            return

    if not text and image_part is None:
        await message.reply_text("Please send text or a supported image.")
        return

    logger.info(
        "Routing chat message to AI chat_id=%s has_image=%s text_len=%d",
        chat_id,
        image_part is not None,
        len(text or ""),
    )
    reply = await companion.handle_message(chat_id, text, image_part)
    await message.reply_text(safe_message(reply), parse_mode=ParseMode.HTML)


async def _extract_photo(message, context: ContextTypes.DEFAULT_TYPE) -> tuple[dict | None, str | None]:
    """Download the largest photo size, validate, and build a multimodal part."""
    settings = get_settings()
    photo = message.photo[-1]  # largest available size

    # Pre-check declared size against the cap before downloading.
    if photo.file_size and photo.file_size > settings.max_media_bytes:
        mb = settings.max_media_bytes // (1024 * 1024)
        return None, f"Image too large. Maximum size is {mb} MB."

    tg_file = await context.bot.get_file(photo.file_id)
    raw = bytes(await tg_file.download_as_bytearray())

    # Telegram photos are JPEG; validate size + assume image/jpeg MIME.
    mime_type = "image/jpeg"
    error = companion.validate_image(len(raw), mime_type)
    if error:
        return None, error
    return companion.build_image_part(raw, mime_type), None


# ── Helpers ──────────────────────────────────────────────────────────────────
def _build_callback(
    record: NotificationRecord, response_type: ResponseType, value: str
) -> tuple[WebhookCallback, str | None]:
    callback = WebhookCallback(
        tracking_id=record.tracking_id,
        user_id=record.chat_id,
        response_type=response_type,
        response_value=value,
        original_message=record.payload_text,
    )
    return callback, record.webhook_url


def _dispatch_webhook(callback: WebhookCallback, webhook_url: str | None) -> None:
    """Fire-and-forget webhook delivery (dispatcher owns retries/backoff)."""
    if not webhook_url:
        return
    asyncio.create_task(deliver_response(callback, webhook_url))


# ── Registration ─────────────────────────────────────────────────────────────
def register_handlers(application: Application) -> None:
    application.add_handler(CommandHandler("authenticate", cmd_authenticate))
    application.add_handler(CommandHandler("start", cmd_start))
    application.add_handler(CommandHandler("chat", cmd_chat))
    application.add_handler(CommandHandler("endchat", cmd_endchat))
    application.add_handler(CallbackQueryHandler(on_callback_query))
    # Any non-command text or photo message.
    application.add_handler(
        MessageHandler(
            (filters.TEXT & ~filters.COMMAND) | filters.PHOTO,
            on_message,
        )
    )
