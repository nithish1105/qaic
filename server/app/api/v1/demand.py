"""Crop-water demand, crop reference editor, CSV import, data health & async recompute endpoints."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any, Literal

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Query, Request, Response, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import require_permission
from app.core.config import Settings, get_settings
from app.db.base import get_db_session
from app.demand.crops_catalog import ensure_default_crop_catalog
from app.ingestion.crops_csv import CROP_CSV_TEMPLATE, import_village_crop_areas_csv
from app.ml.inference import FAO56_BASELINE_VERSION, MethodType, load_model_bundle, predict_demand_with_fallback
from app.models.agriculture import Crop, CropCalendar, CropCoefficient
from app.models.demand import DemandJob, MLModelRegistry, VillageDemandPeriod, VillageStressIndex
from app.models.network import CommandArea, VillageSourceLink
from app.models.regions import District, Mandal, Village
from app.models.timeseries import IngestionRun
from app.policy.rbac import (
    Permission,
    Principal,
    RoleId,
    assert_district_in_scope,
    assert_village_access,
    principal_has_district_scope,
)
from app.schemas.demand import (
    CropCalendarItem,
    CropCsvImportRequest,
    CropCsvImportResponse,
    CropReferenceItem,
    CropReferenceUpdateRequest,
    CropStageItem,
    DataHealthResponse,
    DemandJobStatusResponse,
    DemandPeriodItem,
    DemandRecomputeRequest,
    IngestionRunItem,
    RegionDemandSummaryResponse,
    RegionGroupDemandItem,
    SimplifiedFarmerDemand,
    VillageDemandRankItem,
    VillageDemandResponse,
)
from app.services.audit import record_audit_event
from app.services.read_cache import apply_etag_headers, cache_get_json, cache_set_json, invalidate_cache_prefix
from app.services.redis_client import get_redis
from app.worker import run_demand_recompute_job

router = APIRouter(prefix="/demand", tags=["demand"])


@router.get("/crops", response_model=list[CropReferenceItem])
async def list_crop_references(
    _principal: Principal = Depends(require_permission(Permission.DEMAND_READ)),
    db: AsyncSession = Depends(get_db_session),
) -> list[CropReferenceItem]:
    await ensure_default_crop_catalog(db)
    await db.commit()
    crops = list((await db.execute(select(Crop).order_by(Crop.crop_code.asc()))).scalars().all())
    coeffs = list((await db.execute(select(CropCoefficient))).scalars().all())
    cals = list((await db.execute(select(CropCalendar))).scalars().all())

    coeffs_by_c: dict[str, list[CropStageItem]] = {}
    stage_order = {"initial": 0, "development": 1, "mid": 2, "late": 3}
    for cc in sorted(coeffs, key=lambda x: stage_order.get(x.stage, 9)):
        coeffs_by_c.setdefault(cc.crop_id, []).append(
            CropStageItem(
                stage=cc.stage,
                kc_value=cc.kc_value,
                duration_days=cc.duration_days,
                ky_stress_factor=cc.ky_stress_factor,
            )
        )

    cals_by_c: dict[str, list[CropCalendarItem]] = {}
    for cal in cals:
        cals_by_c.setdefault(cal.crop_id, []).append(
            CropCalendarItem(
                id=cal.id,
                district_lgd_code=cal.district_lgd_code,
                season=cal.season,
                sowing_start_doy=cal.sowing_start_doy,
                sowing_end_doy=cal.sowing_end_doy,
                harvest_doy=cal.harvest_doy,
                is_override=cal.is_override,
                notes=cal.notes,
            )
        )

    return [
        CropReferenceItem(
            id=c.id,
            crop_code=c.crop_code,
            name_en=c.name_en,
            name_te=c.name_te,
            name_hi=c.name_hi,
            name_ta=c.name_ta,
            default_season=c.default_season,
            root_depth_m=c.root_depth_m,
            max_height_m=c.max_height_m,
            default_efficiency=c.default_efficiency,
            is_paddy=c.is_paddy,
            puddling_mm=c.puddling_mm,
            percolation_mm_day=c.percolation_mm_day,
            source_reference=c.source_reference,
            is_demo=c.is_demo,
            stages=coeffs_by_c.get(c.id, []),
            calendars=cals_by_c.get(c.id, []),
        )
        for c in crops
    ]


@router.put("/crops/{crop_code}", response_model=CropReferenceItem)
async def update_crop_reference(
    crop_code: str,
    payload: CropReferenceUpdateRequest,
    principal: Principal = Depends(require_permission(Permission.DEMAND_WRITE)),
    db: AsyncSession = Depends(get_db_session),
) -> CropReferenceItem:
    crop = (await db.execute(select(Crop).where(Crop.crop_code == crop_code.upper()))).scalar_one_or_none()
    if crop is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"Unknown crop '{crop_code}'.")

    before = {
        "default_efficiency": crop.default_efficiency,
        "puddling_mm": crop.puddling_mm,
        "percolation_mm_day": crop.percolation_mm_day,
    }
    if payload.default_efficiency is not None:
        crop.default_efficiency = payload.default_efficiency
    if payload.puddling_mm is not None:
        crop.puddling_mm = payload.puddling_mm
    if payload.percolation_mm_day is not None:
        crop.percolation_mm_day = payload.percolation_mm_day
    if payload.source_reference is not None:
        crop.source_reference = payload.source_reference

    if payload.stages:
        existing_stages = {
            row.stage: row
            for row in (await db.execute(select(CropCoefficient).where(CropCoefficient.crop_id == crop.id)))
            .scalars()
            .all()
        }
        for st in payload.stages:
            row = existing_stages.get(st.stage)
            if row is not None:
                row.kc_value = st.kc_value
                row.duration_days = st.duration_days
                if st.ky_stress_factor is not None:
                    row.ky_stress_factor = st.ky_stress_factor
            else:
                db.add(
                    CropCoefficient(
                        crop_id=crop.id,
                        stage=st.stage,
                        kc_value=st.kc_value,
                        duration_days=st.duration_days,
                        ky_stress_factor=st.ky_stress_factor,
                    )
                )

    if payload.calendar_override is not None:
        co = payload.calendar_override
        if co.district_lgd_code is not None:
            assert_district_in_scope(principal, co.district_lgd_code)
        cal = (
            await db.execute(
                select(CropCalendar).where(
                    CropCalendar.crop_id == crop.id,
                    CropCalendar.district_lgd_code == co.district_lgd_code,
                    CropCalendar.season == co.season,
                )
            )
        ).scalar_one_or_none()
        if cal is None:
            db.add(
                CropCalendar(
                    crop_id=crop.id,
                    district_lgd_code=co.district_lgd_code,
                    season=co.season,
                    sowing_start_doy=co.sowing_start_doy,
                    sowing_end_doy=co.sowing_end_doy,
                    harvest_doy=co.harvest_doy,
                    is_override=True,
                    notes=co.notes,
                )
            )
        else:
            cal.sowing_start_doy = co.sowing_start_doy
            cal.sowing_end_doy = co.sowing_end_doy
            cal.harvest_doy = co.harvest_doy
            cal.is_override = True
            cal.notes = co.notes

    await record_audit_event(
        db,
        action="demand.crop_update",
        resource_type="crop",
        resource_id=crop.crop_code,
        actor_user_id=principal.user_id,
        actor_role=principal.role.value,
        outcome="allowed",
        details={
            "before": before,
            "after": payload.model_dump(mode="json", exclude_none=True),
        },
    )
    await db.commit()
    all_items = await list_crop_references(principal, db)
    for item in all_items:
        if item.crop_code == crop.crop_code:
            return item
    raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail="Updated crop lookup failed.")


@router.get("/crops/template.csv")
async def download_crop_csv_template(
    _principal: Principal = Depends(require_permission(Permission.DEMAND_READ)),
) -> Response:
    return Response(
        content=CROP_CSV_TEMPLATE,
        media_type="text/csv",
        headers={"Content-Disposition": 'attachment; filename="village_crop_areas_template.csv"'},
    )


@router.post("/crops/import-csv", response_model=CropCsvImportResponse)
async def import_crops_csv_endpoint(
    payload: CropCsvImportRequest,
    principal: Principal = Depends(require_permission(Permission.DEMAND_WRITE)),
    db: AsyncSession = Depends(get_db_session),
    settings: Settings = Depends(get_settings),
) -> CropCsvImportResponse:
    report = await import_village_crop_areas_csv(db, csv_text=payload.csv_text, is_demo=payload.is_demo)
    await record_audit_event(
        db,
        action="demand.crop_csv_import",
        resource_type="village_crop_areas",
        resource_id=report.checksum_sha256[:16],
        actor_user_id=principal.user_id,
        actor_role=principal.role.value,
        outcome="allowed" if not report.errors else "partial",
        details={"inserted": report.inserted, "updated": report.updated, "errors": report.errors[:10]},
    )
    await db.commit()
    try:
        await invalidate_cache_prefix(await get_redis(settings), "demand:")
    except Exception:
        pass
    return CropCsvImportResponse(
        inserted=report.inserted,
        updated=report.updated,
        errors=report.errors,
        checksum_sha256=report.checksum_sha256,
    )


@router.get("/villages/{lgd_code}", response_model=VillageDemandResponse)
async def get_village_demand(
    lgd_code: int,
    season: Literal["kharif", "rabi", "zaid"] = Query(default="kharif"),
    scenario: Literal["dry", "normal", "wet"] = Query(default="normal"),
    period_type: Literal["weekly", "monthly"] = Query(default="weekly"),
    year: int = Query(default=2025),
    principal: Principal = Depends(require_permission(Permission.DEMAND_READ)),
    db: AsyncSession = Depends(get_db_session),
) -> VillageDemandResponse:
    village = (await db.execute(select(Village).where(Village.lgd_code == lgd_code))).scalar_one_or_none()
    if village is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"Village LGD {lgd_code} not found.")

    assert_village_access(principal, village_lgd_code=lgd_code, district_lgd_code=village.district_lgd_code)

    rows = list(
        (
            await db.execute(
                select(VillageDemandPeriod)
                .where(
                    VillageDemandPeriod.village_lgd_code == lgd_code,
                    VillageDemandPeriod.season == season,
                    VillageDemandPeriod.year == year,
                    VillageDemandPeriod.period_type == period_type,
                    VillageDemandPeriod.scenario == scenario,
                )
                .order_by(VillageDemandPeriod.period_index.asc())
            )
        )
        .scalars()
        .all()
    )

    all_scen_rows = list(
        (
            await db.execute(
                select(VillageDemandPeriod).where(
                    VillageDemandPeriod.village_lgd_code == lgd_code,
                    VillageDemandPeriod.season == season,
                    VillageDemandPeriod.year == year,
                    VillageDemandPeriod.period_type == "weekly",
                )
            )
        )
        .scalars()
        .all()
    )
    scen_totals: dict[str, float] = {"dry": 0.0, "normal": 0.0, "wet": 0.0}
    for sr in all_scen_rows:
        scen_totals[sr.scenario] = round(scen_totals.get(sr.scenario, 0.0) + sr.total_demand_m3, 2)

    is_demo = any(r.is_demo for r in rows) if rows else True
    qual = rows[0].quality_flag if rows else "estimated"
    prov = rows[0].source_summary if rows else "No demand run computed yet for this season."

    # Check if an authorized admin/analyst explicitly activated a trained demand model
    active_reg = (
        await db.execute(
            select(MLModelRegistry).where(
                MLModelRegistry.model_key == "demand_rf",
                MLModelRegistry.is_active.is_(True),
            )
        )
    ).scalar_one_or_none()
    active_bundle = load_model_bundle(active_reg.artifact_path) if (active_reg and active_reg.artifact_path) else None
    active_model_obj, active_model_meta = active_bundle if active_bundle else (None, None)
    default_method: MethodType = "FAO-56"
    default_version = FAO56_BASELINE_VERSION

    # Simplified response strictly scoped for farmers
    if principal.role == RoleId.FARMER:
        sample_wk = rows[0] if rows else None
        crop_names = (
            [str(c.get("crop_name_en", "")) for c in (sample_wk.crop_breakdown_json or [])]
            if sample_wk
            else []
        )
        wk_need = round(sample_wk.field_demand_m3, 0) if sample_wk else 0.0
        plain = (
            f"Your village ({village.name_en}) crops need about {wk_need:,.0f} m3 this week "
            f"under {scenario} rainfall expectations."
            if sample_wk
            else f"No scheduled irrigation demand calculated yet for {village.name_en} ({season})."
        )
        how_steps = (
            [
                f"Evapotranspiration (ET0): {sample_wk.et0_mm_day:.2f} mm/day ({sample_wk.et0_method})",
                f"Crop requirement (ETc): {sample_wk.etc_mm:.1f} mm/week minus {sample_wk.effective_rainfall_mm:.1f} mm effective rain",
                f"Paddy land prep & percolation: {sample_wk.paddy_special_mm:.1f} mm",
                f"Sown area irrigated: {sample_wk.total_area_ha:.1f} hectares",
            ]
            if sample_wk
            else ["Awaiting seasonal computation."]
        )
        return VillageDemandResponse(
            village_lgd_code=lgd_code,
            village_name_en=village.name_en,
            village_name_te=village.name_te,
            district_lgd_code=village.district_lgd_code,
            mandal_lgd_code=village.mandal_lgd_code,
            season=season,
            year=year,
            scenario=scenario,
            period_type=period_type,
            is_farmer_simplified=True,
            calculation_method=default_method,
            model_version=default_version,
            uncertainty_low_m3=round(sample_wk.uncertainty_low_m3, 0) if sample_wk else 0.0,
            uncertainty_high_m3=round(sample_wk.uncertainty_high_m3, 0) if sample_wk else 0.0,
            simplified_farmer=SimplifiedFarmerDemand(
                village_lgd_code=lgd_code,
                village_name_en=village.name_en,
                season=season,
                current_week_label=sample_wk.period_label if sample_wk else "N/A",
                weekly_need_m3=wk_need,
                uncertainty_low_m3=round(sample_wk.uncertainty_low_m3, 0) if sample_wk else 0.0,
                uncertainty_high_m3=round(sample_wk.uncertainty_high_m3, 0) if sample_wk else 0.0,
                crops_grown=crop_names,
                plain_message=plain,
                how_calculated=how_steps,
                calculation_method=default_method,
                model_version=default_version,
                is_demo=is_demo,
                quality_flag=qual,
            ),
            provenance=prov,
            quality_flag=qual,
            is_demo=is_demo,
        )

    period_items: list[DemandPeriodItem] = []
    methods_used: set[MethodType] = set()
    versions_used: set[str] = set()
    for r in rows:
        inf = predict_demand_with_fallback(
            features={
                "et0_mm_day": r.et0_mm_day,
                "rainfall_mm": r.rainfall_mm,
                "period_index": float(r.period_index),
                "area_ha": r.total_area_ha,
                "delivery_loss_factor": r.delivery_loss_factor,
            },
            fao56_baseline_m3=r.field_demand_m3,
            fao56_low_m3=r.uncertainty_low_m3,
            fao56_high_m3=r.uncertainty_high_m3,
            active_model=active_model_obj,
            model_metadata=active_model_meta,
        )
        methods_used.add(inf.method)
        versions_used.add(inf.model_version)
        period_items.append(
            DemandPeriodItem(
                id=r.id,
                period_type=r.period_type,
                period_index=r.period_index,
                period_label=r.period_label,
                period_start_at=r.period_start_at,
                period_end_at=r.period_end_at,
                et0_mm_day=r.et0_mm_day,
                et0_method=r.et0_method,
                et0_confidence=r.et0_confidence,
                rainfall_mm=r.rainfall_mm,
                effective_rainfall_mm=r.effective_rainfall_mm,
                effective_rain_method=r.effective_rain_method,
                etc_mm=r.etc_mm,
                paddy_special_mm=r.paddy_special_mm,
                net_irrigation_mm=r.net_irrigation_mm,
                gross_field_mm=r.gross_field_mm,
                total_area_ha=r.total_area_ha,
                field_demand_m3=r.field_demand_m3,
                delivery_loss_factor=r.delivery_loss_factor,
                at_source_demand_m3=r.at_source_demand_m3,
                non_ag_drinking_m3=r.non_ag_drinking_m3,
                non_ag_livestock_m3=r.non_ag_livestock_m3,
                non_ag_industrial_m3=r.non_ag_industrial_m3,
                total_demand_m3=r.total_demand_m3,
                uncertainty_low_m3=inf.uncertainty_low_m3,
                uncertainty_high_m3=inf.uncertainty_high_m3,
                ml_refined_m3=r.ml_refined_m3,
                ml_model_version=r.ml_model_version,
                ml_explanation=r.ml_explanation_json,
                demand_method=inf.method,
                model_version_used=inf.model_version,
                inference_fallback_reason=inf.fallback_reason,
                crop_breakdown=r.crop_breakdown_json or [],
                calculation_steps=r.calculation_steps_json or {},
            )
        )

    agg_method: MethodType = (
        next(iter(methods_used))
        if len(methods_used) == 1
        else ("blended" if methods_used else "FAO-56")
    )
    agg_version = (
        next(iter(versions_used))
        if len(versions_used) == 1
        else (f"{active_reg.model_key}:{active_reg.version}" if active_reg else FAO56_BASELINE_VERSION)
    )

    return VillageDemandResponse(
        village_lgd_code=lgd_code,
        village_name_en=village.name_en,
        village_name_te=village.name_te,
        district_lgd_code=village.district_lgd_code,
        mandal_lgd_code=village.mandal_lgd_code,
        season=season,
        year=year,
        scenario=scenario,
        period_type=period_type,
        is_farmer_simplified=False,
        calculation_method=agg_method,
        model_version=agg_version,
        uncertainty_low_m3=round(sum(p.uncertainty_low_m3 for p in period_items), 2),
        uncertainty_high_m3=round(sum(p.uncertainty_high_m3 for p in period_items), 2),
        total_field_demand_m3=round(sum(r.field_demand_m3 for r in rows), 2),
        total_at_source_demand_m3=round(sum(r.at_source_demand_m3 for r in rows), 2),
        total_non_ag_reserve_m3=round(
            sum(r.non_ag_drinking_m3 + r.non_ag_livestock_m3 + r.non_ag_industrial_m3 for r in rows), 2
        ),
        total_demand_m3=round(sum(r.total_demand_m3 for r in rows), 2),
        scenario_totals_m3=scen_totals,
        periods=period_items,
        provenance=prov,
        quality_flag=qual,
        is_demo=is_demo,
    )


@router.get("/regions/{lgd_code}/summary", response_model=RegionDemandSummaryResponse)
async def get_region_demand_summary(
    request: Request,
    response: Response,
    lgd_code: int,
    season: Literal["kharif", "rabi", "zaid"] = Query(default="kharif"),
    scenario: Literal["dry", "normal", "wet"] = Query(default="normal"),
    group_by: Literal["district", "mandal", "command_area"] = Query(default="mandal"),
    year: int = Query(default=2025),
    principal: Principal = Depends(require_permission(Permission.DEMAND_READ)),
    db: AsyncSession = Depends(get_db_session),
    settings: Settings = Depends(get_settings),
) -> RegionDemandSummaryResponse | Response:
    if principal.role == RoleId.FARMER:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Farmers cannot view multi-village regional demand summaries.",
        )

    scope_tag = ",".join(str(x) for x in sorted(principal.district_scopes)) if principal.is_scoped else "all"
    cache_key = f"demand:region:{lgd_code}:{season}:{scenario}:{group_by}:{year}:{scope_tag}"
    redis = None
    try:
        redis = await get_redis(settings)
    except Exception:
        redis = None
    cached = await cache_get_json(redis, cache_key)
    if cached is not None:
        if apply_etag_headers(request, response, cached, max_age_seconds=45):
            return Response(status_code=304, headers=dict(response.headers))
        return RegionDemandSummaryResponse(**cached)

    stmt = select(VillageDemandPeriod).where(
        VillageDemandPeriod.season == season,
        VillageDemandPeriod.year == year,
        VillageDemandPeriod.period_type == "weekly",
        VillageDemandPeriod.scenario == scenario,
    )
    if lgd_code != 28:
        mandals_in_lgd = set(
            (await db.execute(select(Mandal.lgd_code).where(Mandal.district_lgd_code == lgd_code))).scalars().all()
        )
        if mandals_in_lgd:
            assert_district_in_scope(principal, lgd_code)
            stmt = stmt.where(VillageDemandPeriod.district_lgd_code == lgd_code)
        else:
            m_row = (await db.execute(select(Mandal).where(Mandal.lgd_code == lgd_code))).scalar_one_or_none()
            if m_row is None:
                raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"Region {lgd_code} not found.")
            assert_district_in_scope(principal, m_row.district_lgd_code)
            v_in_m = list(
                (await db.execute(select(Village.lgd_code).where(Village.mandal_lgd_code == lgd_code))).scalars().all()
            )
            stmt = stmt.where(VillageDemandPeriod.village_lgd_code.in_(v_in_m or [-1]))

    rows = [
        r
        for r in (await db.execute(stmt)).scalars().all()
        if principal_has_district_scope(principal, r.district_lgd_code)
    ]

    villages = {v.lgd_code: v for v in (await db.execute(select(Village))).scalars().all()}
    mandals = {m.lgd_code: m for m in (await db.execute(select(Mandal))).scalars().all()}
    districts = {d.lgd_code: d for d in (await db.execute(select(District))).scalars().all()}
    vsl_rows = list((await db.execute(select(VillageSourceLink))).scalars().all())
    reach_by_v = {r.village_lgd_code: r.reach_position for r in vsl_rows if r.reach_position}
    ca_rows = {ca.id: ca for ca in (await db.execute(select(CommandArea))).scalars().all()}
    ca_by_canal = {ca.canal_id: ca for ca in ca_rows.values() if ca.canal_id}
    ca_by_v = {
        r.village_lgd_code: ca_by_canal[r.canal_id].name_en
        for r in vsl_rows
        if r.canal_id and r.canal_id in ca_by_canal
    }

    stress_by_v = {
        s.village_lgd_code: s
        for s in (
            await db.execute(
                select(VillageStressIndex).where(
                    VillageStressIndex.season == season,
                    VillageStressIndex.year == year,
                )
            )
        )
        .scalars()
        .all()
    }

    # Aggregate weekly rows per village
    by_v: dict[int, dict[str, Any]] = {}
    for r in rows:
        entry = by_v.setdefault(
            r.village_lgd_code,
            {
                "area": r.total_area_ha,
                "field": 0.0,
                "source": 0.0,
                "non_ag": 0.0,
                "total": 0.0,
                "low": 0.0,
                "high": 0.0,
                "is_demo": r.is_demo,
            },
        )
        entry["field"] += r.field_demand_m3
        entry["source"] += r.at_source_demand_m3
        entry["non_ag"] += r.non_ag_drinking_m3 + r.non_ag_livestock_m3 + r.non_ag_industrial_m3
        entry["total"] += r.total_demand_m3
        entry["low"] += r.uncertainty_low_m3
        entry["high"] += r.uncertainty_high_m3

    active_reg = (
        await db.execute(
            select(MLModelRegistry).where(
                MLModelRegistry.model_key == "demand_rf",
                MLModelRegistry.is_active.is_(True),
            )
        )
    ).scalar_one_or_none()
    reg_method: Literal["FAO-56", "ML", "blended"] = "blended" if active_reg else "FAO-56"
    reg_version = f"{active_reg.model_key}:{active_reg.version}" if active_reg else FAO56_BASELINE_VERSION

    ranked: list[VillageDemandRankItem] = []
    features: list[dict[str, Any]] = []
    groups_acc: dict[str, dict[str, Any]] = {}

    for v_lgd, agg in by_v.items():
        v = villages.get(v_lgd)
        if not v:
            continue
        m = mandals.get(v.mandal_lgd_code)
        d = districts.get(v.district_lgd_code)
        st = stress_by_v.get(v_lgd)
        area = max(0.01, float(agg["area"]))
        per_ha = agg["total"] / area

        item = VillageDemandRankItem(
            village_lgd_code=v_lgd,
            village_name_en=v.name_en,
            mandal_lgd_code=v.mandal_lgd_code,
            mandal_name_en=m.name_en if m else None,
            reach_position=reach_by_v.get(v_lgd),
            total_area_ha=round(agg["area"], 1),
            field_demand_m3=round(agg["field"], 1),
            at_source_demand_m3=round(agg["source"], 1),
            non_ag_reserve_m3=round(agg["non_ag"], 1),
            total_demand_m3=round(agg["total"], 1),
            demand_per_ha_m3=round(per_ha, 1),
            uncertainty_low_m3=round(agg["low"], 1),
            uncertainty_high_m3=round(agg["high"], 1),
            stress_score=st.stress_score if st else None,
            stress_category=st.stress_category if st else None,
            lon=v.centroid_lon,
            lat=v.centroid_lat,
            calculation_method=reg_method,
            model_version=reg_version,
            is_demo=agg["is_demo"],
        )
        ranked.append(item)

        if v.centroid_lon is not None and v.centroid_lat is not None:
            features.append(
                {
                    "type": "Feature",
                    "geometry": {"type": "Point", "coordinates": [v.centroid_lon, v.centroid_lat]},
                    "properties": {
                        "entityType": "demand_point",
                        "villageLgdCode": v_lgd,
                        "name": v.name_en,
                        "reachPosition": reach_by_v.get(v_lgd) or "middle",
                        "demandPerHaM3": round(per_ha, 1),
                        "totalDemandM3": round(agg["total"], 1),
                        "stressScore": st.stress_score if st else 0.3,
                        "isDemo": agg["is_demo"],
                    },
                }
            )

        if group_by == "district":
            gk, gl = str(v.district_lgd_code), d.name_en if d else str(v.district_lgd_code)
        elif group_by == "command_area":
            gl = ca_by_v.get(v_lgd, "Unlinked / Minor Tanks")
            gk = gl
        else:
            gk, gl = str(v.mandal_lgd_code), m.name_en if m else str(v.mandal_lgd_code)

        g_entry = groups_acc.setdefault(
            gk,
            {"label": gl, "cnt": 0, "area": 0.0, "field": 0.0, "source": 0.0, "non_ag": 0.0, "total": 0.0},
        )
        g_entry["cnt"] += 1
        g_entry["area"] += agg["area"]
        g_entry["field"] += agg["field"]
        g_entry["source"] += agg["source"]
        g_entry["non_ag"] += agg["non_ag"]
        g_entry["total"] += agg["total"]

    ranked.sort(key=lambda x: x.total_demand_m3, reverse=True)
    groups = [
        RegionGroupDemandItem(
            group_key=k,
            group_label=g["label"],
            village_count=g["cnt"],
            total_area_ha=round(g["area"], 1),
            field_demand_m3=round(g["field"], 1),
            at_source_demand_m3=round(g["source"], 1),
            non_ag_reserve_m3=round(g["non_ag"], 1),
            total_demand_m3=round(g["total"], 1),
        )
        for k, g in sorted(groups_acc.items(), key=lambda kv: kv[1]["total"], reverse=True)
    ]

    summary_out = RegionDemandSummaryResponse(
        region_lgd_code=lgd_code,
        season=season,
        year=year,
        scenario=scenario,
        group_by=group_by,
        total_area_ha=round(sum(x.total_area_ha for x in ranked), 1),
        total_field_demand_m3=round(sum(x.field_demand_m3 for x in ranked), 1),
        total_at_source_demand_m3=round(sum(x.at_source_demand_m3 for x in ranked), 1),
        total_non_ag_reserve_m3=round(sum(x.non_ag_reserve_m3 for x in ranked), 1),
        total_demand_m3=round(sum(x.total_demand_m3 for x in ranked), 1),
        villages=ranked,
        groups=groups,
        choropleth_geojson={"type": "FeatureCollection", "features": features},
        has_demo_data=any(x.is_demo for x in ranked) if ranked else True,
    )
    summary_dict = summary_out.model_dump(mode="json")
    await cache_set_json(redis, cache_key, summary_dict, ttl_seconds=120)
    if apply_etag_headers(request, response, summary_dict, max_age_seconds=45):
        return Response(status_code=304, headers=dict(response.headers))
    return summary_out


async def _enqueue_or_run_job(
    job_id: str,
    *,
    season: str,
    year: int,
    district_lgd_code: int | None,
    eff_rain_method: Literal["usda_scs", "fixed_percentage"],
    settings: Settings,
) -> None:
    if settings.redis_url:
        try:
            from arq import create_pool
            from arq.connections import RedisSettings

            pool = await create_pool(RedisSettings.from_dsn(settings.redis_url))
            await pool.enqueue_job(
                "run_demand_recompute_job",
                job_id,
                season=season,
                year=year,
                district_lgd_code=district_lgd_code,
                eff_rain_method=eff_rain_method,
            )
            await pool.aclose()
            return
        except Exception:
            pass
    await run_demand_recompute_job(
        {},
        job_id,
        season=season,
        year=year,
        district_lgd_code=district_lgd_code,
        eff_rain_method=eff_rain_method,
        settings=settings,
    )


@router.post("/recompute", response_model=DemandJobStatusResponse, status_code=status.HTTP_202_ACCEPTED)
async def trigger_demand_recompute(
    payload: DemandRecomputeRequest,
    background_tasks: BackgroundTasks,
    principal: Principal = Depends(require_permission(Permission.DEMAND_RECOMPUTE)),
    db: AsyncSession = Depends(get_db_session),
    settings: Settings = Depends(get_settings),
) -> DemandJobStatusResponse:
    if payload.district_lgd_code is not None:
        assert_district_in_scope(principal, payload.district_lgd_code)

    job = DemandJob(
        job_type="demand_recompute",
        season=payload.season,
        district_lgd_code=payload.district_lgd_code,
        status="queued",
        progress_pct=5,
        requested_by=principal.user_id,
    )
    db.add(job)
    await db.flush()
    await record_audit_event(
        db,
        action="demand.recompute_queued",
        resource_type="demand_job",
        resource_id=job.id,
        actor_user_id=principal.user_id,
        actor_role=principal.role.value,
        outcome="allowed",
        details=payload.model_dump(mode="json"),
    )
    await db.commit()

    background_tasks.add_task(
        _enqueue_or_run_job,
        job.id,
        season=payload.season,
        year=payload.year,
        district_lgd_code=payload.district_lgd_code,
        eff_rain_method=payload.effective_rain_method,
        settings=settings,
    )

    return DemandJobStatusResponse(
        id=job.id,
        job_type=job.job_type,
        season=job.season,
        district_lgd_code=job.district_lgd_code,
        status=job.status,
        progress_pct=job.progress_pct,
        result_summary=job.result_summary_json,
        error_message=job.error_message,
        created_at=job.created_at,
        completed_at=job.completed_at,
    )


@router.get("/recompute/{job_id}", response_model=DemandJobStatusResponse)
async def get_demand_job_status(
    job_id: str,
    _principal: Principal = Depends(require_permission(Permission.DEMAND_READ)),
    db: AsyncSession = Depends(get_db_session),
) -> DemandJobStatusResponse:
    job = (await db.execute(select(DemandJob).where(DemandJob.id == job_id))).scalar_one_or_none()
    if job is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Demand job not found.")
    return DemandJobStatusResponse(
        id=job.id,
        job_type=job.job_type,
        season=job.season,
        district_lgd_code=job.district_lgd_code,
        status=job.status,
        progress_pct=job.progress_pct,
        result_summary=job.result_summary_json,
        error_message=job.error_message,
        created_at=job.created_at,
        completed_at=job.completed_at,
    )


@router.get("/data-health", response_model=DataHealthResponse)
async def get_data_health(
    _principal: Principal = Depends(require_permission(Permission.DEMAND_READ)),
    db: AsyncSession = Depends(get_db_session),
) -> DataHealthResponse:
    runs = list((await db.execute(select(IngestionRun).order_by(IngestionRun.finished_at.desc()).limit(30))).scalars().all())
    latest_by_conn: dict[str, IngestionRun] = {}
    for r in runs:
        latest_by_conn.setdefault(r.connector_key, r)

    now = datetime.now(timezone.utc)
    stale_warnings: list[str] = []
    missing_warnings: list[str] = []
    expected = ["nasa_power", "era5", "chirps", "sentinel2", "crop_csv"]
    for key in expected:
        run = latest_by_conn.get(key)
        if run is None:
            missing_warnings.append(f"Connector '{key}' has not ingested data yet.")
        else:
            ts = run.finished_at if run.finished_at.tzinfo else run.finished_at.replace(tzinfo=timezone.utc)
            if (now - ts) > timedelta(days=14):
                stale_warnings.append(f"Source '{key}' last updated {(now - ts).days} days ago.")
            if run.missing_fields_count > 0:
                missing_warnings.append(f"Source '{key}' reported {run.missing_fields_count} missing fields/rows.")

    items = [
        IngestionRunItem(
            id=r.id,
            connector_key=r.connector_key,
            status=r.status,
            records_ingested=r.records_ingested,
            missing_fields_count=r.missing_fields_count,
            quality_badge=r.quality_badge,
            is_demo=r.is_demo,
            checksum_sha256=r.checksum_sha256,
            notes=r.notes,
            finished_at=r.finished_at,
        )
        for r in latest_by_conn.values()
    ]
    return DataHealthResponse(
        connectors=items,
        stale_warnings=stale_warnings,
        missing_data_warnings=missing_warnings,
        has_demo_data=any(i.is_demo for i in items) if items else True,
    )
