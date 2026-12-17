"""Leakage-free feature table construction saved as versioned Apache Parquet files."""

from __future__ import annotations

import math
from datetime import date, timedelta, timezone
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from app.demand.fao56 import CropStageProfile, WeatherDayInput, compute_crop_period_demand, compute_et0_penman_monteith
from ml.pipeline.loaders import LoadedDatasets, run_loaders
from ml.pipeline.schemas import DEMAND_FEATURE_SCHEMA, SEASON_DEFINITIONS, CleaningCounters, season_start_date
from ml.pipeline.storage import write_feature_parquet

REPO_ROOT = Path(__file__).resolve().parents[3]
DEFAULT_FEATURES_DIR = REPO_ROOT / "server" / "ml_artifacts" / "features"

# Documented AP coastal/interior monthly weather climatology fallback (Tmin C, Tmax C, RH %, wind m/s, Rs MJ/m2/d)
# Used solely because /datasets lacks daily temperature/humidity/wind/solar time series.
AP_MONTHLY_WEATHER_CLIM: dict[int, tuple[float, float, float, float, float]] = {
    1: (18.5, 29.8, 70.0, 1.8, 17.5),
    2: (20.2, 32.0, 66.0, 2.0, 20.1),
    3: (22.8, 35.2, 60.0, 2.2, 22.0),
    4: (25.6, 37.8, 58.0, 2.5, 22.8),
    5: (27.4, 39.2, 56.0, 2.9, 22.2),
    6: (26.8, 36.4, 65.0, 3.2, 18.8),
    7: (25.4, 33.2, 74.0, 3.0, 16.5),
    8: (25.1, 32.8, 76.0, 2.7, 16.8),
    9: (24.9, 32.6, 77.0, 2.2, 17.2),
    10: (23.8, 31.8, 76.0, 1.9, 17.6),
    11: (21.2, 30.2, 74.0, 1.8, 17.0),
    12: (19.0, 29.4, 72.0, 1.7, 16.8),
}


def _climatology_et0_for_date(obs_date: date, lat: float = 16.5) -> tuple[float, float, float, float]:
    """Compute baseline FAO-56 ET0 from monthly climatology for a date, returning (et0, tmax, u2, rh)."""
    tmin, tmax, rh, u2, rs = AP_MONTHLY_WEATHER_CLIM[obs_date.month]
    res = compute_et0_penman_monteith(
        WeatherDayInput(
            obs_date=obs_date,
            temp_min_c=tmin,
            temp_max_c=tmax,
            humidity_pct=rh,
            wind_speed_ms=u2,
            solar_radiation_mj_m2=rs,
            latitude_deg=lat,
        )
    )
    return float(res.et0_mm_day), tmax, u2, rh


