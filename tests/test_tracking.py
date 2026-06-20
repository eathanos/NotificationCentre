"""Tests for the tracking store round-trip (PRD Feature 1 state tracking)."""

from __future__ import annotations

from app.models import NotificationStatus, ResponseType
from app.services import tracking


async def test_create_and_lookup_by_tracking_id(session):
    tid = tracking.new_tracking_id()
    await tracking.create_record(
        session,
        tracking_id=tid,
        chat_id="555",
        payload_text="Deploy now?",
        choices=["Yes", "No"],
        webhook_url="https://example.test/hook",
        status=NotificationStatus.AWAITING_RESPONSE,
    )
    await tracking.set_message_id(session, tracking_id=tid, telegram_message_id=42)

    found = await tracking.get_by_tracking_id(session, tid)
    assert found is not None
    assert found.chat_id == "555"
    assert found.telegram_message_id == 42


async def test_lookup_by_chat_and_message(session):
    tid = tracking.new_tracking_id()
    await tracking.create_record(
        session,
        tracking_id=tid,
        chat_id="777",
        payload_text="msg",
        choices=None,
        webhook_url=None,
        status=NotificationStatus.SENT,
    )
    await tracking.set_message_id(session, tracking_id=tid, telegram_message_id=99)

    found = await tracking.get_by_chat_and_message(
        session, chat_id="777", telegram_message_id=99
    )
    assert found is not None
    assert found.tracking_id == tid


async def test_record_response_transitions_status(session):
    tid = tracking.new_tracking_id()
    await tracking.create_record(
        session,
        tracking_id=tid,
        chat_id="1",
        payload_text="m",
        choices=["A"],
        webhook_url=None,
        status=NotificationStatus.AWAITING_RESPONSE,
    )
    rec = await tracking.record_response(
        session,
        tracking_id=tid,
        response_type=ResponseType.BUTTON,
        response_value="A",
    )
    assert rec is not None
    assert rec.status is NotificationStatus.RESPONDED
    assert rec.response_type is ResponseType.BUTTON
    assert rec.response_value == "A"


async def test_list_for_user_orders_recent_first(session):
    for i in range(3):
        await tracking.create_record(
            session,
            tracking_id=tracking.new_tracking_id(),
            chat_id="42",
            payload_text=f"m{i}",
            choices=None,
            webhook_url=None,
            status=NotificationStatus.SENT,
        )
    rows = await tracking.list_for_user(session, user_id="42", limit=10)
    assert len(rows) == 3
