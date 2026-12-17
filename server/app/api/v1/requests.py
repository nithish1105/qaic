"""Farmer water requests, drafts & offline sync, quotas, evidence checker, clustering & admin reviews."""

from __future__ import annotations

import hashlib
import json
import secrets
from datetime import datetime, timedelta, timezone
from typing import Any

from fastapi import APIRouter, Depends, File, Header, HTTPException, Query, Response, UploadFile, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import require_permission
from app.core.config import Settings, get_settings
from app.db.base import get_db_session
from app.models.admin import SystemSetting
from app.models.auth import User
from app.models.demand import VillageDemandPeriod
from app.models.network import Canal, VillageSourceLink
from app.models.operations import AllocationResult, AllocationRun, IdempotencyKey, RequestAttachment, WaterRequest
from app.models.regions import Village
from app.policy.rbac import (
    Permission,
    Principal,
    RoleId,
    assert_district_in_scope,
    assert_village_access,
    principal_has_district_scope,
)
from app.schemas.admin import BulkRequestReviewPayload
from app.schemas.domain import (
    AttachmentItem,
    WaterRequestCreate,
    WaterRequestFarmerUpdate,
    WaterRequestItem,
    WaterRequestListResponse,
    WaterRequestReview,
    WaterRequestWithdrawRequest,
)
from app.services.audit import record_audit_event
from app.services.evidence import compute_evidence_fairness_audit, compute_request_evidence
from app.services.notifications import dispatch_farmer_notification
from app.services.storage import get_storage_backend, validate_and_store_upload

router = APIRouter(prefix="/requests", tags=["requests"])


async def _hydrate_request(db: AsyncSession, req: WaterRequest, *, sla_hours: float = 48.0) -> WaterRequestItem:
    village = await db.get(Village, req.village_lgd_code)
    atts = (
        await db.execute(select(RequestAttachment).where(RequestAttachment.request_id == req.id))
    ).scalars().all()
    created_utc = req.created_at.replace(tzinfo=timezone.utc) if req.created_at.tzinfo is None else req.created_at
    elapsed_h = round(max(0.0, (datetime.now(timezone.utc) - created_utc).total_seconds() / 3600.0), 1)
    breached = req.status in {"submitted", "under_review", "needs_more_info"} and elapsed_h > sla_hours

    dem_rows = (
        await db.execute(
            select(VillageDemandPeriod.total_demand_m3).where(
                VillageDemandPeriod.village_lgd_code == req.village_lgd_code,
                VillageDemandPeriod.scenario == "normal",
                VillageDemandPeriod.period_type == "weekly",
            )
        )
    ).scalars().all()
    dem_mcm = round(sum(float(x) for x in dem_rows) / 1e6, 4) if dem_rows else None

    alloc_row = (
        await db.execute(
            select(AllocationResult.allocated_mcm)
            .join(AllocationRun, AllocationRun.id == AllocationResult.run_id)
            .where(
                AllocationResult.village_lgd_code == req.village_lgd_code,
                AllocationRun.run_type == "basin_allocation",
                AllocationRun.status == "approved",
            )
            .order_by(AllocationRun.created_at.desc())
            .limit(1)
        )
    ).scalar_one_or_none()

    return WaterRequestItem(
        id=req.id,
        reference_code=req.reference_code,
        client_draft_id=req.client_draft_id,
        farmer_user_id=req.farmer_user_id,
        village_lgd_code=req.village_lgd_code,
        village_name_en=village.name_en if village else None,
        district_lgd_code=village.district_lgd_code if village else None,
        request_type=req.request_type,
        reason_code=req.reason_code,
        crop_name=req.crop_name,
        affected_area_acres=req.affected_area_acres,
        urgency_level=req.urgency_level,
        requested_volume_mcm=req.requested_volume_mcm,
        approved_volume_mcm=req.approved_volume_mcm,
        crop_stage_note=req.crop_stage_note,
        description=req.description,
        status=req.status,
        season=req.season,
        year=req.year,
        soil_report_id=req.soil_report_id,
        evidence_gps=req.evidence_gps_json,
        version=req.version,
        history=list(req.history_json or []),
        evidence_summary=req.evidence_summary_json,
        evidence_checked_at=req.evidence_checked_at,
        info_requested_prompt=req.info_requested_prompt,
        reviewed_by=req.reviewed_by,
        review_notes=req.review_notes,
        reviewed_at=req.reviewed_at,
        allocation_run_id=req.allocation_run_id,
        allocated_extra_mcm=req.allocated_extra_mcm,
        outcome_reason=req.outcome_reason,
        withdrawn_at=req.withdrawn_at,
        sla_hours_elapsed=elapsed_h,
        sla_breached=breached,
        current_village_demand_mcm=dem_mcm,
        current_village_allocated_mcm=round(float(alloc_row), 4) if alloc_row is not None else None,
        is_demo=req.is_demo,
        created_at=req.created_at,
        attachments=[
            AttachmentItem(
                id=a.id,
                original_filename=a.original_filename,
                content_type=a.content_type,
                size_bytes=a.size_bytes,
                sha256_hex=a.sha256_hex,
                scan_status=a.scan_status,
                created_at=a.created_at,
            )
            for a in atts
        ],
    )


