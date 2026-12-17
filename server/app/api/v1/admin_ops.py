"""Admin Portal overview aggregation, super_admin settings, alert rule engine & Server-Sent Events stream."""

from __future__ import annotations

import asyncio
import json
from datetime import datetime, timedelta, timezone
from typing import Any, AsyncGenerator

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from fastapi.responses import StreamingResponse
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_principal, require_permission
from app.api.v1.water import _build_gauge
from app.core.config import Settings, get_settings
from app.db.base import get_db_session
from app.models.admin import AlertRule, SoilReport, SystemSetting
from app.models.iot import IoTDevice
from app.models.network import Reservoir
from app.models.operations import AllocationResult, AllocationRun, AuditLog, Notification, WaterRequest
from app.models.timeseries import CanalObservation, GroundwaterObservation, IngestionRun, RainfallObservation, ReservoirObservation, SensorReading
from app.network.validate import run_validation
from app.policy.rbac import (
    Permission,
    Principal,
    RoleId,
    assert_district_in_scope,
    principal_has_district_scope,
)
from app.schemas.admin import (
    AdminOverviewResponse,
    AlertEvaluateResponse,
    AlertRuleItem,
    AlertRuleUpdateRequest,
    AttentionItem,
    SystemSettingItem,
    SystemSettingUpdateRequest,
)
from app.services.audit import record_audit_event
from app.services.email import get_email_provider

router = APIRouter(prefix="/admin", tags=["admin_portal"])

DEFAULT_SETTINGS: list[tuple[str, dict[str, Any], str, str]] = [
    (
        "default_fairness_metric",
        {"metric": "max_min"},
        "optimizer",
        "Default equity metric used by newly queued optimization scenarios.",
    ),
    (
        "two_person_approval_threshold_mcm",
        {"threshold_mcm": 150.0},
        "governance",
        "Plans whose total allocated volume exceeds this MCM threshold require two distinct water_admin sign-offs.",
    ),
    (
        "default_canal_efficiency",
        {"efficiency": 0.72},
        "hydraulics",
        "Baseline conveyance efficiency assumption when edge loss telemetry is unavailable.",
    ),
    (
        "request_sla_hours",
        {"hours": 48},
        "operations",
        "Maximum hours a submitted farmer request may remain pending before flagging an SLA breach.",
    ),
    (
        "default_locale",
        {"locale": "en"},
        "localization",
        "Default portal interface language (en | te | hi | ta).",
    ),
    (
        "audit_retention_days",
        {"days": 2555},
        "compliance",
        "Minimum statutory retention horizon (days) for append-only audit logs and immutable approval records.",
    ),
    (
        "max_farmer_requests_per_season",
        {"max_requests": 5},
        "farmer_portal",
        "Configurable maximum submitted additional-water requests per farmer account per season.",
    ),
    (
        "max_farmer_extra_volume_mcm",
        {"max_mcm": 1.0},
        "farmer_portal",
        "Single-request upper bound (MCM) for farmer additional water requests before super-threshold review.",
    ),
]

DEFAULT_ALERT_RULES: list[tuple[str, str, str, float, str, list[str]]] = [
    ("ALERT-RES-LOW", "Reservoir Live Storage Below 25%", "reservoir_below_pct", 25.0, "critical", ["water_admin", "super_admin"]),
    ("ALERT-FEED-STALE", "Observation Feed Stale (> 7 Days)", "feed_stale_days", 7.0, "warning", ["analyst", "super_admin"]),
    ("ALERT-NET-ERR", "Physical Graph Validation Errors", "network_validation_error", 0.0, "critical", ["water_admin", "analyst"]),
    ("ALERT-REQ-SLA", "Farmer Request SLA Exceeded (48h)", "request_sla_hours", 48.0, "warning", ["water_admin"]),
    ("ALERT-GW-FALL", "Groundwater Falling Faster Than 0.5m/7d", "gw_rapid_fall", 0.5, "critical", ["water_admin", "analyst"]),
    ("ALERT-CANAL-LOW", "Canal Flow Below 50% Expected Delivery", "canal_low_flow", 50.0, "warning", ["water_admin", "analyst"]),
    ("ALERT-SOIL-LOW", "Soil Moisture Critically Low (< 22%)", "soil_moisture_critical", 22.0, "warning", ["water_admin", "analyst"]),
    ("ALERT-RAIN-DISAGREE", "Rain Gauge vs Gridded Disagreement (>25mm)", "rain_gauge_disagreement", 25.0, "info", ["analyst"]),
    ("ALERT-DEV-SILENT", "IoT Sensor Silent (> 24 Hours)", "device_silent", 24.0, "critical", ["water_admin", "super_admin"]),
]


