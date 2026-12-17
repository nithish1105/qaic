"""Deterministic demo crop-water demand seeder anchored on Prompt 4 network & LGD villages."""

from __future__ import annotations

import random
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone

from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings, get_settings
from app.demand.crops_catalog import ensure_default_crop_catalog
from app.demand.engine import SEASON_START_MONTH_DAY, recompute_season_demand
from app.ingestion.base import upsert_data_source
from app.ingestion.rainfall import run_chirps_connector
from app.ingestion.satellite import run_sentinel2_connector
from app.ingestion.weather import run_era5_connector, run_nasa_power_connector
from app.ml.pipeline import train_and_register_models
from app.ml.stress import recompute_village_stress_indices
from app.models.agriculture import VillageCropArea
from app.models.demand import MLModelRegistry, NonAgDemandNorm
from app.models.network import CanalNode
from app.models.regions import Village
from app.models.timeseries import GroundwaterObservation


@dataclass(frozen=True)
class DemoDemandSeedResult:
    season: str
    year: int
    villages_seeded: int
    crop_rows_written: int
    demand_periods_written: int
    stress_indices_written: int
    models_registered: int
    is_demo: bool = True


async def seed_demo_demand(
    db: AsyncSession,
    *,
    region_lgd: int = 510,
    season: str = "kharif",
    year: int = 2025,
    seed: int = 42,
    settings: Settings | None = None,
) -> DemoDemandSeedResult:
    """Seed one complete season of demo crop areas, weather/rainfall/EO/GW telemetry, demand & ML registry."""
    cfg = settings or get_settings()
    crops = await ensure_default_crop_catalog(db)

    # Prefer villages currently linked to the Prompt 4 physical graph, falling back to first 48 in region
    net_v_codes = sorted(
        {
            code
            for code in (
                await db.execute(
                    select(CanalNode.village_lgd_code).where(
                        CanalNode.node_type == "village_demand_point",
                        CanalNode.district_lgd_code == region_lgd,
                        CanalNode.village_lgd_code.is_not(None),
                    )
                )
            )
            .scalars()
            .all()
            if code is not None
        }
    )

    if net_v_codes:
        villages = list(
            (await db.execute(select(Village).where(Village.lgd_code.in_(net_v_codes)).order_by(Village.lgd_code.asc())))
            .scalars()
            .all()
        )
    else:
        villages = list(
            (
                await db.execute(
                    select(Village)
                    .where(Village.district_lgd_code == region_lgd)
                    .order_by(Village.lgd_code.asc())
                    .limit(48)
                )
            )
            .scalars()
            .all()
        )

    if not villages:
        return DemoDemandSeedResult(
            season=season,
            year=year,
            villages_seeded=0,
            crop_rows_written=0,
            demand_periods_written=0,
            stress_indices_written=0,
            models_registered=0,
        )

    v_codes = [v.lgd_code for v in villages]
    demo_src = await upsert_data_source(
        db,
        name="Synthetic Kharif Demo Crop Acreage",
        provider="Q-WATER AP Demo Generator",
        license_str="Synthetic Demo Data (Do Not Cite as Official Statistics)",
        notes="Deterministic village crop mix anchored on real LGD village codes.",
    )

    await db.execute(
        delete(VillageCropArea).where(
            VillageCropArea.village_lgd_code.in_(v_codes),
            VillageCropArea.season == season,
            VillageCropArea.year == year,
        )
    )
    await db.execute(delete(NonAgDemandNorm).where(NonAgDemandNorm.village_lgd_code.in_(v_codes)))
    await db.execute(delete(GroundwaterObservation).where(GroundwaterObservation.village_lgd_code.in_(v_codes)))

    rng = random.Random(seed + region_lgd)
    crop_rows_written = 0
    month_s, day_s, num_weeks = SEASON_START_MONTH_DAY.get(season, (7, 1, 18))
    start_d = date(year, month_s, day_s)
    end_d = start_d + timedelta(days=num_weeks * 7)

    season_crop_codes = (
        ["PADDY_KHARIF", "COTTON", "CHILLI"]
        if season == "kharif"
        else (["GROUNDNUT", "MAIZE", "PULSES"] if season == "rabi" else ["BANANA", "MAIZE", "PULSES"])
    )

    for idx, v in enumerate(villages):
        primary_code = season_crop_codes[0]
        secondary_code = season_crop_codes[1 + (idx % (len(season_crop_codes) - 1))]
        paddy_area = round(140.0 + (idx % 7) * 28.0 + rng.uniform(5.0, 25.0), 1)
        sec_area = round(42.0 + (idx % 5) * 14.0 + rng.uniform(2.0, 14.0), 1)

        for code_str, area_val in [(primary_code, paddy_area), (secondary_code, sec_area)]:
            c = crops.get(code_str)
            if not c:
                continue
            db.add(
                VillageCropArea(
                    village_lgd_code=v.lgd_code,
                    crop_id=c.id,
                    season=season,
                    year=year,
                    area_ha=area_val,
                    irrigated_area_ha=round(area_val * 0.94, 1),
                    source_id=demo_src.id,
                    is_demo=True,
                )
            )
            crop_rows_written += 1

        pop_est = 1650 + ((v.lgd_code * 17) % 2900)
        db.add(
            NonAgDemandNorm(
                village_lgd_code=v.lgd_code,
                district_lgd_code=v.district_lgd_code,
                estimated_population=pop_est,
                drinking_lpcd=55.0,
                livestock_m3_day=round(14.0 + (pop_est / 400.0), 1),
                industrial_m3_day=round(6.0 + (idx % 4) * 4.5, 1),
                source_reference="Demo JJM 55 LPCD + Livestock Placeholder",
                is_demo=True,
            )
        )

        # Synthetic groundwater depth trend across 3 checkpoints (rising depth on tail villages)
        tail_drop = 1.6 if (idx % 3 == 2) else 0.4
        base_dtw = 6.2 + (idx % 4) * 0.9
        for step_i in range(3):
            obs_dt = datetime.combine(start_d + timedelta(days=step_i * 42), datetime.min.time(), tzinfo=timezone.utc)
            db.add(
                GroundwaterObservation(
                    village_lgd_code=v.lgd_code,
                    mandal_lgd_code=v.mandal_lgd_code,
                    station_code=f"DEMO-PZ-{v.lgd_code}",
                    observed_at=obs_dt,
                    depth_to_water_m=round(base_dtw + tail_drop * (step_i / 2.0), 2),
                    source="CGWB / APGWD Demo Synthetic Piezometer",
                    quality="demo_synthetic",
                    is_demo=True,
                )
            )

    await db.flush()

    mean_lat = sum((v.centroid_lat or 16.3) for v in villages) / len(villages)
    mean_lon = sum((v.centroid_lon or 80.8) for v in villages) / len(villages)

    await run_nasa_power_connector(
        db,
        district_lgd_code=region_lgd,
        latitude_deg=mean_lat,
        longitude_deg=mean_lon,
        start_date=start_d,
        end_date=end_d,
        settings=cfg,
    )
    await run_era5_connector(db, district_lgd_code=region_lgd, latitude_deg=mean_lat, settings=cfg)
    await run_chirps_connector(db, villages=villages, start_date=start_d, end_date=end_d, seed=seed)
    await run_sentinel2_connector(db, villages=villages, start_date=start_d, num_weeks=num_weeks, seed=seed, settings=cfg)

    demand_summary = await recompute_season_demand(
        db,
        season=season,
        year=year,
        district_lgd_code=region_lgd,
        eff_rain_method="usda_scs",
    )
    stress_count = await recompute_village_stress_indices(
        db,
        season=season,
        year=year,
        district_lgd_code=region_lgd,
    )

    # Clear existing demo models with matching version before re-registering cleanly
    vtag = f"demo-{season}-{year}"
    await db.execute(delete(MLModelRegistry).where(MLModelRegistry.version == vtag))
    models = await train_and_register_models(db, season=season, year=year, version_tag=vtag)
    await db.commit()

    return DemoDemandSeedResult(
        season=season,
        year=year,
        villages_seeded=len(villages),
        crop_rows_written=crop_rows_written,
        demand_periods_written=demand_summary.periods_written,
        stress_indices_written=stress_count,
        models_registered=len(models),
    )
