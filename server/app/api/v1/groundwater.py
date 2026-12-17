"""Groundwater analytics, Kriging/IDW level-change surfaces, recharge estimation, stress thresholds & feedback loop API."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import require_permission
from app.core.config import Settings, get_settings
from app.db.base import get_db_session
from app.services.read_cache import apply_etag_headers, cache_get_json, cache_set_json
from app.services.redis_client import get_redis
from app.groundwater.analytics import (
    estimate_groundwater_recharge,
    get_allocation_feedback_loop,
    get_groundwater_trends,
    get_level_change_surface,
    get_station_series,
)
from app.iot.demo_seed import ensure_groundwater_defaults
from app.models.iot import (
    AquiferParameter,
    DeviceInstallation,
    GroundwaterStressThreshold,
    IoTDevice,
)
from app.policy.rbac import (
    Permission,
    Principal,
    RoleId,
    assert_district_in_scope,
    principal_has_district_scope,
)
from app.schemas.iot_gw_assistant import (
    AquiferParameterUpdateRequest,
    GroundwaterThresholdUpdateRequest,
)
from app.services.audit import record_audit_event

router = APIRouter(prefix="/groundwater", tags=["groundwater"])


def _require_non_farmer(principal: Principal) -> None:
    if principal.role == RoleId.FARMER:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Farmers view village groundwater status through /api/v1/farmer/dashboard.",
        )


@router.get("/stations")
async def list_groundwater_stations(
    district_lgd: int | None = Query(default=None),
    principal: Principal = Depends(require_permission(Permission.REGIONS_READ)),
    db: AsyncSession = Depends(get_db_session),
) -> dict[str, Any]:
    _require_non_farmer(principal)
    if district_lgd is not None:
        assert_district_in_scope(principal, district_lgd)
    eff_dist = district_lgd or (sorted(principal.district_scopes)[0] if principal.district_scopes else None)
    data = await get_groundwater_trends(db, district_lgd=eff_dist)
    return {
        "district_lgd": eff_dist,
        "station_count": len(data["stations"]),
        "stations": data["stations"],
        "is_demo": True,
    }


@router.get("/stations/{station_id}/series")
async def get_groundwater_station_series(
    station_id: str,
    days: int = Query(default=240, ge=7, le=3650),
    principal: Principal = Depends(require_permission(Permission.REGIONS_READ)),
    db: AsyncSession = Depends(get_db_session),
) -> dict[str, Any]:
    _require_non_farmer(principal)
    # Accept either station_code OR device UUID seamlessly
    target_code = station_id
    dev = await db.get(IoTDevice, station_id)
    if dev is not None:
        target_code = dev.device_code
    inst = (await db.execute(select(DeviceInstallation).where(DeviceInstallation.station_code == target_code))).scalar_one_or_none()
    if inst is not None and not principal_has_district_scope(principal, inst.district_lgd_code):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Station outside regional scope.")

    res = await get_station_series(db, station_code=target_code, days=days)
    if res is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"Groundwater station '{station_id}' not found.")
    return res


@router.get("/trends")
async def get_regional_groundwater_trends(
    request: Request,
    response: Response,
    district_lgd: int | None = Query(default=None),
    principal: Principal = Depends(require_permission(Permission.REGIONS_READ)),
    db: AsyncSession = Depends(get_db_session),
    settings: Settings = Depends(get_settings),
) -> Any:
    _require_non_farmer(principal)
    if district_lgd is not None:
        assert_district_in_scope(principal, district_lgd)
    eff_dist = district_lgd or (sorted(principal.district_scopes)[0] if principal.district_scopes else None)
    cache_key = f"gw:trends:{eff_dist or 'all'}"
    redis = None
    try:
        redis = await get_redis(settings)
    except Exception:
        redis = None
    cached = await cache_get_json(redis, cache_key)
    if cached is not None:
        if apply_etag_headers(request, response, cached, max_age_seconds=45):
            return Response(status_code=304, headers=dict(response.headers))
        return cached
    data = await get_groundwater_trends(db, district_lgd=eff_dist)
    await cache_set_json(redis, cache_key, data, ttl_seconds=60)
    if apply_etag_headers(request, response, data, max_age_seconds=45):
        return Response(status_code=304, headers=dict(response.headers))
    return data


@router.get("/maps/level-change")
async def get_groundwater_level_change_map(
    district_lgd: int | None = Query(default=None),
    method: Literal["kriging", "idw"] = Query(default="kriging"),
    grid_n: int = Query(default=8, ge=4, le=18),
    principal: Principal = Depends(require_permission(Permission.REGIONS_READ)),
    db: AsyncSession = Depends(get_db_session),
) -> dict[str, Any]:
    _require_non_farmer(principal)
    if district_lgd is not None:
        assert_district_in_scope(principal, district_lgd)
    eff_dist = district_lgd or (sorted(principal.district_scopes)[0] if principal.district_scopes else None)
    return await get_level_change_surface(db, district_lgd=eff_dist, method=method, grid_n=grid_n)


@router.get("/recharge-estimate")
async def get_groundwater_recharge_estimate(
    district_lgd: int = Query(default=510),
    duration_days: int = Query(default=90, ge=7, le=365),
    include_swb: bool = Query(default=True),
    include_seepage: bool = Query(default=True),
    principal: Principal = Depends(require_permission(Permission.REGIONS_READ)),
    db: AsyncSession = Depends(get_db_session),
) -> dict[str, Any]:
    _require_non_farmer(principal)
    assert_district_in_scope(principal, district_lgd)
    return await estimate_groundwater_recharge(
        db,
        district_lgd=district_lgd,
        duration_days=duration_days,
        include_swb=include_swb,
        include_seepage=include_seepage,
    )


@router.get("/feedback-loop")
async def get_command_area_feedback_loop(
    district_lgd: int = Query(default=510),
    principal: Principal = Depends(require_permission(Permission.REGIONS_READ)),
    db: AsyncSession = Depends(get_db_session),
) -> dict[str, Any]:
    _require_non_farmer(principal)
    assert_district_in_scope(principal, district_lgd)
    return await get_allocation_feedback_loop(db, district_lgd=district_lgd)


@router.get("/parameters")
async def list_aquifer_parameters(
    district_lgd: int | None = Query(default=None),
    principal: Principal = Depends(require_permission(Permission.REGIONS_READ)),
    db: AsyncSession = Depends(get_db_session),
) -> list[dict[str, Any]]:
    _require_non_farmer(principal)
    if district_lgd is not None:
        assert_district_in_scope(principal, district_lgd)
    stmt = select(AquiferParameter).order_by(AquiferParameter.district_lgd_code.asc())
    if district_lgd is not None:
        stmt = stmt.where(AquiferParameter.district_lgd_code == district_lgd)
    rows = [
        p
        for p in (await db.execute(stmt)).scalars().all()
        if principal_has_district_scope(principal, p.district_lgd_code)
    ]
    return [
        {
            "id": p.id,
            "district_lgd_code": p.district_lgd_code,
            "mandal_lgd_code": p.mandal_lgd_code,
            "aquifer_unit": p.aquifer_unit,
            "specific_yield": p.specific_yield,
            "specific_yield_uncertainty": p.specific_yield_uncertainty,
            "specific_yield_confidence": p.specific_yield_confidence,
            "aquifer_area_ha": p.aquifer_area_ha,
            "area_uncertainty_pct": p.area_uncertainty_pct,
            "area_confidence": p.area_confidence,
            "recession_rate_m_day": p.recession_rate_m_day,
            "canal_seepage_recharge_fraction": p.canal_seepage_recharge_fraction,
            "source_reference": p.source_reference,
            "quality": p.quality,
            "is_demo": p.is_demo,
            "updated_at": p.updated_at.isoformat(),
        }
        for p in rows
    ]


@router.put("/parameters")
async def upsert_aquifer_parameters(
    payload: AquiferParameterUpdateRequest,
    principal: Principal = Depends(require_permission(Permission.NETWORK_WRITE)),
    db: AsyncSession = Depends(get_db_session),
) -> dict[str, Any]:
    _require_non_farmer(principal)
    if principal.role not in {RoleId.WATER_ADMIN, RoleId.SUPER_ADMIN}:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Only water_admin or super_admin may edit hydrogeological parameters.",
        )
    assert_district_in_scope(principal, payload.district_lgd_code)

    existing = (
        await db.execute(
            select(AquiferParameter).where(
                AquiferParameter.district_lgd_code == payload.district_lgd_code,
                AquiferParameter.mandal_lgd_code == payload.mandal_lgd_code,
                AquiferParameter.aquifer_unit == payload.aquifer_unit,
            )
        )
    ).scalar_one_or_none()

    before: dict[str, Any] = {}
    if existing is None:
        row = AquiferParameter(
            district_lgd_code=payload.district_lgd_code,
            mandal_lgd_code=payload.mandal_lgd_code,
            aquifer_unit=payload.aquifer_unit,
            specific_yield=payload.specific_yield,
            specific_yield_uncertainty=payload.specific_yield_uncertainty,
            specific_yield_confidence=payload.specific_yield_confidence,
            aquifer_area_ha=payload.aquifer_area_ha,
            area_uncertainty_pct=payload.area_uncertainty_pct,
            area_confidence=payload.area_confidence,
            recession_rate_m_day=payload.recession_rate_m_day,
            canal_seepage_recharge_fraction=payload.canal_seepage_recharge_fraction,
            source_reference=payload.source_reference,
            quality=payload.quality,
            is_demo=payload.is_demo,
            updated_by=principal.user_id,
        )
        db.add(row)
        await db.flush()
    else:
        row = existing
        before = {
            "specific_yield": row.specific_yield,
            "aquifer_area_ha": row.aquifer_area_ha,
            "source_reference": row.source_reference,
        }
        row.specific_yield = payload.specific_yield
        row.specific_yield_uncertainty = payload.specific_yield_uncertainty
        row.specific_yield_confidence = payload.specific_yield_confidence
        row.aquifer_area_ha = payload.aquifer_area_ha
        row.area_uncertainty_pct = payload.area_uncertainty_pct
        row.area_confidence = payload.area_confidence
        row.recession_rate_m_day = payload.recession_rate_m_day
        row.canal_seepage_recharge_fraction = payload.canal_seepage_recharge_fraction
        row.source_reference = payload.source_reference
        row.quality = payload.quality
        row.is_demo = payload.is_demo
        row.updated_by = principal.user_id
        row.updated_at = datetime.now(timezone.utc)

    await record_audit_event(
        db,
        action="groundwater.parameters_updated",
        resource_type="aquifer_parameter",
        resource_id=row.id,
        actor_user_id=principal.user_id,
        actor_role=principal.role.value,
        district_lgd_code=payload.district_lgd_code,
        ip_address=principal.ip_address,
        outcome="allowed",
        details={
            "before": before,
            "after": {
                "specific_yield": row.specific_yield,
                "aquifer_area_ha": row.aquifer_area_ha,
                "source_reference": row.source_reference,
            },
        },
    )
    await db.commit()
    return {
        "id": row.id,
        "district_lgd_code": row.district_lgd_code,
        "aquifer_unit": row.aquifer_unit,
        "specific_yield": row.specific_yield,
        "aquifer_area_ha": row.aquifer_area_ha,
        "source_reference": row.source_reference,
        "is_demo": row.is_demo,
    }


@router.get("/thresholds")
async def list_groundwater_thresholds(
    principal: Principal = Depends(require_permission(Permission.REGIONS_READ)),
    db: AsyncSession = Depends(get_db_session),
) -> list[dict[str, Any]]:
    _require_non_farmer(principal)
    await ensure_groundwater_defaults(db)
    await db.commit()
    rows = list((await db.execute(select(GroundwaterStressThreshold).order_by(GroundwaterStressThreshold.min_depth_m.asc()))).scalars().all())
    return [
        {
            "category": r.category,
            "min_depth_m": r.min_depth_m,
            "max_depth_m": r.max_depth_m,
            "min_decline_m_year": r.min_decline_m_year,
            "source_note": r.source_note,
        }
        for r in rows
    ]


@router.put("/thresholds/{category}")
async def update_groundwater_threshold(
    category: Literal["safe", "semi_critical", "critical", "over_exploited"],
    payload: GroundwaterThresholdUpdateRequest,
    principal: Principal = Depends(require_permission(Permission.NETWORK_WRITE)),
    db: AsyncSession = Depends(get_db_session),
) -> dict[str, Any]:
    _require_non_farmer(principal)
    if principal.role not in {RoleId.WATER_ADMIN, RoleId.SUPER_ADMIN}:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Only water_admin or super_admin may edit thresholds.")
    await ensure_groundwater_defaults(db)
    row = await db.get(GroundwaterStressThreshold, category)
    if row is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Threshold category not found.")
    before = {"min_depth_m": row.min_depth_m, "max_depth_m": row.max_depth_m}
    row.min_depth_m = payload.min_depth_m
    row.max_depth_m = payload.max_depth_m
    row.min_decline_m_year = payload.min_decline_m_year
    row.source_note = payload.source_note
    row.updated_by = principal.user_id
    await record_audit_event(
        db,
        action="groundwater.threshold_updated",
        resource_type="groundwater_threshold",
        resource_id=category,
        actor_user_id=principal.user_id,
        actor_role=principal.role.value,
        ip_address=principal.ip_address,
        outcome="allowed",
        details={"before": before, "after": payload.model_dump()},
    )
    await db.commit()
    return {"category": row.category, "min_depth_m": row.min_depth_m, "max_depth_m": row.max_depth_m, "source_note": row.source_note}
