"""Transparent rule-based composite water-stress index with data freshness checks."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.demand import VillageDemandPeriod, VillageStressIndex
from app.models.regions import Village
from app.models.timeseries import GroundwaterObservation, RainfallObservation, SatelliteObservation, SensorReading

STRESS_FORMULA_TEXT = (
    "WSI = clip(0.35 * Rainfall_Deficit + 0.25 * (1 - Soil_Moisture_Index) "
    "+ 0.25 * NDVI_Deficit + 0.15 * Groundwater_Decline, 0, 1) [v2-gw-iot-optional]"
)


def categorize_stress(score: float) -> str:
    if score >= 0.75:
        return "critical"
    if score >= 0.55:
        return "high"
    if score >= 0.30:
        return "moderate"
    return "low"


async def recompute_village_stress_indices(
    db: AsyncSession,
    *,
    season: str = "kharif",
    year: int = 2025,
    district_lgd_code: int | None = None,
) -> int:
    """Compute documented composite stress index for all target villages."""
    now = datetime.now(timezone.utc)
    v_stmt = select(Village)
    if district_lgd_code is not None:
        v_stmt = v_stmt.where(Village.district_lgd_code == district_lgd_code)
    villages = {v.lgd_code: v for v in (await db.execute(v_stmt)).scalars().all()}
    if not villages:
        return 0

    demand_villages = set(
        (
            await db.execute(
                select(VillageDemandPeriod.village_lgd_code).where(
                    VillageDemandPeriod.season == season,
                    VillageDemandPeriod.year == year,
                    VillageDemandPeriod.village_lgd_code.in_(list(villages.keys())),
                )
            )
        )
        .scalars()
        .all()
    )
    target_codes = sorted(demand_villages or villages.keys())

    rain_rows = list(
        (await db.execute(select(RainfallObservation).where(RainfallObservation.village_lgd_code.in_(target_codes))))
        .scalars()
        .all()
    )
    sat_rows = list(
        (await db.execute(select(SatelliteObservation).where(SatelliteObservation.village_lgd_code.in_(target_codes))))
        .scalars()
        .all()
    )
    gw_rows = list(
        (
            await db.execute(
                select(GroundwaterObservation).where(
                    GroundwaterObservation.village_lgd_code.in_(target_codes),
                    GroundwaterObservation.quality != "bad",
                )
            )
        )
        .scalars()
        .all()
    )
    iot_sm_rows = list(
        (
            await db.execute(
                select(SensorReading).where(
                    SensorReading.village_lgd_code.in_(target_codes),
                    SensorReading.metric_type == "soil_moisture_pct",
                    SensorReading.quality == "good",
                )
            )
        )
        .scalars()
        .all()
    )
    iot_sm_by_v: dict[int, list[SensorReading]] = {}
    for sm in iot_sm_rows:
        if sm.village_lgd_code is not None:
            iot_sm_by_v.setdefault(sm.village_lgd_code, []).append(sm)

    rain_by_v: dict[int, list[RainfallObservation]] = {}
    for r in rain_rows:
        if r.village_lgd_code is not None:
            rain_by_v.setdefault(r.village_lgd_code, []).append(r)

    sat_by_v: dict[int, list[SatelliteObservation]] = {}
    for s in sat_rows:
        if s.village_lgd_code is not None:
            sat_by_v.setdefault(s.village_lgd_code, []).append(s)

    gw_by_v: dict[int, list[GroundwaterObservation]] = {}
    for g in gw_rows:
        if g.village_lgd_code is not None:
            gw_by_v.setdefault(g.village_lgd_code, []).append(g)

    # Normal seasonal rainfall reference (mm across season)
    season_totals = [sum(r.rainfall_mm for r in lst) for lst in rain_by_v.values() if lst]
    normal_season_rain = max(300.0, float(sum(season_totals) / len(season_totals))) if season_totals else 450.0

    await db.execute(
        delete(VillageStressIndex).where(
            VillageStressIndex.village_lgd_code.in_(target_codes),
            VillageStressIndex.season == season,
            VillageStressIndex.year == year,
        )
    )

    written = 0
    for lgd in target_codes:
        v = villages[lgd]
        vrain = rain_by_v.get(lgd, [])
        vsat = sat_by_v.get(lgd, [])
        vgw = sorted(gw_by_v.get(lgd, []), key=lambda x: x.observed_at)

        total_rain = sum(r.rainfall_mm for r in vrain) if vrain else normal_season_rain * 0.72
        rain_deficit = max(0.0, min(1.0, (normal_season_rain - total_rain) / normal_season_rain))

        latest_smi = vsat[-1].soil_moisture_index if vsat else 0.48
        v_iot_sm = sorted(iot_sm_by_v.get(lgd, []), key=lambda x: x.observed_at)
        if v_iot_sm:
            # Blend validated in-situ soil probe reading with satellite SMI cleanly
            latest_smi = round(0.5 * latest_smi + 0.5 * max(0.0, min(1.0, float(v_iot_sm[-1].metric_value) / 60.0)), 4)
        smi_stress = max(0.0, min(1.0, 1.0 - latest_smi))

        latest_anom = vsat[-1].ndvi_anomaly if vsat else -0.05
        ndvi_deficit = max(0.0, min(1.0, -latest_anom / 0.25)) if latest_anom < 0 else 0.0

        if len(vgw) >= 2:
            delta_m = vgw[-1].depth_to_water_m - vgw[0].depth_to_water_m
            gw_component = max(0.0, min(1.0, delta_m / 3.0))
        elif len(vgw) == 1:
            gw_component = max(0.0, min(1.0, (vgw[0].depth_to_water_m - 6.0) / 10.0))
        else:
            gw_component = 0.25

        score = round(
            max(0.0, min(1.0, 0.35 * rain_deficit + 0.25 * smi_stress + 0.25 * ndvi_deficit + 0.15 * gw_component)),
            4,
        )

        # Freshness indicator
        timestamps = (
            [r.ingested_at for r in vrain]
            + [s.ingested_at for s in vsat]
            + [g.ingested_at for g in vgw]
        )
        latest_ts = max(timestamps) if timestamps else None
        if latest_ts is None:
            freshness = "stale"
        else:
            ts_utc = latest_ts if latest_ts.tzinfo else latest_ts.replace(tzinfo=timezone.utc)
            freshness = "fresh" if (now - ts_utc) <= timedelta(days=14) else "stale"

        is_demo = (
            any(x.is_demo for x in vrain)
            or any(x.is_demo for x in vsat)
            or any(x.is_demo for x in vgw)
            or (not vrain and not vsat)
        )
        sources = sorted(
            {r.source for r in vrain[:1]}
            | {s.source for s in vsat[:1]}
            | {g.source for g in vgw[:1]}
        ) or ["Offline Fallback"]

        db.add(
            VillageStressIndex(
                village_lgd_code=lgd,
                district_lgd_code=v.district_lgd_code,
                season=season,
                year=year,
                stress_score=score,
                stress_category=categorize_stress(score),
                rainfall_deficit_component=round(rain_deficit, 4),
                soil_moisture_component=round(smi_stress, 4),
                ndvi_anomaly_component=round(ndvi_deficit, 4),
                groundwater_trend_component=round(gw_component, 4),
                formula_text=STRESS_FORMULA_TEXT,
                calculation_mode="rule_based",
                freshness_status=freshness,
                source_summary=", ".join(sources)[:240],
                is_demo=is_demo,
            )
        )
        written += 1

    await db.flush()
    return written