async def _enforce_farmer_quota(
    db: AsyncSession,
    *,
    farmer_user_id: str,
    requested_volume_mcm: float | None,
    exclude_request_id: str | None = None,
) -> None:
    """Enforce configurable seasonal count and single-request volume bounds cleanly."""
    s_max_req = await db.get(SystemSetting, "max_farmer_requests_per_season")
    s_max_vol = await db.get(SystemSetting, "max_farmer_extra_volume_mcm")
    max_req = int((s_max_req.value_json or {}).get("max_requests", 5)) if s_max_req else 5
    max_vol = float((s_max_vol.value_json or {}).get("max_mcm", 1.0)) if s_max_vol else 1.0

    if requested_volume_mcm is not None and requested_volume_mcm > max_vol:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=(
                f"Requested volume ({requested_volume_mcm} MCM) exceeds single-request limit "
                f"({max_vol} MCM). Reduce volume or split by field block."
            ),
        )

    stmt = select(WaterRequest).where(
        WaterRequest.farmer_user_id == farmer_user_id,
        WaterRequest.status.notin_(["draft", "withdrawn", "expired"]),
    )
    if exclude_request_id:
        stmt = stmt.where(WaterRequest.id != exclude_request_id)
    existing = (await db.execute(stmt)).scalars().all()
    if len(existing) >= max_req:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail=f"Seasonal limit reached ({max_req} active/submitted requests per farmer per season). Withdraw an unneeded request first.",
        )


