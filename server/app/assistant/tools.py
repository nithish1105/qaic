"""Fixed read-only backend tool catalog enforced with caller RBAC and regional/village scopes."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any
from urllib.parse import urlencode

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.assistant.grounding import extract_numbers_from_text, sanitize_untrusted_text
from app.groundwater.analytics import get_farmer_groundwater_and_soil_cards, get_groundwater_trends
from app.models.demand import VillageDemandPeriod
from app.models.iot import DeviceInstallation, IoTDevice
from app.models.network import Canal, Reservoir, VillageSourceLink
from app.models.operations import AllocationResult, AllocationRun, Notification, WaterRequest
from app.models.optimizer import AllocationConstraintShadow
from app.models.regions import Village
from app.models.timeseries import RainfallObservation, ReservoirObservation, SensorReading
from app.policy.rbac import (
    Principal,
    RoleId,
    assert_district_in_scope,
    assert_village_access,
    principal_has_district_scope,
)

ASSISTANT_TOOL_CATALOG: list[dict[str, Any]] = [
    {"name": "get_village_allocation", "mode": "farmer", "access": "read_only", "description": "Read published approved weekly water allocation for the farmer's own village."},
    {"name": "get_water_source_info", "mode": "farmer", "access": "read_only", "description": "Read linked canal, reservoir, and head/middle/tail reach position for the farmer's village."},
    {"name": "get_crop_need", "mode": "farmer", "access": "read_only", "description": "Read FAO-56 estimated weekly crop water demand and uncertainty range for the village."},
    {"name": "get_request_status", "mode": "farmer", "access": "read_only", "description": "Read status and sanctioned review notes of the farmer's own additional-water requests."},
    {"name": "get_weather_summary", "mode": "farmer", "access": "read_only", "description": "Read recent 7-day district/village rainfall observations."},
    {"name": "get_groundwater_summary", "mode": "both", "access": "read_only", "description": "Read farmer-safe groundwater level AND soil moisture sensor status near village, or district piezometer and soil moisture telemetry for officials."},
    {"name": "get_notices", "mode": "farmer", "access": "read_only", "description": "Read recent sanitized notifications addressed directly to the caller."},
    {"name": "explain_shortage", "mode": "both", "access": "read_only", "description": "Explain supply constraints strictly from Prompt 6 rule-based binding constraint records."},
    {"name": "get_help_content", "mode": "both", "access": "read_only", "description": "Provide official water office helpline and portal navigation help."},
    {"name": "prepare_water_request_prefill", "mode": "farmer", "access": "guided_ui_prefill_only", "description": "Prepare a /farmer/request URL prefill that still requires explicit user tap to confirm and submit."},
    {"name": "get_admin_plan_status", "mode": "official", "access": "read_only", "description": "Read latest basin allocation plans and equity metrics within official scope."},
    {"name": "get_pending_approvals", "mode": "official", "access": "read_only", "description": "Read count of allocation runs awaiting water_admin sign-off and open farmer requests."},
    {"name": "get_reservoir_status", "mode": "official", "access": "read_only", "description": "Read latest reservoir live fill % and storage telemetry within scope."},
    {"name": "get_data_health", "mode": "official", "access": "read_only", "description": "Read IoT device health breakdown (online/silent/faulty/maintenance) and suspect reading queue count."},
]


def get_role_tool_schemas(role: RoleId) -> list[dict[str, Any]]:
    """Build OpenAI/Groq function-calling tool schemas restricted strictly to caller's role."""
    is_farmer = role == RoleId.FARMER
    allowed_modes = {"farmer", "both"} if is_farmer else {"official", "both"}
    schemas: list[dict[str, Any]] = []
    for item in ASSISTANT_TOOL_CATALOG:
        if item["mode"] not in allowed_modes:
            continue
        if item["name"] == "prepare_water_request_prefill":
            params: dict[str, Any] = {
                "type": "object",
                "properties": {
                    "crop": {"type": "string", "description": "Crop name such as Paddy, Cotton, Chilli, Maize."},
                    "acres": {"type": "number", "description": "Affected crop acreage."},
                    "reason": {
                        "type": "string",
                        "enum": ["delayed_canal_supply", "crop_stage_critical", "low_rainfall", "pump_failure", "other"],
                    },
                },
            }
        else:
            params = {"type": "object", "properties": {}}
        schemas.append(
            {
                "type": "function",
                "function": {
                    "name": item["name"],
                    "description": item["description"],
                    "parameters": params,
                },
            }
        )
    return schemas


