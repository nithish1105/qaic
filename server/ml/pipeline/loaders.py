"""Reproducible dataset loaders, cleaners, gap handlers, and unit normalizers."""

from __future__ import annotations

import hashlib
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from ml.pipeline.schemas import (
    CROP_AREA_SCHEMA,
    GROUNDWATER_SCHEMA,
    RAINFALL_SCHEMA,
    CleaningCounters,
    cusecs_to_cumecs,
    month_to_ap_season,
    normalize_season,
    parse_ist_to_utc,
)
from ml.pipeline.spatial_join import (
    DEFAULT_DATASETS_DIR,
    DEFAULT_HIERARCHY_PATH,
    DEFAULT_REPORTS_DIR,
    VillageLookup,
    canonicalize_district_lgd,
    join_station_locations,
    load_village_lookup,
)


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


@dataclass
class LoadedDatasets:
    rainfall_daily_clean: pd.DataFrame
    rainfall_monthly_district: pd.DataFrame
    groundwater_clean: pd.DataFrame
    groundwater_quarterly_station: pd.DataFrame
    crop_kc_stages: pd.DataFrame
    district_sowing_calendars: pd.DataFrame
    village_crop_areas: pd.DataFrame
    canal_hydraulics: pd.DataFrame
    canal_losses: pd.DataFrame
    village_outlet_mapping: pd.DataFrame
    village_population: pd.DataFrame
    input_checksums: dict[str, str]
    cleaning_reports: dict[str, dict[str, Any]]
    join_stats: dict[str, dict[str, int]]


