"""Tracking store: the state map between tracking_id, Telegram message_id, and
the originating client's webhook_url (PRD Feature 1 "State Tracking").

All reads/writes go through the async ORM — no raw SQL.
"""

from __future__ import annotations

import uuid
from datetime import datetime, timezone

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import NotificationRecord, NotificationStatus, ResponseType


def new_tracking_id() -> str:
    return uuid.uuid4().hex


async def create_record(
    session: AsyncSession,
    *,
    tracking_id: str,
    chat_id: str,
    payload_text: str,
    choices: list[str] | None,
    webhook_url: str | None,
    status: NotificationStatus,
) -> NotificationRecord:
    record = NotificationRecord(
        tracking_id=tracking_id,
        chat_id=chat_id,
        payload_text=payload_text,
        choices=choices,
        webhook_url=webhook_url,
        status=status,
    )
    session.add(record)
    await session.flush()  # populate record.id without ending the transaction
    return record


async def set_message_id(
    session: AsyncSession, *, tracking_id: str, telegram_message_id: int
) -> None:
    record = await get_by_tracking_id(session, tracking_id)
    if record is not None:
        record.telegram_message_id = telegram_message_id
        record.updated_at = datetime.now(timezone.utc)
        session.add(record)


async def get_by_tracking_id(
    session: AsyncSession, tracking_id: str
) -> NotificationRecord | None:
    result = await session.execute(
        select(NotificationRecord).where(NotificationRecord.tracking_id == tracking_id)
    )
    return result.scalar_one_or_none()


async def get_by_chat_and_message(
    session: AsyncSession, *, chat_id: str, telegram_message_id: int
) -> NotificationRecord | None:
    result = await session.execute(
        select(NotificationRecord).where(
            NotificationRecord.chat_id == chat_id,
            NotificationRecord.telegram_message_id == telegram_message_id,
        )
    )
    return result.scalar_one_or_none()


async def record_response(
    session: AsyncSession,
    *,
    tracking_id: str,
    response_type: ResponseType,
    response_value: str,
) -> NotificationRecord | None:
    record = await get_by_tracking_id(session, tracking_id)
    if record is None:
        return None
    record.status = NotificationStatus.RESPONDED
    record.response_type = response_type
    record.response_value = response_value
    record.updated_at = datetime.now(timezone.utc)
    session.add(record)
    return record


async def mark_status(
    session: AsyncSession, *, tracking_id: str, status: NotificationStatus
) -> None:
    record = await get_by_tracking_id(session, tracking_id)
    if record is not None:
        record.status = status
        record.updated_at = datetime.now(timezone.utc)
        session.add(record)


async def list_for_user(
    session: AsyncSession, *, user_id: str, limit: int
) -> list[NotificationRecord]:
    result = await session.execute(
        select(NotificationRecord)
        .where(NotificationRecord.chat_id == user_id)
        .order_by(NotificationRecord.created_at.desc())
        .limit(limit)
    )
    return list(result.scalars().all())
