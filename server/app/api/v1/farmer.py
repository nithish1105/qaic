"""Farmer Portal aggregated dashboard, onboarding/profile, accessibility & privacy routes."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any, Literal

from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import build_user_summary, require_permission
from app.groundwater.analytics import get_farmer_groundwater_and_soil_cards
from app.models.admin import SoilReport, SystemSetting
from app.models.auth import User
from app.models.demand import VillageDemandPeriod, VillageStressIndex
from app.models.network import Canal, Reservoir, VillageSourceLink
from app.models.operations import (
    AllocationResult,
    AllocationRun,
    Notification,
    WaterRequest,
)
from app.models.optimizer import AllocationPeriodDelivery
from app.models.regions import Village
from app.models.timeseries import RainfallObservation, SatelliteObservation
from app.db.base import get_db_session
from app.policy.rbac import Permission, Principal, RoleId, assert_village_access
from app.services.audit import record_audit_event

router = APIRouter(prefix="/farmer", tags=["farmer_portal"])

RECOMMENDATION_NOTICE = "Recommendations only. Dam and canal operations remain under authorized human control."


class FarmerProfilePatchRequest(BaseModel):
    preferred_locale: Literal["en", "te", "hi", "ta"] | None = None
    village_lgd_code: int | None = None
    land_parcel_ref: str | None = Field(default=None, max_length=120)
    land_area_acres: float | None = Field(default=None, gt=0, le=5000)
    farm_profile: dict[str, Any] | None = None
    notification_prefs: dict[str, Any] | None = None
    accessibility_prefs: dict[str, Any] | None = None
    accept_privacy_notice: bool = False
    complete_onboarding: bool = False


class FarmerDeletionRequest(BaseModel):
    reason: str = Field(default="Requested via Farmer Portal privacy settings", min_length=3, max_length=500)


def _format_equivalents(m3: float) -> dict[str, Any]:
    """Translate cubic metres into plain farmer-relatable figures (~tanker loads & ~acre-days)."""
    tankers_10k_l = max(0, round(m3 / 10.0))  # 10,000 L agricultural tanker = 10 m3
    acre_inches = round(m3 / 102.79, 1)  # 1 acre-inch ~ 102.79 m3
    return {
        "m3": round(m3, 1),
        "tanker_loads_10k_liters": tankers_10k_l,
        "acre_inches": acre_inches,
    }


@router.get("/dashboard")
async def get_farmer_dashboard(
    village_lgd_code: int | None = Query(default=None),
    principal: Principal = Depends(require_permission(Permission.PROFILE_SELF)),
    db: AsyncSession = Depends(get_db_session),
) -> dict[str, Any]:
    """Single-round-trip lightweight dashboard bundle tailored for 360px farmer mobile view."""
    user = await db.get(User, principal.user_id)
    if user is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found.")

    target_v = user.village_lgd_code if principal.role == RoleId.FARMER else (village_lgd_code or user.village_lgd_code)
    user_summary = await build_user_summary(db, user)

    if target_v is None:
        return {
            "needs_onboarding": True,
            "user": user_summary.model_dump(mode="json"),
            "village_source": None,
            "approved_allocation": None,
            "crop_demand": None,
            "weather_strip": None,
            "quota": {"seasonal_submitted": 0, "max_requests_per_season": 5, "max_extra_volume_mcm": 1.0},
            "latest_requests": [],
            "soil_reports": [],
            "unread_notifications_count": 0,
            "recommendation_notice": RECOMMENDATION_NOTICE,
        }

    village = await db.get(Village, target_v)
    if village is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"Village LGD {target_v} not found.")
    assert_village_access(principal, village_lgd_code=target_v, district_lgd_code=village.district_lgd_code)

    # 1. Water source & reach diagram info
    vsl = (
        await db.execute(select(VillageSourceLink).where(VillageSourceLink.village_lgd_code == target_v))
    ).scalar_one_or_none()
    canal = await db.get(Canal, vsl.canal_id) if (vsl and vsl.canal_id) else None
    reservoir = None
    if vsl and vsl.reservoir_id:
        reservoir = await db.get(Reservoir, vsl.reservoir_id)
    elif canal and canal.reservoir_id:
        reservoir = await db.get(Reservoir, canal.reservoir_id)

    village_source = None
    if vsl is not None:
        village_source = {
            "village_lgd_code": target_v,
            "village_name_en": village.name_en,
            "reach_position": vsl.reach_position or "middle",
            "canal_name": canal.name_en if canal else "Regional Distributary",
            "canal_code": canal.code if canal else None,
            "reservoir_name": reservoir.name_en if reservoir else "Basin Source",
            "reservoir_code": reservoir.code if reservoir else None,
            "share_fraction": float(vsl.share_fraction),
            "is_demo": bool(vsl.is_demo or (canal.is_demo if canal else True)),
        }

    # 2. Approved (or pending fallback) water allocation + 4-week timeline bars
    approved_row = (
        await db.execute(
            select(AllocationRun, AllocationResult)
            .join(AllocationResult, AllocationResult.run_id == AllocationRun.id)
            .where(
                AllocationResult.village_lgd_code == target_v,
                AllocationRun.run_type == "basin_allocation",
                AllocationRun.status == "approved",
                AllocationRun.is_visible_to_farmers.is_(True),
            )
            .order_by(AllocationRun.created_at.desc())
            .limit(1)
        )
    ).first()

    alloc_bundle: dict[str, Any]
    if approved_row is not None:
        run, res = approved_row
        p_rows = list(
            (
                await db.execute(
                    select(AllocationPeriodDelivery)
                    .where(
                        AllocationPeriodDelivery.run_id == run.id,
                        AllocationPeriodDelivery.village_lgd_code == target_v,
                        AllocationPeriodDelivery.scenario == "normal",
                    )
                    .order_by(AllocationPeriodDelivery.period_index.asc())
                )
            )
            .scalars()
            .all()
        )
        by_wk: dict[int, dict[str, float]] = {}
        for p in p_rows:
            bk = by_wk.setdefault(p.period_index, {"demand_m3": 0.0, "allocated_m3": 0.0})
            bk["demand_m3"] += float(p.demand_m3)
            bk["allocated_m3"] += float(p.allocated_m3)
        weeks: list[dict[str, Any]] = []
        for idx_w in range(1, max(1, min(4, run.horizon_weeks)) + 1):
            w_data = by_wk.get(idx_w)
            if w_data:
                w_alloc = round(w_data["allocated_m3"], 1)
                w_dem = round(w_data["demand_m3"], 1)
            else:
                w_alloc = round((float(res.allocated_mcm) * 1e6) / max(1, run.horizon_weeks), 1)
                w_dem = round((float(res.demand_mcm) * 1e6) / max(1, run.horizon_weeks), 1)
            weeks.append(
                {
                    "week_index": idx_w,
                    "label": f"Week {idx_w}",
                    "allocated_m3": w_alloc,
                    "demand_m3": w_dem,
                    "pct": round(min(100.0, (w_alloc / max(1.0, w_dem)) * 100.0), 1),
                }
            )
        w1_m3: float = float(weeks[0]["allocated_m3"]) if weeks else round(
            (float(res.allocated_mcm) * 1e6) / max(1, run.horizon_weeks), 1
        )
        alloc_bundle = {
            "has_approved_plan": True,
            "run_id": run.id,
            "run_code": run.run_code,
            "season": run.season,
            "weekly_planned_m3": w1_m3,
            "equivalents": _format_equivalents(w1_m3),
            "satisfaction_pct": round(res.satisfaction_pct, 1),
            "status_label": f"Approved plan ({run.run_code})",
            "transfer_notice": (run.metrics_json or {}).get("transfer_notice"),
            "weeks": weeks,
            "updated_at": (run.completed_at or run.created_at).isoformat(),
            "is_demo": run.is_demo,
        }
    else:
        alloc_bundle = {
            "has_approved_plan": False,
            "run_id": None,
            "run_code": None,
            "season": "kharif",
            "weekly_planned_m3": 0.0,
            "equivalents": _format_equivalents(0.0),
            "satisfaction_pct": 0.0,
            "status_label": "No published schedule yet",
            "weeks": [],
            "updated_at": None,
            "is_demo": True,
        }

    # 3. Village Crop Need (FAO-56 estimated)
    dem_rows = list(
        (
            await db.execute(
                select(VillageDemandPeriod)
                .where(
                    VillageDemandPeriod.village_lgd_code == target_v,
                    VillageDemandPeriod.scenario == "normal",
                    VillageDemandPeriod.period_type == "weekly",
                )
                .order_by(VillageDemandPeriod.period_index.asc())
            )
        )
        .scalars()
        .all()
    )
    crop_demand = None
    if dem_rows:
        d0 = dem_rows[0]
        crops = [str(c.get("crop_name") or c.get("crop_code") or "Crop") for c in (d0.crop_breakdown_json or [])[:4]]
        weekly_need = round(float(d0.total_demand_m3), 1)
        crop_demand = {
            "weekly_need_m3": weekly_need,
            "equivalents": _format_equivalents(weekly_need),
            "uncertainty_low_m3": round(float(d0.uncertainty_low_m3), 1),
            "uncertainty_high_m3": round(float(d0.uncertainty_high_m3), 1),
            "current_week_label": d0.period_label,
            "crops_grown": crops,
            "quality_flag": d0.quality_flag,
            "how_calculated": [
                f"Based on FAO-56 Penman-Monteith crop evapotranspiration (ET0 {d0.et0_mm_day:.1f} mm/day).",
                f"Accounts for effective rainfall ({d0.effective_rainfall_mm:.1f} mm) and village crop mix.",
                "Protected village drinking-water reserve is prioritized first before irrigation allocation.",
            ],
            "is_demo": d0.is_demo,
        }

    # 4. Weather & soil moisture strip
    cutoff_7d = datetime.now(timezone.utc) - timedelta(days=7)
    rain_rows = list(
        (
            await db.execute(
                select(RainfallObservation).where(
                    RainfallObservation.district_lgd_code == village.district_lgd_code,
                    RainfallObservation.observed_at >= cutoff_7d,
                )
            )
        )
        .scalars()
        .all()
    )
    sat = (
        await db.execute(
            select(SatelliteObservation)
            .where(SatelliteObservation.village_lgd_code == target_v)
            .order_by(SatelliteObservation.observed_at.desc())
            .limit(1)
        )
    ).scalar_one_or_none()
    vsi = (
        await db.execute(
            select(VillageStressIndex)
            .where(VillageStressIndex.village_lgd_code == target_v)
            .order_by(VillageStressIndex.computed_at.desc())
            .limit(1)
        )
    ).scalar_one_or_none()
    weather_strip = {
        "rainfall_7d_mm": round(sum(float(r.rainfall_mm) for r in rain_rows), 1) if rain_rows else (round(float(dem_rows[0].rainfall_mm), 1) if dem_rows else 0.0),
        "soil_moisture_index": round(float(sat.soil_moisture_index), 2) if sat else None,
        "stress_category": vsi.stress_category if vsi else "moderate",
        "quality_label": "Estimated / Demo data",
        "updated_at": (sat.observed_at if sat else (vsi.computed_at if vsi else datetime.now(timezone.utc))).isoformat(),
    }

    # 5. Seasonal quota & farmer's own requests / soil reports / unread notices
    s_max_req = await db.get(SystemSetting, "max_farmer_requests_per_season")
    s_max_vol = await db.get(SystemSetting, "max_farmer_extra_volume_mcm")
    max_req = int((s_max_req.value_json or {}).get("max_requests", 5)) if s_max_req else 5
    max_vol = float((s_max_vol.value_json or {}).get("max_mcm", 1.0)) if s_max_vol else 1.0

    my_reqs = list(
        (
            await db.execute(
                select(WaterRequest)
                .where(WaterRequest.farmer_user_id == user.id)
                .order_by(WaterRequest.created_at.desc())
                .limit(10)
            )
        )
        .scalars()
        .all()
    )
    submitted_count = sum(1 for r in my_reqs if r.status not in {"draft", "withdrawn", "expired"})

    my_soil = list(
        (
            await db.execute(
                select(SoilReport)
                .where(SoilReport.farmer_user_id == user.id)
                .order_by(SoilReport.created_at.desc())
                .limit(5)
            )
        )
        .scalars()
        .all()
    )
    unread_count = len(
        (
            await db.execute(
                select(Notification.id).where(
                    Notification.recipient_user_id == user.id,
                    Notification.read_at.is_(None),
                )
            )
        )
        .scalars()
        .all()
    )

    gw_soil = await get_farmer_groundwater_and_soil_cards(db, village_lgd_code=target_v)

    return {
        "needs_onboarding": user.onboarding_completed_at is None and user.privacy_consent_at is None,
        "user": user_summary.model_dump(mode="json"),
        "village_source": village_source,
        "approved_allocation": alloc_bundle,
        "crop_demand": crop_demand,
        "weather_strip": weather_strip,
        "groundwater_status": gw_soil["groundwater"],
        "soil_moisture_status": gw_soil["soil_moisture"],
        "quota": {
            "seasonal_submitted": submitted_count,
            "max_requests_per_season": max_req,
            "remaining_requests": max(0, max_req - submitted_count),
            "max_extra_volume_mcm": max_vol,
        },
        "latest_requests": [
            {
                "id": r.id,
                "reference_code": r.reference_code,
                "request_type": r.request_type,
                "requested_volume_mcm": r.requested_volume_mcm,
                "approved_volume_mcm": r.approved_volume_mcm,
                "allocated_extra_mcm": r.allocated_extra_mcm,
                "crop_name": r.crop_name,
                "status": r.status,
                "version": r.version,
                "review_notes": r.review_notes,
                "info_requested_prompt": r.info_requested_prompt,
                "outcome_reason": r.outcome_reason,
                "created_at": r.created_at.isoformat(),
            }
            for r in my_reqs
        ],
        "soil_reports": [
            {
                "id": sr.id,
                "reference_code": sr.reference_code,
                "status": sr.status,
                "ocr_status": sr.ocr_status,
                "ocr_confidence": sr.ocr_confidence,
                "extracted_fields": sr.farmer_corrected_fields_json or sr.extracted_fields_json or {},
                "created_at": sr.created_at.isoformat(),
            }
            for sr in my_soil
        ],
        "unread_notifications_count": unread_count,
        "recommendation_notice": RECOMMENDATION_NOTICE,
    }


@router.patch("/me/profile")
async def update_my_farmer_profile(
    payload: FarmerProfilePatchRequest,
    principal: Principal = Depends(require_permission(Permission.PROFILE_SELF)),
    db: AsyncSession = Depends(get_db_session),
) -> dict[str, Any]:
    """Update language, optional farm profile, village link, accessibility, notification prefs & privacy consent."""
    user = await db.get(User, principal.user_id)
    if user is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found.")

    now = datetime.now(timezone.utc)
    if payload.preferred_locale is not None:
        user.preferred_locale = payload.preferred_locale

    if payload.village_lgd_code is not None and payload.village_lgd_code != user.village_lgd_code:
        v = await db.get(Village, payload.village_lgd_code)
        if v is None:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Unknown village LGD code.")
        user.village_lgd_code = v.lgd_code
        if user.role_id == RoleId.FARMER.value:
            # Changing village re-triggers admin land/village verification
            user.verification_status = "pending"
            user.verified_by = None
            user.verified_at = None

    if payload.land_parcel_ref is not None:
        user.land_parcel_ref = payload.land_parcel_ref.strip() or None
    if payload.land_area_acres is not None:
        user.land_area_acres = payload.land_area_acres
    if payload.farm_profile is not None:
        merged = dict(user.farm_profile_json or {})
        merged.update(payload.farm_profile)
        user.farm_profile_json = merged
    if payload.notification_prefs is not None:
        merged_np = dict(user.notification_prefs_json or {})
        merged_np.update(payload.notification_prefs)
        user.notification_prefs_json = merged_np
    if payload.accessibility_prefs is not None:
        merged_acc = dict(user.accessibility_prefs_json or {})
        merged_acc.update(payload.accessibility_prefs)
        user.accessibility_prefs_json = merged_acc
    if payload.accept_privacy_notice and user.privacy_consent_at is None:
        user.privacy_consent_at = now
    if payload.complete_onboarding and user.onboarding_completed_at is None:
        user.onboarding_completed_at = now

    await record_audit_event(
        db,
        action="farmer.profile_updated",
        resource_type="user",
        resource_id=user.id,
        actor_user_id=principal.user_id,
        actor_role=principal.role.value,
        ip_address=principal.ip_address,
        outcome="allowed",
        details={
            "locale": user.preferred_locale,
            "village_lgd_code": user.village_lgd_code,
            "privacy_consented": bool(user.privacy_consent_at),
        },
    )
    await db.commit()
    summary = await build_user_summary(db, user)
    return summary.model_dump(mode="json")


@router.get("/me/export")
async def export_my_farmer_data(
    principal: Principal = Depends(require_permission(Permission.PROFILE_SELF)),
    db: AsyncSession = Depends(get_db_session),
) -> dict[str, Any]:
    """Download-my-data export: strictly scoped to the authenticated user's own records."""
    user = await db.get(User, principal.user_id)
    if user is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found.")

    summary = await build_user_summary(db, user)
    reqs = list(
        (await db.execute(select(WaterRequest).where(WaterRequest.farmer_user_id == user.id).order_by(WaterRequest.created_at.desc())))
        .scalars()
        .all()
    )
    soil = list(
        (await db.execute(select(SoilReport).where(SoilReport.farmer_user_id == user.id).order_by(SoilReport.created_at.desc())))
        .scalars()
        .all()
    )
    notifs = list(
        (await db.execute(select(Notification).where(Notification.recipient_user_id == user.id).order_by(Notification.created_at.desc())))
        .scalars()
        .all()
    )

    await record_audit_event(
        db,
        action="farmer.data_exported",
        resource_type="user",
        resource_id=user.id,
        actor_user_id=principal.user_id,
        actor_role=principal.role.value,
        ip_address=principal.ip_address,
        outcome="allowed",
        details={"requests": len(reqs), "soil_reports": len(soil), "notifications": len(notifs)},
    )
    await db.commit()

    return {
        "exported_at": datetime.now(timezone.utc).isoformat(),
        "privacy_notice": "Q-WATER AP personal data export. Sensitive authentication hashes are excluded.",
        "profile": summary.model_dump(mode="json"),
        "water_requests": [
            {
                "id": r.id,
                "reference_code": r.reference_code,
                "village_lgd_code": r.village_lgd_code,
                "request_type": r.request_type,
                "requested_volume_mcm": r.requested_volume_mcm,
                "approved_volume_mcm": r.approved_volume_mcm,
                "status": r.status,
                "description": r.description,
                "outcome_reason": r.outcome_reason,
                "created_at": r.created_at.isoformat(),
            }
            for r in reqs
        ],
        "soil_reports": [
            {
                "id": sr.id,
                "reference_code": sr.reference_code,
                "sample_date": sr.sample_date.isoformat(),
                "status": sr.status,
                "extracted_fields": sr.extracted_fields_json,
                "farmer_corrected_fields": sr.farmer_corrected_fields_json,
                "created_at": sr.created_at.isoformat(),
            }
            for sr in soil
        ],
        "notifications": [
            {
                "id": n.id,
                "channel": n.channel,
                "locale": n.locale,
                "title": n.title,
                "body": n.body,
                "delivery_status": n.delivery_status,
                "created_at": n.created_at.isoformat(),
            }
            for n in notifs
        ],
    }


@router.post("/me/deletion-request")
async def request_farmer_data_deletion(
    payload: FarmerDeletionRequest,
    principal: Principal = Depends(require_permission(Permission.PROFILE_SELF)),
    db: AsyncSession = Depends(get_db_session),
) -> dict[str, Any]:
    """Record a verifiable account/personal-data deletion request for administrator processing."""
    user = await db.get(User, principal.user_id)
    if user is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found.")

    now = datetime.now(timezone.utc)
    user.deletion_requested_at = now
    user.deletion_reason = payload.reason

    await record_audit_event(
        db,
        action="farmer.deletion_requested",
        resource_type="user",
        resource_id=user.id,
        actor_user_id=principal.user_id,
        actor_role=principal.role.value,
        ip_address=principal.ip_address,
        outcome="allowed",
        details={"reason": payload.reason},
    )
    await db.commit()
    return {
        "status": "deletion_requested",
        "requested_at": now.isoformat(),
        "detail": "Your data deletion request has been logged and will be completed while preserving anonymized statutory audit logs.",
    }