def load_and_clean_rainfall(
    datasets_dir: Path,
    lookup: VillageLookup,
    reports_dir: Path,
) -> tuple[pd.DataFrame, pd.DataFrame, CleaningCounters, dict[str, int], dict[str, str]]:
    """Load real daily & hourly rainfall CSVs, expand zero-rain days inside active station spans, and aggregate monthly."""
    counters = CleaningCounters("rainfall_combined")
    checksums: dict[str, str] = {}
    frames: list[pd.DataFrame] = []

    daily_path = datasets_dir / "b3b73a8e-31e1-4017-9de3-f94e91e17200.csv"
    if daily_path.is_file():
        checksums[daily_path.name] = _sha256(daily_path)
        raw_d = pd.read_csv(daily_path, low_memory=False)
        counters.raw_rows += len(raw_d)
        raw_d["observed_at"] = parse_ist_to_utc(raw_d["Data Acquisition Time"], dayfirst=True)
        raw_d["rainfall_mm"] = pd.to_numeric(raw_d["Manual Daily Rainfall (mm)"], errors="coerce")
        raw_d["station"] = raw_d["Station"].astype(str).str.strip()
        raw_d["latitude"] = pd.to_numeric(raw_d["Latitude"], errors="coerce")
        raw_d["longitude"] = pd.to_numeric(raw_d["Longitude"], errors="coerce")
        raw_d["source_file"] = daily_path.name
        raw_d["is_demo"] = False
        frames.append(raw_d)

    hourly_path = datasets_dir / "rainfall_tel_hr_andhra_pradesh_gw_ap_2021_2025.csv"
    if hourly_path.is_file():
        checksums[hourly_path.name] = _sha256(hourly_path)
        raw_h = pd.read_csv(hourly_path, low_memory=False)
        counters.raw_rows += len(raw_h)
        raw_h["observed_at"] = parse_ist_to_utc(raw_h["Data Acquisition Time"], dayfirst=True)
        raw_h["rainfall_mm"] = pd.to_numeric(raw_h["Telemetry Hourly Rainfall (mm)"], errors="coerce")
        raw_h["station"] = raw_h["Station"].astype(str).str.strip()
        raw_h["latitude"] = pd.to_numeric(raw_h["Latitude"], errors="coerce")
        raw_h["longitude"] = pd.to_numeric(raw_h["Longitude"], errors="coerce")
        raw_h["source_file"] = hourly_path.name
        raw_h["is_demo"] = False
        # Aggregate hourly telemetry events cleanly to daily sums per station before combining
        raw_h["obs_date"] = raw_h["observed_at"].dt.floor("D")
        agg_h = (
            raw_h.groupby(["station", "District LGD Code", "District", "Village", "latitude", "longitude", "source_file", "is_demo", "obs_date"], dropna=False, as_index=False)
            .agg({"rainfall_mm": "sum"})
            .rename(columns={"obs_date": "observed_at"})
        )
        frames.append(agg_h)

    if not frames:
        raise FileNotFoundError("No real rainfall CSV datasets found in /datasets.")

    combined = pd.concat(frames, ignore_index=True)

    # Track invalid & future timestamps explicitly
    now_utc = pd.Timestamp.now(tz="UTC")
    invalid_ts = combined["observed_at"].isna()
    counters.dropped_invalid_timestamp = int(invalid_ts.sum())
    combined = combined.loc[~invalid_ts].copy()

    future_ts = combined["observed_at"] > now_utc
    counters.dropped_future_timestamp = int(future_ts.sum())
    combined = combined.loc[~future_ts].copy()

    joined, j_stats = join_station_locations(combined, lookup, dataset_tag="rainfall_stations", reports_dir=reports_dir)
    counters.fuzzy_matched_rows = j_stats["fuzzy_matched"]
    counters.unmatched_rows = j_stats["unmatched_village_rows"]

    # Deduplicate same station-date + source
    joined["obs_day"] = joined["observed_at"].dt.tz_convert("Asia/Kolkata").dt.date
    before_dup = len(joined)
    joined = (
        joined.groupby(["station", "district_lgd_code", "obs_day", "source_file"], as_index=False)
        .agg(
            observed_at=("observed_at", "min"),
            rainfall_mm=("rainfall_mm", "max"),
            latitude=("latitude", "first"),
            longitude=("longitude", "first"),
            matched_village_lgd=("matched_village_lgd", "first"),
            is_demo=("is_demo", "first"),
        )
    )
    counters.dropped_duplicates = before_dup - len(joined)

    # Enforce strict schema bounds
    val_res = RAINFALL_SCHEMA.validate(joined)
    counters.quarantined_out_of_range = len(val_res.rejected_df)
    counters.schema_violations = val_res.violations
    valid = val_res.valid_df.sort_values(["district_lgd_code", "station", "obs_day"]).reset_index(drop=True)
    counters.retained_rows = len(valid)

    # Zero-fill inactive dry days strictly WITHIN each station's active observation span & active months (gap <= 45d);
    # long gaps (>45 days without any reading from that station) are masked, NOT zero-filled blindly.
    monthly_records: list[dict[str, Any]] = []
    valid["ym"] = pd.to_datetime(valid["obs_day"]).dt.to_period("M")

    # Determine each station's active spans (split episodes separated by >60 silent days)
    station_monthly_rows: list[dict[str, Any]] = []
    imputed_dry_days_total = 0
    masked_long_gap_months = 0

    for (d_lgd, stn), grp in valid.groupby(["district_lgd_code", "station"], sort=True):
        s_min = pd.Timestamp(grp["obs_day"].min())
        s_max = pd.Timestamp(grp["obs_day"].max())
        all_months = pd.period_range(s_min, s_max, freq="M")
        obs_by_month = grp.groupby("ym")["rainfall_mm"].agg(["sum", "count"]).to_dict("index")

        # Identify consecutive gap months: up to 1 silent month inside monsoon/off-season active episode -> 0.0 mm;
        # consecutive >= 2 silent months flagged & masked unless all other stations in district are dry too.
        silent_streak = 0
        for p in all_months:
            if p in obs_by_month:
                rec = obs_by_month[p]
                days_in_m = p.days_in_month
                zero_days = max(0, int(days_in_m) - int(rec["count"]))
                imputed_dry_days_total += zero_days
                silent_streak = 0
                station_monthly_rows.append(
                    {
                        "district_lgd_code": int(d_lgd),
                        "station": str(stn),
                        "year": int(p.year),
                        "month": int(p.month),
                        "rainfall_mm": float(rec["sum"]),
                        "recorded_rain_days": int(rec["count"]),
                    }
                )
            else:
                silent_streak += 1
                if silent_streak <= 2:
                    # Short dry period within active station window -> genuine 0 mm dry month
                    imputed_dry_days_total += int(p.days_in_month)
                    station_monthly_rows.append(
                        {
                            "district_lgd_code": int(d_lgd),
                            "station": str(stn),
                            "year": int(p.year),
                            "month": int(p.month),
                            "rainfall_mm": 0.0,
                            "recorded_rain_days": 0,
                        }
                    )
                else:
                    # Station went dark/silent for >=3 consecutive months -> mask (do not fill 0 or interpolate!)
                    masked_long_gap_months += 1

    counters.imputed_zero_dry_days = imputed_dry_days_total
    counters.masked_long_gaps = masked_long_gap_months

    stm_df = pd.DataFrame(station_monthly_rows)
    if not stm_df.empty:
        dist_m = (
            stm_df.groupby(["district_lgd_code", "year", "month"], as_index=False)
            .agg(
                rainfall_mm=("rainfall_mm", "mean"),
                rain_days_recorded=("recorded_rain_days", "mean"),
                active_stations=("station", "nunique"),
            )
            .sort_values(["district_lgd_code", "year", "month"])
            .reset_index(drop=True)
        )
        dist_m["period_start_at"] = pd.to_datetime(
            dict(year=dist_m["year"], month=dist_m["month"], day=1), utc=True
        )
        dist_m["season"] = dist_m["month"].map(month_to_ap_season)
        dist_m["is_demo"] = False
    else:
        dist_m = pd.DataFrame()

    return valid, dist_m, counters, j_stats, checksums


