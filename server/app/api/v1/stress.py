"""Village and regional composite water-stress endpoints with formula transparency."""

from __future__ import annotations

from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import require_permission
from app.db.base import get_db_session
from app.ml.stress import STRESS_FORMULA_TEXT
from app.models.demand import VillageStressIndex
from app.models.regions import Mandal, Village
from app.policy.rbac import (
    Permission,
    Principal,
    RoleId,
    assert_district_in_scope,
    assert_village_access,
    principal_has_district_scope,
)
from app.schemas.demand import RegionStressSummaryResponse, VillageStressResponse

router = APIRouter(prefix="/stress", tags=["stress"])


@router.get("/villages/{lgd_code}", response_model=VillageStressResponse)
async def get_village_stress(
    lgd_code: int,
    season: Literal["kharif", "rabi", "zaid"] = Query(default="kharif"),
    year: int = Query(default=2025),
    principal: Principal = Depends(require_permission(Permission.DEMAND_READ)),
    db: AsyncSession = Depends(get_db_session),
) -> VillageStressResponse:
    village = (await db.execute(select(Village).where(Village.lgd_code == lgd_code))).scalar_one_or_none()
    if village is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"Village LGD {lgd_code} not found.")
    assert_village_access(principal, village_lgd_code=lgd_code, district_lgd_code=village.district_lgd_code)

    row = (
        await db.execute(
            select(VillageStressIndex).where(
                VillageStressIndex.village_lgd_code == lgd_code,
                VillageStressIndex.season == season,
                VillageStressIndex.year == year,
            )
        )
    ).scalar_one_or_none()
    if row is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Stress index not computed yet for village.")

    return VillageStressResponse(
        village_lgd_code=lgd_code,
        village_name_en=village.name_en,
        district_lgd_code=village.district_lgd_code,
        season=row.season,
        year=row.year,
        stress_score=row.stress_score,
        stress_category=row.stress_category,
        rainfall_deficit_component=row.rainfall_deficit_component,
        soil_moisture_component=row.soil_moisture_component,
        ndvi_anomaly_component=row.ndvi_anomaly_component,
        groundwater_trend_component=row.groundwater_trend_component,
        formula_text=row.formula_text,
        calculation_mode=row.calculation_mode,
        freshness_status=row.freshness_status,
        source_summary=row.source_summary,
        is_demo=row.is_demo,
        computed_at=row.computed_at,
    )


@router.get("/regions/{lgd_code}/summary", response_model=RegionStressSummaryResponse)
async def get_region_stress_summary(
    lgd_code: int,
    season: Literal["kharif", "rabi", "zaid"] = Query(default="kharif"),
    year: int = Query(default=2025),
    principal: Principal = Depends(require_permission(Permission.DEMAND_READ)),
    db: AsyncSession = Depends(get_db_session),
) -> RegionStressSummaryResponse:
    if principal.role == RoleId.FARMER:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Farmers cannot view multi-village stress maps.")

    stmt = select(VillageStressIndex).where(
        VillageStressIndex.season == season,
        VillageStressIndex.year == year,
    )
    if lgd_code != 28:
        mandal_check = (await db.execute(select(Mandal).where(Mandal.lgd_code == lgd_code))).scalar_one_or_none()
        if mandal_check is not None:
            assert_district_in_scope(principal, mandal_check.district_lgd_code)
            v_codes = list(
                (await db.execute(select(Village.lgd_code).where(Village.mandal_lgd_code == lgd_code))).scalars().all()
            )
            stmt = stmt.where(VillageStressIndex.village_lgd_code.in_(v_codes or [-1]))
        else:
            assert_district_in_scope(principal, lgd_code)
            stmt = stmt.where(VillageStressIndex.district_lgd_code == lgd_code)

    rows = [
        r
        for r in (await db.execute(stmt)).scalars().all()
        if principal_has_district_scope(principal, r.district_lgd_code)
    ]
    villages = {v.lgd_code: v for v in (await db.execute(select(Village))).scalars().all()}

    items: list[VillageStressResponse] = []
    features: list[dict[str, object]] = []
    for r in rows:
        v = villages.get(r.village_lgd_code)
        if not v:
            continue
        items.append(
            VillageStressResponse(
                village_lgd_code=r.village_lgd_code,
                village_name_en=v.name_en,
                district_lgd_code=r.district_lgd_code,
                season=r.season,
                year=r.year,
                stress_score=r.stress_score,
                stress_category=r.stress_category,
                rainfall_deficit_component=r.rainfall_deficit_component,
                soil_moisture_component=r.soil_moisture_component,
                ndvi_anomaly_component=r.ndvi_anomaly_component,
                groundwater_trend_component=r.groundwater_trend_component,
                formula_text=r.formula_text,
                calculation_mode=r.calculation_mode,
                freshness_status=r.freshness_status,
                source_summary=r.source_summary,
                is_demo=r.is_demo,
                computed_at=r.computed_at,
            )
        )
        if v.centroid_lon is not None and v.centroid_lat is not None:
            features.append(
                {
                    "type": "Feature",
                    "geometry": {"type": "Point", "coordinates": [v.centroid_lon, v.centroid_lat]},
                    "properties": {
                        "entityType": "demand_point",
                        "villageLgdCode": r.village_lgd_code,
                        "name": v.name_en,
                        "stressScore": r.stress_score,
                        "stressCategory": r.stress_category,
                        "freshness": r.freshness_status,
                        "isDemo": r.is_demo,
                    },
                }
            )

    items.sort(key=lambda i: i.stress_score, reverse=True)
    return RegionStressSummaryResponse(
        region_lgd_code=lgd_code,
        season=season,
        year=year,
        formula_text=STRESS_FORMULA_TEXT,
        items=items,
        choropleth_geojson={"type": "FeatureCollection", "features": features},
        stale_count=sum(1 for i in items if i.freshness_status != "fresh"),
        has_demo_data=any(i.is_demo for i in items) if items else True,
    )
