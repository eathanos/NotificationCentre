"""End-to-end API tests via TestClient (auth, validation, rate limiting)."""

from __future__ import annotations

from fastapi import FastAPI
from starlette.testclient import TestClient

from app.api.routes import router
from app.config import get_settings

API_KEY = "test-api-key"  # matches conftest


def _client() -> TestClient:
    app = FastAPI()
    app.include_router(router)
    return TestClient(app)


def test_healthz_ok():
    assert _client().get("/healthz").status_code == 200


def test_notify_requires_api_key():
    r = _client().post("/api/v1/notify", json={"user_id": "1", "message": "hi"})
    assert r.status_code == 401


def test_notify_rejects_wrong_key():
    r = _client().post(
        "/api/v1/notify",
        headers={"X-API-Key": "wrong"},
        json={"user_id": "1", "message": "hi"},
    )
    assert r.status_code == 401


def test_notify_rejects_oversized_message():
    r = _client().post(
        "/api/v1/notify",
        headers={"X-API-Key": API_KEY},
        json={"user_id": "1", "message": "x" * 5000},
    )
    assert r.status_code == 422


def test_notify_rejects_unauthorized_recipient(monkeypatch):
    # An unauthorized recipient is blocked before any Telegram dispatch — a
    # valid API key cannot be used to message an arbitrary chat_id.
    async def _not_authorized(_user_id):
        return False

    monkeypatch.setattr("app.api.routes.auth.is_authorized", _not_authorized)
    r = _client().post(
        "/api/v1/notify",
        headers={"X-API-Key": API_KEY},
        json={"user_id": "999", "message": "hi"},
    )
    assert r.status_code == 403


def test_notify_allows_authorized_recipient(monkeypatch):
    # Authorized recipient passes the gate; send then fails at Telegram (502),
    # proving the request got past the authorization check.
    monkeypatch.setattr(get_settings(), "authorized_chat_ids", "100")

    async def _boom(_request):
        raise RuntimeError("telegram down")

    monkeypatch.setattr("app.api.routes.notifier.send_notification", _boom)
    r = _client().post(
        "/api/v1/notify",
        headers={"X-API-Key": API_KEY},
        json={"user_id": "100", "message": "hi"},
    )
    assert r.status_code == 502
