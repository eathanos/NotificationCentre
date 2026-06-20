"""Configurable OpenAI-compatible client (PRD Feature 2).

The model and base_url are read from settings, so this can target OpenAI,
DeepSeek, or any OpenAI-compatible endpoint without code changes. All calls are
async with an explicit timeout, and failures are surfaced as ``AIEngineError``
so callers can present a sanitized message (PRD §4.3 fault isolation).
"""

from __future__ import annotations

from openai import AsyncOpenAI

from app.config import get_settings
from app.logging_config import get_logger

logger = get_logger(__name__)


class AIEngineError(RuntimeError):
    """Raised when the AI engine is unavailable or returns an error."""


_client: AsyncOpenAI | None = None


def _get_client() -> AsyncOpenAI:
    global _client
    if _client is None:
        settings = get_settings()
        if not settings.openai_api_key:
            raise AIEngineError("OPENAI_API_KEY is not configured.")
        _client = AsyncOpenAI(
            api_key=settings.openai_api_key,
            base_url=settings.openai_base_url or None,
            timeout=settings.http_timeout_seconds,
        )
    return _client


async def complete_chat(messages: list[dict]) -> str:
    """Send a chat completion request and return the assistant text.

    ``messages`` follows the OpenAI chat format; content may be a string or a
    list of multimodal parts (text + image_url data URLs).
    """
    import time

    settings = get_settings()
    client = _get_client()
    logger.info(
        "AI request model=%s messages=%d base_url=%s",
        settings.openai_model,
        len(messages),
        settings.openai_base_url or "default",
    )
    start = time.monotonic()
    try:
        response = await client.chat.completions.create(
            model=settings.openai_model,
            messages=messages,
        )
    except Exception as exc:  # noqa: BLE001 — wrap any SDK/transport error
        logger.warning("AI engine call failed: %s: %s", type(exc).__name__, exc)
        raise AIEngineError(str(exc)) from exc
    logger.info("AI response received in %.2fs", time.monotonic() - start)

    choice = response.choices[0] if response.choices else None
    content = choice.message.content if choice and choice.message else None
    if not content:
        raise AIEngineError("AI engine returned an empty response.")
    return content
