"""Tests for the bot user-authorization gate (allowlist + passphrase)."""

from __future__ import annotations

import pytest

from app.config import get_settings
from app.models import AuthorizedUser
from app.services import auth


@pytest.fixture(autouse=True)
def _auth_settings(monkeypatch):
    """Configure an allowlist + passphrase and reset the settings cache.

    ``auth`` reads config via ``get_settings()`` and persists via
    ``session_scope()``; we patch the cached Settings fields directly so we
    don't depend on env load order, and point the DB at the test session.
    """
    settings = get_settings()
    monkeypatch.setattr(settings, "authorized_chat_ids", "100,200")
    monkeypatch.setattr(settings, "auth_password", "s3cret")
    yield


@pytest.fixture
def _patch_session(session, monkeypatch):
    """Route auth's session_scope() to the test's in-memory session."""
    from contextlib import asynccontextmanager

    @asynccontextmanager
    async def _scope():
        yield session

    monkeypatch.setattr(auth, "session_scope", _scope)
    return session


def test_allowlist_is_authorized():
    assert auth.is_allowlisted("100") is True
    assert auth.is_allowlisted("200") is True
    assert auth.is_allowlisted("999") is False


async def test_allowlisted_chat_authorized_without_db(_patch_session):
    assert await auth.is_authorized("100") is True


async def test_unknown_chat_not_authorized(_patch_session):
    assert await auth.is_authorized("999") is False


async def test_authenticate_wrong_password_rejected(_patch_session):
    assert await auth.authenticate("999", "nope") is False
    assert await auth.is_authorized("999") is False


async def test_authenticate_correct_password_persists(_patch_session, session):
    assert await auth.authenticate("999", "s3cret") is True
    # Now authorized via the persisted row.
    assert await auth.is_authorized("999") is True

    from sqlalchemy import select

    rows = (await session.execute(select(AuthorizedUser))).scalars().all()
    assert [r.chat_id for r in rows] == ["999"]


async def test_authenticate_is_idempotent(_patch_session, session):
    assert await auth.authenticate("999", "s3cret") is True
    assert await auth.authenticate("999", "s3cret") is True

    from sqlalchemy import select

    rows = (await session.execute(select(AuthorizedUser))).scalars().all()
    assert len(rows) == 1  # no duplicate row


async def test_allowlisted_authenticate_short_circuits(_patch_session, session):
    # Allowlisted chats are authorized regardless of the supplied secret.
    assert await auth.authenticate("100", "whatever") is True

    from sqlalchemy import select

    rows = (await session.execute(select(AuthorizedUser))).scalars().all()
    assert rows == []  # nothing persisted for allowlisted chats


async def test_blank_password_disables_passphrase(_patch_session, monkeypatch):
    monkeypatch.setattr(get_settings(), "auth_password", "")
    assert await auth.authenticate("999", "") is False
    assert await auth.authenticate("999", "anything") is False