@router.get("/admin/clusters-and-fairness")
async def get_admin_clusters_and_fairness(
    principal: Principal = Depends(require_permission(Permission.REQUESTS_READ)),
    db: AsyncSession = Depends(get_db_session),
) -> dict[str, Any]:
    """Assistive reach-level request clusters & bias/fairness audit across submitted farmer requests."""
    if principal.role == RoleId.FARMER:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Restricted to portal officials.")

    active_reqs = list(
        (
            await db.execute(
                select(WaterRequest).where(
                    WaterRequest.status.in_(["submitted", "needs_more_info", "under_review", "approved", "partially_approved"])
                )
            )
        )
        .scalars()
        .all()
    )
    vsl_rows = {v.village_lgd_code: v for v in (await db.execute(select(VillageSourceLink))).scalars().all()}
    canals = {c.id: c for c in (await db.execute(select(Canal))).scalars().all()}
    villages = {v.lgd_code: v for v in (await db.execute(select(Village))).scalars().all()}

    clusters_map: dict[str, dict[str, Any]] = {}
    for req in active_reqs:
        v = villages.get(req.village_lgd_code)
        d_lgd = v.district_lgd_code if v else None
        if not principal_has_district_scope(principal, d_lgd):
            continue
        vsl = vsl_rows.get(req.village_lgd_code)
        c_id = vsl.canal_id if (vsl and vsl.canal_id) else f"village:{req.village_lgd_code}"
        canal = canals.get(vsl.canal_id) if (vsl and vsl.canal_id) else None
        cl = clusters_map.setdefault(
            c_id,
            {
                "cluster_key": c_id,
                "canal_name": canal.name_en if canal else (v.name_en if v else str(req.village_lgd_code)),
                "reach_position": vsl.reach_position if vsl else "unknown",
                "village_names": set(),
                "request_ids": [],
                "count": 0,
            },
        )
        if v:
            cl["village_names"].add(v.name_en)
        cl["request_ids"].append(req.id)
        cl["count"] += 1

    clusters = [
        {
            "cluster_key": cl["cluster_key"],
            "canal_name": cl["canal_name"],
            "reach_position": cl["reach_position"],
            "villages": sorted(cl["village_names"]),
            "request_ids": cl["request_ids"],
            "count": cl["count"],
            "summary_note": (
                f"{cl['count']} requests clustered along {cl['canal_name']} ({cl['reach_position']} reach) — inspect for shared upstream constraint."
            ),
        }
        for cl in clusters_map.values()
        if cl["count"] >= 2
    ]

    fairness_audit = await compute_evidence_fairness_audit(db)
    return {"clusters": sorted(clusters, key=lambda x: -x["count"]), "fairness_audit": fairness_audit}


@router.get("/attachments/{attachment_id}/file")
async def download_request_attachment_file(
    attachment_id: str,
    principal: Principal = Depends(require_permission(Permission.REQUESTS_READ)),
    db: AsyncSession = Depends(get_db_session),
    settings: Settings = Depends(get_settings),
) -> Response:
    """Serve uploaded request photo/PDF bytes strictly to owner or scoped administrator."""
    att = await db.get(RequestAttachment, attachment_id)
    if att is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Attachment not found.")
    req = await db.get(WaterRequest, att.request_id)
    if req is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Parent request not found.")
    if principal.role == RoleId.FARMER:
        if req.farmer_user_id != principal.user_id:
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Access denied.")
    else:
        v = await db.get(Village, req.village_lgd_code)
        assert_district_in_scope(principal, v.district_lgd_code if v else None)

    backend = get_storage_backend(settings)
    data = await backend.load(key=att.storage_key)
    return Response(content=data, media_type=att.content_type)


@router.get("", response_model=WaterRequestListResponse)
async def list_requests(
    status_filter: str | None = Query(default=None, alias="status"),
    request_type: str | None = Query(default=None),
    district_lgd: int | None = Query(default=None),
    village_lgd: int | None = Query(default=None),
    q: str | None = Query(default=None, max_length=100),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=50, ge=1, le=200),
    principal: Principal = Depends(require_permission(Permission.REQUESTS_READ)),
    db: AsyncSession = Depends(get_db_session),
) -> WaterRequestListResponse:
    if district_lgd is not None and principal.role != RoleId.FARMER:
        assert_district_in_scope(principal, district_lgd)
    stmt = select(WaterRequest).order_by(WaterRequest.created_at.desc())
    if principal.role == RoleId.FARMER:
        stmt = stmt.where(WaterRequest.farmer_user_id == principal.user_id)
    else:
        # Admins don't need unsubmitted private farmer drafts in the triage queue unless explicitly filtering for drafts
        if not status_filter:
            stmt = stmt.where(WaterRequest.status != "draft")
    if status_filter:
        stmt = stmt.where(WaterRequest.status == status_filter)
    if request_type:
        stmt = stmt.where(WaterRequest.request_type == request_type)
    if village_lgd is not None:
        stmt = stmt.where(WaterRequest.village_lgd_code == village_lgd)
    rows = (await db.execute(stmt)).scalars().all()

    items: list[WaterRequestItem] = []
    q_low = q.strip().lower() if q else ""
    for row in rows:
        item = await _hydrate_request(db, row)
        if district_lgd is not None and item.district_lgd_code != district_lgd:
            continue
        if principal.role != RoleId.FARMER and not principal_has_district_scope(principal, item.district_lgd_code):
            continue
        if q_low:
            hay = f"{item.reference_code} {item.village_name_en or ''} {item.village_lgd_code} {item.description} {item.crop_name or ''}".lower()
            if q_low not in hay:
                continue
        items.append(item)

    start = (page - 1) * page_size
    return WaterRequestListResponse(items=items[start : start + page_size], total=len(items))