async def ensure_default_admin_config(db: AsyncSession) -> None:
    """Seed idempotent default SystemSettings and AlertRules on first portal access."""
    for key, val, cat, desc in DEFAULT_SETTINGS:
        if await db.get(SystemSetting, key) is None:
            db.add(SystemSetting(key=key, value_json=val, category=cat, description=desc))
    for code, name, rtype, thresh, sev, roles in DEFAULT_ALERT_RULES:
        existing = (await db.execute(select(AlertRule).where(AlertRule.code == code))).scalar_one_or_none()
        if existing is None:
            db.add(
                AlertRule(
                    code=code,
                    name=name,
                    rule_type=rtype,
                    threshold_value=thresh,
                    severity=sev,
                    notify_roles_json=roles,
                )
            )
    await db.flush()


@router.get("/overview", response_model=AdminOverviewResponse)
async def get_admin_overview(
    district_lgd: int | None = Query(default=None),
    principal: Principal = Depends(require_permission(Permission.REGIONS_READ)),
    db: AsyncSession = Depends(get_db_session),
) -> AdminOverviewResponse:
    if principal.role == RoleId.FARMER:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Farmers use the stakeholder portal.")
    if district_lgd is not None:
        assert_district_in_scope(principal, district_lgd)
    eff_district = district_lgd or (sorted(principal.district_scopes)[0] if principal.district_scopes else None)

    await ensure_default_admin_config(db)
    await db.commit()

    # 1. Reservoir gauges
    reservoirs_orm = list((await db.execute(select(Reservoir).order_by(Reservoir.name_en.asc()))).scalars().all())
    res_obs = list((await db.execute(select(ReservoirObservation).order_by(ReservoirObservation.observed_at.desc()))).scalars().all())
    latest_res_obs: dict[str, ReservoirObservation] = {}
    for o in res_obs:
        latest_res_obs.setdefault(o.reservoir_id, o)
    gauges = [
        _build_gauge(r, latest_res_obs.get(r.id))
        for r in reservoirs_orm
        if (eff_district is None or r.district_lgd_code in {None, eff_district})
        and (r.district_lgd_code is None or principal_has_district_scope(principal, r.district_lgd_code))
    ]

    # 2. Runs, approved plan, pending approvals
    runs_stmt = (
        select(AllocationRun)
        .where(AllocationRun.run_type == "basin_allocation")
        .order_by(AllocationRun.created_at.desc())
        .limit(15)
    )
    if eff_district is not None:
        runs_stmt = (
            select(AllocationRun)
            .where(AllocationRun.scope_district_lgd == eff_district, AllocationRun.run_type == "basin_allocation")
            .order_by(AllocationRun.created_at.desc())
            .limit(15)
        )
    runs = list((await db.execute(runs_stmt)).scalars().all())
    pending_runs = [r for r in runs if r.status in {"completed_pending_approval", "awaiting_second_approval"}]
    approved_run = next((r for r in runs if r.status == "approved"), None)

    # 3. Pending farmer requests & soil reports (only count when role can access)
    pending_reqs = 0
    pending_soil = 0
    if principal.role in {RoleId.SUPER_ADMIN, RoleId.WATER_ADMIN}:
        req_rows = (
            await db.execute(select(WaterRequest).where(WaterRequest.status.in_(["submitted", "under_review"])))
        ).scalars().all()
        pending_reqs = len(req_rows)
        soil_rows = (
            await db.execute(select(SoilReport).where(SoilReport.status == "pending_verification"))
        ).scalars().all()
        pending_soil = len(soil_rows)

    # 4. Data feed staleness & validation issues
    latest_ing = list((await db.execute(select(IngestionRun).order_by(IngestionRun.finished_at.desc()).limit(20))).scalars().all())
    stale_feeds = sum(
        1
        for g in gauges
        if g.freshness_status != "fresh"
    )
    net_val = await run_validation(db, district_lgd=eff_district)
    net_errors = int(net_val.summary.get("errors", 0))

    attention: list[AttentionItem] = []
    if pending_runs:
        attention.append(
            AttentionItem(
                key="pending_approvals",
                category="approval",
                title=f"{len(pending_runs)} Allocation Plan(s) Awaiting Review",
                detail="Completed MILP recommendations require water_admin approval before farmer release.",
                count=len(pending_runs),
                severity="warning",
                href="/admin/allocations",
            )
        )
    if pending_reqs > 0:
        attention.append(
            AttentionItem(
                key="pending_requests",
                category="request",
                title=f"{pending_reqs} Farmer Water Request(s) Pending",
                detail="Review village requests against seasonal demand & approved allocation.",
                count=pending_reqs,
                severity="warning",
                href="/admin/requests",
            )
        )
    if pending_soil > 0:
        attention.append(
            AttentionItem(
                key="pending_soil",
                category="soil",
                title=f"{pending_soil} Soil Report(s) Awaiting Verification",
                detail="Verify farmer laboratory sheets against assistive OCR placeholder fields.",
                count=pending_soil,
                severity="info",
                href="/admin/soil-reports",
            )
        )
    if net_errors > 0:
        attention.append(
            AttentionItem(
                key="network_errors",
                category="network",
                title=f"{net_errors} Physical Network Validation Error(s)",
                detail="Inspect broken edges or disconnected nodes before running new optimizations.",
                count=net_errors,
                severity="critical",
                href="/admin/network",
            )
        )
    if stale_feeds > 0 or not latest_ing:
        attention.append(
            AttentionItem(
                key="stale_feeds",
                category="data_feed",
                title=f"{max(1, stale_feeds)} Telemetry Feed(s) Demo / Stale",
                detail="Use manual reservoir entry or the guided import wizard to refresh measurements.",
                count=max(1, stale_feeds),
                severity="info",
                href="/admin/imports",
            )
        )

    # 5. Recent audit logs (only for super_admin / auditor)
    recent_audit: list[dict[str, Any]] = []
    if principal.has_permission(Permission.AUDIT_READ):
        a_rows = list((await db.execute(select(AuditLog).order_by(AuditLog.id.desc()).limit(6))).scalars().all())
        recent_audit = [
            {
                "id": a.id,
                "action": a.action,
                "actor_role": a.actor_role,
                "resource_type": a.resource_type,
                "outcome": a.outcome,
                "event_time": a.event_time.isoformat(),
            }
            for a in a_rows
        ]

    fairness_raw = (approved_run.metrics_json or {}).get("fairness", {}) if approved_run else (
        (runs[0].metrics_json or {}).get("fairness", {}) if runs else {}
    )
    approved_total_mcm = 0.0
    fairness_snap: dict[str, Any] = dict(fairness_raw)
    if approved_run is not None:
        res_rows = list(
            (await db.execute(select(AllocationResult).where(AllocationResult.run_id == approved_run.id)))
            .scalars()
            .all()
        )
        approved_total_mcm = round(sum(float(x.allocated_mcm or 0.0) for x in res_rows), 3)
        fairness_snap["fairness_gini"] = approved_run.fairness_gini
        for reach_key in ("head", "middle", "tail"):
            avg_def_key = f"{reach_key}_avg_deficit_ratio"
            if avg_def_key in fairness_raw:
                fairness_snap[f"{reach_key}_satisfaction_pct"] = round(
                    max(0.0, min(100.0, (1.0 - float(fairness_raw[avg_def_key])) * 100.0)), 1
                )
            else:
                r_vals = [float(x.satisfaction_pct) for x in res_rows if (x.head_tail_position or "") == reach_key]
                if r_vals:
                    fairness_snap[f"{reach_key}_satisfaction_pct"] = round(sum(r_vals) / len(r_vals), 1)

    return AdminOverviewResponse(
        scope_label=f"District LGD {eff_district}" if eff_district else "Andhra Pradesh (Statewide)",
        district_lgd_code=eff_district,
        pending_attention_count=len(attention),
        attention_items=attention,
        reservoirs=gauges,
        approved_plan={
            "id": approved_run.id,
            "run_code": approved_run.run_code,
            "title": approved_run.title,
            "fairness_gini": approved_run.fairness_gini,
            "total_allocated_mcm": approved_total_mcm,
            "is_visible_to_farmers": bool(approved_run.is_visible_to_farmers),
            "completed_at": approved_run.completed_at.isoformat() if approved_run.completed_at else None,
            "is_demo": approved_run.is_demo,
        }
        if approved_run
        else None,
        fairness_snapshot=fairness_snap,
        recent_runs=[
            {
                "id": r.id,
                "run_code": r.run_code,
                "title": r.title,
                "status": r.status,
                "solver_mode": r.solver_mode,
                "fairness_gini": r.fairness_gini,
                "is_demo": r.is_demo,
                "created_at": r.created_at.isoformat(),
            }
            for r in runs[:6]
        ],
        recent_audit=recent_audit,
        is_demo=any(g.is_demo for g in gauges) or any(r.is_demo for r in runs) or True,
    )