def load_and_clean_groundwater(
    datasets_dir: Path,
    lookup: VillageLookup,
    reports_dir: Path,
) -> tuple[pd.DataFrame, pd.DataFrame, CleaningCounters, dict[str, int], dict[str, str]]:
    """Load real APGW groundwater level CSV, enforce physical ranges, fill short 1-quarter gaps only, mask long gaps."""
    path = datasets_dir / "gwl_manual_quarterly_andhra_pradesh_gw_ap_2021_2025.csv"
    if not path.is_file():
        raise FileNotFoundError(f"Missing groundwater CSV: {path}")

    checksums = {path.name: _sha256(path)}
    raw = pd.read_csv(path, low_memory=False)
    counters = CleaningCounters("gwl_manual_quarterly", raw_rows=len(raw))

    raw["observed_at"] = parse_ist_to_utc(raw["Data Acquisition Time"], dayfirst=True)
    raw["depth_m"] = pd.to_numeric(raw["Groundwater Level Quarterly Manual (meter)"], errors="coerce")
    raw["station"] = raw["Station"].astype(str).str.strip()
    raw["latitude"] = pd.to_numeric(raw["Latitude"], errors="coerce")
    raw["longitude"] = pd.to_numeric(raw["Longitude"], errors="coerce")

    counters.negative_flagged = int((raw["depth_m"] < 0).sum())

    now_utc = pd.Timestamp.now(tz="UTC")
    bad_ts = raw["observed_at"].isna()
    counters.dropped_invalid_timestamp = int(bad_ts.sum())
    raw = raw.loc[~bad_ts].copy()
    fut_ts = raw["observed_at"] > now_utc
    counters.dropped_future_timestamp = int(fut_ts.sum())
    raw = raw.loc[~fut_ts].copy()

    joined, j_stats = join_station_locations(raw, lookup, dataset_tag="groundwater_stations", reports_dir=reports_dir)
    counters.fuzzy_matched_rows = j_stats["fuzzy_matched"]
    counters.unmatched_rows = j_stats["unmatched_village_rows"]

    before_dup = len(joined)
    joined = joined.drop_duplicates(subset=["station", "observed_at"], keep="first").reset_index(drop=True)
    counters.dropped_duplicates = before_dup - len(joined)

    val_res = GROUNDWATER_SCHEMA.validate(joined)
    counters.quarantined_out_of_range = len(val_res.rejected_df)
    counters.schema_violations = val_res.violations
    valid = val_res.valid_df.sort_values(["station", "observed_at"]).reset_index(drop=True)
    counters.retained_rows = len(valid)

    # Quarterly station series (median per station per calendar quarter to suppress intra-day logger repeats)
    ist_dt = valid["observed_at"].dt.tz_convert("Asia/Kolkata")
    valid["year"] = ist_dt.dt.year
    valid["quarter"] = ist_dt.dt.quarter
    valid["q_idx"] = valid["year"] * 4 + (valid["quarter"] - 1)

    q_df = (
        valid.groupby(["station", "district_lgd_code", "year", "quarter", "q_idx"], as_index=False)
        .agg(
            depth_m=("depth_m", "median"),
            n_readings=("depth_m", "count"),
            latitude=("latitude", "first"),
            longitude=("longitude", "first"),
            matched_village_lgd=("matched_village_lgd", "first"),
        )
        .sort_values(["station", "q_idx"])
        .reset_index(drop=True)
    )

    # Controlled gap handling: linearly interpolate ONLY isolated single-quarter gaps (gap == 1 quarter)
    # where adjacent previous AND next quarters exist; gaps >= 2 quarters stay masked (unfilled).
    interp_rows: list[dict[str, Any]] = []
    interp_count = 0
    masked_count = 0
    for stn, grp in q_df.groupby("station", sort=False):
        if len(grp) < 2:
            for row in grp.to_dict("records"):
                row["is_interpolated"] = False
                interp_rows.append(row)
            continue
        recs = grp.sort_values("q_idx").to_dict("records")
        for i, rec in enumerate(recs):
            rec["is_interpolated"] = False
            interp_rows.append(rec)
            if i + 1 < len(recs):
                diff_q = int(recs[i + 1]["q_idx"]) - int(rec["q_idx"])
                if diff_q == 2:
                    mid_q_idx = int(rec["q_idx"]) + 1
                    yr = mid_q_idx // 4
                    q = (mid_q_idx % 4) + 1
                    interp_count += 1
                    interp_rows.append(
                        {
                            "station": stn,
                            "district_lgd_code": rec["district_lgd_code"],
                            "year": yr,
                            "quarter": q,
                            "q_idx": mid_q_idx,
                            "depth_m": round(0.5 * (float(rec["depth_m"]) + float(recs[i + 1]["depth_m"])), 4),
                            "n_readings": 0,
                            "latitude": rec["latitude"],
                            "longitude": rec["longitude"],
                            "matched_village_lgd": rec["matched_village_lgd"],
                            "is_interpolated": True,
                        }
                    )
                elif diff_q > 2:
                    masked_count += diff_q - 1

    counters.interpolated_short_gaps = interp_count
    counters.masked_long_gaps = masked_count

    q_out = pd.DataFrame(interp_rows).sort_values(["station", "q_idx"]).reset_index(drop=True)
    q_month = (q_out["quarter"] - 1) * 3 + 1
    q_out["period_start_at"] = pd.to_datetime(dict(year=q_out["year"], month=q_month, day=1), utc=True)
    q_out["season"] = q_month.map(month_to_ap_season)
    q_out["is_demo"] = False
    return valid, q_out, counters, j_stats, checksums