@router.post("", response_model=WaterRequestItem, status_code=status.HTTP_201_CREATED)
async def create_water_request(
    payload: WaterRequestCreate,
    response: Response,
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
    principal: Principal = Depends(require_permission(Permission.REQUESTS_CREATE)),
    db: AsyncSession = Depends(get_db_session),
    settings: Settings = Depends(get_settings),
) -> WaterRequestItem:
    village = await db.get(Village, payload.village_lgd_code)
    if village is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"Village LGD {payload.village_lgd_code} not found.")

    is_operational = payload.request_type != "verification"
    # Farmers may always save drafts; non-draft operational requests require farmer verification
    assert_village_access(
        principal,
        village_lgd_code=village.lgd_code,
        district_lgd_code=village.district_lgd_code,
        require_verified_for_operational_write=(not payload.is_draft),
        is_operational_write=is_operational,
    )

    endpoint_tag = "POST:/api/v1/requests"
    req_hash = hashlib.sha256(json.dumps(payload.model_dump(), sort_keys=True, default=str).encode("utf-8")).hexdigest()

    if idempotency_key:
        existing_idem = (
            await db.execute(
                select(IdempotencyKey).where(
                    IdempotencyKey.key == idempotency_key,
                    IdempotencyKey.user_id == principal.user_id,
                    IdempotencyKey.endpoint == endpoint_tag,
                )
            )
        ).scalar_one_or_none()
        if existing_idem is not None:
            if existing_idem.request_hash != req_hash:
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail="Idempotency-Key already used with a different request payload.",
                )
            response.status_code = existing_idem.response_status
            return WaterRequestItem(**existing_idem.response_body_json)

    # Check if updating/syncing an existing client_draft_id offline draft
    existing_draft: WaterRequest | None = None
    if payload.client_draft_id:
        existing_draft = (
            await db.execute(
                select(WaterRequest).where(
                    WaterRequest.farmer_user_id == principal.user_id,
                    WaterRequest.client_draft_id == payload.client_draft_id,
                )
            )
        ).scalar_one_or_none()
        if existing_draft is not None and existing_draft.status != "draft":
            response.status_code = status.HTTP_200_OK
            return await _hydrate_request(db, existing_draft)

    if not payload.is_draft and principal.role == RoleId.FARMER:
        await _enforce_farmer_quota(
            db,
            farmer_user_id=principal.user_id,
            requested_volume_mcm=payload.requested_volume_mcm,
            exclude_request_id=existing_draft.id if existing_draft else None,
        )

    now = datetime.now(timezone.utc)
    target_status = "draft" if payload.is_draft else "submitted"

    if existing_draft is not None:
        row = existing_draft
        row.request_type = payload.request_type
        row.reason_code = payload.reason_code
        row.crop_name = payload.crop_name
        row.affected_area_acres = payload.affected_area_acres
        row.urgency_level = payload.urgency_level
        row.requested_volume_mcm = payload.requested_volume_mcm
        row.crop_stage_note = payload.crop_stage_note
        row.description = payload.description
        row.soil_report_id = payload.soil_report_id
        row.evidence_gps_json = payload.evidence_gps
        row.season = payload.season or "kharif"
        row.year = payload.year or now.year
        row.status = target_status
        row.version += 1
        hist = list(row.history_json or [])
        hist.append({"at": now.isoformat(), "actor_id": principal.user_id, "action": target_status, "version": row.version})
        row.history_json = hist
    else:
        prefix = "DRF" if payload.is_draft else "REQ"
        ref_code = f"{prefix}-{now.strftime('%Y%m%d')}-{secrets.token_hex(3).upper()}"
        row = WaterRequest(
            reference_code=ref_code,
            client_draft_id=payload.client_draft_id,
            farmer_user_id=principal.user_id,
            village_lgd_code=village.lgd_code,
            request_type=payload.request_type,
            reason_code=payload.reason_code,
            crop_name=payload.crop_name,
            affected_area_acres=payload.affected_area_acres,
            urgency_level=payload.urgency_level,
            requested_volume_mcm=payload.requested_volume_mcm,
            crop_stage_note=payload.crop_stage_note,
            description=payload.description,
            soil_report_id=payload.soil_report_id,
            evidence_gps_json=payload.evidence_gps,
            season=payload.season or "kharif",
            year=payload.year or now.year,
            status=target_status,
            version=1,
            history_json=[{"at": now.isoformat(), "actor_id": principal.user_id, "action": target_status, "version": 1}],
        )
        db.add(row)
    await db.flush()

    if not payload.is_draft:
        row.evidence_summary_json = await compute_request_evidence(db, row)
        row.evidence_checked_at = now
        farmer_user = await db.get(User, principal.user_id)
        if farmer_user is not None:
            await dispatch_farmer_notification(
                db,
                recipient=farmer_user,
                template_key="request_submitted",
                category="request_status",
                reference_type="water_request",
                reference_id=row.id,
                settings=settings,
                is_urgent=False,
                ref=row.reference_code,
            )

    item = await _hydrate_request(db, row)
    if idempotency_key:
        db.add(
            IdempotencyKey(
                key=idempotency_key,
                user_id=principal.user_id,
                endpoint=endpoint_tag,
                request_hash=req_hash,
                response_status=status.HTTP_201_CREATED,
                response_body_json=item.model_dump(mode="json"),
                expires_at=now + timedelta(hours=24),
            )
        )

    await record_audit_event(
        db,
        action="requests.draft_saved" if payload.is_draft else "requests.created",
        resource_type="water_request",
        resource_id=row.id,
        actor_user_id=principal.user_id,
        actor_role=principal.role.value,
        district_lgd_code=village.district_lgd_code,
        ip_address=principal.ip_address,
        outcome="allowed",
        details={"request_type": row.request_type, "village_lgd_code": row.village_lgd_code, "status": row.status},
    )
    await db.commit()
    return item