async def _resolve_farmer_village(db: AsyncSession, principal: Principal, requested_village_lgd: int | None = None) -> Village:
    target_v = principal.village_lgd_code if principal.role == RoleId.FARMER else (requested_village_lgd or principal.village_lgd_code)
    if target_v is None:
        v = (await db.execute(select(Village).order_by(Village.lgd_code.asc()).limit(1))).scalar_one_or_none()
        if v is None:
            raise PermissionError("No village linked to profile.")
        if principal.role == RoleId.FARMER:
            raise PermissionError("Farmer profile is not yet linked to a village.")
        target_v = v.lgd_code

    village = await db.get(Village, target_v)
    if village is None:
        raise ValueError(f"Village LGD {target_v} not found.")
    assert_village_access(principal, village_lgd_code=target_v, district_lgd_code=village.district_lgd_code)
    return village


async def tool_get_village_allocation(db: AsyncSession, principal: Principal, village_lgd: int | None = None) -> dict[str, Any]:
    village = await _resolve_farmer_village(db, principal, village_lgd)
    rows = (
        await db.execute(
            select(AllocationResult, AllocationRun)
            .join(AllocationRun, AllocationRun.id == AllocationResult.run_id)
            .where(
                AllocationResult.village_lgd_code == village.lgd_code,
                AllocationRun.run_type == "basin_allocation",
                AllocationRun.status == "approved",
                AllocationRun.is_visible_to_farmers.is_(True),
            )
            .order_by(AllocationRun.completed_at.desc(), AllocationRun.created_at.desc())
            .limit(1)
        )
    ).first()
    if rows is None:
        return {
            "found": False,
            "village_lgd_code": village.lgd_code,
            "village_name_en": village.name_en,
            "source_label": "No published approved allocation schedule yet",
            "is_demo": True,
        }
    res, run = rows
    w_m3 = round((float(res.allocated_mcm) * 1e6) / max(1, run.horizon_weeks), 1)
    tankers = max(0, round(w_m3 / 10.0))
    pub_dt = (run.completed_at or run.created_at).date().isoformat()
    return {
        "found": True,
        "village_lgd_code": village.lgd_code,
        "village_name_en": village.name_en,
        "run_code": run.run_code,
        "season": run.season,
        "weekly_planned_m3": w_m3,
        "tankers_approx": tankers,
        "satisfaction_pct": round(float(res.satisfaction_pct), 1),
        "published_date": pub_dt,
        "source_label": f"Approved plan {run.run_code} published on {pub_dt}",
        "is_demo": bool(run.is_demo),
    }


async def tool_get_water_source_info(db: AsyncSession, principal: Principal, village_lgd: int | None = None) -> dict[str, Any]:
    village = await _resolve_farmer_village(db, principal, village_lgd)
    vsl = (
        await db.execute(select(VillageSourceLink).where(VillageSourceLink.village_lgd_code == village.lgd_code))
    ).scalar_one_or_none()
    if vsl is None:
        return {
            "found": False,
            "village_name_en": village.name_en,
            "source_label": "Village source mapping unavailable",
            "is_demo": True,
        }
    canal = await db.get(Canal, vsl.canal_id) if vsl.canal_id else None
    res = await db.get(Reservoir, vsl.reservoir_id) if vsl.reservoir_id else (await db.get(Reservoir, canal.reservoir_id) if canal else None)
    return {
        "found": True,
        "village_name_en": village.name_en,
        "canal_name": canal.name_en if canal else "Regional Distributary",
        "canal_code": canal.code if canal else "D1",
        "reservoir_name": res.name_en if res else "Basin Reservoir",
        "reach_position": vsl.reach_position or "middle",
        "source_label": "Validated physical water network link",
        "is_demo": bool(vsl.is_demo or (canal.is_demo if canal else True)),
    }