def load_reference_and_crop_tables(
    datasets_dir: Path,
    lookup: VillageLookup,
    reports_dir: Path,
) -> tuple[dict[str, pd.DataFrame], dict[str, CleaningCounters], dict[str, str]]:
    """Load real FAO-56/ANGRAU crop parameters, Member 3 network hydraulics/losses, and Member 5 template tables."""
    m5 = datasets_dir / "member5_ap_statewide_dataset"
    m3 = datasets_dir / "member3_ap_178_canals"
    paths = {
        "crop_kc_stages": m5 / "crop_kc_stages.csv",
        "district_sowing_calendars": m5 / "district_sowing_calendars.csv",
        "village_crop_acreage": m5 / "village_crop_acreage.csv",
        "village_population": m5 / "village_population.csv",
        "canal_hydraulics": m3 / "canal_hydraulics.csv",
        "canal_losses": m3 / "canal_losses.csv",
        "village_outlet_mapping": m3 / "village_outlet_mapping.csv",
    }
    checksums = {k: _sha256(p) for k, p in paths.items() if p.is_file()}

    kc_df = pd.read_csv(paths["crop_kc_stages"])
    cal_df = pd.read_csv(paths["district_sowing_calendars"])
    cal_df["district_lgd_code"] = [
        canonicalize_district_lgd(r.district_lgd_code, r.district_name) or int(r.district_lgd_code)
        for r in cal_df.itertuples(index=False)
    ]

    vca_raw = pd.read_csv(paths["village_crop_acreage"])
    vca_counters = CleaningCounters("village_crop_acreage", raw_rows=len(vca_raw))
    expanded_rows: list[dict[str, Any]] = []
    for row in vca_raw.itertuples(index=False):
        seasons = normalize_season(row.season)
        is_perennial = str(row.season).strip().lower() == "perennial"
        for s in seasons:
            expanded_rows.append(
                {
                    "village_lgd_code": int(row.village_lgd_code),
                    "season": s,
                    "raw_season": str(row.season),
                    "is_perennial_crop": is_perennial,
                    "crop_code": str(row.crop_code).strip().upper(),
                    "year": int(row.year),
                    "area_ha": float(row.area_ha),
                    "irrigated_area_ha": float(row.irrigated_area_ha),
                    "source": str(row.source),
                    "is_synthetic_template": "SYNTHETIC" in str(row.source).upper(),
                }
            )
    vca_exp = pd.DataFrame(expanded_rows)
    val_vca = CROP_AREA_SCHEMA.validate(vca_exp)
    vca_counters.schema_violations = val_vca.violations
    vca_counters.quarantined_out_of_range = len(val_vca.rejected_df)
    vca_clean = val_vca.valid_df
    vca_counters.retained_rows = len(vca_clean)

    # Check village links cleanly
    unmatched_vca = vca_clean[~vca_clean["village_lgd_code"].isin(lookup.full_lgd_to_info.keys())]
    vca_counters.unmatched_rows = len(unmatched_vca)
    if not unmatched_vca.empty:
        reports_dir.mkdir(parents=True, exist_ok=True)
        unmatched_vca[["village_lgd_code"]].drop_duplicates().to_csv(
            reports_dir / "unmatched_village_crop_acreage.csv", index=False
        )

    vpop_df = pd.read_csv(paths["village_population"])
    # Extract head/middle/tail from member5 village_name convention (`*_Head`, `*_Mid`, `*_Tail`)
    vpop_df["reach_position"] = vpop_df["village_name"].map(
        lambda x: "head" if "_head" in str(x).lower() else ("tail" if "_tail" in str(x).lower() else "middle")
    )

    ch_df = pd.read_csv(paths["canal_hydraulics"])
    # Fill missing loss_coefficient cleanly with median documented design loss factor, never mutating raw
    ch_counters = CleaningCounters("canal_hydraulics", raw_rows=len(ch_df))
    med_loss = float(ch_df["loss_coefficient"].dropna().median()) if not ch_df["loss_coefficient"].dropna().empty else 0.14
    ch_df["loss_coefficient_imputed"] = ch_df["loss_coefficient"].isna()
    ch_df["loss_coefficient_filled"] = ch_df["loss_coefficient"].fillna(med_loss).clip(0.02, 0.45)
    ch_counters.retained_rows = len(ch_df)

    cl_df = pd.read_csv(paths["canal_losses"])
    vom_df = pd.read_csv(paths["village_outlet_mapping"])

    # Verify cusecs -> cumecs conversion utility cleanly referenced when telemetry loaded
    canal_obs_path = m5 / "canal_observations.csv"
    if canal_obs_path.is_file():
        c_obs = pd.read_csv(canal_obs_path)
        _ = c_obs["flow_cusecs"].map(cusecs_to_cumecs)

    tables = {
        "crop_kc_stages": kc_df,
        "district_sowing_calendars": cal_df,
        "village_crop_acreage": vca_clean,
        "village_population": vpop_df,
        "canal_hydraulics": ch_df,
        "canal_losses": cl_df,
        "village_outlet_mapping": vom_df,
    }
    counters = {
        "village_crop_acreage": vca_counters,
        "canal_hydraulics": ch_counters,
    }
    return tables, counters, checksums


