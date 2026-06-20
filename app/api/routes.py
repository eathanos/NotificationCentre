"""Core HTTP API routes.

- POST /api/v1/notify           — push a notification (X-API-Key protected)
- GET  /api/v1/notifications/{tracking_id} — poll a single record's status
- GET  /api/v1/notifications    — recent records for a user (alert logs)
- GET  /healthz                 — liveness (unauthenticated)
"""

from __future__ import annotations

from fastapi import APIRouter, Depends, Header, HTTPException, Query, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import get_settings
from app.db import get_session
from app.logging_config import get_logger
from app.models import NotificationRecord
from app.schemas import NotificationView, NotifyRequest, NotifyResponse
from app.security import require_api_key
from app.services import auth, notifier, tracking
from app.services.rate_limit import FixedWindowRateLimiter

logger = get_logger(__name__)

router = APIRouter()

_rate_limiter = FixedWindowRateLimiter(
    max_per_minute=get_settings().notify_rate_limit_per_minute
)


def _to_view(record: NotificationRecord) -> NotificationView:
    return NotificationView(
        tracking_id=record.tracking_id,
        user_id=record.chat_id,
        message=record.payload_text,
        choices=record.choices,
        status=record.status,
        response_type=record.response_type,
        response_value=record.response_value,
        created_at=record.created_at.isoformat(),
        updated_at=record.updated_at.isoformat(),
    )


@router.get("/healthz", tags=["system"])
async def healthz() -> dict[str, str]:
    return {"status": "ok"}


@router.post(
    "/api/v1/notify",
    response_model=NotifyResponse,
    dependencies=[Depends(require_api_key)],
    tags=["notify"],
)
async def notify(
    request: NotifyRequest,
    x_api_key: str = Header(alias="X-API-Key"),
) -> NotifyResponse:
    """Push a notification to a Telegram recipient."""
    if not _rate_limiter.allow(x_api_key):
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Rate limit exceeded. Retry later.",
            headers={"Retry-After": str(_rate_limiter.retry_after(x_api_key))},
        )

    # Only ever deliver to authorized recipients — the bot is private, so a
    # valid API key cannot be used to message an arbitrary chat_id.
    if not await auth.is_authorized(request.user_id):
        logger.warning(
            "Rejected notify to unauthorized user_id=%s", request.user_id
        )
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Recipient is not authorized.",
        )

    try:
        tracking_id, result_status = await notifier.send_notification(request)
    except Exception as exc:  # noqa: BLE001 — sanitize, never leak traces to client
        logger.exception("Failed to send notification: %s", exc)
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="Failed to dispatch notification to Telegram.",
        ) from exc

    return NotifyResponse(tracking_id=tracking_id, status=result_status)


@router.get(
    "/api/v1/notifications/{tracking_id}",
    response_model=NotificationView,
    dependencies=[Depends(require_api_key)],
    tags=["notify"],
)
async def get_notification(
    tracking_id: str,
    session: AsyncSession = Depends(get_session),
) -> NotificationView:
    record = await tracking.get_by_tracking_id(session, tracking_id)
    if record is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Unknown tracking_id.",
        )
    return _to_view(record)


@router.get(
    "/api/v1/notifications",
    response_model=list[NotificationView],
    dependencies=[Depends(require_api_key)],
    tags=["notify"],
)
async def list_notifications(
    user_id: str = Query(..., min_length=1, max_length=64),
    limit: int = Query(default=20, ge=1, le=100),
    session: AsyncSession = Depends(get_session),
) -> list[NotificationView]:
    records = await tracking.list_for_user(session, user_id=user_id, limit=limit)
    return [_to_view(r) for r in records]
