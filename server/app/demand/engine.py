"""Demand computation orchestrator joining FAO-56 physics, network loss paths, and non-ag reserves."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from typing import Any

import numpy as np
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.demand.crops_catalog import ensure_default_crop_catalog
from app.demand.fao56 import (
    CropStageProfile,
    EffectiveRainMethod,
    WeatherDayInput,
    compute_crop_period_demand,
    compute_et0_penman_monteith,
)
from app.models.agriculture import Crop, CropCalendar, CropCoefficient, VillageCropArea
from app.models.demand import NonAgDemandNorm, VillageDemandPeriod
from app.models.network import CanalEdge, CanalNode
from app.models.regions import Village
from app.models.timeseries import RainfallObservation, WeatherObservation
from app.network.validate import SOURCE_NODE_TYPES, build_networkx_graph, compute_feasible_paths

SEASON_START_MONTH_DAY: dict[str, tuple[int, int, int]] = {
    "kharif": (7, 1, 18),   # July 1, 18 weeks (~126 days)
    "rabi": (11, 15, 16),   # Nov 15, 16 weeks (~112 days)
    "zaid": (3, 1, 14),     # Mar 1, 14 weeks (~98 days)
}

SCENARIO_RAIN_MULTIPLIER: dict[str, float] = {
    "dry": 0.55,
    "normal": 1.00,
    "wet": 1.40,
}


@dataclass(frozen=True)
class DemandComputeSummary:
    season: str
    year: int
    villages_processed: int
    periods_written: int
    is_demo: bool


def _build_crop_stage_profile(
    crop: Crop,
    coeffs: list[CropCoefficient],
) -> CropStageProfile:
    by_stage = {c.stage: c for c in coeffs}
    kc_ini = by_stage["initial"].kc_value if "initial" in by_stage else 0.5
    kc_mid = by_stage["mid"].kc_value if "mid" in by_stage else 1.15
    kc_end = by_stage["late"].kc_value if "late" in by_stage else 0.60
    l_ini = by_stage["initial"].duration_days if "initial" in by_stage else 25
    l_dev = by_stage["development"].duration_days if "development" in by_stage else 35
    l_mid = by_stage["mid"].duration_days if "mid" in by_stage else 45
    l_late = by_stage["late"].duration_days if "late" in by_stage else 25
    return CropStageProfile(
        crop_code=crop.crop_code,
        kc_ini=kc_ini,
        kc_mid=kc_mid,
        kc_end=kc_end,
        l_ini=l_ini,
        l_dev=l_dev,
        l_mid=l_mid,
        l_late=l_late,
        max_height_m=crop.max_height_m,
        default_efficiency=crop.default_efficiency,
        is_paddy=crop.is_paddy,
        puddling_mm=crop.puddling_mm,
        percolation_mm_day=crop.percolation_mm_day,
    )


async def _compute_village_delivery_fractions(db: AsyncSession) -> dict[int, float]:
    """Use Prompt 4 directed graph paths to get best delivery_fraction = prod(1 - loss_i) per village."""
    nodes = list((await db.execute(select(CanalNode))).scalars().all())
    edges = list((await db.execute(select(CanalEdge))).scalars().all())
    if not nodes or not edges:
        return {}

    graph = build_networkx_graph(nodes, edges, active_only=True)
    source_ids = [n.id for n in nodes if n.node_type in SOURCE_NODE_TYPES]
    fractions: dict[int, float] = {}
    for n in nodes:
        if n.node_type != "village_demand_point" or n.village_lgd_code is None:
            continue
        best_delivery: float | None = None
        for sid in source_ids:
            paths = compute_feasible_paths(graph, from_node_id=sid, to_node_id=n.id, max_paths=1)
            if paths:
                d = paths[0].delivery_fraction
                if best_delivery is None or d > best_delivery:
                    best_delivery = d
        if best_delivery is not None and best_delivery > 0:
            fractions[n.village_lgd_code] = best_delivery
    return fractions


async def recompute_season_demand(
    db: AsyncSession,
    *,
    season: str = "kharif",
    year: int = 2025,
    district_lgd_code: int | None = None,
    eff_rain_method: EffectiveRainMethod = "usda_scs",
) -> DemandComputeSummary:
    """Compute weekly & monthly FAO-56 physics demand for dry/normal/wet scenarios and persist."""
    await ensure_default_crop_catalog(db)

    crops = list((await db.execute(select(Crop))).scalars().all())
    crop_by_id = {c.id: c for c in crops}
    all_coeffs = list((await db.execute(select(CropCoefficient))).scalars().all())
    coeffs_by_crop: dict[str, list[CropCoefficient]] = {}
    for cc in all_coeffs:
        coeffs_by_crop.setdefault(cc.crop_id, []).append(cc)

    calendars = list((await db.execute(select(CropCalendar))).scalars().all())

    v_stmt = select(Village)
    if district_lgd_code is not None:
        v_stmt = v_stmt.where(Village.district_lgd_code == district_lgd_code)
    villages = {v.lgd_code: v for v in (await db.execute(v_stmt)).scalars().all()}
    if not villages:
        return DemandComputeSummary(season=season, year=year, villages_processed=0, periods_written=0, is_demo=True)

    vca_stmt = select(VillageCropArea).where(
        VillageCropArea.season == season,
        VillageCropArea.year == year,
        VillageCropArea.village_lgd_code.in_(list(villages.keys())),
    )
    vca_rows = list((await db.execute(vca_stmt)).scalars().all())
    vca_by_village: dict[int, list[VillageCropArea]] = {}
    for row in vca_rows:
        vca_by_village.setdefault(row.village_lgd_code, []).append(row)

    target_villages = [lgd for lgd in sorted(villages.keys()) if lgd in vca_by_village]
    if not target_villages:
        return DemandComputeSummary(season=season, year=year, villages_processed=0, periods_written=0, is_demo=True)

    norms_by_village = {
        n.village_lgd_code: n
        for n in (
            await db.execute(select(NonAgDemandNorm).where(NonAgDemandNorm.village_lgd_code.in_(target_villages)))
        )
        .scalars()
        .all()
        if n.village_lgd_code is not None
    }

    delivery_fractions = await _compute_village_delivery_fractions(db)

    month_start, day_start, num_weeks = SEASON_START_MONTH_DAY.get(season, (7, 1, 16))
    start_date = date(year, month_start, day_start)
    end_date = start_date + timedelta(days=num_weeks * 7)

    # Fetch available weather & rainfall observations over season window
    weather_rows = list(
        (
            await db.execute(
                select(WeatherObservation).where(
                    WeatherObservation.observed_at >= datetime.combine(start_date, datetime.min.time(), tzinfo=timezone.utc),
                    WeatherObservation.observed_at <= datetime.combine(end_date, datetime.max.time(), tzinfo=timezone.utc),
                )
            )
        )
        .scalars()
        .all()
    )
    weather_by_dist_date: dict[tuple[int, date], WeatherObservation] = {}
    for w in weather_rows:
        obs_d = w.observed_at.date()
        weather_by_dist_date[(w.district_lgd_code, obs_d)] = w

    rain_rows = list(
        (
            await db.execute(
                select(RainfallObservation).where(
                    RainfallObservation.observed_at >= datetime.combine(start_date, datetime.min.time(), tzinfo=timezone.utc),
                    RainfallObservation.observed_at <= datetime.combine(end_date, datetime.max.time(), tzinfo=timezone.utc),
                )
            )
        )
        .scalars()
        .all()
    )
    rain_by_v_date: dict[tuple[int, date], float] = {}
    rain_by_d_date: dict[tuple[int, date], list[float]] = {}
    rain_sources: set[str] = set()
    for r in rain_rows:
        obs_d = r.observed_at.date()
        rain_sources.add(r.source)
        if r.village_lgd_code is not None:
            rain_by_v_date[(r.village_lgd_code, obs_d)] = r.rainfall_mm
        rain_by_d_date.setdefault((r.district_lgd_code, obs_d), []).append(r.rainfall_mm)

    # Derive empirical dry (P20), normal (P50), wet (P80) ratios when multi-year historical rainfall exists
    hist_rain_rows = list((await db.execute(select(RainfallObservation))).scalars().all())
    yearly_season_totals: dict[int, float] = {}
    for hr in hist_rain_rows:
        if hr.observed_at.month in {6, 7, 8, 9, 10, 11, 12, 1, 2, 3}:
            yr = hr.observed_at.year
            yearly_season_totals[yr] = yearly_season_totals.get(yr, 0.0) + hr.rainfall_mm
    scenario_multipliers = dict(SCENARIO_RAIN_MULTIPLIER)
    if len(yearly_season_totals) >= 3:
        vals = np.array(list(yearly_season_totals.values()), dtype=float)
        p20, p50, p80 = np.percentile(vals, [20, 50, 80])
        if p50 > 1.0:
            scenario_multipliers = {
                "dry": round(max(0.25, float(p20 / p50)), 3),
                "normal": 1.0,
                "wet": round(min(2.2, float(p80 / p50)), 3),
            }

    # Remove old records cleanly before bulk writing recomputed season
    await db.execute(
        delete(VillageDemandPeriod).where(
            VillageDemandPeriod.village_lgd_code.in_(target_villages),
            VillageDemandPeriod.season == season,
            VillageDemandPeriod.year == year,
        )
    )

    periods_written = 0
    for v_lgd in target_villages:
        village = villages[v_lgd]
        d_lgd = village.district_lgd_code
        lat = village.centroid_lat or 16.5
        deliv_frac = delivery_fractions.get(v_lgd, 0.86)
        norm = norms_by_village.get(v_lgd)
        pop = norm.estimated_population if norm else 2200
        lpcd = norm.drinking_lpcd if norm else 55.0
        livestock_day = norm.livestock_m3_day if norm else 18.0
        industrial_day = norm.industrial_m3_day if norm else 10.0

        crop_rows = vca_by_village[v_lgd]
        total_area_ha = sum((r.irrigated_area_ha if r.irrigated_area_ha is not None else r.area_ha) for r in crop_rows)
        is_demo_row = any(r.is_demo for r in crop_rows) or any(w.is_demo for w in weather_rows)

        weekly_cache: dict[str, list[dict[str, Any]]] = {"dry": [], "normal": [], "wet": []}

        for w_idx in range(1, num_weeks + 1):
            w_start = start_date + timedelta(days=(w_idx - 1) * 7)
            w_end = w_start + timedelta(days=6)
            mid_day_since_sowing = (w_idx - 1) * 7 + 3

            # Gather daily weather across 7 days of week
            daily_et0_vals: list[float] = []
            et0_method_used = "penman_monteith"
            et0_conf_used = "high"
            u2_samples: list[float] = []
            rh_samples: list[float] = []
            t_min_samples: list[float] = []
            t_max_samples: list[float] = []
            solar_samples: list[float] = []
            rain_week_normal = 0.0
            weather_sources: set[str] = set()

            for d_off in range(7):
                cur_d = w_start + timedelta(days=d_off)
                w_obs = weather_by_dist_date.get((d_lgd, cur_d))
                if w_obs is not None:
                    weather_sources.add(w_obs.source)
                    t_min = w_obs.temp_min_c if w_obs.temp_min_c is not None else 24.5
                    t_max = w_obs.temp_max_c if w_obs.temp_max_c is not None else 33.5
                    w_res = compute_et0_penman_monteith(
                        WeatherDayInput(
                            obs_date=cur_d,
                            temp_min_c=t_min,
                            temp_max_c=t_max,
                            humidity_pct=w_obs.humidity_pct,
                            wind_speed_ms=w_obs.wind_speed_ms,
                            solar_radiation_mj_m2=w_obs.solar_radiation_mj_m2,
                            latitude_deg=lat,
                            elevation_m=18.0,
                        )
                    )
                    daily_et0_vals.append(w_obs.et0_mm_day if w_obs.et0_mm_day is not None else w_res.et0_mm_day)
                    if w_res.method != "penman_monteith":
                        et0_method_used = w_res.method
                        et0_conf_used = w_res.confidence
                    t_min_samples.append(t_min)
                    t_max_samples.append(t_max)
                    if w_obs.wind_speed_ms is not None:
                        u2_samples.append(w_obs.wind_speed_ms)
                    if w_obs.humidity_pct is not None:
                        rh_samples.append(max(25.0, w_obs.humidity_pct - 12.0))
                    if w_obs.solar_radiation_mj_m2 is not None:
                        solar_samples.append(w_obs.solar_radiation_mj_m2)
                else:
                    # Baseline climatology fallback when day missing
                    w_res = compute_et0_penman_monteith(
                        WeatherDayInput(
                            obs_date=cur_d,
                            temp_min_c=24.0,
                            temp_max_c=33.0,
                            humidity_pct=None,
                            wind_speed_ms=None,
                            latitude_deg=lat,
                        )
                    )
                    daily_et0_vals.append(w_res.et0_mm_day)
                    et0_method_used = w_res.method
                    et0_conf_used = w_res.confidence

                v_rain = rain_by_v_date.get((v_lgd, cur_d))
                if v_rain is None:
                    d_rains = rain_by_d_date.get((d_lgd, cur_d))
                    v_rain = sum(d_rains) / len(d_rains) if d_rains else 0.0
                rain_week_normal += v_rain

            et0_avg_day = sum(daily_et0_vals) / max(1, len(daily_et0_vals))
            u2_mean = sum(u2_samples) / len(u2_samples) if u2_samples else 2.0
            rh_min_approx = sum(rh_samples) / len(rh_samples) if rh_samples else 52.0

            drinking_w = round((pop * lpcd / 1000.0) * 7.0, 2)
            livestock_w = round(livestock_day * 7.0, 2)
            industrial_w = round(industrial_day * 7.0, 2)

            scenario_results: dict[str, dict[str, Any]] = {}
            for scen_name, mult in scenario_multipliers.items():
                scen_rain = round(rain_week_normal * mult, 3)
                crop_details: list[dict[str, Any]] = []
                tot_field_m3 = 0.0
                tot_source_m3 = 0.0
                weighted_etc_num = 0.0
                weighted_nir_num = 0.0
                weighted_gfr_num = 0.0
                weighted_pe_num = 0.0
                weighted_paddy_num = 0.0

                for vca in crop_rows:
                    crop = crop_by_id.get(vca.crop_id)
                    if not crop:
                        continue
                    area_eff = float(vca.irrigated_area_ha if vca.irrigated_area_ha is not None else vca.area_ha)
                    if area_eff <= 0:
                        continue
                    # Optional calendar shift for regional override
                    sow_doy_shift = 0
                    for cal in calendars:
                        if cal.crop_id == crop.id and cal.season == season and (
                            cal.district_lgd_code == d_lgd or cal.district_lgd_code is None
                        ):
                            base_doy = start_date.timetuple().tm_yday
                            sow_doy_shift = max(-14, min(14, base_doy - cal.sowing_start_doy))
                            if cal.district_lgd_code == d_lgd:
                                break
                    profile = _build_crop_stage_profile(crop, coeffs_by_crop.get(crop.id, []))
                    cpd = compute_crop_period_demand(
                        profile=profile,
                        crop_name_en=crop.name_en,
                        area_ha=area_eff,
                        et0_mm_day=et0_avg_day,
                        period_days=7,
                        period_index=w_idx,
                        rain_mm=scen_rain,
                        day_since_sowing=max(0, mid_day_since_sowing + sow_doy_shift),
                        u2_ms=u2_mean,
                        rh_min_pct=rh_min_approx,
                        eff_rain_method=eff_rain_method,
                        delivery_fraction=deliv_frac,
                    )
                    crop_details.append(cpd.to_dict())
                    tot_field_m3 += cpd.field_volume_m3
                    tot_source_m3 += cpd.at_source_volume_m3
                    weighted_etc_num += cpd.etc_mm * area_eff
                    weighted_nir_num += cpd.net_irrigation_mm * area_eff
                    weighted_gfr_num += cpd.gross_field_mm * area_eff
                    weighted_pe_num += cpd.effective_rain_mm * area_eff
                    weighted_paddy_num += cpd.paddy_special_mm * area_eff

                denom_area = max(total_area_ha, 1e-6)
                non_ag_total = drinking_w + livestock_w + industrial_w
                total_m3 = round(tot_source_m3 + non_ag_total, 2)
                scenario_results[scen_name] = {
                    "rain_mm": scen_rain,
                    "eff_rain_mm": round(weighted_pe_num / denom_area, 3),
                    "etc_mm": round(weighted_etc_num / denom_area, 3),
                    "paddy_special_mm": round(weighted_paddy_num / denom_area, 3),
                    "net_mm": round(weighted_nir_num / denom_area, 3),
                    "gross_mm": round(weighted_gfr_num / denom_area, 3),
                    "field_m3": round(tot_field_m3, 2),
                    "source_m3": round(tot_source_m3, 2),
                    "total_m3": total_m3,
                    "crop_details": crop_details,
                }

            unc_low = scenario_results["wet"]["total_m3"]
            unc_high = scenario_results["dry"]["total_m3"]
            source_desc = ", ".join(sorted(weather_sources | rain_sources)) or "Bundled AP Climatology"

            for scen_name, res in scenario_results.items():
                steps_json = {
                    "et0_method": et0_method_used,
                    "et0_confidence": et0_conf_used,
                    "effective_rain_method": eff_rain_method,
                    "period_days": 7,
                    "avg_temp_min_c": round(sum(t_min_samples) / max(1, len(t_min_samples)), 2) if t_min_samples else 24.0,
                    "avg_temp_max_c": round(sum(t_max_samples) / max(1, len(t_max_samples)), 2) if t_max_samples else 33.0,
                    "avg_wind_u2_ms": round(u2_mean, 2),
                    "avg_solar_mj_m2_d": round(sum(solar_samples) / max(1, len(solar_samples)), 2) if solar_samples else 19.5,
                    "delivery_fraction": round(deliv_frac, 4),
                    "delivery_loss_factor": round(1.0 / max(0.25, deliv_frac), 4),
                    "non_ag_norms": {
                        "estimated_population": pop,
                        "drinking_lpcd": lpcd,
                        "livestock_m3_day": livestock_day,
                        "industrial_m3_day": industrial_day,
                    },
                    "scenario_multiplier": scenario_multipliers[scen_name],
                    "equations": [
                        "ET0 = [0.408*Delta*(Rn-G) + gamma*(900/(T+273))*u2*(es-ea)] / [Delta + gamma*(1+0.34*u2)]",
                        "ETc = Kc_adjusted * ET0 * period_days",
                        "NIR = max(0, ETc - Pe) + Paddy_Puddling_Percolation",
                        "Field_m3 = sum_crops((NIR / Ea) * 10 * Area_ha)",
                        "At_Source_m3 = Field_m3 / prod(1 - edge_loss_i)",
                    ],
                }
                row_obj = VillageDemandPeriod(
                    village_lgd_code=v_lgd,
                    district_lgd_code=d_lgd,
                    season=season,
                    year=year,
                    period_type="weekly",
                    period_index=w_idx,
                    period_label=f"W{w_idx:02d} ({w_start.strftime('%d %b')})",
                    period_start_at=datetime.combine(w_start, datetime.min.time(), tzinfo=timezone.utc),
                    period_end_at=datetime.combine(w_end, datetime.max.time(), tzinfo=timezone.utc),
                    scenario=scen_name,
                    et0_mm_day=round(et0_avg_day, 3),
                    et0_method=et0_method_used,
                    et0_confidence=et0_conf_used,
                    rainfall_mm=res["rain_mm"],
                    effective_rainfall_mm=res["eff_rain_mm"],
                    effective_rain_method=eff_rain_method,
                    etc_mm=res["etc_mm"],
                    paddy_special_mm=res["paddy_special_mm"],
                    net_irrigation_mm=res["net_mm"],
                    gross_field_mm=res["gross_mm"],
                    total_area_ha=round(total_area_ha, 2),
                    field_demand_m3=res["field_m3"],
                    delivery_loss_factor=round(1.0 / max(0.25, deliv_frac), 4),
                    at_source_demand_m3=res["source_m3"],
                    non_ag_drinking_m3=drinking_w,
                    non_ag_livestock_m3=livestock_w,
                    non_ag_industrial_m3=industrial_w,
                    total_demand_m3=res["total_m3"],
                    uncertainty_low_m3=unc_low,
                    uncertainty_high_m3=unc_high,
                    crop_breakdown_json=res["crop_details"],
                    calculation_steps_json=steps_json,
                    source_summary=source_desc[:240],
                    quality_flag="demo_synthetic" if is_demo_row else "modelled",
                    is_demo=is_demo_row,
                )
                db.add(row_obj)
                periods_written += 1
                weekly_cache[scen_name].append(
                    {
                        "month_key": (w_start.year, w_start.month),
                        "start": w_start,
                        "end": w_end,
                        "et0_mm_day": et0_avg_day,
                        "rain_mm": res["rain_mm"],
                        "eff_rain_mm": res["eff_rain_mm"],
                        "etc_mm": res["etc_mm"],
                        "paddy_special_mm": res["paddy_special_mm"],
                        "net_mm": res["net_mm"],
                        "gross_mm": res["gross_mm"],
                        "field_m3": res["field_m3"],
                        "source_m3": res["source_m3"],
                        "drinking_m3": drinking_w,
                        "livestock_m3": livestock_w,
                        "industrial_m3": industrial_w,
                        "total_m3": res["total_m3"],
                        "unc_low": unc_low,
                        "unc_high": unc_high,
                    }
                )

        # Aggregate monthly periods per scenario cleanly from weekly results
        for scen_name, weeks in weekly_cache.items():
            grouped: dict[tuple[int, int], list[dict[str, Any]]] = {}
            for wk in weeks:
                grouped.setdefault(wk["month_key"], []).append(wk)
            for m_idx, (mk, group) in enumerate(sorted(grouped.items()), start=1):
                m_start = min(g["start"] for g in group)
                m_end = max(g["end"] for g in group)
                db.add(
                    VillageDemandPeriod(
                        village_lgd_code=v_lgd,
                        district_lgd_code=d_lgd,
                        season=season,
                        year=year,
                        period_type="monthly",
                        period_index=m_idx,
                        period_label=date(mk[0], mk[1], 1).strftime("%b %Y"),
                        period_start_at=datetime.combine(m_start, datetime.min.time(), tzinfo=timezone.utc),
                        period_end_at=datetime.combine(m_end, datetime.max.time(), tzinfo=timezone.utc),
                        scenario=scen_name,
                        et0_mm_day=round(sum(g["et0_mm_day"] for g in group) / len(group), 3),
                        et0_method=et0_method_used,
                        et0_confidence=et0_conf_used,
                        rainfall_mm=round(sum(g["rain_mm"] for g in group), 2),
                        effective_rainfall_mm=round(sum(g["eff_rain_mm"] for g in group), 2),
                        effective_rain_method=eff_rain_method,
                        etc_mm=round(sum(g["etc_mm"] for g in group), 2),
                        paddy_special_mm=round(sum(g["paddy_special_mm"] for g in group), 2),
                        net_irrigation_mm=round(sum(g["net_mm"] for g in group), 2),
                        gross_field_mm=round(sum(g["gross_mm"] for g in group), 2),
                        total_area_ha=round(total_area_ha, 2),
                        field_demand_m3=round(sum(g["field_m3"] for g in group), 2),
                        delivery_loss_factor=round(1.0 / max(0.25, deliv_frac), 4),
                        at_source_demand_m3=round(sum(g["source_m3"] for g in group), 2),
                        non_ag_drinking_m3=round(sum(g["drinking_m3"] for g in group), 2),
                        non_ag_livestock_m3=round(sum(g["livestock_m3"] for g in group), 2),
                        non_ag_industrial_m3=round(sum(g["industrial_m3"] for g in group), 2),
                        total_demand_m3=round(sum(g["total_m3"] for g in group), 2),
                        uncertainty_low_m3=round(sum(g["unc_low"] for g in group), 2),
                        uncertainty_high_m3=round(sum(g["unc_high"] for g in group), 2),
                        crop_breakdown_json=[],
                        calculation_steps_json={"aggregated_from_weeks": len(group), "delivery_fraction": round(deliv_frac, 4)},
                        source_summary=source_desc[:240],
                        quality_flag="demo_synthetic" if is_demo_row else "modelled",
                        is_demo=is_demo_row,
                    )
                )
                periods_written += 1

    await db.flush()
    return DemandComputeSummary(
        season=season,
        year=year,
        villages_processed=len(target_villages),
        periods_written=periods_written,
        is_demo=True,
    )
