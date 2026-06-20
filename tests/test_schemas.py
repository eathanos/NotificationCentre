"""Tests for Pydantic request validation (PRD §4.2)."""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from app.schemas import NotifyRequest


def test_valid_request():
    req = NotifyRequest(user_id="123", message="hello", choices=["Yes", "No"])
    assert req.user_id == "123"
    assert req.choices == ["Yes", "No"]


def test_message_over_4000_chars_rejected():
    with pytest.raises(ValidationError):
        NotifyRequest(user_id="123", message="x" * 4001)


def test_empty_message_rejected():
    with pytest.raises(ValidationError):
        NotifyRequest(user_id="123", message="")


def test_too_many_choices_rejected():
    with pytest.raises(ValidationError):
        NotifyRequest(user_id="123", message="hi", choices=[str(i) for i in range(11)])


def test_duplicate_choices_rejected():
    with pytest.raises(ValidationError):
        NotifyRequest(user_id="123", message="hi", choices=["A", "A"])


def test_invalid_webhook_url_rejected():
    with pytest.raises(ValidationError):
        NotifyRequest(user_id="123", message="hi", webhook_url="not-a-url")
