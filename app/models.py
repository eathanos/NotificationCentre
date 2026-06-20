"""Database models (SQLModel / async SQLAlchemy).

All persistence flows through these ORM models — raw f-string SQL is forbidden
(PRD §4.2 SQL injection shield).
"""

from __future__ import annotations

import enum
from datetime import datetime, timezone

from sqlalchemy import Column, DateTime
from sqlmodel import JSON, Field, SQLModel


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


class NotificationStatus(str, enum.Enum):
    """Lifecycle of an outbound notification and its 2-way response."""

    SENT = "SENT"  # delivered, no response expected
    AWAITING_RESPONSE = "AWAITING_RESPONSE"  # delivered, expecting button/text reply
    RESPONDED = "RESPONDED"  # user replied (button or text)
    DELIVERY_FAILED = "DELIVERY_FAILED"  # webhook delivery exhausted retries


class ResponseType(str, enum.Enum):
    BUTTON = "button"
    TEXT = "text"


class NotificationRecord(SQLModel, table=True):
    """State map linking a tracking_id, Telegram message_id, and webhook_url."""

    __tablename__ = "notification_records"

    id: int | None = Field(default=None, primary_key=True)
    tracking_id: str = Field(index=True, unique=True)
    chat_id: str = Field(index=True)

    telegram_message_id: int | None = Field(default=None, index=True)
    webhook_url: str | None = Field(default=None)

    payload_text: str = Field()
    choices: list[str] | None = Field(default=None, sa_column=Column(JSON))

    status: NotificationStatus = Field(default=NotificationStatus.SENT, index=True)
    response_type: ResponseType | None = Field(default=None)
    response_value: str | None = Field(default=None)

    created_at: datetime = Field(
        default_factory=_utcnow,
        sa_column=Column(DateTime(timezone=True)),
    )
    updated_at: datetime = Field(
        default_factory=_utcnow,
        sa_column=Column(DateTime(timezone=True)),
    )


class AuthorizedUser(SQLModel, table=True):
    """A chat_id that has authenticated and may interact with the bot.

    Chat IDs in ``Settings.authorized_chat_id_set`` are authorized implicitly;
    this table records anyone who passed the ``/authenticate`` passphrase flow,
    so authorization survives Core restarts.
    """

    __tablename__ = "authorized_users"

    id: int | None = Field(default=None, primary_key=True)
    chat_id: str = Field(index=True, unique=True)
    created_at: datetime = Field(
        default_factory=_utcnow,
        sa_column=Column(DateTime(timezone=True)),
    )


class ChatTurn(SQLModel, table=True):
    """A single turn in a /chat companion conversation (sliding-window memory)."""

    __tablename__ = "chat_turns"

    id: int | None = Field(default=None, primary_key=True)
    chat_id: str = Field(index=True)
    role: str = Field()  # "user" | "assistant" | "system"
    content: str = Field()
    created_at: datetime = Field(
        default_factory=_utcnow,
        sa_column=Column(DateTime(timezone=True)),
    )