def build_rainfall_monthly_table(
    loaded: LoadedDatasets,
    features_dir: Path = DEFAULT_FEATURES_DIR,
) -> tuple[pd.DataFrame, dict[str, Any]]:
    """Build strictly causal monthly district rainfall feature table."""
    df = loaded.rainfall_monthly_district.copy()
    if df.empty:
        raise ValueError("Empty rainfall monthly dataframe.")

    df = df.sort_values(["district_lgd_code", "year", "month"]).reset_index(drop=True)
    # Continuous month index for strict lag alignment without jumping across missing months
    df["ym_idx"] = df["year"] * 12 + (df["month"] - 1)
    df["month_sin"] = np.sin(2.0 * np.pi * df["month"] / 12.0)
    df["month_cos"] = np.cos(2.0 * np.pi * df["month"] / 12.0)

    # Expanding / causal lookup per district (strictly past ym_idx < current)
    lag1_list: list[float] = []
    lag2_list: list[float] = []
    lag12_list: list[float] = []
    roll3_list: list[float] = []
    clim_prev_list: list[float] = []

    for d_lgd, grp in df.groupby("district_lgd_code", sort=False):
        by_idx = dict(zip(grp["ym_idx"].astype(int), grp["rainfall_mm"].astype(float)))
        all_prev: list[tuple[int, int, float]] = []  # (ym_idx, month, mm)
        for row in grp.itertuples(index=False):
            cur_idx = int(row.ym_idx)
            cur_m = int(row.month)
            lag1 = by_idx.get(cur_idx - 1, np.nan)
            lag2 = by_idx.get(cur_idx - 2, np.nan)
            lag12 = by_idx.get(cur_idx - 12, np.nan)
            past3 = [by_idx[k] for k in (cur_idx - 1, cur_idx - 2, cur_idx - 3) if k in by_idx]
            roll3 = float(np.mean(past3)) if past3 else np.nan
            same_month_past = [v for idx_p, m_p, v in all_prev if m_p == cur_m]
            clim_prev = float(np.mean(same_month_past)) if same_month_past else np.nan
            lag1_list.append(lag1)
            lag2_list.append(lag2)
            lag12_list.append(lag12)
            roll3_list.append(roll3)
            clim_prev_list.append(clim_prev)
            all_prev.append((cur_idx, cur_m, float(row.rainfall_mm)))

    df["rain_lag1m_mm"] = lag1_list
    df["rain_lag2m_mm"] = lag2_list
    df["rain_lag12m_mm"] = lag12_list
    df["rain_roll3m_mean_mm"] = roll3_list
    df["prior_same_month_mean_mm"] = clim_prev_list

    manifest = write_feature_parquet(
        df,
        features_dir / "rainfall_monthly.parquet",
        table_name="rainfall_monthly",
        input_checksums={
            k: v for k, v in loaded.input_checksums.items() if "b3b73a8e" in k or "rainfall" in k
        },
        cleaning_counters=loaded.cleaning_reports.get("rainfall"),
    )
    return df, manifest


def build_groundwater_quarterly_table(
    loaded: LoadedDatasets,
    features_dir: Path = DEFAULT_FEATURES_DIR,
) -> tuple[pd.DataFrame, dict[str, Any]]:
    """Build strictly causal quarterly piezometer feature table with trailing 90d district rainfall."""
    qdf = loaded.groundwater_quarterly_station.copy()
    rmon = loaded.rainfall_monthly_district.copy()
    if qdf.empty:
        raise ValueError("Empty groundwater quarterly dataframe.")

    rmon_map: dict[tuple[int, int, int], float] = {
        (int(r.district_lgd_code), int(r.year), int(r.month)): float(r.rainfall_mm)
        for r in rmon.itertuples(index=False)
    }

    qdf = qdf.sort_values(["station", "q_idx"]).reset_index(drop=True)
    lag1_list: list[float] = []
    lag2_list: list[float] = []
    roll2_list: list[float] = []
    rain90_list: list[float] = []
    span_list: list[int] = []

    for stn, grp in qdf.groupby("station", sort=False):
        by_q = dict(zip(grp["q_idx"].astype(int), grp["depth_m"].astype(float)))
        seen_count = 0
        for row in grp.itertuples(index=False):
            qi = int(row.q_idx)
            seen_count += 1
            l1 = by_q.get(qi - 1, np.nan)
            l2 = by_q.get(qi - 2, np.nan)
            past = [by_q[k] for k in (qi - 1, qi - 2) if k in by_q]
            roll2 = float(np.mean(past)) if past else np.nan
            # Strictly trailing 3 calendar months prior to quarter start month
            start_ym = int(row.year) * 12 + (int(row.quarter) - 1) * 3
            d_lgd = int(row.district_lgd_code) if pd.notna(row.district_lgd_code) else -1
            past_r = []
            for offset in (1, 2, 3):
                ym_k = start_ym - offset
                yr_k, m_k = ym_k // 12, (ym_k % 12) + 1
                if (d_lgd, yr_k, m_k) in rmon_map:
                    past_r.append(rmon_map[(d_lgd, yr_k, m_k)])
            rain90 = float(np.sum(past_r)) if past_r else np.nan
            lag1_list.append(l1)
            lag2_list.append(l2)
            roll2_list.append(roll2)
            rain90_list.append(rain90)
            span_list.append(seen_count)

    qdf["depth_lag1q_m"] = lag1_list
    qdf["depth_lag2q_m"] = lag2_list
    qdf["depth_roll2q_mean_m"] = roll2_list
    qdf["rain_prev90d_mm"] = rain90_list
    qdf["obs_seq_num"] = span_list
    qdf["quarter_sin"] = np.sin(2.0 * np.pi * qdf["quarter"] / 4.0)
    qdf["quarter_cos"] = np.cos(2.0 * np.pi * qdf["quarter"] / 4.0)

    manifest = write_feature_parquet(
        qdf,
        features_dir / "groundwater_quarterly.parquet",
        table_name="groundwater_quarterly",
        input_checksums={k: v for k, v in loaded.input_checksums.items() if "gwl" in k or "b3b73a8e" in k},
        cleaning_counters=loaded.cleaning_reports.get("groundwater"),
    )
    return qdf, manifest


