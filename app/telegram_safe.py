"""Telegram-bound text safety helpers (PRD §4.4 Format Escaping).

All text sent to Telegram with ``ParseMode.HTML`` is HTML-entity escaped to
prevent formatting injection / rendering failures, and truncated to the
configured maximum length.
"""

from __future__ import annotations

import html

from app.config import get_settings


def escape_html(text: str) -> str:
    """Escape HTML entities so user/content text renders literally in Telegram.

    ``quote=False`` keeps single/double quotes readable; Telegram's HTML parser
    only requires ``&``, ``<`` and ``>`` to be escaped.
    """
    return html.escape(text, quote=False)


def clamp_length(text: str, limit: int | None = None) -> str:
    """Truncate text to the Telegram-safe message limit, with an ellipsis."""
    limit = limit or get_settings().max_message_chars
    if len(text) <= limit:
        return text
    return text[: max(0, limit - 1)] + "…"


def safe_message(text: str) -> str:
    """Escape then clamp text for safe delivery to Telegram."""
    return escape_html(clamp_length(text))