async def tool_get_crop_need(db: AsyncSession, principal: Principal, village_lgd: int | None = None) -> dict[str, Any]:
    village = await _resolve_farmer_village(db, principal, village_lgd)
    d0 = (
        await db.execute(
            select(VillageDemandPeriod)
            .where(VillageDemandPeriod.village_lgd_code == village.lgd_code, VillageDemandPeriod.scenario == "normal")
            .order_by(VillageDemandPeriod.period_index.asc())
            .limit(1)
        )
    ).scalar_one_or_none()
    if d0 is None:
        return {"found": False, "village_name_en": village.name_en, "source_label": "Crop demand not computed yet", "is_demo": True}
    m3 = round(float(d0.total_demand_m3), 1)
    return {
        "found": True,
        "village_name_en": village.name_en,
        "weekly_need_m3": m3,
        "tankers_approx": max(0, round(m3 / 10.0)),
        "uncertainty_low_m3": round(float(d0.uncertainty_low_m3), 1),
        "uncertainty_high_m3": round(float(d0.uncertainty_high_m3), 1),
        "et0_mm_day": round(float(d0.et0_mm_day), 1),
        "quality_flag": d0.quality_flag,
        "source_label": f"FAO-56 Penman-Monteith crop demand ({d0.period_label})",
        "is_demo": bool(d0.is_demo),
    }


async def tool_get_request_status(db: AsyncSession, principal: Principal) -> dict[str, Any]:
    reqs = list(
        (
            await db.execute(
                select(WaterRequest)
                .where(WaterRequest.farmer_user_id == principal.user_id)
                .order_by(WaterRequest.created_at.desc())
                .limit(3)
            )
        )
        .scalars()
        .all()
    )
    if not reqs:
        return {"found": False, "count": 0, "items": [], "source_label": "Farmer water requests ledger", "is_demo": True}
    r0 = reqs[0]
    req_m3 = round(float(r0.requested_volume_mcm or 0.0) * 1e6, 1)
    safe_note = sanitize_untrusted_text(r0.outcome_reason or r0.review_notes)
    return {
        "found": True,
        "count": len(reqs),
        "latest_ref": r0.reference_code,
        "latest_status": r0.status,
        "requested_m3": req_m3,
        "requested_tankers": max(0, round(req_m3 / 10.0)),
        "safe_note": safe_note,
        "created_date": r0.created_at.date().isoformat(),
        "source_label": f"Farmer request {r0.reference_code} recorded on {r0.created_at.date().isoformat()}",
        "is_demo": False,
    }


async def tool_get_weather_summary(db: AsyncSession, principal: Principal, village_lgd: int | None = None) -> dict[str, Any]:
    village = await _resolve_farmer_village(db, principal, village_lgd)
    cutoff = datetime.now(timezone.utc) - timedelta(days=7)
    r_rows = list(
        (
            await db.execute(
                select(RainfallObservation).where(
                    RainfallObservation.district_lgd_code == village.district_lgd_code,
                    RainfallObservation.observed_at >= cutoff,
                    RainfallObservation.quality != "bad",
                )
            )
        )
        .scalars()
        .all()
    )
    total_rain = round(sum(float(r.rainfall_mm) for r in r_rows), 1) if r_rows else 0.0
    return {
        "found": len(r_rows) > 0,
        "village_name_en": village.name_en,
        "rainfall_7d_mm": total_rain,
        "window_days": 7,
        "samples": len(r_rows),
        "source_label": "Validated district rainfall observations (last 7 days)",
        "is_demo": any(r.is_demo for r in r_rows) or True,
    }


