"""User authorization gate for bot interaction.

Only authorized chat IDs may interact with the bot (commands, alert button
clicks, replies, and /chat). Authorization is granted two ways:

1. **Allowlist** — chat IDs in ``Settings.authorized_chat_id_set`` (the owner's
   numeric Telegram ID) are always authorized, no passphrase needed.
2. **Passphrase** — any other chat that runs ``/authenticate <secret>`` with the
   correct ``AUTH_PASSWORD`` is persisted in the ``AuthorizedUser`` table and
   stays authorized across Core restarts.

All DB access for ``AuthorizedUser`` lives here — no raw SQL, ORM only.
"""

from __future__ import annotations

import hmac

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import get_settings
from app.db import session_scope
from app.logging_config import get_logger
from app.models import AuthorizedUser

logger = get_logger(__name__)


def is_allowlisted(chat_id: str) -> bool:
    """True if the chat_id is in the static .env allowlist (auto-authorized)."""
    return chat_id in get_settings().authorized_chat_id_set


async def _is_persisted(session: AsyncSession, chat_id: str) -> bool:
    result = await session.execute(
        select(AuthorizedUser).where(AuthorizedUser.chat_id == chat_id)
    )
    return result.scalar_one_or_none() is not None


async def is_authorized(chat_id: str) -> bool:
    """True if the chat_id is allowlisted or has passed /authenticate."""
    if is_allowlisted(chat_id):
        return True
    async with session_scope() as session:
        return await _is_persisted(session, chat_id)


async def authenticate(chat_id: str, secret: str) -> bool:
    """Validate the passphrase and persist the chat_id if it matches.

    Returns True on success (including when already authorized). Uses a
    constant-time comparison to avoid leaking the secret via timing.
    """
    settings = get_settings()

    if is_allowlisted(chat_id):
        return True  # already authorized; nothing to persist.

    configured = settings.auth_password
    if not configured or not hmac.compare_digest(secret, configured):
        logger.info("Failed /authenticate attempt for chat_id=%s", chat_id)
        return False

    async with session_scope() as session:
        if not await _is_persisted(session, chat_id):
            session.add(AuthorizedUser(chat_id=chat_id))
            logger.info("Authorized new chat_id=%s via passphrase", chat_id)
    return True