@router.patch("/{request_id}", response_model=WaterRequestItem)
async def update_farmer_request(
    request_id: str,
    payload: WaterRequestFarmerUpdate,
    principal: Principal = Depends(require_permission(Permission.REQUESTS_CREATE)),
    db: AsyncSession = Depends(get_db_session),
    settings: Settings = Depends(get_settings),
) -> WaterRequestItem:
    """Update a draft or reply to 'needs_more_info' with version history preserved."""
    req = await db.get(WaterRequest, request_id)
    if req is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Water request not found.")
    if req.farmer_user_id != principal.user_id:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Only the request owner can edit this request.")
    if req.status not in {"draft", "submitted", "needs_more_info"}:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Cannot edit request in status '{req.status}'. Withdraw or create a new request instead.",
        )

    village = await db.get(Village, req.village_lgd_code)
    assert_village_access(
        principal,
        village_lgd_code=req.village_lgd_code,
        district_lgd_code=village.district_lgd_code if village else None,
        require_verified_for_operational_write=(payload.submit_now and (req.request_type != "verification")),
        is_operational_write=(req.request_type != "verification"),
    )

    now = datetime.now(timezone.utc)
    if payload.request_type is not None:
        req.request_type = payload.request_type
    if payload.reason_code is not None:
        req.reason_code = payload.reason_code
    if payload.crop_name is not None:
        req.crop_name = payload.crop_name
    if payload.affected_area_acres is not None:
        req.affected_area_acres = payload.affected_area_acres
    if payload.urgency_level is not None:
        req.urgency_level = payload.urgency_level
    if payload.requested_volume_mcm is not None:
        req.requested_volume_mcm = payload.requested_volume_mcm
    if payload.crop_stage_note is not None:
        req.crop_stage_note = payload.crop_stage_note
    if payload.description is not None:
        req.description = payload.description
    if payload.soil_report_id is not None:
        req.soil_report_id = payload.soil_report_id
    if payload.evidence_gps is not None:
        req.evidence_gps_json = payload.evidence_gps

    if payload.submit_now and req.status in {"draft", "needs_more_info"}:
        if principal.role == RoleId.FARMER:
            await _enforce_farmer_quota(
                db,
                farmer_user_id=principal.user_id,
                requested_volume_mcm=req.requested_volume_mcm,
                exclude_request_id=req.id,
            )
        req.status = "under_review" if req.status == "needs_more_info" else "submitted"
        if req.reference_code.startswith("DRF-"):
            req.reference_code = f"REQ-{now.strftime('%Y%m%d')}-{secrets.token_hex(3).upper()}"

    req.version += 1
    hist = list(req.history_json or [])
    hist.append(
        {
            "at": now.isoformat(),
            "actor_id": principal.user_id,
            "action": f"edited_v{req.version}",
            "version": req.version,
            "status": req.status,
            "requested_volume_mcm": req.requested_volume_mcm,
        }
    )
    req.history_json = hist

    if req.status != "draft":
        req.evidence_summary_json = await compute_request_evidence(db, req)
        req.evidence_checked_at = now
        if payload.submit_now:
            farmer_user = await db.get(User, principal.user_id)
            if farmer_user is not None:
                await dispatch_farmer_notification(
                    db,
                    recipient=farmer_user,
                    template_key="request_submitted",
                    category="request_status",
                    reference_type="water_request",
                    reference_id=req.id,
                    settings=settings,
                    ref=req.reference_code,
                )

    await record_audit_event(
        db,
        action="requests.updated",
        resource_type="water_request",
        resource_id=req.id,
        actor_user_id=principal.user_id,
        actor_role=principal.role.value,
        district_lgd_code=village.district_lgd_code if village else None,
        ip_address=principal.ip_address,
        outcome="allowed",
        details={"version": req.version, "status": req.status},
    )
    await db.commit()
    return await _hydrate_request(db, req)


