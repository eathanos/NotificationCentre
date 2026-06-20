"""Pydantic v2 request/response schemas.

Inbound HTTP payloads are strictly validated here (PRD §4.2). Message text is
capped at the configured Telegram-safe limit, and choices are bounded so a
single inline keyboard cannot grow unbounded.
"""

from __future__ import annotations

from typing import Annotated

from pydantic import BaseModel, Field, HttpUrl, field_validator

from app.config import get_settings
from app.models import NotificationStatus, ResponseType

_MAX_CHARS = get_settings().max_message_chars
_MAX_CHOICES = 10
_MAX_CHOICE_LEN = 64  # Telegram inline button text practical cap


class NotifyRequest(BaseModel):
    """Inbound payload for POST /api/v1/notify."""

    user_id: str = Field(
        ...,
        min_length=1,
        max_length=64,
        description="Target Telegram chat_id (numeric id as string).",
    )
    message: Annotated[str, Field(min_length=1, max_length=_MAX_CHARS)] = Field(
        ...,
        description=f"Notification text (max {_MAX_CHARS} chars).",
    )
    choices: list[Annotated[str, Field(min_length=1, max_length=_MAX_CHOICE_LEN)]] | None = Field(
        default=None,
        description="Optional inline keyboard button labels.",
    )
    webhook_url: HttpUrl | None = Field(
        default=None,
        description="Where to POST the user's response (button click or text reply).",
    )

    @field_validator("choices")
    @classmethod
    def _validate_choices(cls, v: list[str] | None) -> list[str] | None:
        if v is None:
            return v
        if len(v) > _MAX_CHOICES:
            raise ValueError(f"At most {_MAX_CHOICES} choices are allowed.")
        if len(v) != len({c.strip() for c in v}):
            raise ValueError("Choices must be unique.")
        return v


class NotifyResponse(BaseModel):
    tracking_id: str
    status: NotificationStatus


class NotificationView(BaseModel):
    """Read model for status/log endpoints (no internal db ids leaked)."""

    tracking_id: str
    user_id: str
    message: str
    choices: list[str] | None
    status: NotificationStatus
    response_type: ResponseType | None
    response_value: str | None
    created_at: str
    updated_at: str


class WebhookCallback(BaseModel):
    """Payload POSTed to the client's registered webhook_url on a user response."""

    tracking_id: str
    user_id: str
    response_type: ResponseType
    response_value: str
    original_message: str