@router.get("/settings", response_model=list[SystemSettingItem])
async def list_system_settings(
    _principal: Principal = Depends(require_permission(Permission.SETTINGS_MANAGE)),
    db: AsyncSession = Depends(get_db_session),
) -> list[SystemSettingItem]:
    await ensure_default_admin_config(db)
    await db.commit()
    rows = list((await db.execute(select(SystemSetting).order_by(SystemSetting.category.asc(), SystemSetting.key.asc()))).scalars().all())
    return [
        SystemSettingItem(
            key=s.key,
            value=s.value_json,
            category=s.category,
            description=s.description,
            updated_by=s.updated_by,
            updated_at=s.updated_at,
        )
        for s in rows
    ]


@router.put("/settings/{setting_key}", response_model=SystemSettingItem)
async def update_system_setting(
    setting_key: str,
    payload: SystemSettingUpdateRequest,
    principal: Principal = Depends(require_permission(Permission.SETTINGS_MANAGE)),
    db: AsyncSession = Depends(get_db_session),
) -> SystemSettingItem:
    await ensure_default_admin_config(db)
    setting = await db.get(SystemSetting, setting_key)
    if setting is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"Unknown system setting '{setting_key}'.")

    before = dict(setting.value_json or {})
    setting.value_json = payload.value
    setting.updated_by = principal.user_id
    setting.updated_at = datetime.now(timezone.utc)

    await record_audit_event(
        db,
        action="settings.updated",
        resource_type="system_setting",
        resource_id=setting_key,
        actor_user_id=principal.user_id,
        actor_role=principal.role.value,
        ip_address=principal.ip_address,
        outcome="allowed",
        details={"before": before, "after": payload.value},
    )
    await db.commit()
    return SystemSettingItem(
        key=setting.key,
        value=setting.value_json,
        category=setting.category,
        description=setting.description,
        updated_by=setting.updated_by,
        updated_at=setting.updated_at,
    )


