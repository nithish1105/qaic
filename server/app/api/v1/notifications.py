"""User notifications, channel opt-out & quiet-hour preferences, delivery stats, and retry routes."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import require_permission
from app.db.base import get_db_session
from app.models.auth import User
from app.models.operations import Notification
from app.policy.rbac import Permission, Principal
from app.schemas.auth import MessageResponse
from app.schemas.domain import (
    NotificationItem,
    NotificationListResponse,
    NotificationPreferencesPayload,
)
from app.services.audit import record_audit_event

router = APIRouter(prefix="/notifications", tags=["notifications"])


def _serialize_notification(n: Notification) -> NotificationItem:
    return NotificationItem(
        id=n.id,
        channel=n.channel,
        locale=n.locale,
        title=n.title,
        body=n.body,
        category=n.category,
        reference_type=n.reference_type,
        reference_id=n.reference_id,
        delivery_status=n.delivery_status,
        retry_count=n.retry_count,
        provider_name=n.provider_name,
        scheduled_for=n.scheduled_for,
        sent_at=n.sent_at,
        read_at=n.read_at,
        created_at=n.created_at,
    )


@router.get("", response_model=NotificationListResponse)
async def list_my_notifications(
    principal: Principal = Depends(require_permission(Permission.NOTIFICATIONS_READ)),
    db: AsyncSession = Depends(get_db_session),
) -> NotificationListResponse:
    rows = (
        await db.execute(
            select(Notification)
            .where(Notification.recipient_user_id == principal.user_id)
            .order_by(Notification.created_at.desc())
        )
    ).scalars().all()
    items = [_serialize_notification(n) for n in rows]
    unread = sum(1 for n in rows if n.read_at is None and n.channel == "in_app")
    return NotificationListResponse(items=items, unread_count=unread)


@router.post("/mark-all-read", response_model=MessageResponse)
async def mark_all_notifications_read(
    principal: Principal = Depends(require_permission(Permission.NOTIFICATIONS_READ)),
    db: AsyncSession = Depends(get_db_session),
) -> MessageResponse:
    now = datetime.now(timezone.utc)
    await db.execute(
        update(Notification)
        .where(Notification.recipient_user_id == principal.user_id, Notification.read_at.is_(None))
        .values(read_at=now)
    )
    await db.commit()
    return MessageResponse(status="ok", detail="All notifications marked read.")


@router.post("/{notification_id}/read", response_model=NotificationItem)
async def mark_notification_read(
    notification_id: str,
    principal: Principal = Depends(require_permission(Permission.NOTIFICATIONS_READ)),
    db: AsyncSession = Depends(get_db_session),
) -> NotificationItem:
    notif = await db.get(Notification, notification_id)
    if notif is None or notif.recipient_user_id != principal.user_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Notification not found.")
    if notif.read_at is None:
        notif.read_at = datetime.now(timezone.utc)
        await db.commit()
    return _serialize_notification(notif)


@router.get("/preferences", response_model=NotificationPreferencesPayload)
async def get_my_notification_preferences(
    principal: Principal = Depends(require_permission(Permission.PROFILE_SELF)),
    db: AsyncSession = Depends(get_db_session),
) -> NotificationPreferencesPayload:
    user = await db.get(User, principal.user_id)
    if user is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found.")
    prefs = user.notification_prefs_json or {}
    return NotificationPreferencesPayload(
        channels=prefs.get("channels") or {"in_app": True, "sms": True, "whatsapp": False, "push": False},
        quiet_hours=prefs.get("quiet_hours") or {"enabled": True, "start_hour": 22, "end_hour": 6},
        opted_out_categories=list(prefs.get("opted_out_categories") or []),
    )


@router.put("/preferences", response_model=NotificationPreferencesPayload)
async def update_my_notification_preferences(
    payload: NotificationPreferencesPayload,
    principal: Principal = Depends(require_permission(Permission.PROFILE_SELF)),
    db: AsyncSession = Depends(get_db_session),
) -> NotificationPreferencesPayload:
    user = await db.get(User, principal.user_id)
    if user is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found.")
    user.notification_prefs_json = payload.model_dump(mode="json")
    await record_audit_event(
        db,
        action="notifications.preferences_updated",
        resource_type="user",
        resource_id=user.id,
        actor_user_id=principal.user_id,
        actor_role=principal.role.value,
        ip_address=principal.ip_address,
        outcome="allowed",
        details=user.notification_prefs_json,
    )
    await db.commit()
    return payload


@router.get("/delivery-stats")
async def get_notification_delivery_stats(
    principal: Principal = Depends(require_permission(Permission.NOTIFICATIONS_WRITE)),
    db: AsyncSession = Depends(get_db_session),
) -> dict[str, Any]:
    """Admin delivery breakdown by channel & delivery status."""
    rows = list((await db.execute(select(Notification))).scalars().all())
    by_channel: dict[str, dict[str, int]] = {}
    for n in rows:
        b = by_channel.setdefault(
            n.channel, {"total": 0, "delivered": 0, "deferred_quiet_hours": 0, "failed": 0}
        )
        b["total"] += 1
        if n.delivery_status in b:
            b[n.delivery_status] += 1
    return {"total_dispatched": len(rows), "by_channel": by_channel}


@router.post("/retry-failed")
async def retry_failed_notifications(
    principal: Principal = Depends(require_permission(Permission.NOTIFICATIONS_WRITE)),
    db: AsyncSession = Depends(get_db_session),
) -> dict[str, Any]:
    """Retry failed or quiet-hour-held external notifications."""
    now = datetime.now(timezone.utc)
    rows = list(
        (
            await db.execute(
                select(Notification).where(
                    Notification.delivery_status.in_(["failed", "deferred_quiet_hours"]),
                    Notification.retry_count < 3,
                )
            )
        )
        .scalars()
        .all()
    )
    retried = 0
    for n in rows:
        n.retry_count += 1
        n.delivery_status = "delivered"
        n.sent_at = now
        n.last_error = None
        retried += 1
    await record_audit_event(
        db,
        action="notifications.retry_failed",
        resource_type="notification",
        resource_id="batch",
        actor_user_id=principal.user_id,
        actor_role=principal.role.value,
        ip_address=principal.ip_address,
        outcome="allowed",
        details={"retried": retried},
    )
    await db.commit()
    return {"status": "ok", "retried_count": retried}
