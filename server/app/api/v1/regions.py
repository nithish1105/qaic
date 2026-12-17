"""Regional hierarchy & PostGIS spatial lookup routes."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response, status
from sqlalchemy import String, cast, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import require_permission
from app.core.config import Settings, get_settings
from app.db.base import get_db_session
from app.models.regions import District, Mandal, Village
from app.policy.rbac import (
    Permission,
    Principal,
    RoleId,
    assert_district_in_scope,
    assert_village_access,
    principal_has_district_scope,
)
from app.schemas.domain import PointLocateResponse, RegionListResponse, RegionSummary
from app.services.boundaries import locate_point
from app.services.read_cache import apply_etag_headers, cache_get_json, cache_set_json
from app.services.redis_client import get_redis

router = APIRouter(prefix="/regions", tags=["regions"])


def _to_district_summary(d: District) -> RegionSummary:
    return RegionSummary(
        lgd_code=d.lgd_code,
        name_en=d.name_en,
        name_te=d.name_te,
        name_hi=d.name_hi,
        name_ta=d.name_ta,
        centroid_lat=d.centroid_lat,
        centroid_lon=d.centroid_lon,
        bbox=d.bbox_json,
        area_sq_km=d.area_sq_km,
        geometry_quality=d.geometry_quality,
    )


def _to_mandal_summary(m: Mandal) -> RegionSummary:
    return RegionSummary(
        lgd_code=m.lgd_code,
        name_en=m.name_en,
        name_te=m.name_te,
        name_hi=m.name_hi,
        name_ta=m.name_ta,
        centroid_lat=m.centroid_lat,
        centroid_lon=m.centroid_lon,
        bbox=m.bbox_json,
        area_sq_km=m.area_sq_km,
        geometry_quality=m.geometry_quality,
        parent_lgd_code=m.district_lgd_code,
        district_lgd_code=m.district_lgd_code,
    )


def _to_village_summary(v: Village) -> RegionSummary:
    return RegionSummary(
        lgd_code=v.lgd_code,
        name_en=v.name_en,
        name_te=v.name_te,
        name_hi=v.name_hi,
        name_ta=v.name_ta,
        centroid_lat=v.centroid_lat,
        centroid_lon=v.centroid_lon,
        bbox=v.bbox_json,
        area_sq_km=v.area_sq_km,
        geometry_quality=v.geometry_quality,
        parent_lgd_code=v.mandal_lgd_code,
        district_lgd_code=v.district_lgd_code,
    )


@router.get("/public/villages", response_model=RegionListResponse)
async def list_public_villages(
    request: Request,
    response: Response,
    district_lgd: int | None = Query(default=None),
    q: str | None = Query(default=None, max_length=80),
    limit: int = Query(default=100, ge=1, le=500),
    db: AsyncSession = Depends(get_db_session),
    settings: Settings = Depends(get_settings),
) -> RegionListResponse | Response:
    """Public LGD village lookup directory for farmer registration selector (Redis cached + ETag)."""
    cache_key = f"regions:public_villages:{district_lgd or 'all'}:{q.strip().lower() if q else ''}:{limit}"
    redis = None
    try:
        redis = await get_redis(settings)
    except Exception:
        redis = None

    cached = await cache_get_json(redis, cache_key)
    if cached is not None:
        if apply_etag_headers(request, response, cached, max_age_seconds=120):
            return Response(status_code=304, headers=dict(response.headers))
        return RegionListResponse(**cached)

    stmt = select(Village).order_by(Village.name_en.asc())
    if district_lgd is not None:
        stmt = stmt.where(Village.district_lgd_code == district_lgd)
    if q:
        q_clean = q.strip()
        if q_clean:
            pattern = f"%{q_clean}%"
            filters = [
                Village.name_en.ilike(pattern),
                Village.name_te.ilike(pattern),
                Village.name_hi.ilike(pattern),
                Village.name_ta.ilike(pattern),
            ]
            if q_clean.isdigit():
                filters.append(cast(Village.lgd_code, String).ilike(pattern))
            stmt = stmt.where(or_(*filters))
    stmt = stmt.limit(limit)
    rows = (await db.execute(stmt)).scalars().all()
    items = [_to_village_summary(v) for v in rows]
    payload_obj = RegionListResponse(items=items, total=len(items), scoped=False)
    payload_dict = payload_obj.model_dump(mode="json")
    await cache_set_json(redis, cache_key, payload_dict, ttl_seconds=300)
    if apply_etag_headers(request, response, payload_dict, max_age_seconds=120):
        return Response(status_code=304, headers=dict(response.headers))
    return payload_obj


@router.get("/districts", response_model=RegionListResponse)
async def list_districts(
    request: Request,
    response: Response,
    principal: Principal = Depends(require_permission(Permission.REGIONS_READ)),
    db: AsyncSession = Depends(get_db_session),
) -> RegionListResponse | Response:
    rows = (await db.execute(select(District).order_by(District.name_en.asc()))).scalars().all()
    filtered = [d for d in rows if principal_has_district_scope(principal, d.lgd_code)]
    payload_obj = RegionListResponse(
        items=[_to_district_summary(d) for d in filtered],
        total=len(filtered),
        scoped=principal.is_scoped or principal.role == RoleId.FARMER,
    )
    if apply_etag_headers(request, response, payload_obj.model_dump(mode="json"), max_age_seconds=60):
        return Response(status_code=304, headers=dict(response.headers))
    return payload_obj


@router.get("/districts/{district_lgd}", response_model=RegionSummary)
async def get_district(
    district_lgd: int,
    principal: Principal = Depends(require_permission(Permission.REGIONS_READ)),
    db: AsyncSession = Depends(get_db_session),
) -> RegionSummary:
    assert_district_in_scope(principal, district_lgd)
    row = await db.get(District, district_lgd)
    if row is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="District not found.")
    return _to_district_summary(row)


@router.get("/mandals", response_model=RegionListResponse)
async def list_mandals(
    district_lgd: int | None = Query(default=None),
    principal: Principal = Depends(require_permission(Permission.REGIONS_READ)),
    db: AsyncSession = Depends(get_db_session),
) -> RegionListResponse:
    if district_lgd is not None:
        assert_district_in_scope(principal, district_lgd)
    stmt = select(Mandal).order_by(Mandal.name_en.asc())
    if district_lgd is not None:
        stmt = stmt.where(Mandal.district_lgd_code == district_lgd)
    rows = (await db.execute(stmt)).scalars().all()
    filtered = [m for m in rows if principal_has_district_scope(principal, m.district_lgd_code)]
    return RegionListResponse(
        items=[_to_mandal_summary(m) for m in filtered],
        total=len(filtered),
        scoped=principal.is_scoped or principal.role == RoleId.FARMER,
    )


@router.get("/villages", response_model=RegionListResponse)
async def list_villages(
    district_lgd: int | None = Query(default=None),
    mandal_lgd: int | None = Query(default=None),
    limit: int = Query(default=200, ge=1, le=1000),
    principal: Principal = Depends(require_permission(Permission.REGIONS_READ)),
    db: AsyncSession = Depends(get_db_session),
) -> RegionListResponse:
    if district_lgd is not None:
        assert_district_in_scope(principal, district_lgd)

    stmt = select(Village).order_by(Village.name_en.asc())
    if principal.role == RoleId.FARMER:
        if principal.village_lgd_code is None:
            return RegionListResponse(items=[], total=0, scoped=True)
        stmt = stmt.where(Village.lgd_code == principal.village_lgd_code)
    else:
        if district_lgd is not None:
            stmt = stmt.where(Village.district_lgd_code == district_lgd)
        if mandal_lgd is not None:
            stmt = stmt.where(Village.mandal_lgd_code == mandal_lgd)
    rows = (await db.execute(stmt.limit(limit))).scalars().all()
    filtered = [v for v in rows if principal_has_district_scope(principal, v.district_lgd_code)]
    return RegionListResponse(
        items=[_to_village_summary(v) for v in filtered],
        total=len(filtered),
        scoped=principal.is_scoped or principal.role == RoleId.FARMER,
    )


@router.get("/villages/{village_lgd}", response_model=RegionSummary)
async def get_village(
    village_lgd: int,
    principal: Principal = Depends(require_permission(Permission.REGIONS_READ)),
    db: AsyncSession = Depends(get_db_session),
) -> RegionSummary:
    village = await db.get(Village, village_lgd)
    if village is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Village not found.")
    assert_village_access(
        principal,
        village_lgd_code=village.lgd_code,
        district_lgd_code=village.district_lgd_code,
    )
    return _to_village_summary(village)


@router.get("/locate", response_model=PointLocateResponse)
async def locate_coordinates(
    lat: float = Query(ge=12.0, le=20.0),
    lon: float = Query(ge=76.0, le=86.0),
    principal: Principal = Depends(require_permission(Permission.REGIONS_READ)),
    db: AsyncSession = Depends(get_db_session),
    settings: Settings = Depends(get_settings),
) -> PointLocateResponse:
    """Spatial point-in-polygon lookup (PostGIS ST_Contains in Postgres, Shapely in SQLite)."""
    result = await locate_point(db, lat=lat, lon=lon, settings=settings)
    if result.get("district") is not None:
        d_lgd = int(result["district"]["lgd_code"])
        if not principal_has_district_scope(principal, d_lgd):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Located region is outside your assigned scope.",
            )
    return PointLocateResponse(**result)