@router.get("/alert-rules", response_model=list[AlertRuleItem])
async def list_alert_rules(
    _principal: Principal = Depends(require_permission(Permission.NETWORK_READ)),
    db: AsyncSession = Depends(get_db_session),
) -> list[AlertRuleItem]:
    await ensure_default_admin_config(db)
    await db.commit()
    rows = list((await db.execute(select(AlertRule).order_by(AlertRule.code.asc()))).scalars().all())
    return [
        AlertRuleItem(
            id=r.id,
            code=r.code,
            name=r.name,
            rule_type=r.rule_type,
            threshold_value=r.threshold_value,
            is_enabled=r.is_enabled,
            severity=r.severity,
            notify_roles=r.notify_roles_json or [],
            email_enabled=r.email_enabled,
            sms_enabled=r.sms_enabled,
            updated_at=r.updated_at,
        )
        for r in rows
    ]


@router.put("/alert-rules/{rule_id}", response_model=AlertRuleItem)
async def update_alert_rule(
    rule_id: str,
    payload: AlertRuleUpdateRequest,
    principal: Principal = Depends(require_permission(Permission.SETTINGS_MANAGE)),
    db: AsyncSession = Depends(get_db_session),
) -> AlertRuleItem:
    rule = await db.get(AlertRule, rule_id)
    if rule is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Alert rule not found.")
    before = {"threshold_value": rule.threshold_value, "is_enabled": rule.is_enabled, "severity": rule.severity}
    rule.threshold_value = payload.threshold_value
    rule.is_enabled = payload.is_enabled
    rule.severity = payload.severity
    rule.email_enabled = payload.email_enabled
    rule.sms_enabled = payload.sms_enabled
    rule.updated_by = principal.user_id

    await record_audit_event(
        db,
        action="alert_rules.updated",
        resource_type="alert_rule",
        resource_id=rule.id,
        actor_user_id=principal.user_id,
        actor_role=principal.role.value,
        ip_address=principal.ip_address,
        outcome="allowed",
        details={"before": before, "after": payload.model_dump()},
    )
    await db.commit()
    return AlertRuleItem(
        id=rule.id,
        code=rule.code,
        name=rule.name,
        rule_type=rule.rule_type,
        threshold_value=rule.threshold_value,
        is_enabled=rule.is_enabled,
        severity=rule.severity,
        notify_roles=rule.notify_roles_json or [],
        email_enabled=rule.email_enabled,
        sms_enabled=rule.sms_enabled,
        updated_at=rule.updated_at,
    )