@router.post("/{request_id}/withdraw", response_model=WaterRequestItem)
async def withdraw_water_request(
    request_id: str,
    payload: WaterRequestWithdrawRequest,
    principal: Principal = Depends(require_permission(Permission.REQUESTS_CREATE)),
    db: AsyncSession = Depends(get_db_session),
) -> WaterRequestItem:
    """Allow a farmer to withdraw their own pending request."""
    req = await db.get(WaterRequest, request_id)
    if req is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Water request not found.")
    if req.farmer_user_id != principal.user_id:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Only the request owner can withdraw it.")
    if req.status in {"fulfilled", "withdrawn", "rejected", "expired"}:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=f"Request in status '{req.status}' cannot be withdrawn.")

    now = datetime.now(timezone.utc)
    req.status = "withdrawn"
    req.withdrawn_at = now
    req.outcome_reason = payload.reason
    hist = list(req.history_json or [])
    hist.append({"at": now.isoformat(), "actor_id": principal.user_id, "action": "withdrawn", "note": payload.reason})
    req.history_json = hist

    village = await db.get(Village, req.village_lgd_code)
    await record_audit_event(
        db,
        action="requests.withdrawn",
        resource_type="water_request",
        resource_id=req.id,
        actor_user_id=principal.user_id,
        actor_role=principal.role.value,
        district_lgd_code=village.district_lgd_code if village else None,
        ip_address=principal.ip_address,
        outcome="allowed",
        details={"reason": payload.reason},
    )
    await db.commit()
    return await _hydrate_request(db, req)