async def tool_get_groundwater_summary(
    db: AsyncSession,
    principal: Principal,
    village_lgd: int | None = None,
) -> dict[str, Any]:
    if principal.role == RoleId.FARMER:
        village = await _resolve_farmer_village(db, principal, village_lgd)
        cards = await get_farmer_groundwater_and_soil_cards(db, village_lgd_code=village.lgd_code)
        gw = cards["groundwater"]
        sm = cards["soil_moisture"]
        return {
            "mode": "farmer",
            "village_name_en": village.name_en,
            "gw_available": gw["available"],
            "gw_direction": gw.get("direction", "unavailable"),
            "gw_message": gw["message"],
            "gw_last_date": gw.get("last_reading_date"),
            "soil_available": sm["available"],
            "soil_state": sm.get("state", "unavailable"),
            "soil_message": sm["message"],
            "soil_last_date": sm.get("last_reading_date"),
            "source_label": f"Validated local station telemetry ({gw.get('last_reading_date') or sm.get('last_reading_date') or 'no reading'})",
            "is_demo": bool(gw.get("is_demo") or sm.get("is_demo")),
        }

    eff_dist = sorted(principal.district_scopes)[0] if principal.district_scopes else 510
    trends = await get_groundwater_trends(db, district_lgd=eff_dist)
    good_stations = [s for s in trends["stations"] if s.get("latest_depth_m") is not None]
    mean_d = round(sum(float(s["latest_depth_m"]) for s in good_stations) / len(good_stations), 2) if good_stations else 0.0

    # Also summarize district soil moisture sensors for officials
    sm_devs = list(
        (
            await db.execute(
                select(IoTDevice, DeviceInstallation)
                .join(DeviceInstallation, DeviceInstallation.device_id == IoTDevice.id)
                .where(
                    IoTDevice.device_type_code == "soil_moisture_sensor",
                    DeviceInstallation.district_lgd_code == eff_dist,
                )
            )
        ).all()
    )
    sm_vals: list[float] = []
    for dev, _inst in sm_devs:
        if dev.status in {"faulty", "revoked", "maintenance"}:
            continue
        r0 = (
            await db.execute(
                select(SensorReading)
                .where(
                    SensorReading.device_id == dev.id,
                    SensorReading.quality == "good",
                )
                .order_by(SensorReading.observed_at.desc())
                .limit(1)
            )
        ).scalar_one_or_none()
        if r0 is not None and r0.corrected_value is not None:
            sm_vals.append(float(r0.corrected_value))
    return {
        "mode": "official",
        "district_lgd": eff_dist,
        "station_count": len(trends["stations"]),
        "validated_count": len(good_stations),
        "mean_depth_m": mean_d,
        "soil_available": len(sm_devs) > 0,
        "soil_station_count": len(sm_devs),
        "soil_validated_count": len(sm_vals),
        "soil_mean_pct": round(sum(sm_vals) / len(sm_vals), 1) if sm_vals else 0.0,
        "signal_status": trends["signal_separation"]["status"],
        "source_label": "Validated DWLR / piezometer & soil moisture rollup",
        "is_demo": True,
    }


async def tool_get_notices(db: AsyncSession, principal: Principal) -> dict[str, Any]:
    rows = list(
        (
            await db.execute(
                select(Notification)
                .where(Notification.recipient_user_id == principal.user_id)
                .order_by(Notification.created_at.desc())
                .limit(3)
            )
        )
        .scalars()
        .all()
    )
    items = [
        {
            "title": sanitize_untrusted_text(n.title, max_len=100),
            "body": sanitize_untrusted_text(n.body, max_len=160),
            "date": n.created_at.date().isoformat(),
        }
        for n in rows
    ]
    verified_numbers: list[float] = []
    if items:
        verified_numbers.extend(extract_numbers_from_text(f"{items[0]['title']} {items[0]['body']}"))
    return {
        "count": len(items),
        "items": items,
        "verified_numbers": verified_numbers,
        "source_label": "User notification inbox (sanitized)",
        "is_demo": False,
    }


