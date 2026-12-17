"""Water availability routes: reservoir gauges, historical curves, forecast outlook, manual telemetry & canal flows."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import require_permission
from app.db.base import get_db_session
from app.models.network import Canal, Reservoir
from app.models.timeseries import CanalObservation, ReservoirObservation
from app.network.units import cusecs_to_m3s, m3s_to_cusecs
from app.policy.rbac import (
    Permission,
    Principal,
    assert_district_in_scope,
    principal_has_district_scope,
)
from app.schemas.admin import (
    CanalFlowSummaryItem,
    ManualReservoirObservationRequest,
    ReservoirDetailResponse,
    ReservoirGaugeSummary,
)
from app.services.audit import record_audit_event

router = APIRouter(prefix="/water", tags=["water_availability"])


def _freshness(observed_at: datetime | None) -> str:
    if observed_at is None:
        return "missing"
    obs_utc = observed_at.replace(tzinfo=timezone.utc) if observed_at.tzinfo is None else observed_at
    age = datetime.now(timezone.utc) - obs_utc
    return "fresh" if age <= timedelta(days=7) else "stale"


def _build_gauge(res: Reservoir, latest: ReservoirObservation | None) -> ReservoirGaugeSummary:
    dead = float(res.dead_storage_mcm or (res.dead_storage_m3 or 0.0) / 1e6 or 50.0)
    live_cap = float(res.live_capacity_mcm or (res.live_storage_m3 or 0.0) / 1e6 or 220.0)
    cur_stor = float(latest.storage_mcm) if latest else dead + live_cap * 0.55
    live_stor = max(0.0, cur_stor - dead)
    fill_pct = round(min(100.0, (live_stor / max(1e-6, live_cap)) * 100.0), 1)
    inflow = float(latest.inflow_cusecs or 0.0) if latest else 0.0
    outflow = float(latest.outflow_cusecs or 0.0) if latest else 0.0

    # Estimated days of live supply remaining under current net outflow rate (clearly labelled estimate)
    net_out_m3s = max(0.0, cusecs_to_m3s(outflow) - cusecs_to_m3s(inflow))
    days_rem: float | None = None
    if net_out_m3s > 0.1:
        days_rem = round((live_stor * 1e6) / (net_out_m3s * 86400.0), 1)

    return ReservoirGaugeSummary(
        id=res.id,
        code=res.code,
        name_en=res.name_en,
        name_te=res.name_te,
        district_lgd_code=res.district_lgd_code,
        dead_storage_mcm=round(dead, 2),
        live_capacity_mcm=round(live_cap, 2),
        current_storage_mcm=round(cur_stor, 2),
        live_storage_mcm=round(live_stor, 2),
        live_fill_pct=fill_pct,
        water_level_m=latest.water_level_m if latest else res.full_reservoir_level_m,
        inflow_cusecs=round(inflow, 1),
        outflow_cusecs=round(outflow, 1),
        estimated_days_remaining=days_rem,
        source=latest.source if latest else "design_baseline_estimate",
        quality=latest.quality if latest else "estimated",
        observed_at=latest.observed_at if latest else None,
        freshness_status=_freshness(latest.observed_at if latest else None),
        is_demo=bool(latest.is_demo) if latest else res.is_demo,
    )


@router.get("/reservoirs", response_model=list[ReservoirGaugeSummary])
async def list_reservoir_gauges(
    district_lgd: int | None = Query(default=None),
    principal: Principal = Depends(require_permission(Permission.NETWORK_READ)),
    db: AsyncSession = Depends(get_db_session),
) -> list[ReservoirGaugeSummary]:
    if district_lgd is not None:
        assert_district_in_scope(principal, district_lgd)
    reservoirs = list((await db.execute(select(Reservoir).order_by(Reservoir.name_en.asc()))).scalars().all())
    obs_rows = list(
        (await db.execute(select(ReservoirObservation).order_by(ReservoirObservation.observed_at.desc())))
        .scalars()
        .all()
    )
    latest_by_res: dict[str, ReservoirObservation] = {}
    for o in obs_rows:
        latest_by_res.setdefault(o.reservoir_id, o)

    items: list[ReservoirGaugeSummary] = []
    for r in reservoirs:
        if district_lgd is not None and r.district_lgd_code not in {None, district_lgd}:
            continue
        if r.district_lgd_code is not None and not principal_has_district_scope(principal, r.district_lgd_code):
            continue
        items.append(_build_gauge(r, latest_by_res.get(r.id)))
    return items


@router.get("/reservoirs/{reservoir_id}", response_model=ReservoirDetailResponse)
async def get_reservoir_detail(
    reservoir_id: str,
    principal: Principal = Depends(require_permission(Permission.NETWORK_READ)),
    db: AsyncSession = Depends(get_db_session),
) -> ReservoirDetailResponse:
    res = await db.get(Reservoir, reservoir_id)
    if res is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Reservoir not found.")
    if res.district_lgd_code is not None:
        assert_district_in_scope(principal, res.district_lgd_code)

    obs_list = list(
        (
            await db.execute(
                select(ReservoirObservation)
                .where(ReservoirObservation.reservoir_id == res.id)
                .order_by(ReservoirObservation.observed_at.asc())
            )
        )
        .scalars()
        .all()
    )
    latest = obs_list[-1] if obs_list else None
    gauge = _build_gauge(res, latest)

    # Forecast outlook under Prompt 5 rainfall scenario multipliers
    cur_live = gauge.live_storage_mcm
    inflow_mcm_wk = (cusecs_to_m3s(gauge.inflow_cusecs) * 7.0 * 86400.0) / 1e6
    outflow_mcm_wk = (cusecs_to_m3s(gauge.outflow_cusecs) * 7.0 * 86400.0) / 1e6
    scenario_forecast: dict[str, Any] = {}
    for sc, mult in [("dry", 0.65), ("normal", 1.0), ("wet", 1.35)]:
        proj = max(0.0, min(gauge.live_capacity_mcm, cur_live + 4.0 * (inflow_mcm_wk * mult - outflow_mcm_wk)))
        scenario_forecast[sc] = {
            "projected_4w_live_mcm": round(proj, 2),
            "projected_fill_pct": round((proj / max(1e-6, gauge.live_capacity_mcm)) * 100.0, 1),
            "is_estimate": True,
        }

    # Historical comparison summary by year if multi-year observations exist
    by_year: dict[int, list[float]] = {}
    for o in obs_list:
        by_year.setdefault(o.observed_at.year, []).append(o.storage_mcm)
    hist_cmp = [
        {"year": yr, "mean_storage_mcm": round(sum(vals) / len(vals), 2), "observations": len(vals)}
        for yr, vals in sorted(by_year.items())
    ]

    return ReservoirDetailResponse(
        reservoir=gauge,
        full_reservoir_level_m=res.full_reservoir_level_m,
        max_release_rate_m3s=res.max_release_rate_m3s,
        storage_curve=res.storage_curve or [],
        observations=[
            {
                "id": o.id,
                "observed_at": o.observed_at.isoformat(),
                "storage_mcm": o.storage_mcm,
                "water_level_m": o.water_level_m,
                "inflow_cusecs": o.inflow_cusecs,
                "outflow_cusecs": o.outflow_cusecs,
                "source": o.source,
                "quality": o.quality,
                "is_demo": o.is_demo,
            }
            for o in obs_list[-60:]
        ],
        historical_comparison=hist_cmp,
        scenario_forecast=scenario_forecast,
    )


@router.post("/reservoirs/{reservoir_id}/manual-observation", status_code=status.HTTP_201_CREATED)
async def create_manual_reservoir_observation(
    reservoir_id: str,
    payload: ManualReservoirObservationRequest,
    principal: Principal = Depends(require_permission(Permission.NETWORK_WRITE)),
    db: AsyncSession = Depends(get_db_session),
) -> dict[str, Any]:
    """Audited manual reservoir telemetry fallback when automated feeds are delayed."""
    res = await db.get(Reservoir, reservoir_id)
    if res is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Reservoir not found.")
    if res.district_lgd_code is not None:
        assert_district_in_scope(principal, res.district_lgd_code)

    total_cap = float(res.dead_storage_mcm or 50.0) + float(res.live_capacity_mcm or 220.0)
    if payload.storage_mcm > total_cap * 1.1:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Entered storage ({payload.storage_mcm} MCM) exceeds 110% of physical capacity ({total_cap:.1f} MCM).",
        )

    now = datetime.now(timezone.utc)
    obs = ReservoirObservation(
        reservoir_id=res.id,
        observed_at=now,
        water_level_m=payload.water_level_m,
        storage_mcm=payload.storage_mcm,
        inflow_cusecs=payload.inflow_cusecs,
        outflow_cusecs=payload.outflow_cusecs,
        source=f"manual_entry:{principal.full_name}",
        quality="manually_entered",
        is_demo=False,
    )
    db.add(obs)
    await db.flush()
    await record_audit_event(
        db,
        action="water.manual_reservoir_observation",
        resource_type="reservoir",
        resource_id=res.id,
        actor_user_id=principal.user_id,
        actor_role=principal.role.value,
        district_lgd_code=res.district_lgd_code,
        ip_address=principal.ip_address,
        outcome="allowed",
        details={
            "observation_id": obs.id,
            "storage_mcm": payload.storage_mcm,
            "inflow_cusecs": payload.inflow_cusecs,
            "outflow_cusecs": payload.outflow_cusecs,
            "reason": payload.reason,
        },
    )
    await db.commit()
    return {"id": obs.id, "reservoir_code": res.code, "quality": obs.quality, "observed_at": obs.observed_at.isoformat()}


@router.get("/canals/flow-summary", response_model=list[CanalFlowSummaryItem])
async def list_canal_flow_summary(
    _principal: Principal = Depends(require_permission(Permission.NETWORK_READ)),
    db: AsyncSession = Depends(get_db_session),
) -> list[CanalFlowSummaryItem]:
    canals = list((await db.execute(select(Canal).order_by(Canal.name_en.asc()))).scalars().all())
    obs_rows = list(
        (await db.execute(select(CanalObservation).order_by(CanalObservation.observed_at.desc())))
        .scalars()
        .all()
    )
    latest_by_canal: dict[str, CanalObservation] = {}
    for o in obs_rows:
        latest_by_canal.setdefault(o.canal_id, o)

    items: list[CanalFlowSummaryItem] = []
    for c in canals:
        cap_cumecs = float(c.design_capacity_cumecs or 15.0)
        obs = latest_by_canal.get(c.id)
        obs_cumecs = round(cusecs_to_m3s(obs.flow_cusecs), 2) if obs else None
        util = round((obs_cumecs / max(1e-6, cap_cumecs)) * 100.0, 1) if obs_cumecs is not None else None
        anomaly: str | None = None
        if obs is None:
            anomaly = "missing_gauge_feed"
        elif util is not None and util > 100.0:
            anomaly = "exceeds_design_capacity"
        elif c.minimum_flow_m3s and obs_cumecs is not None and obs_cumecs < c.minimum_flow_m3s:
            anomaly = "below_min_environmental_flow"

        items.append(
            CanalFlowSummaryItem(
                canal_id=c.id,
                code=c.code,
                name_en=c.name_en,
                hierarchy_type=c.hierarchy_type,
                design_capacity_cumecs=round(cap_cumecs, 2),
                observed_flow_cumecs=obs_cumecs,
                utilization_pct=util,
                anomaly_flag=anomaly,
                observed_at=obs.observed_at if obs else None,
                source=obs.source if obs else "unmonitored_canal_design",
                quality=obs.quality if obs else "estimated",
                is_demo=bool(obs.is_demo) if obs else c.is_demo,
            )
        )
    return items