@router.post("/{request_id}/check-evidence", response_model=WaterRequestItem)
async def refresh_request_evidence(
    request_id: str,
    principal: Principal = Depends(require_permission(Permission.REQUESTS_READ)),
    db: AsyncSession = Depends(get_db_session),
) -> WaterRequestItem:
    """Re-run rule-based assistive evidence check for official review."""
    if principal.role == RoleId.FARMER:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Evidence checker refresh is for portal officials.")
    req = await db.get(WaterRequest, request_id)
    if req is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Water request not found.")
    village = await db.get(Village, req.village_lgd_code)
    assert_district_in_scope(principal, village.district_lgd_code if village else None)

    now = datetime.now(timezone.utc)
    req.evidence_summary_json = await compute_request_evidence(db, req)
    req.evidence_checked_at = now
    await db.commit()
    return await _hydrate_request(db, req)


@router.post("/{request_id}/attachments", response_model=AttachmentItem, status_code=status.HTTP_201_CREATED)
async def upload_request_attachment(
    request_id: str,
    file: UploadFile = File(...),
    principal: Principal = Depends(require_permission(Permission.REQUESTS_UPLOAD)),
    db: AsyncSession = Depends(get_db_session),
    settings: Settings = Depends(get_settings),
) -> AttachmentItem:
    req = await db.get(WaterRequest, request_id)
    if req is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Water request not found.")
    if req.farmer_user_id != principal.user_id:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Only the request owner may upload attachments.")

    stored, _ = await validate_and_store_upload(file, settings=settings, request_id=req.id, prefix="requests")
    att = RequestAttachment(
        request_id=req.id,
        uploaded_by=principal.user_id,
        original_filename=stored.original_filename,
        content_type=stored.content_type,
        size_bytes=stored.size_bytes,
        sha256_hex=stored.sha256_hex,
        storage_key=stored.storage_key,
        scan_status=stored.scan_status,
    )
    db.add(att)
    await db.flush()

    await record_audit_event(
        db,
        action="requests.attachment_uploaded",
        resource_type="request_attachment",
        resource_id=att.id,
        actor_user_id=principal.user_id,
        actor_role=principal.role.value,
        ip_address=principal.ip_address,
        outcome="allowed",
        details={"size_bytes": att.size_bytes, "content_type": att.content_type},
    )
    await db.commit()
    return AttachmentItem(
        id=att.id,
        original_filename=att.original_filename,
        content_type=att.content_type,
        size_bytes=att.size_bytes,
        sha256_hex=att.sha256_hex,
        scan_status=att.scan_status,
        created_at=att.created_at,
    )