async def tool_explain_shortage(db: AsyncSession, principal: Principal, village_lgd: int | None = None) -> dict[str, Any]:
    if principal.role != RoleId.FARMER:
        eff_dist = sorted(principal.district_scopes)[0] if principal.district_scopes else None
        run_q = select(AllocationRun).where(AllocationRun.run_type == "basin_allocation")
        if eff_dist is not None:
            run_q = run_q.where(AllocationRun.scope_district_lgd == eff_dist)
        run_obj = (await db.execute(run_q.order_by(AllocationRun.completed_at.desc(), AllocationRun.created_at.desc()).limit(1))).scalar_one_or_none()
        if run_obj is None:
            return {"found": False, "reach_position": "tail", "canal_name": "Basin Canal", "canal_code": "D1", "binding_week": None, "satisfaction_pct": None, "reason": "No optimization run constraints recorded yet.", "source_label": "Optimization constraint ledger", "is_demo": True}
        shadows = list(
            (
                await db.execute(
                    select(AllocationConstraintShadow)
                    .where(AllocationConstraintShadow.run_id == run_obj.id, AllocationConstraintShadow.is_binding.is_(True))
                    .order_by(AllocationConstraintShadow.shadow_price.desc())
                    .limit(5)
                )
            ).scalars().all()
        )
        top_s = shadows[0] if shadows else None
        reason_txt = sanitize_untrusted_text(top_s.explanation_text if top_s else "No binding capacity constraints flagged.", max_len=200)
        return {
            "found": True,
            "run_code": run_obj.run_code,
            "binding_count": len(shadows),
            "reach_position": "tail",
            "canal_name": top_s.entity_code if top_s else "Main Canal",
            "canal_code": top_s.entity_code if top_s else "MC",
            "binding_week": top_s.period_index if top_s else None,
            "satisfaction_pct": None,
            "reason": reason_txt,
            "verified_numbers": extract_numbers_from_text(reason_txt),
            "source_label": f"Binding constraints ({run_obj.run_code})",
            "is_demo": bool(run_obj.is_demo),
        }

    village = await _resolve_farmer_village(db, principal, village_lgd)
    src = await tool_get_water_source_info(db, principal, village.lgd_code)
    alloc_row = (
        await db.execute(
            select(AllocationResult, AllocationRun)
            .join(AllocationRun, AllocationRun.id == AllocationResult.run_id)
            .where(
                AllocationResult.village_lgd_code == village.lgd_code,
                AllocationRun.run_type == "basin_allocation",
                AllocationRun.status == "approved",
            )
            .order_by(AllocationRun.completed_at.desc(), AllocationRun.created_at.desc())
            .limit(1)
        )
    ).first()
    if alloc_row is None:
        return {
            "found": False,
            "reach_position": src.get("reach_position", "tail"),
            "canal_name": src.get("canal_name", "Canal"),
            "canal_code": src.get("canal_code", "D1"),
            "binding_week": None,
            "satisfaction_pct": None,
            "reason": "No published allocation run constraint shadows available yet.",
            "source_label": "Prompt 6 optimization constraint layer",
            "is_demo": True,
        }
    res, run = alloc_row
    shadows = list(
        (
            await db.execute(
                select(AllocationConstraintShadow).where(
                    AllocationConstraintShadow.run_id == run.id,
                    AllocationConstraintShadow.is_binding.is_(True),
                )
            )
        )
        .scalars()
        .all()
    )
    cap_shadow = next((s for s in shadows if "cap" in s.constraint_type or "canal" in s.constraint_type), shadows[0] if shadows else None)
    return {
        "found": True,
        "reach_position": res.head_tail_position or src.get("reach_position", "tail"),
        "canal_name": src.get("canal_name", "Distributary Canal"),
        "canal_code": src.get("canal_code", "D4"),
        "binding_week": cap_shadow.period_index if cap_shadow else None,
        "satisfaction_pct": round(float(res.satisfaction_pct), 1),
        "reason": sanitize_untrusted_text(cap_shadow.explanation_text if cap_shadow else res.rationale, max_len=200),
        "source_label": f"Constraint shadow log from plan {run.run_code}",
        "is_demo": bool(run.is_demo),
    }


def tool_get_help_content(locale: str) -> dict[str, Any]:
    return {
        "helpline": "1800-425-0000",
        "emergency": "112",
        "office_hours": "09:30 to 17:00 IST (Mon-Sat)",
        "source_label": "Q-WATER AP Official Help Directory",
        "is_demo": True,
        "locale": locale,
    }


def tool_prepare_water_request_prefill(crop: str = "Paddy", acres: float = 2.0, reason: str = "crop_stage_critical") -> dict[str, Any]:
    qs = urlencode({"prefill": "1", "reason": reason, "crop": crop, "acres": str(acres)})
    return {
        "url": f"/farmer/request?{qs}",
        "crop": crop,
        "acres": acres,
        "reason": reason,
        "requires_confirmation": True,
        "source_label": "Guided water request form prefill (requires user confirmation)",
        "is_demo": False,
    }


