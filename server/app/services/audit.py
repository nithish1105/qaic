"""Append-only tamper-evident audit logging service."""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any

from sqlalchemy import asc, desc, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.logging import actor_id_ctx, request_id_ctx
from app.models.operations import AuditLog


def compute_audit_hash(
    *,
    prev_hash: str,
    event_time_iso: str,
    actor_user_id: str | None,
    actor_role: str | None,
    action: str,
    resource_type: str,
    resource_id: str | None,
    district_lgd_code: int | None,
    outcome: str,
    details: dict[str, Any] | None,
) -> str:
    canonical = json.dumps(
        {
            "prev_hash": prev_hash,
            "event_time": event_time_iso,
            "actor_user_id": actor_user_id,
            "actor_role": actor_role,
            "action": action,
            "resource_type": resource_type,
            "resource_id": resource_id,
            "district_lgd_code": district_lgd_code,
            "outcome": outcome,
            "details": details or {},
        },
        sort_keys=True,
        default=str,
    )
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


@dataclass(frozen=True)
class AuditChainVerification:
    intact: bool
    checked_entries: int
    broken_entry_id: int | None
    latest_hash: str | None


async def verify_audit_chain(db: AsyncSession) -> AuditChainVerification:
    """Verify monotonic prev_hash linkage AND SHA-256 payload digest for every audit row."""
    rows = list((await db.execute(select(AuditLog).order_by(asc(AuditLog.id)))).scalars().all())
    if not rows:
        return AuditChainVerification(intact=True, checked_entries=0, broken_entry_id=None, latest_hash=None)

    expected_prev = "0" * 64
    for idx, r in enumerate(rows, start=1):
        if r.prev_hash != expected_prev or len(r.entry_hash or "") != 64:
            return AuditChainVerification(
                intact=False,
                checked_entries=idx,
                broken_entry_id=r.id,
                latest_hash=rows[-1].entry_hash,
            )
        ev_utc = r.event_time.replace(tzinfo=timezone.utc) if r.event_time.tzinfo is None else r.event_time.astimezone(timezone.utc)
        cand_hashes = {
            compute_audit_hash(
                prev_hash=r.prev_hash,
                event_time_iso=ts_iso,
                actor_user_id=r.actor_user_id,
                actor_role=r.actor_role,
                action=r.action,
                resource_type=r.resource_type,
                resource_id=r.resource_id,
                district_lgd_code=r.district_lgd_code,
                outcome=r.outcome,
                details=r.details_json,
            )
            for ts_iso in {ev_utc.isoformat(), r.event_time.isoformat()}
        }
        if r.entry_hash not in cand_hashes:
            return AuditChainVerification(
                intact=False,
                checked_entries=idx,
                broken_entry_id=r.id,
                latest_hash=rows[-1].entry_hash,
            )
        expected_prev = r.entry_hash

    return AuditChainVerification(
        intact=True,
        checked_entries=len(rows),
        broken_entry_id=None,
        latest_hash=rows[-1].entry_hash,
    )


async def record_audit_event(
    db: AsyncSession,
    *,
    action: str,
    resource_type: str,
    resource_id: str | None = None,
    actor_user_id: str | None = None,
    actor_role: str | None = None,
    district_lgd_code: int | None = None,
    ip_address: str | None = None,
    user_agent: str | None = None,
    outcome: str = "allowed",
    details: dict[str, Any] | None = None,
) -> AuditLog:
    """Append an immutable hash-chained event row to audit_logs."""
    last_hash_stmt = select(AuditLog.entry_hash).order_by(desc(AuditLog.id)).limit(1)
    last_hash = (await db.execute(last_hash_stmt)).scalar_one_or_none() or ("0" * 64)

    now = datetime.now(timezone.utc)
    effective_actor = actor_user_id or actor_id_ctx.get()
    req_id = request_id_ctx.get()

    entry_hash = compute_audit_hash(
        prev_hash=last_hash,
        event_time_iso=now.isoformat(),
        actor_user_id=effective_actor,
        actor_role=actor_role,
        action=action,
        resource_type=resource_type,
        resource_id=resource_id,
        district_lgd_code=district_lgd_code,
        outcome=outcome,
        details=details,
    )

    entry = AuditLog(
        event_time=now,
        actor_user_id=effective_actor,
        actor_role=actor_role,
        action=action,
        resource_type=resource_type,
        resource_id=resource_id,
        district_lgd_code=district_lgd_code,
        ip_address=ip_address,
        user_agent=user_agent[:300] if user_agent else None,
        request_id=req_id,
        outcome=outcome,
        details_json=details or {},
        prev_hash=last_hash,
        entry_hash=entry_hash,
    )
    db.add(entry)
    await db.flush()
    return entry
