"""AI companion (`/chat`) — Pillar 2.

Per-chat conversational mode with sliding-window memory persisted in ``ChatTurn``.
Handles text and images (validated MIME + size, converted to base64 data URLs).
On any AI engine failure a sanitized message is returned (PRD §4.3); no traces
are exposed.
"""

from __future__ import annotations

import base64

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai.openai_client import AIEngineError, complete_chat
from app.config import get_settings
from app.db import session_scope
from app.logging_config import get_logger
from app.models import ChatTurn

logger = get_logger(__name__)

AI_UNAVAILABLE_MESSAGE = (
    "The AI engine is temporarily unresponsive. Please retry shortly."
)

_SYSTEM_PROMPT = (
    "You are a helpful, concise assistant embedded in a Telegram notification "
    "gateway. Keep replies clear and to the point."
)

# In-memory set of chat_ids currently in /chat mode (per Core process).
_active_sessions: set[str] = set()


def activate(chat_id: str) -> None:
    _active_sessions.add(chat_id)


def deactivate(chat_id: str) -> None:
    _active_sessions.discard(chat_id)


def is_active(chat_id: str) -> bool:
    return chat_id in _active_sessions


async def _load_history(session: AsyncSession, chat_id: str) -> list[ChatTurn]:
    window = get_settings().chat_history_window
    result = await session.execute(
        select(ChatTurn)
        .where(ChatTurn.chat_id == chat_id)
        .order_by(ChatTurn.created_at.desc())
        .limit(window)
    )
    turns = list(result.scalars().all())
    turns.reverse()  # chronological order
    return turns


async def _save_turn(session: AsyncSession, chat_id: str, role: str, content: str) -> None:
    session.add(ChatTurn(chat_id=chat_id, role=role, content=content))


def build_image_part(raw: bytes, mime_type: str) -> dict:
    """Build an OpenAI multimodal image part from raw bytes (base64 data URL)."""
    b64 = base64.b64encode(raw).decode("ascii")
    return {
        "type": "image_url",
        "image_url": {"url": f"data:{mime_type};base64,{b64}"},
    }


def validate_image(size_bytes: int, mime_type: str) -> str | None:
    """Return an error message if the image is rejected, else None (PRD §4.2)."""
    settings = get_settings()
    if mime_type not in settings.allowed_image_mime_types:
        allowed = ", ".join(sorted(settings.allowed_image_mime_types))
        return f"Unsupported image type. Allowed: {allowed}."
    if size_bytes > settings.max_media_bytes:
        mb = settings.max_media_bytes // (1024 * 1024)
        return f"Image too large. Maximum size is {mb} MB."
    return None


async def handle_message(
    chat_id: str,
    text: str | None,
    image_part: dict | None = None,
) -> str:
    """Process one companion turn; return the assistant's reply text.

    Persists user and assistant turns. On AI failure returns the sanitized
    unavailable message without raising.
    """
    settings = get_settings()
    user_text = text or ("[image]" if image_part else "")

    try:
        async with session_scope() as session:
            history = await _load_history(session, chat_id)

        messages: list[dict] = [{"role": "system", "content": _SYSTEM_PROMPT}]
        for turn in history:
            messages.append({"role": turn.role, "content": turn.content})

        # Current user turn (multimodal if an image is attached and vision is on).
        if image_part is not None and settings.openai_vision_enabled:
            parts: list[dict] = []
            if text:
                parts.append({"type": "text", "text": text})
            parts.append(image_part)
            messages.append({"role": "user", "content": parts})
        else:
            messages.append({"role": "user", "content": user_text})

        reply = await complete_chat(messages)

        # Persist both turns (store the textual representation for the user turn).
        async with session_scope() as session:
            await _save_turn(session, chat_id, "user", user_text)
            await _save_turn(session, chat_id, "assistant", reply)

        return reply
    except AIEngineError:
        logger.warning("AI engine unavailable for chat_id=%s", chat_id)
        return AI_UNAVAILABLE_MESSAGE
    except Exception:  # noqa: BLE001 — never leak traces to the user
        logger.exception("Unexpected error in /chat handler for chat_id=%s", chat_id)
        return AI_UNAVAILABLE_MESSAGE