async def tool_get_admin_plan_status(db: AsyncSession, principal: Principal) -> dict[str, Any]:
    if principal.role == RoleId.FARMER:
        raise PermissionError("Officials only")
    runs = list(
        (
            await db.execute(
                select(AllocationRun)
                .where(AllocationRun.run_type == "basin_allocation")
                .order_by(AllocationRun.created_at.desc())
                .limit(10)
            )
        )
        .scalars()
        .all()
    )
    scoped = [r for r in runs if r.scope_district_lgd is None or principal_has_district_scope(principal, r.scope_district_lgd)]
    if not scoped:
        return {"found": False, "source_label": "Allocation run ledger", "is_demo": True}
    top = scoped[0]
    return {
        "found": True,
        "run_code": top.run_code,
        "status": top.status,
        "fairness_gini": round(float(top.fairness_gini or 0.0), 3),
        "runs_count": len(scoped),
        "source_label": f"Allocation ledger ({top.run_code})",
        "is_demo": bool(top.is_demo),
    }


async def tool_get_pending_approvals(db: AsyncSession, principal: Principal) -> dict[str, Any]:
    if principal.role == RoleId.FARMER:
        raise PermissionError("Officials only")
    pend_runs = list(
        (
            await db.execute(
                select(AllocationRun).where(
                    AllocationRun.run_type == "basin_allocation",
                    AllocationRun.status.in_(["completed_pending_approval", "awaiting_second_approval"]),
                )
            )
        )
        .scalars()
        .all()
    )
    pend_reqs = list(
        (await db.execute(select(WaterRequest).where(WaterRequest.status.in_(["submitted", "under_review"])))).scalars().all()
    )
    return {
        "pending_plans": len(pend_runs),
        "pending_requests": len(pend_reqs),
        "source_label": "Admin governance queues",
        "is_demo": True,
    }


async def tool_get_reservoir_status(db: AsyncSession, principal: Principal) -> dict[str, Any]:
    if principal.role == RoleId.FARMER:
        raise PermissionError("Officials only")
    eff_dist = sorted(principal.district_scopes)[0] if principal.district_scopes else None
    if eff_dist is not None:
        assert_district_in_scope(principal, eff_dist)
    res_list = list((await db.execute(select(Reservoir))).scalars().all())
    obs_list = list((await db.execute(select(ReservoirObservation).order_by(ReservoirObservation.observed_at.desc()).limit(40))).scalars().all())
    latest: dict[str, ReservoirObservation] = {}
    for o in obs_list:
        latest.setdefault(o.reservoir_id, o)
    scoped_res = [r for r in res_list if eff_dist is None or r.district_lgd_code in {None, eff_dist}]
    if not scoped_res:
        return {"found": False, "source_label": "Reservoir telemetry", "is_demo": True}
    r0 = scoped_res[0]
    o0 = latest.get(r0.id)
    sto = round(float(o0.storage_mcm if o0 else (r0.live_capacity_mcm or 0.0) * 0.5), 1)
    cap = max(1.0, float(r0.live_capacity_mcm or 100.0))
    fill_pct = round(min(100.0, (sto / cap) * 100.0), 1)
    return {
        "found": True,
        "reservoir_count": len(scoped_res),
        "primary_name": r0.name_en,
        "storage_mcm": sto,
        "fill_pct": fill_pct,
        "source_label": f"Reservoir telemetry ({r0.code})",
        "is_demo": bool(r0.is_demo or (o0.is_demo if o0 else True)),
    }


async def tool_get_data_health(db: AsyncSession, principal: Principal) -> dict[str, Any]:
    if principal.role == RoleId.FARMER:
        raise PermissionError("Officials only")
    devs = list((await db.execute(select(IoTDevice))).scalars().all())
    suspects = list((await db.execute(select(SensorReading.id).where(SensorReading.quality == "suspect", SensorReading.review_status == "auto"))).scalars().all())
    return {
        "total_devices": len(devs),
        "active": sum(1 for d in devs if d.status == "active"),
        "silent": sum(1 for d in devs if d.status == "silent"),
        "faulty": sum(1 for d in devs if d.status == "faulty"),
        "maintenance": sum(1 for d in devs if d.status == "maintenance"),
        "suspect_readings": len(suspects),
        "source_label": "IoT device health & QC review queue",
        "is_demo": True,
    }