@router.post("/alert-rules/evaluate", response_model=AlertEvaluateResponse)
async def evaluate_alert_rules(
    principal: Principal = Depends(require_permission(Permission.NOTIFICATIONS_WRITE)),
    db: AsyncSession = Depends(get_db_session),
    settings: Settings = Depends(get_settings),
) -> AlertEvaluateResponse:
    """Evaluate active alert rules against live telemetry, queues & validation, dispatching mock notifications."""
    await ensure_default_admin_config(db)
    rules = list((await db.execute(select(AlertRule).where(AlertRule.is_enabled.is_(True)))).scalars().all())
    triggered: list[dict[str, Any]] = []
    mailer = get_email_provider(settings)

    reservoirs = list((await db.execute(select(Reservoir))).scalars().all())
    obs_list = list((await db.execute(select(ReservoirObservation).order_by(ReservoirObservation.observed_at.desc()))).scalars().all())
    latest_obs: dict[str, ReservoirObservation] = {}
    for o in obs_list:
        latest_obs.setdefault(o.reservoir_id, o)

    for rule in rules:
        hit_reason: str | None = None
        if rule.rule_type == "reservoir_below_pct":
            for r in reservoirs:
                g = _build_gauge(r, latest_obs.get(r.id))
                if g.live_fill_pct < rule.threshold_value:
                    hit_reason = f"{r.code} live storage at {g.live_fill_pct}% (< {rule.threshold_value}%)"
                    break
        elif rule.rule_type == "feed_stale_days":
            cutoff = datetime.now(timezone.utc) - timedelta(days=rule.threshold_value)
            for r in reservoirs:
                obs_item = latest_obs.get(r.id)
                if obs_item is None or (obs_item.observed_at.replace(tzinfo=timezone.utc) if obs_item.observed_at.tzinfo is None else obs_item.observed_at) < cutoff:
                    hit_reason = f"Telemetry feed for {r.code} exceeds {rule.threshold_value}d freshness threshold"
                    break
        elif rule.rule_type == "network_validation_error":
            rep = await run_validation(db)
            errs = int(rep.summary.get("errors", 0))
            if errs > rule.threshold_value:
                hit_reason = f"Network validation reported {errs} error(s)"
        elif rule.rule_type == "request_sla_hours":
            cutoff_req = datetime.now(timezone.utc) - timedelta(hours=rule.threshold_value)
            pending = list((await db.execute(select(WaterRequest).where(WaterRequest.status.in_(["submitted", "under_review"])))).scalars().all())
            for req in pending:
                c_at = req.created_at.replace(tzinfo=timezone.utc) if req.created_at.tzinfo is None else req.created_at
                if c_at < cutoff_req:
                    hit_reason = f"Request {req.reference_code} exceeded {rule.threshold_value}h SLA"
                    break
        elif rule.rule_type == "gw_rapid_fall":
            gw_rows = list(
                (await db.execute(select(GroundwaterObservation).where(GroundwaterObservation.quality == "good").order_by(GroundwaterObservation.observed_at.desc()).limit(250)))
                .scalars()
                .all()
            )
            by_st: dict[str, list[GroundwaterObservation]] = {}
            for gwo in gw_rows:
                by_st.setdefault(gwo.station_code, []).append(gwo)
            for st_c, st_obs in by_st.items():
                if len(st_obs) >= 2:
                    newest, older = st_obs[0], st_obs[min(len(st_obs) - 1, 7)]
                    fall_m = float(newest.depth_to_water_m) - float(older.depth_to_water_m)
                    if fall_m > rule.threshold_value:
                        hit_reason = f"Station {st_c} water level fell {fall_m:.2f}m (> {rule.threshold_value}m threshold)"
                        break
        elif rule.rule_type == "canal_low_flow":
            c_rows = list((await db.execute(select(CanalObservation).order_by(CanalObservation.observed_at.desc()).limit(100))).scalars().all())
            by_c: dict[str, list[CanalObservation]] = {}
            for co in c_rows:
                by_c.setdefault(co.canal_id, []).append(co)
            for c_obs_list in by_c.values():
                if len(c_obs_list) >= 3:
                    latest_q = float(c_obs_list[0].flow_cusecs)
                    baseline_q = sum(float(x.flow_cusecs) for x in c_obs_list[1:]) / max(1, len(c_obs_list) - 1)
                    if baseline_q > 20.0 and (latest_q / baseline_q) * 100.0 < rule.threshold_value:
                        hit_reason = f"Canal flow dropped to {latest_q:.1f} cusecs (< {rule.threshold_value}% of {baseline_q:.1f} cusecs baseline)"
                        break
        elif rule.rule_type == "soil_moisture_critical":
            sm_rows = list(
                (await db.execute(select(SensorReading).where(SensorReading.metric_type == "soil_moisture_pct", SensorReading.quality == "good").order_by(SensorReading.observed_at.desc()).limit(50)))
                .scalars()
                .all()
            )
            for sm in sm_rows:
                if float(sm.metric_value) < rule.threshold_value:
                    hit_reason = f"Sensor {sm.sensor_id} reported critically low soil moisture {sm.metric_value:.1f}% (< {rule.threshold_value}%)"
                    break
        elif rule.rule_type == "rain_gauge_disagreement":
            susp_rain = list(
                (await db.execute(select(SensorReading).where(SensorReading.metric_type == "rainfall_mm", SensorReading.quality == "suspect").order_by(SensorReading.observed_at.desc()).limit(20)))
                .scalars()
                .all()
            )
            if susp_rain:
                hit_reason = f"Rain gauge {susp_rain[0].sensor_id} flagged suspect: {susp_rain[0].quality_reason or 'disagreement'}"
        elif rule.rule_type == "device_silent":
            cutoff_dev = datetime.now(timezone.utc) - timedelta(hours=rule.threshold_value)
            devs = list((await db.execute(select(IoTDevice).where(IoTDevice.status.notin_(["maintenance", "revoked"])))).scalars().all())
            for d in devs:
                seen = d.last_seen_at.replace(tzinfo=timezone.utc) if (d.last_seen_at and d.last_seen_at.tzinfo is None) else d.last_seen_at
                if d.status == "silent" or (seen is not None and seen < cutoff_dev):
                    hit_reason = f"IoT device {d.device_code} silent beyond {rule.threshold_value}h threshold"
                    break

        if hit_reason:
            triggered.append({"code": rule.code, "severity": rule.severity, "message": hit_reason})
            db.add(
                Notification(
                    recipient_user_id=principal.user_id,
                    channel="in_app",
                    title=f"[{rule.severity.upper()}] {rule.name}",
                    body=hit_reason,
                    category="alert_rule",
                    reference_type="alert_rule",
                    reference_id=rule.id,
                )
            )
            if rule.email_enabled:
                await mailer.send_email(
                    recipients=[principal.email or "alerts@qwater-ap.demo"],
                    subject=f"[Q-WATER AP Alert] {rule.name}",
                    body=hit_reason,
                )

    await db.commit()
    return AlertEvaluateResponse(evaluated_rules=len(rules), alerts_triggered=triggered)


