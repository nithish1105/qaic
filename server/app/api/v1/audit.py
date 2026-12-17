"""Read-only append-only audit log, tamper-evident hash chain verification & export (super_admin & auditor)."""

from __future__ import annotations

import csv
import hashlib
import io
import json
from datetime import datetime, timezone
from typing import Literal

from fastapi import APIRouter, Depends, Query, Response
from sqlalchemy import asc, desc, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import require_permission
from app.db.base import get_db_session
from app.models.operations import AuditLog
from app.models.regions import DataSource
from app.policy.rbac import Permission, Principal, principal_has_district_scope
from app.schemas.admin import AuditChainVerifyResponse
from app.schemas.domain import AuditLogItem, AuditLogListResponse, DataSourceItem
from app.services.audit import verify_audit_chain

router = APIRouter(prefix="/audit", tags=["audit"])


@router.get("/logs", response_model=AuditLogListResponse)
async def list_audit_logs(
    action: str | None = Query(default=None),
    outcome: str | None = Query(default=None),
    actor_role: str | None = Query(default=None),
    q: str | None = Query(default=None, max_length=120),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=50, ge=1, le=500),
    limit: int | None = Query(default=None, ge=1, le=500),
    principal: Principal = Depends(require_permission(Permission.AUDIT_READ)),
    db: AsyncSession = Depends(get_db_session),
) -> AuditLogListResponse:
    stmt = select(AuditLog).order_by(AuditLog.id.desc())
    if action:
        stmt = stmt.where(AuditLog.action.ilike(f"%{action.strip()}%"))
    if outcome:
        stmt = stmt.where(AuditLog.outcome == outcome)
    if actor_role:
        stmt = stmt.where(AuditLog.actor_role == actor_role)
    if q:
        pat = f"%{q.strip()}%"
        stmt = stmt.where(
            or_(
                AuditLog.action.ilike(pat),
                AuditLog.resource_type.ilike(pat),
                AuditLog.resource_id.ilike(pat),
                AuditLog.ip_address.ilike(pat),
            )
        )

    rows = (await db.execute(stmt.limit(1000))).scalars().all()
    filtered = [
        r
        for r in rows
        if not principal.is_scoped or (r.district_lgd_code is not None and principal_has_district_scope(principal, r.district_lgd_code))
    ]
    eff_size = limit if limit is not None else page_size
    start = (page - 1) * eff_size if limit is None else 0
    page_rows = filtered[start : start + eff_size]
    return AuditLogListResponse(
        items=[
            AuditLogItem(
                id=r.id,
                event_time=r.event_time,
                actor_user_id=r.actor_user_id,
                actor_role=r.actor_role,
                action=r.action,
                resource_type=r.resource_type,
                resource_id=r.resource_id,
                district_lgd_code=r.district_lgd_code,
                ip_address=r.ip_address,
                request_id=r.request_id,
                outcome=r.outcome,
                details_json=r.details_json,
                prev_hash=r.prev_hash,
                entry_hash=r.entry_hash,
            )
            for r in page_rows
        ],
        total=len(filtered),
    )


@router.get("/verify-chain", response_model=AuditChainVerifyResponse)
async def verify_audit_hash_chain(
    _principal: Principal = Depends(require_permission(Permission.AUDIT_READ)),
    db: AsyncSession = Depends(get_db_session),
) -> AuditChainVerifyResponse:
    """Verify full SHA-256 hash chain linkage and payload integrity across append-only audit_logs."""
    res = await verify_audit_chain(db)
    return AuditChainVerifyResponse(
        intact=res.intact,
        checked_entries=res.checked_entries,
        broken_entry_id=res.broken_entry_id,
        latest_hash=res.latest_hash,
    )


@router.get("/export")
async def export_audit_logs(
    format: Literal["csv", "json"] = "csv",
    limit: int = Query(default=500, ge=1, le=2000),
    principal: Principal = Depends(require_permission(Permission.AUDIT_READ)),
    db: AsyncSession = Depends(get_db_session),
) -> Response:
    rows = list((await db.execute(select(AuditLog).order_by(desc(AuditLog.id)).limit(limit))).scalars().all())
    filtered = [
        r
        for r in rows
        if not principal.is_scoped or (r.district_lgd_code is not None and principal_has_district_scope(principal, r.district_lgd_code))
    ]
    if format == "json":
        payload = json.dumps(
            [
                {
                    "id": r.id,
                    "event_time": r.event_time.isoformat(),
                    "actor_user_id": r.actor_user_id,
                    "actor_role": r.actor_role,
                    "action": r.action,
                    "resource_type": r.resource_type,
                    "resource_id": r.resource_id,
                    "outcome": r.outcome,
                    "ip_address": r.ip_address,
                    "prev_hash": r.prev_hash,
                    "entry_hash": r.entry_hash,
                    "details": r.details_json,
                }
                for r in filtered
            ],
            indent=2,
            default=str,
        )
        return Response(
            content=payload,
            media_type="application/json",
            headers={"Content-Disposition": "attachment; filename=qwater_audit_logs.json"},
        )

    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(["id", "event_time", "actor_role", "actor_user_id", "action", "resource_type", "resource_id", "outcome", "ip_address", "prev_hash", "entry_hash"])
    for r in filtered:
        w.writerow([r.id, r.event_time.isoformat(), r.actor_role, r.actor_user_id, r.action, r.resource_type, r.resource_id, r.outcome, r.ip_address, r.prev_hash, r.entry_hash])
    return Response(
        content=buf.getvalue(),
        media_type="text/csv",
        headers={"Content-Disposition": "attachment; filename=qwater_audit_logs.csv"},
    )


@router.get("/data-sources", response_model=list[DataSourceItem])
async def list_data_sources(
    _principal: Principal = Depends(require_permission(Permission.AUDIT_READ)),
    db: AsyncSession = Depends(get_db_session),
) -> list[DataSourceItem]:
    rows = (await db.execute(select(DataSource).order_by(DataSource.ingested_at.desc()))).scalars().all()
    return [
        DataSourceItem(
            id=d.id,
            name=d.name,
            provider=d.provider,
            license=d.license,
            url=d.url,
            checksum_sha256=d.checksum_sha256,
            notes=d.notes,
            ingested_at=d.ingested_at,
        )
        for d in rows
    ]