@router.post("/{request_id}/review", response_model=WaterRequestItem)
async def review_water_request(
    request_id: str,
    payload: WaterRequestReview,
    principal: Principal = Depends(require_permission(Permission.REQUESTS_REVIEW)),
    db: AsyncSession = Depends(get_db_session),
    settings: Settings = Depends(get_settings),
) -> WaterRequestItem:
    req = await db.get(WaterRequest, request_id)
    if req is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Water request not found.")

    village = await db.get(Village, req.village_lgd_code)
    district_lgd = village.district_lgd_code if village else None
    assert_district_in_scope(principal, district_lgd)

    if payload.decision in {"rejected", "partially_approved", "needs_more_info"} and len(payload.review_notes.strip()) < 5:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Clear review reason notes (>=5 chars) are mandatory for '{payload.decision}'.",
        )

    now = datetime.now(timezone.utc)
    req.status = payload.decision
    req.reviewed_by = principal.user_id
    req.review_notes = payload.review_notes
    req.reviewed_at = now
    if payload.decision == "needs_more_info":
        req.info_requested_prompt = payload.review_notes
    elif payload.decision == "partially_approved":
        if payload.approved_volume_mcm is None:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="approved_volume_mcm is required for partially_approved decisions.",
            )
        req.approved_volume_mcm = payload.approved_volume_mcm
    elif payload.decision == "approved":
        req.approved_volume_mcm = payload.approved_volume_mcm or req.requested_volume_mcm

    hist = list(req.history_json or [])
    hist.append(
        {
            "at": now.isoformat(),
            "actor_id": principal.user_id,
            "action": payload.decision,
            "approved_volume_mcm": req.approved_volume_mcm,
            "note": payload.review_notes,
        }
    )
    req.history_json = hist

    tpl_map = {
        "needs_more_info": "request_needs_more_info",
        "approved": "request_approved",
        "partially_approved": "request_partially_approved",
        "rejected": "request_rejected",
    }
    farmer = await db.get(User, req.farmer_user_id)
    if farmer is not None:
        tpl_key = tpl_map.get(payload.decision, "request_approved")
        await dispatch_farmer_notification(
            db,
            recipient=farmer,
            template_key=tpl_key,
            category="request_review",
            reference_type="water_request",
            reference_id=req.id,
            settings=settings,
            is_urgent=True,
            ref=req.reference_code,
            note=payload.review_notes,
            title=f"Water request {req.reference_code}: {payload.decision}",
            body=payload.review_notes,
        )

    await record_audit_event(
        db,
        action="requests.reviewed",
        resource_type="water_request",
        resource_id=req.id,
        actor_user_id=principal.user_id,
        actor_role=principal.role.value,
        district_lgd_code=district_lgd,
        ip_address=principal.ip_address,
        outcome="allowed",
        details={"decision": payload.decision, "approved_volume_mcm": req.approved_volume_mcm},
    )
    await db.commit()
    return await _hydrate_request(db, req)


@router.post("/bulk-review", response_model=WaterRequestListResponse)
async def bulk_review_water_requests(
    payload: BulkRequestReviewPayload,
    principal: Principal = Depends(require_permission(Permission.REQUESTS_REVIEW)),
    db: AsyncSession = Depends(get_db_session),
    settings: Settings = Depends(get_settings),
) -> WaterRequestListResponse:
    """Safe scoped bulk review with per-item RBAC, localized notifications & audit logging."""
    now = datetime.now(timezone.utc)
    updated_items: list[WaterRequestItem] = []
    tpl_map = {"approved": "request_approved", "rejected": "request_rejected"}
    for rid in payload.request_ids:
        req = await db.get(WaterRequest, rid)
        if req is None:
            continue
        village = await db.get(Village, req.village_lgd_code)
        district_lgd = village.district_lgd_code if village else None
        assert_district_in_scope(principal, district_lgd)
        req.status = payload.decision
        req.reviewed_by = principal.user_id
        req.review_notes = payload.review_notes
        req.reviewed_at = now
        if payload.decision == "approved":
            req.approved_volume_mcm = req.approved_volume_mcm or req.requested_volume_mcm

        farmer = await db.get(User, req.farmer_user_id)
        if farmer is not None:
            await dispatch_farmer_notification(
                db,
                recipient=farmer,
                template_key=tpl_map.get(payload.decision, "request_approved"),
                category="request_review",
                reference_type="water_request",
                reference_id=req.id,
                settings=settings,
                is_urgent=True,
                ref=req.reference_code,
                note=payload.review_notes,
                title=f"Water request {req.reference_code}: {payload.decision}",
                body=payload.review_notes,
            )

        await record_audit_event(
            db,
            action="requests.bulk_reviewed",
            resource_type="water_request",
            resource_id=req.id,
            actor_user_id=principal.user_id,
            actor_role=principal.role.value,
            district_lgd_code=district_lgd,
            ip_address=principal.ip_address,
            outcome="allowed",
            details={"decision": payload.decision, "notes": payload.review_notes},
        )
        updated_items.append(await _hydrate_request(db, req))

    await db.commit()
    return WaterRequestListResponse(items=updated_items, total=len(updated_items))