@router.get("/events/stream")
async def stream_admin_events(
    request: Request,
    once: bool = Query(default=False, description="Emit a single snapshot event immediately (useful in automated tests)"),
    principal: Principal = Depends(get_current_principal),
    db: AsyncSession = Depends(get_db_session),
) -> StreamingResponse:
    """Server-Sent Events (SSE) live stream of unread alerts, running optimizer jobs, and pending request count."""
    if principal.role == RoleId.FARMER:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Admin portal event stream restricted to officials.")

    async def _event_gen() -> AsyncGenerator[str, None]:
        while True:
            if await request.is_disconnected():
                break
            unread_notifs = len(
                (
                    await db.execute(
                        select(Notification.id).where(
                            Notification.recipient_user_id == principal.user_id,
                            Notification.read_at.is_(None),
                        )
                    )
                )
                .scalars()
                .all()
            )
            active_runs = list(
                (
                    await db.execute(
                        select(AllocationRun).where(
                            AllocationRun.run_type == "basin_allocation",
                            AllocationRun.status.in_(["queued", "running"]),
                        )
                    )
                )
                .scalars()
                .all()
            )
            pending_approvals = len(
                (
                    await db.execute(
                        select(AllocationRun.id).where(
                            AllocationRun.run_type == "basin_allocation",
                            AllocationRun.status.in_(["completed_pending_approval", "awaiting_second_approval"]),
                        )
                    )
                )
                .scalars()
                .all()
            )
            payload = {
                "timestamp": datetime.now(timezone.utc).isoformat(),
                "unread_notifications": unread_notifs,
                "active_runs": [{"id": r.id, "run_code": r.run_code, "status": r.status, "progress_pct": r.progress_pct} for r in active_runs],
                "pending_approvals": pending_approvals,
            }
            yield f"event: portal_tick\ndata: {json.dumps(payload)}\n\n"
            if once:
                break
            await asyncio.sleep(4.0)

    return StreamingResponse(_event_gen(), media_type="text/event-stream")