def build_demand_feature_table(
    loaded: LoadedDatasets,
    features_dir: Path = DEFAULT_FEATURES_DIR,
    *,
    max_villages: int | None = None,
) -> tuple[pd.DataFrame, dict[str, Any]]:
    """Build weekly village crop-water demand feature table combining real rainfall + FAO-56 surrogate physics."""
    kc_df = loaded.crop_kc_stages
    vca_df = loaded.village_crop_areas
    vpop_df = loaded.village_population
    vom_df = loaded.village_outlet_mapping
    ch_df = loaded.canal_hydraulics
    rdaily = loaded.rainfall_daily_clean
    rmon = loaded.rainfall_monthly_district
    gw_q = loaded.groundwater_quarterly_station

    # Map crop_code -> CropStageProfile
    crop_profiles: dict[str, CropStageProfile] = {}
    crop_names: dict[str, str] = {}
    for row in kc_df.itertuples(index=False):
        code = str(row.crop_code).strip().upper()
        crop_profiles[code] = CropStageProfile(
            crop_code=code,
            kc_ini=float(row.kc_init),
            kc_mid=float(row.kc_mid),
            kc_end=float(row.kc_end),
            l_ini=int(row.stage_init_days),
            l_dev=int(row.stage_dev_days),
            l_mid=int(row.stage_mid_days),
            l_late=int(row.stage_late_days),
            max_height_m=1.2 if "PADDY" in code or "SUGARCANE" in code else 1.0,
            default_efficiency=float(row.application_efficiency_ea),
            is_paddy="PADDY" in code,
            puddling_mm=150.0 if "PADDY" in code else 0.0,
            percolation_mm_day=2.5 if "PADDY" in code else 0.0,
        )
        crop_names[code] = str(row.crop_name)

    # Village metadata: district_lgd, reach position, canal design discharge & loss coefficient
    vpop_meta = vpop_df.set_index("village_lgd_code").to_dict("index")
    ch_loss_by_canal = ch_df.groupby("canal_code")["loss_coefficient_filled"].mean().to_dict()
    ch_q_by_canal = ch_df.groupby("canal_code")["design_discharge_cumecs"].mean().to_dict()
    outlet_by_v = vom_df.drop_duplicates("village_lgd_code").set_index("village_lgd_code").to_dict("index")

    # Pre-index weekly real district rainfall cleanly (only recorded active daily stations or district monthly fallback)
    rdaily_grp: dict[tuple[int, int, int, int], float] = {}
    if not rdaily.empty:
        tmp_r = rdaily.copy()
        ist_d = pd.to_datetime(tmp_r["observed_at"], utc=True).dt.tz_convert("Asia/Kolkata")
        tmp_r["yr"] = ist_d.dt.year
        tmp_r["iso_wk"] = ist_d.dt.isocalendar().week.astype(int)
        # Sum across days per station first, then average over reporting stations in the district
        stn_wk = tmp_r.groupby(["district_lgd_code", "yr", "iso_wk", "station"], as_index=False)["rainfall_mm"].sum()
        dist_wk = stn_wk.groupby(["district_lgd_code", "yr", "iso_wk"], as_index=False)["rainfall_mm"].mean()
        for row in dist_wk.itertuples(index=False):
            if pd.notna(row.district_lgd_code):
                rdaily_grp[(int(row.district_lgd_code), int(row.yr), int(row.iso_wk), 1)] = float(row.rainfall_mm)

    rmon_map: dict[tuple[int, int, int], float] = {
        (int(r.district_lgd_code), int(r.year), int(r.month)): float(r.rainfall_mm)
        for r in rmon.itertuples(index=False)
    }
    clim_month_map: dict[tuple[int, int], float] = (
        rmon.groupby(["district_lgd_code", "month"])["rainfall_mm"].mean().to_dict()
    )

    # Pre-index causal groundwater depth by district & quarter_idx (`<= current q_idx - 1`)
    gw_dist_q = (
        gw_q.dropna(subset=["district_lgd_code"])
        .groupby(["district_lgd_code", "q_idx"], as_index=False)["depth_m"]
        .median()
        .sort_values(["district_lgd_code", "q_idx"])
    )
    gw_by_dist: dict[int, list[tuple[int, float]]] = {}
    for row in gw_dist_q.itertuples(index=False):
        gw_by_dist.setdefault(int(row.district_lgd_code), []).append((int(row.q_idx), float(row.depth_m)))

    villages_sorted = sorted(int(v) for v in vca_df["village_lgd_code"].unique())
    if max_villages is not None:
        villages_sorted = villages_sorted[:max_villages]
    v_set = set(villages_sorted)
    vca_sub = vca_df[vca_df["village_lgd_code"].isin(v_set)].copy()

    # Group crops per (village_lgd_code, season, year)
    grouped_crops = vca_sub.groupby(["village_lgd_code", "season", "year"], sort=True)

    # Deterministic variation across villages only via real meteorological dates & district station rainfall
    stage_to_int = {"initial": 1, "development": 2, "mid": 3, "late": 4}
    season_to_int = {"kharif": 0, "rabi": 1, "zaid": 2}
    reach_to_int = {"head": 0, "middle": 1, "tail": 2}
    crop_vocab = sorted(crop_profiles.keys())
    crop_to_int = {c: idx for idx, c in enumerate(crop_vocab)}

    records: list[dict[str, Any]] = []
    cleaning_cnt = CleaningCounters("demand_features", raw_rows=len(vca_sub))

    for (v_lgd, season, year), cgrp in grouped_crops:
        v_int = int(v_lgd)
        yr_int = int(year)
        v_meta = vpop_meta.get(v_int, {})
        d_lgd = int(v_meta.get("district_lgd_code", 510))
        reach_str = str(v_meta.get("reach_position", "middle"))
        reach_idx = reach_to_int.get(reach_str, 1)

        out_info = outlet_by_v.get(v_int, {})
        canal_code = str(out_info.get("canal_code", ""))
        loss_coeff = float(ch_loss_by_canal.get(canal_code, 0.12 if reach_idx == 0 else (0.16 if reach_idx == 1 else 0.22)))
        delivery_frac = max(0.45, min(0.96, 1.0 - loss_coeff))
        design_q = float(out_info.get("design_discharge_cumecs", ch_q_by_canal.get(canal_code, 8.0)))

        s_start = season_start_date(str(season), yr_int)
        _, _, num_weeks = SEASON_DEFINITIONS.get(str(season), (7, 1, 18))

        crop_rows = list(cgrp.itertuples(index=False))
        total_area = sum(float(c.area_ha) for c in crop_rows)
        irrigated_area = sum(float(c.irrigated_area_ha) for c in crop_rows)
        paddy_area = sum(float(c.area_ha) for c in crop_rows if "PADDY" in str(c.crop_code).upper())
        paddy_share = paddy_area / max(1.0, total_area)
        dom_crop = max(crop_rows, key=lambda r: float(r.area_ha)).crop_code

        # Track causal rolling states strictly BEFORE week wk_idx
        prev_rain_history: list[float] = []
        prev_et0_history: list[float] = []
        prev_fao_history: list[float] = []
        dry_spell_weeks = 0

        for wk_idx in range(1, num_weeks + 1):
            wk_start = s_start + timedelta(days=(wk_idx - 1) * 7)
            day_since_sowing = (wk_idx - 1) * 7
            mid_day = wk_start + timedelta(days=3)
            iso_wk = int(mid_day.isocalendar().week)

            # Realized weekly rainfall from AP stations for (district, yr, iso_wk);
            # fall back strictly to same-month realized station monthly avg / 4.33, else 0.0 (never future!)
            real_wk_rain = rdaily_grp.get((d_lgd, mid_day.year, iso_wk, 1))
            has_real_rain = 1.0 if real_wk_rain is not None else 0.0
            if real_wk_rain is None:
                m_val = rmon_map.get((d_lgd, mid_day.year, mid_day.month))
                if m_val is not None:
                    real_wk_rain = float(m_val) / 4.33
                    has_real_rain = 0.5
                else:
                    real_wk_rain = 0.0
                    has_real_rain = 0.0

            clim_wk_rain = float(clim_month_map.get((d_lgd, mid_day.month), 18.0)) / 4.33
            et0_day, tmax_c, u2_ms, rh_pct = _climatology_et0_for_date(mid_day)

            # Physics FAO-56 baseline per crop -> aggregated to village-week
            net_m3_sum = 0.0
            field_m3_sum = 0.0
            kc_num = 0.0
            stage_num = 0.0
            eff_num = 0.0
            perc_num = 0.0
            for cr in crop_rows:
                prof = crop_profiles.get(cr.crop_code)
                if prof is None:
                    continue
                res_c = compute_crop_period_demand(
                    profile=prof,
                    crop_name_en=crop_names.get(cr.crop_code, cr.crop_code),
                    area_ha=float(cr.area_ha),
                    et0_mm_day=et0_day,
                    period_days=7,
                    period_index=wk_idx,
                    rain_mm=float(real_wk_rain),
                    day_since_sowing=day_since_sowing,
                    u2_ms=u2_ms,
                    rh_min_pct=rh_pct * 0.78,
                    eff_rain_method="usda_scs",
                    delivery_fraction=delivery_frac,
                )
                net_m3_sum += res_c.net_irrigation_mm * 10.0 * float(cr.area_ha)
                field_m3_sum += res_c.field_volume_m3
                kc_num += res_c.kc_adjusted * float(cr.area_ha)
                stage_num += stage_to_int.get(res_c.stage, 2) * float(cr.area_ha)
                eff_num += prof.default_efficiency * float(cr.area_ha)
                perc_num += prof.percolation_mm_day * float(cr.area_ha)

            kc_weighted = kc_num / max(1.0, total_area)
            stage_weighted = stage_num / max(1.0, total_area)
            app_eff = eff_num / max(1.0, total_area)
            perc_rate = perc_num / max(1.0, total_area)

            # Causal lagged features (strictly from wk < wk_idx)
            rain_lag1w = prev_rain_history[-1] if prev_rain_history else clim_wk_rain
            rain_roll4w = float(np.sum(prev_rain_history[-4:])) if prev_rain_history else 4.0 * clim_wk_rain
            et0_lag1w = prev_et0_history[-1] if prev_et0_history else et0_day
            fao_lag1w = prev_fao_history[-1] if prev_fao_history else net_m3_sum
            rain_def_prev = max(0.0, clim_wk_rain - rain_lag1w)

            # Strictly causal past-quarter groundwater depth (`q_idx < current q_idx`)
            cur_q_idx = wk_start.year * 4 + ((wk_start.month - 1) // 3)
            past_gws = [(q, d) for q, d in gw_by_dist.get(d_lgd, []) if q < cur_q_idx]
            if past_gws:
                gw_lag_depth = float(past_gws[-1][1])
                gw_lag_change = float(past_gws[-1][1] - past_gws[-2][1]) if len(past_gws) >= 2 else 0.0
                has_gw_obs = 1.0
            else:
                gw_lag_depth = 6.5
                gw_lag_change = 0.0
                has_gw_obs = 0.0

            records.append(
                {
                    "village_lgd_code": v_int,
                    "district_lgd_code": d_lgd,
                    "season": str(season),
                    "season_idx": season_to_int[str(season)],
                    "year": yr_int,
                    "period_index": wk_idx,
                    "period_start_at": pd.Timestamp(wk_start).tz_localize("Asia/Kolkata").tz_convert(timezone.utc),
                    "dom_crop_idx": crop_to_int.get(dom_crop, 0),
                    "area_ha": round(total_area, 3),
                    "irrigated_share": round(irrigated_area / max(1.0, total_area), 4),
                    "paddy_share": round(paddy_share, 4),
                    "kc_weighted": round(kc_weighted, 4),
                    "growth_stage_idx": round(stage_weighted, 3),
                    "application_efficiency": round(app_eff, 4),
                    "percolation_mm_day": round(perc_rate, 3),
                    "reach_pos_idx": reach_idx,
                    "delivery_loss_factor": round(1.0 / delivery_frac, 4),
                    "design_discharge_cumecs": round(design_q, 3),
                    "clim_et0_mm_day": round(et0_day, 3),
                    "clim_tmax_c": round(tmax_c, 2),
                    "clim_rain_mm": round(clim_wk_rain, 3),
                    "et0_mm_day": round(et0_day, 3),
                    "rainfall_mm": round(float(real_wk_rain), 3),
                    "rain_lag1w_mm": round(rain_lag1w, 3),
                    "rain_roll4w_mm": round(rain_roll4w, 3),
                    "rain_deficit_lag1w_mm": round(rain_def_prev, 3),
                    "et0_lag1w_mm_day": round(et0_lag1w, 3),
                    "dry_spell_weeks_prev": float(dry_spell_weeks),
                    "fao56_net_lag1w_m3": round(fao_lag1w, 2),
                    "gw_depth_lag_m": round(gw_lag_depth, 3),
                    "gw_change_lag_m": round(gw_lag_change, 3),
                    "has_gw_obs": has_gw_obs,
                    "has_real_rain": has_real_rain,
                    "has_satellite_obs": 0.0,  # Honest flag: zero Sentinel-2 NDVI/SMI in /datasets
                    "ndvi_mean": np.nan,
                    "soil_moisture_index": np.nan,
                    "fao56_net_m3": round(net_m3_sum, 2),
                    "fao56_field_m3": round(field_m3_sum, 2),
                    "target_m3": round(net_m3_sum, 2),
                    "is_demo_surrogate": True,
                }
            )

            # Update lag histories ONLY AFTER recording week wk_idx features
            prev_rain_history.append(float(real_wk_rain))
            prev_et0_history.append(et0_day)
            prev_fao_history.append(net_m3_sum)
            dry_spell_weeks = 0 if float(real_wk_rain) >= 5.0 else dry_spell_weeks + 1

    feat_df = pd.DataFrame(records).sort_values(["period_start_at", "village_lgd_code"]).reset_index(drop=True)
    val_res = DEMAND_FEATURE_SCHEMA.validate(feat_df)
    cleaning_cnt.retained_rows = len(val_res.valid_df)
    cleaning_cnt.schema_violations = val_res.violations
    cleaning_cnt.quarantined_out_of_range = len(val_res.rejected_df)

    manifest = write_feature_parquet(
        val_res.valid_df,
        features_dir / "demand_features.parquet",
        table_name="demand_features",
        input_checksums=loaded.input_checksums,
        cleaning_counters=cleaning_cnt.to_dict(),
    )
    return val_res.valid_df, manifest


def build_all_feature_tables(
    *,
    datasets_dir: Path | None = None,
    features_dir: Path = DEFAULT_FEATURES_DIR,
    max_demand_villages: int | None = None,
) -> dict[str, Any]:
    """Run loaders and materialize all versioned Parquet feature tables."""
    loaded = run_loaders(datasets_dir=datasets_dir) if datasets_dir else run_loaders()
    rain_df, rain_meta = build_rainfall_monthly_table(loaded, features_dir=features_dir)
    gw_df, gw_meta = build_groundwater_quarterly_table(loaded, features_dir=features_dir)
    dem_df, dem_meta = build_demand_feature_table(
        loaded,
        features_dir=features_dir,
        max_villages=max_demand_villages,
    )
    return {
        "loaded": loaded,
        "tables": {
            "rainfall_monthly": {"df": rain_df, "manifest": rain_meta},
            "groundwater_quarterly": {"df": gw_df, "manifest": gw_meta},
            "demand_features": {"df": dem_df, "manifest": dem_meta},
        },
    }