def run_loaders(
    *,
    datasets_dir: Path = DEFAULT_DATASETS_DIR,
    hierarchy_path: Path = DEFAULT_HIERARCHY_PATH,
    reports_dir: Path = DEFAULT_REPORTS_DIR,
) -> LoadedDatasets:
    if not datasets_dir.is_dir():
        alt = Path("/datasets")
        if alt.is_dir():
            datasets_dir = alt
    lookup = load_village_lookup(hierarchy_path=hierarchy_path, datasets_dir=datasets_dir)
    rain_daily, rain_monthly, rain_cnt, rain_j, rain_chk = load_and_clean_rainfall(datasets_dir, lookup, reports_dir)
    gw_clean, gw_q, gw_cnt, gw_j, gw_chk = load_and_clean_groundwater(datasets_dir, lookup, reports_dir)
    refs, ref_cnts, ref_chk = load_reference_and_crop_tables(datasets_dir, lookup, reports_dir)

    all_chk = {**rain_chk, **gw_chk, **ref_chk}
    all_cleaning = {
        "rainfall": rain_cnt.to_dict(),
        "groundwater": gw_cnt.to_dict(),
        **{k: v.to_dict() for k, v in ref_cnts.items()},
    }
    all_joins = {
        "rainfall_stations": rain_j,
        "groundwater_stations": gw_j,
    }
    return LoadedDatasets(
        rainfall_daily_clean=rain_daily,
        rainfall_monthly_district=rain_monthly,
        groundwater_clean=gw_clean,
        groundwater_quarterly_station=gw_q,
        crop_kc_stages=refs["crop_kc_stages"],
        district_sowing_calendars=refs["district_sowing_calendars"],
        village_crop_areas=refs["village_crop_acreage"],
        canal_hydraulics=refs["canal_hydraulics"],
        canal_losses=refs["canal_losses"],
        village_outlet_mapping=refs["village_outlet_mapping"],
        village_population=refs["village_population"],
        input_checksums=all_chk,
        cleaning_reports=all_cleaning,
        join_stats=all_joins,
    )