@router.get("/jobs/failed")
async def list_failed_background_jobs(
    limit: int = Query(default=50, ge=1, le=200),
    principal: Principal = Depends(get_current_principal),
    db: AsyncSession = Depends(get_db_session),
) -> dict[str, Any]:
    """Expose failed optimizer runs, failed demand recompute jobs, and IoT dead-letter frames for super_admin/water_admin."""
    if principal.role not in {RoleId.SUPER_ADMIN, RoleId.WATER_ADMIN, RoleId.AUDITOR}:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Failed job diagnostics are restricted to super_admin, water_admin, or auditor.",
        )

    from app.models.demand import DemandJob
    from app.models.iot import SensorDeadLetter

    opt_failed = list(
        (
            await db.execute(
                select(AllocationRun)
                .where(AllocationRun.status == "failed")
                .order_by(AllocationRun.created_at.desc())
                .limit(limit)
            )
        )
        .scalars()
        .all()
    )
    dem_failed = list(
        (
            await db.execute(
                select(DemandJob)
                .where(DemandJob.status == "failed")
                .order_by(DemandJob.created_at.desc())
                .limit(limit)
            )
        )
        .scalars()
        .all()
    )
    iot_dlq = list(
        (
            await db.execute(
                select(SensorDeadLetter).order_by(SensorDeadLetter.received_at.desc()).limit(limit)
            )
        )
        .scalars()
        .all()
    )
    return {
        "failed_optimizer_runs": [
            {
                "id": r.id,
                "run_code": r.run_code,
                "title": r.title,
                "error_message": r.error_message,
                "created_at": r.created_at.isoformat(),
            }
            for r in opt_failed
        ],
        "failed_demand_jobs": [
            {
                "id": j.id,
                "job_type": j.job_type,
                "season": j.season,
                "error_message": j.error_message,
                "created_at": j.created_at.isoformat(),
            }
            for j in dem_failed
        ],
        "iot_dead_letters": [
            {
                "id": d.id,
                "device_code": d.device_code or "unknown",
                "reason": f"{d.error_code}: {d.error_detail}",
                "received_at": d.received_at.isoformat(),
            }
            for d in iot_dlq
        ],
    }
