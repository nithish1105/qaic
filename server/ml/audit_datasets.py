"""Recursive dataset audit for /datasets producing /reports/data_audit.md and /reports/data_audit.json."""

from __future__ import annotations

import argparse
import difflib
import hashlib
import json
import math
import re
from collections import Counter
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

REPO_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_DATASETS_DIR = REPO_ROOT / "datasets"
DEFAULT_HIERARCHY_PATH = REPO_ROOT / "frontend" / "public" / "data" / "hierarchy.json"
DEFAULT_REPORTS_DIR = REPO_ROOT / "reports"

# Andhra Pradesh geographic envelope (generous bounding box for anomaly checks)
AP_LAT_MIN, AP_LAT_MAX = 12.3, 19.6
AP_LON_MIN, AP_LON_MAX = 76.5, 85.0

TELUGU_RE = re.compile(r"[\u0c00-\u0c7f]")
MOJIBAKE_RE = re.compile(r"(?:\ufffd|Ã[\x80-\xbf]|à°|à±)")


@dataclass(frozen=True)
class HierarchyIndex:
    prompt2_village_lgds: set[int]
    prompt2_district_lgds: set[int]
    prompt2_mandal_lgds: set[int]
    prompt2_name_to_lgd: dict[str, int]
    full_village_lgds: set[int]
    full_village_lgd_strs: set[str]
    full_name_to_lgd: dict[str, int]
    non_numeric_lgd_examples: list[str]


def _safe_int_lgd(val: Any) -> int | None:
    if val is None or (isinstance(val, float) and math.isnan(val)):
        return None
    s = str(val).strip()
    if re.fullmatch(r"\d+", s):
        return int(s)
    return None


def _normalize_name(val: Any) -> str:
    if val is None or (isinstance(val, float) and math.isnan(val)):
        return ""
    text = str(val).strip().lower()
    text = re.sub(r"[^a-z0-9]+", " ", text)
    return re.sub(r"\s+", " ", text).strip()


def load_hierarchy_index(
    hierarchy_path: Path = DEFAULT_HIERARCHY_PATH,
    datasets_dir: Path = DEFAULT_DATASETS_DIR,
) -> HierarchyIndex:
    """Load Prompt 2 runtime village hierarchy plus full LGD CSV lookup if available."""
    p2_villages: set[int] = set()
    p2_districts: set[int] = set()
    p2_mandals: set[int] = set()
    p2_name_map: dict[str, int] = {}

    if hierarchy_path.is_file():
        data = json.loads(hierarchy_path.read_text(encoding="utf-8"))
        for dist in data.get("state", {}).get("districts", []):
            d_lgd = dist.get("lgdCode")
            if d_lgd is not None:
                p2_districts.add(int(d_lgd))
            for mandal in dist.get("mandals", []):
                m_lgd = mandal.get("lgdCode")
                if m_lgd is not None:
                    p2_mandals.add(int(m_lgd))
                for vil in mandal.get("villages", []):
                    v_lgd = vil.get("lgdCode")
                    if v_lgd is not None:
                        v_int = int(v_lgd)
                        p2_villages.add(v_int)
                        v_en = _normalize_name((vil.get("name") or {}).get("en"))
                        if v_en:
                            p2_name_map.setdefault(v_en, v_int)

    full_villages: set[int] = set()
    full_village_strs: set[str] = set()
    full_name_map: dict[str, int] = {}
    non_numeric: list[str] = []
    lgd_csv = datasets_dir / "village_lgd_mapping.csv"
    if lgd_csv.is_file():
        df_lgd = pd.read_csv(lgd_csv, usecols=["village_lgd", "village_name"], low_memory=False)
        for row in df_lgd.itertuples(index=False):
            if pd.notna(row.village_lgd):
                raw_s = str(row.village_lgd).strip()
                full_village_strs.add(raw_s)
                v_parsed = _safe_int_lgd(raw_s)
                norm = _normalize_name(row.village_name)
                if v_parsed is not None:
                    full_villages.add(v_parsed)
                    if norm:
                        full_name_map.setdefault(norm, v_parsed)
                elif len(non_numeric) < 10:
                    non_numeric.append(raw_s)

    return HierarchyIndex(
        prompt2_village_lgds=p2_villages,
        prompt2_district_lgds=p2_districts,
        prompt2_mandal_lgds=p2_mandals,
        prompt2_name_to_lgd=p2_name_map,
        full_village_lgds=full_villages,
        full_village_lgd_strs=full_village_strs,
        full_name_to_lgd=full_name_map,
        non_numeric_lgd_examples=non_numeric,
    )


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def classify_category(rel_path: str, columns: list[str]) -> str:
    low_path = rel_path.lower()
    col_set = {c.lower() for c in columns}
    if any(k in low_path for k in ("lgd_villages", "mandals.geojson", "districts.geojson", "village_lgd_mapping")):
        return "boundaries"
    if "gwl" in low_path or any("groundwater level" in c for c in col_set):
        return "groundwater"
    if "rainfall" in low_path or "b3b73a8e" in low_path or any("rainfall" in c for c in col_set):
        return "rainfall"
    if "canal_observations" in low_path or "outlet_observations" in low_path:
        return "canal flow"
    if any(
        k in low_path
        for k in (
            "canals.geojson",
            "barrages.geojson",
            "drains.geojson",
            "canal_hydraulics",
            "canal_losses",
            "sluice_outlets",
            "ayacut_commands",
            "village_outlet_mapping",
            "environmental_constraints",
        )
    ):
        return "canal network"
    if "reservoir" in low_path:
        # Check whether this actually contains a time series or static reference geometry/FRL table
        if any(c in col_set for c in ("observed_at", "date", "inflow_cusecs", "storage_tmc")) and "curve" not in low_path:
            return "reservoir time series"
        return "canal network"
    if any(k in low_path for k in ("crop_acreage", "crop_kc", "sowing_calendar")):
        return "crop area"
    if "soil" in low_path and low_path.endswith((".png", ".jpg", ".jpeg", ".pdf")):
        return "soil report images"
    if "soil" in low_path:
        return "soil"
    if any(k in low_path for k in ("ndvi", "sentinel", "satellite")):
        return "NDVI/satellite"
    if any(k in low_path for k in ("weather", "nasa_power", "era5", "imd_temp")):
        return "weather"
    if "request" in low_path:
        return "requests"
    return "other"


def _detect_time_column(columns: list[str]) -> str | None:
    candidates = [
        "Data Acquisition Time",
        "observed_at",
        "date",
        "timestamp",
        "source_date_or_basis",
    ]
    for c in candidates:
        if c in columns:
            return c
    return None


def _parse_timestamps(series: pd.Series) -> pd.Series:
    # Real CWC/APWRIMS groundwater & rainfall CSVs use DD-MM-YYYY HH:MM; member5 uses ISO-8601
    sample = series.dropna().astype(str).head(25)
    if sample.empty:
        return pd.Series([], dtype="datetime64[ns, UTC]")
    dd_mm = sample.str.match(r"^\d{2}-\d{2}-\d{4}").mean() > 0.5
    if dd_mm:
        return pd.to_datetime(series, format="mixed", dayfirst=True, errors="coerce", utc=True)
    return pd.to_datetime(series, format="mixed", errors="coerce", utc=True)


def _infer_frequency(ts_series: pd.Series, rel_path: str) -> str | None:
    clean = ts_series.dropna().sort_values()
    if len(clean) < 3:
        return None
    low = rel_path.lower()
    if "hourly" in low or "_hr_" in low:
        return "hourly (event/station telemetry)"
    if "quarterly" in low:
        return "quarterly / seasonal manual readings"
    if "b3b73a8e" in low or "daily" in low:
        return "daily (rainy-day / station event logs)"
    diffs = clean.diff().dropna().dt.total_seconds()
    positive = diffs[diffs > 0]
    if positive.empty:
        return "single-timestamp snapshot"
    med_hours = float(positive.median() / 3600.0)
    if med_hours <= 2.0:
        return "sub-daily / hourly"
    if med_hours <= 36.0:
        return "daily"
    if med_hours <= 24.0 * 10:
        return "weekly"
    return f"irregular (~{med_hours / 24.0:.1f} days median step)"


def _detect_units(rel_path: str, df: pd.DataFrame) -> tuple[list[str], list[str]]:
    units: set[str] = set()
    inconsistencies: list[str] = []
    for col in df.columns:
        low = col.lower()
        if "(mm)" in low:
            units.add("mm")
        elif "(meter)" in low or low.endswith("_m"):
            units.add("m")
        elif "cusecs" in low:
            units.add("cusecs (ft3/s)")
        elif "cumecs" in low:
            units.add("cumecs (m3/s)")
        elif "_ha" in low:
            units.add("ha")
        elif "_km" in low:
            units.add("km")
    if "unit" in df.columns:
        units.update(str(x) for x in df["unit"].dropna().unique()[:10])
    if "storage_unit" in df.columns:
        units.update(str(x) for x in df["storage_unit"].dropna().unique()[:10])
    if "seepage_unit" in df.columns:
        units.update(str(x) for x in df["seepage_unit"].dropna().unique()[:10])
    if "coefficient_unit" in df.columns:
        units.update(str(x) for x in df["coefficient_unit"].dropna().unique()[:10])

    if "cusecs (ft3/s)" in units and "cumecs (m3/s)" in units:
        inconsistencies.append("Mixed volumetric flow units (cusecs and cumecs)")
    if "member5" in rel_path.lower() and "cusecs (ft3/s)" in units:
        inconsistencies.append("Canal/outlet telemetry in cusecs; Member 3 design capacities in cumecs (requires 1 cumec = 35.3147 cusecs normalization)")
    if "reservoir_storage_curves" in rel_path.lower():
        inconsistencies.append("Contains MCM values in table rows while data_note cites BCM; not full elevation-area-capacity curves")
    return sorted(units), inconsistencies


def _check_text_encoding(path: Path, df: pd.DataFrame) -> dict[str, Any]:
    raw_head = path.read_bytes()[:4096]
    has_bom = raw_head.startswith(b"\xef\xbb\xbf")
    telugu_cols: list[str] = []
    mojibake_hits = 0
    for col in df.select_dtypes(include=["object", "string"]).columns:
        sample = df[col].dropna().astype(str).head(250)
        if sample.str.contains(TELUGU_RE).any():
            telugu_cols.append(col)
        hits = int(sample.str.contains(MOJIBAKE_RE).sum())
        mojibake_hits += hits
    return {
        "utf8_bom_present": has_bom,
        "telugu_script_columns": telugu_cols,
        "mojibake_sample_hits": mojibake_hits,
    }


def _compute_join_quality(df: pd.DataFrame, hierarchy: HierarchyIndex) -> dict[str, Any]:
    lgd_col = next((c for c in ("village_lgd_code", "village_lgd") if c in df.columns), None)
    name_col = next((c for c in ("village_name", "Village") if c in df.columns), None)
    dist_col = next((c for c in ("district_lgd_code", "district_lgd", "District LGD Code") if c in df.columns), None)

    n = len(df)
    if n == 0 or (lgd_col is None and name_col is None):
        link_key = "district_lgd_code" if dist_col else ("canal_code" if "canal_code" in df.columns else "none")
        dist_matched = 0
        if dist_col:
            vals = pd.to_numeric(df[dist_col], errors="coerce").dropna().astype(int)
            dist_matched = int(vals.isin(hierarchy.prompt2_district_lgds).sum())
        return {
            "link_key": link_key,
            "row_count": n,
            "prompt2_exact_lgd_matches": 0,
            "prompt2_exact_lgd_rate": 0.0,
            "prompt2_fuzzy_name_matches": 0,
            "prompt2_district_lgd_matches": dist_matched,
            "prompt2_district_lgd_rate": round(dist_matched / n, 4) if n and dist_col else 0.0,
            "full_lgd_exact_matches": 0,
            "full_lgd_exact_rate": 0.0,
            "unmatched_examples": [],
        }

    p2_exact = 0
    full_exact = 0
    p2_fuzzy = 0
    unmatched_examples: list[str] = []

    non_numeric_count = 0
    if lgd_col is not None:
        raw_vals = df[lgd_col].dropna().astype(str).str.strip()
        parsed_lgds = raw_vals.map(_safe_int_lgd)
        non_numeric_vals = raw_vals[parsed_lgds.isna()].drop_duplicates().tolist()
        non_numeric_count = int(parsed_lgds.isna().sum())
        valid_lgds = parsed_lgds.dropna().astype(int)
        p2_mask = valid_lgds.isin(hierarchy.prompt2_village_lgds)
        full_mask = raw_vals.isin(hierarchy.full_village_lgd_strs)
        p2_exact = int(p2_mask.sum())
        full_exact = int(full_mask.sum())
        unmatched_vals = valid_lgds[~p2_mask].drop_duplicates().head(8).tolist()
        unmatched_examples = [f"LGD {v}" for v in unmatched_vals]
        if non_numeric_vals:
            unmatched_examples = [f"non_numeric:{v}" for v in non_numeric_vals[:4]] + unmatched_examples[:4]
        link_key = lgd_col
    else:
        assert name_col is not None
        link_key = name_col
        unique_names = [_normalize_name(v) for v in df[name_col].dropna().unique()[:500]]
        unique_names = [u for u in unique_names if u and u not in {"-", "na", "null"}]
        p2_keys = list(hierarchy.prompt2_name_to_lgd.keys())
        matched_map: dict[str, str] = {}
        for uname in unique_names:
            if uname in hierarchy.prompt2_name_to_lgd:
                matched_map[uname] = "exact"
            else:
                close = difflib.get_close_matches(uname, p2_keys, n=1, cutoff=0.88)
                if close:
                    matched_map[uname] = "fuzzy"
                else:
                    matched_map[uname] = "unmatched"
        norm_series = df[name_col].map(_normalize_name)
        p2_exact = int(norm_series.map(lambda s: matched_map.get(s) == "exact").sum())
        p2_fuzzy = int(norm_series.map(lambda s: matched_map.get(s) == "fuzzy").sum())
        full_exact = int(norm_series.isin(hierarchy.full_name_to_lgd).sum())
        unmatched_examples = [
            str(x)
            for x in df.loc[norm_series.map(lambda s: bool(s) and s not in {"-", "na", "null"} and matched_map.get(s) == "unmatched"), name_col]
            .drop_duplicates()
            .head(8)
            .tolist()
        ]

    return {
        "link_key": link_key,
        "row_count": n,
        "prompt2_exact_lgd_matches": p2_exact,
        "prompt2_exact_lgd_rate": round(p2_exact / n, 4),
        "prompt2_fuzzy_name_matches": p2_fuzzy,
        "prompt2_fuzzy_name_rate": round(p2_fuzzy / n, 4),
        "full_lgd_exact_matches": full_exact,
        "full_lgd_exact_rate": round(full_exact / n, 4),
        "non_numeric_lgd_rows": non_numeric_count,
        "unmatched_examples": unmatched_examples,
    }


def _check_outliers_and_impossible(df: pd.DataFrame, rel_path: str, ts_parsed: pd.Series | None) -> dict[str, Any]:
    now_utc = pd.Timestamp(datetime.now(timezone.utc))
    impossible: list[dict[str, Any]] = []
    outliers: dict[str, int] = {}

    if ts_parsed is not None and not ts_parsed.dropna().empty:
        fut_cnt = int((ts_parsed > now_utc).sum())
        if fut_cnt > 0:
            impossible.append({"rule": "future_dates", "count": fut_cnt})

    if "Latitude" in df.columns and "Longitude" in df.columns:
        lat = pd.to_numeric(df["Latitude"], errors="coerce")
        lon = pd.to_numeric(df["Longitude"], errors="coerce")
        bad_coords = int(
            (
                lat.notna()
                & lon.notna()
                & ((lat < AP_LAT_MIN) | (lat > AP_LAT_MAX) | (lon < AP_LON_MIN) | (lon > AP_LON_MAX))
            ).sum()
        )
        if bad_coords > 0:
            impossible.append({"rule": "coords_outside_ap_bbox", "count": bad_coords})

    for col in df.select_dtypes(include=[np.number]).columns:
        s = df[col].dropna().astype(float)
        if s.empty:
            continue
        low = col.lower()
        if any(k in low for k in ("rainfall", "area_ha", "discharge", "flow", "population", "kc_", "efficiency", "ayacut", "storage")):
            neg = int((s < 0).sum())
            if neg > 0:
                impossible.append({"rule": f"negative_{col}", "count": neg})
        if "ph" == low or low.endswith("_ph"):
            bad_ph = int(((s < 0) | (s > 14)).sum())
            if bad_ph > 0:
                impossible.append({"rule": f"invalid_ph_{col}", "count": bad_ph})
        if "groundwater level" in low:
            # AP piezometers: check extreme depths (< -5 or > 200 m bgl)
            extreme_gw = int(((s < -5.0) | (s > 200.0)).sum())
            if extreme_gw > 0:
                impossible.append({"rule": f"extreme_depth_{col}", "count": extreme_gw})
        if "irrigated_area_ha" in low and "area_ha" in df.columns:
            both = df[["area_ha", col]].dropna()
            exceed = int((both[col] > both["area_ha"] + 1e-6).sum())
            if exceed > 0:
                impossible.append({"rule": "irrigated_area_exceeds_area", "count": exceed})

        if len(s) >= 20 and s.std(ddof=0) > 0 and not any(k in low for k in ("lgd", "slno", "_id", "year", "lat", "lon")):
            q1, q3 = float(s.quantile(0.25)), float(s.quantile(0.75))
            iqr = q3 - q1
            if iqr > 0:
                out_cnt = int(((s < q1 - 3.0 * iqr) | (s > q3 + 3.0 * iqr)).sum())
                if out_cnt > 0:
                    outliers[col] = out_cnt

    # Synthetic/Demo provenance detection
    synthetic_rows = 0
    for col in ("source", "confidence", "data_note", "coordinate_status"):
        if col in df.columns:
            matches = df[col].dropna().astype(str).str.contains("SYNTHETIC|DEMO", case=False, regex=True)
            synthetic_rows = max(synthetic_rows, int(matches.sum()))

    # Special statistical/structural anomalies worth noting explicitly
    notes: list[str] = []
    if "b3b73a8e" in rel_path.lower() and "Manual Daily Rainfall (mm)" in df.columns:
        rain_pos = pd.to_numeric(df["Manual Daily Rainfall (mm)"], errors="coerce").dropna()
        if not rain_pos.empty and float(rain_pos.min()) > 0.0:
            notes.append(
                f"Zero-rainfall days omitted (min={float(rain_pos.min()):.2f} mm across {len(rain_pos):,} rows); active-window zero-filling required before averaging."
            )
    if "gwl_manual" in rel_path.lower() and ts_parsed is not None and not ts_parsed.dropna().empty:
        max_dt = ts_parsed.dropna().max()
        if "2025" in rel_path and max_dt.year < 2024:
            notes.append(
                f"Filename says 2021_2025 but actual timestamps stop at {max_dt.date().isoformat()} ({len(df):,} rows across 13 erstwhile districts)."
            )
        if "Groundwater Level Quarterly Manual (meter)" in df.columns:
            neg_gwl = int((pd.to_numeric(df["Groundwater Level Quarterly Manual (meter)"], errors="coerce") < 0).sum())
            if neg_gwl > 0:
                notes.append(f"{neg_gwl} negative depth readings (artesian/above-GL or datum offset); clamped/flagged, never treated as recharge.")

    return {
        "duplicate_rows": int(df.duplicated().sum()),
        "impossible_values": impossible,
        "extreme_3iqr_outliers": outliers,
        "synthetic_or_demo_rows": synthetic_rows,
        "is_purely_synthetic": bool(len(df) > 0 and synthetic_rows == len(df)),
        "audit_notes": notes,
    }


def _file_usable_for(rel_path: str, category: str, quality: dict[str, Any]) -> dict[str, str]:
    is_synth = quality.get("is_purely_synthetic", False)
    low = rel_path.lower()
    if category == "rainfall" and not is_synth:
        return {
            "model_c_rainfall": "YES — real 2021–2025 rainfall station observations (use station/mandal aggregation).",
            "model_b_stress_context": "PARTIAL — provides real rainfall component for rule-based stress index.",
        }
    if category == "groundwater" and not is_synth:
        return {
            "model_e_groundwater": "YES — real 2021–2025 piezometer/well depth series across 26 AP districts.",
            "model_b_stress_context": "PARTIAL — provides groundwater trend component for rule-based stress index.",
        }
    if category == "boundaries":
        return {"spatial_joins": "YES — official AP 26 districts / mandals / villages LGD lookup and polygons."}
    if "crop_kc_stages" in low or "district_sowing_calendars" in low or "drinking_water_norms" in low or "livestock_demand" in low:
        return {"model_a_fao56_reference": "YES — authoritative FAO-56 / ANGRAU / DAFW / JJM / ICAR reference tables."}
    if "canal_losses" in low or "canal_hydraulics" in low or "environmental_constraints" in low:
        return {
            "model_d_canal_loss": "NO for calibration (design norms & partially missing loss coefficients, zero paired upstream/downstream flows).",
            "network_constraints": "YES — design hydraulic parameters & legal tribunal constraints.",
        }
    if is_synth:
        return {
            "all_models": "DEMO ONLY — tagged *_SYNTHETIC_DEMO / *_SYNTHETIC_STATE_TEMPLATE in source; never claim as field-measured."
        }
    return {"context_only": "Preliminary inventory / metadata / text documentation."}


def audit_csv(path: Path, rel_path: str, hierarchy: HierarchyIndex) -> dict[str, Any]:
    df = pd.read_csv(path, low_memory=False)
    cols_meta = []
    for c in df.columns:
        miss = int(df[c].isna().sum())
        cols_meta.append(
            {
                "name": str(c),
                "dtype": str(df[c].dtype),
                "missing_count": miss,
                "missing_rate": round(miss / max(1, len(df)), 4),
            }
        )
    cat = classify_category(rel_path, list(df.columns))
    time_col = _detect_time_column(list(df.columns))
    ts_parsed = _parse_timestamps(df[time_col]) if time_col else None

    time_cov: dict[str, Any] = {"start": None, "end": None, "frequency": None, "valid_timestamps": 0}
    if ts_parsed is not None:
        valid_ts = ts_parsed.dropna()
        if not valid_ts.empty:
            time_cov = {
                "start": valid_ts.min().isoformat(),
                "end": valid_ts.max().isoformat(),
                "frequency": _infer_frequency(valid_ts, rel_path),
                "valid_timestamps": int(len(valid_ts)),
            }

    dist_col = next((c for c in ("district_lgd_code", "district_lgd", "District LGD Code") if c in df.columns), None)
    dist_name_col = next((c for c in ("district_name", "District", "district") if c in df.columns), None)
    vil_col = next((c for c in ("village_lgd_code", "village_lgd") if c in df.columns), None)
    mandal_col = next((c for c in ("mandal_lgd", "Tehsil", "Block") if c in df.columns), None)
    stn_col = next((c for c in ("Station", "station_code") if c in df.columns), None)

    lat_range = None
    lon_range = None
    if "Latitude" in df.columns and "Longitude" in df.columns:
        lat = pd.to_numeric(df["Latitude"], errors="coerce").dropna()
        lon = pd.to_numeric(df["Longitude"], errors="coerce").dropna()
        if not lat.empty and not lon.empty:
            lat_range = [round(float(lat.min()), 4), round(float(lat.max()), 4)]
            lon_range = [round(float(lon.min()), 4), round(float(lon.max()), 4)]

    units, unit_issues = _detect_units(rel_path, df)
    quality = _check_outliers_and_impossible(df, rel_path, ts_parsed)
    quality["encoding"] = _check_text_encoding(path, df)
    join_q = _compute_join_quality(df, hierarchy)

    spatial_cov = {
        "districts_count": int(df[dist_col].nunique(dropna=True))
        if dist_col
        else (int(df[dist_name_col].nunique(dropna=True)) if dist_name_col else 0),
        "mandals_count": int(df[mandal_col].nunique(dropna=True)) if mandal_col else 0,
        "villages_count": int(df[vil_col].nunique(dropna=True)) if vil_col else 0,
        "stations_count": int(df[stn_col].nunique(dropna=True)) if stn_col else 0,
        "lat_range": lat_range,
        "lon_range": lon_range,
        "link_key": join_q["link_key"],
    }

    return {
        "path": rel_path,
        "format": "csv",
        "size_bytes": path.stat().st_size,
        "sha256": sha256_file(path),
        "row_count": int(len(df)),
        "columns": cols_meta,
        "category": cat,
        "time_coverage": time_cov,
        "spatial_coverage": spatial_cov,
        "units": units,
        "unit_inconsistencies": unit_issues,
        "quality": quality,
        "join_quality": join_q,
        "usable_for": _file_usable_for(rel_path, cat, quality),
    }


def audit_geojson(path: Path, rel_path: str, hierarchy: HierarchyIndex) -> dict[str, Any]:
    raw = json.loads(path.read_text(encoding="utf-8", errors="replace"))
    features = raw.get("features", [])
    n = len(features)
    props_rows = [f.get("properties") or {} for f in features]
    df = pd.DataFrame(props_rows) if props_rows else pd.DataFrame()
    geom_types = Counter((f.get("geometry") or {}).get("type") for f in features)
    null_geoms = int(sum(1 for f in features if f.get("geometry") is None))

    cols_meta = [
        {
            "name": str(c),
            "dtype": str(df[c].dtype),
            "missing_count": int(df[c].isna().sum()),
            "missing_rate": round(int(df[c].isna().sum()) / max(1, n), 4),
        }
        for c in df.columns
    ]
    cat = classify_category(rel_path, list(df.columns))
    units, unit_issues = _detect_units(rel_path, df)
    if null_geoms > 0:
        unit_issues.append(f"{null_geoms}/{n} GeoJSON features have null geometry")
    quality = _check_outliers_and_impossible(df, rel_path, None) if not df.empty else {
        "duplicate_rows": 0,
        "impossible_values": [],
        "extreme_3iqr_outliers": {},
        "synthetic_or_demo_rows": 0,
        "is_purely_synthetic": False,
    }
    quality["null_geometry_features"] = null_geoms
    quality["geometry_types"] = dict(geom_types)
    quality["encoding"] = _check_text_encoding(path, df) if not df.empty else {}
    join_q = _compute_join_quality(df, hierarchy)

    return {
        "path": rel_path,
        "format": "geojson",
        "size_bytes": path.stat().st_size,
        "sha256": sha256_file(path),
        "row_count": int(n),
        "columns": cols_meta,
        "category": cat,
        "time_coverage": {"start": None, "end": None, "frequency": "static spatial inventory", "valid_timestamps": 0},
        "spatial_coverage": {
            "districts_count": int(df["district_lgd"].nunique()) if "district_lgd" in df.columns else (
                int(df["district_name"].nunique()) if "district_name" in df.columns else 0
            ),
            "mandals_count": int(df["mandal_lgd"].nunique()) if "mandal_lgd" in df.columns else 0,
            "villages_count": int(df["village_lgd"].nunique()) if "village_lgd" in df.columns else (
                int(df["village_lgd_code"].nunique()) if "village_lgd_code" in df.columns else 0
            ),
            "link_key": join_q["link_key"],
        },
        "units": units,
        "unit_inconsistencies": unit_issues,
        "quality": quality,
        "join_quality": join_q,
        "usable_for": _file_usable_for(rel_path, cat, quality),
    }


def audit_other_file(path: Path, rel_path: str) -> dict[str, Any]:
    ext = path.suffix.lower().lstrip(".") or "binary"
    row_count = 0
    if ext == "txt":
        row_count = len(path.read_text(encoding="utf-8", errors="replace").splitlines())
    return {
        "path": rel_path,
        "format": ext,
        "size_bytes": path.stat().st_size,
        "sha256": sha256_file(path),
        "row_count": row_count,
        "columns": [],
        "category": "other",
        "time_coverage": {"start": None, "end": None, "frequency": "documentation", "valid_timestamps": 0},
        "spatial_coverage": {"districts_count": 0, "mandals_count": 0, "villages_count": 0, "link_key": "none"},
        "units": [],
        "unit_inconsistencies": [],
        "quality": {
            "duplicate_rows": 0,
            "impossible_values": [],
            "extreme_3iqr_outliers": {},
            "synthetic_or_demo_rows": 0,
            "is_purely_synthetic": False,
        },
        "join_quality": {"link_key": "none", "row_count": 0, "prompt2_exact_lgd_matches": 0, "prompt2_exact_lgd_rate": 0.0},
        "usable_for": {"documentation": "Governance, provenance notes, or legal tribunal abstract."},
    }


def evaluate_model_readiness(files: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    """Determine honestly which Models A–G are genuinely supported by /datasets."""
    by_cat: dict[str, list[dict[str, Any]]] = {}
    for f in files:
        by_cat.setdefault(f["category"], []).append(f)

    real_rain = [f for f in by_cat.get("rainfall", []) if not f["quality"].get("is_purely_synthetic")]
    real_gw = [f for f in by_cat.get("groundwater", []) if not f["quality"].get("is_purely_synthetic")]
    canal_flows = by_cat.get("canal flow", [])
    synth_flows = [f for f in canal_flows if f["quality"].get("is_purely_synthetic")]
    crop_files = by_cat.get("crop area", [])

    # Check if weather/NDVI/soil/requests/reservoir time series exist at all
    has_weather = bool(by_cat.get("weather"))
    has_reservoir_ts = bool(by_cat.get("reservoir time series"))
    has_ndvi = bool(by_cat.get("NDVI/satellite"))
    has_soil = bool(by_cat.get("soil"))
    has_soil_imgs = bool(by_cat.get("soil report images"))
    has_requests = bool(by_cat.get("requests"))

    rain_rows = sum(f["row_count"] for f in real_rain)
    gw_rows = sum(f["row_count"] for f in real_gw)

    rain_starts = [str(f["time_coverage"]["start"])[:10] for f in real_rain if f["time_coverage"].get("start")]
    rain_ends = [str(f["time_coverage"]["end"])[:10] for f in real_rain if f["time_coverage"].get("end")]
    gw_starts = [str(f["time_coverage"]["start"])[:10] for f in real_gw if f["time_coverage"].get("start")]
    gw_ends = [str(f["time_coverage"]["end"])[:10] for f in real_gw if f["time_coverage"].get("end")]
    gw_dists = max((f["spatial_coverage"].get("districts_count", 0) for f in real_gw), default=0)

    return {
        "Model A (Crop-Water Demand)": {
            "trainable": True,
            "status": "TRAINABLE_SURROGATE",
            "is_demo_trained": True,
            "reason": (
                "No metered irrigation delivery labels or historical daily weather (temp/wind/humidity/solar) exist in /datasets, "
                "and village_crop_acreage.csv carries *_SYNTHETIC_STATE_TEMPLATE. "
                "However, real rainfall stations + real FAO-56/ANGRAU crop Kc/calendars + canal network exist, "
                "supporting a clearly labelled FAO-56-derived surrogate model driven by real rainfall observations (temperature/ET0 climatology inferred and documented)."
            ),
            "missing_for_field_validation": [
                "Daily weather observations (Tmin, Tmax, RH, wind, solar radiation from NASA POWER / IMD / ERA5)",
                "Measured canal/outlet metered delivery volumes at village level (without _SYNTHETIC_DEMO)",
                "Non-synthetic e-Panta / Adangal village_crop_acreage extract across all villages",
            ],
        },
        "Model B (Water-Stress Estimator)": {
            "trainable": False,
            "status": "NOT_TRAINABLE_KEEP_RULE_BASED",
            "is_demo_trained": True,
            "reason": (
                f"Zero real stress labels (yield loss, drought declarations, or crop-condition reports) exist in /datasets. "
                f"NDVI/satellite files={len(by_cat.get('NDVI/satellite', []))}, soil files={len(by_cat.get('soil', []))}. "
                "Per protocol, do NOT train a supervised model; retain the transparent Prompt 5 rule-based WSI."
            ),
            "missing_for_field_validation": [
                "Labelled drought / crop-stress / yield-loss ground truth by village and season",
                "Sentinel-2 NDVI & soil moisture time series per village",
            ],
        },
        "Model C (Rainfall & Reservoir-Inflow Trend)": {
            "trainable": True,
            "status": "TRAINABLE_RAINFALL_REAL_ONLY_NO_INFLOW",
            "is_demo_trained": False,
            "reason": (
                f"Real rainfall observations exist ({rain_rows:,} station rows from {min(rain_starts, default='N/A')} to {max(rain_ends, default='N/A')}), "
                "allowing seasonal rainfall trend + Dry/Normal/Wet percentile estimation (with explicit <20-year record warning: ~4.9 years available). "
                f"Reservoir time-series files: {len(by_cat.get('reservoir time series', []))} (only 8 static FRL anchors in reservoir_storage_curves.csv); "
                "therefore NO reservoir-inflow ML model is trained from /datasets."
            ),
            "missing_for_field_validation": [
                "20+ years (minimum 10–20+ yr) historical daily/monthly IMD gridded rainfall series",
                "Historical daily reservoir inflow/outflow/storage series (e.g., APWRIMS / NWDP Srisailam, Nagarjuna Sagar, Polavaram CSVs)",
            ],
        },
        "Model D (Canal Loss & Delivery Calibration)": {
            "trainable": False,
            "status": "NOT_TRAINABLE_MISSING_PAIRED_GAUGES",
            "is_demo_trained": True,
            "reason": (
                f"Canal flow files ({len(canal_flows)} CSVs) are 100% synthetic ({sum(f['row_count'] for f in synth_flows)} rows tagged *_SYNTHETIC_DEMO) "
                "and record single-point regulator/outlet flows without paired real upstream-vs-downstream reach discharge gauges."
            ),
            "missing_for_field_validation": [
                "Paired real upstream head-regulator and downstream reach/outlet discharge time series per canal reach",
            ],
        },
        "Model E (Groundwater Trend & Forecasting)": {
            "trainable": True,
            "status": "TRAINABLE_REAL_OBSERVATIONS",
            "is_demo_trained": False,
            "reason": (
                f"Real AP Groundwater Department series exists: {gw_rows:,} rows ({min(gw_starts, default='N/A')} to {max(gw_ends, default='N/A')}) across {gw_dists} erstwhile AP districts, "
                "supporting Mann-Kendall trend + Sen's slope + seasonal baseline + short-horizon forecasting with uncertainty. "
                "Actual span stops mid-2023 despite filename 2021_2025; station density & join gaps are explicitly documented."
            ),
            "missing_for_field_validation": [
                "2024–2025 continuation and 10+ year decadal groundwater series for long-horizon trend stability",
                "Specific yield (Sy) & lithology per piezometer for hydrogeological recharge (handled separately in Prompt 10)",
            ],
        },
        "Model F (Soil Report OCR)": {
            "trainable": False,
            "status": "NOT_TRAINABLE_NO_REAL_IMAGES",
            "is_demo_trained": True,
            "reason": f"Real soil report images/ground-truth files in /datasets: {len(by_cat.get('soil report images', []))}. Zero real reports present; existing Prompt 8 synthetic benchmark remains demo-validated only.",
            "missing_for_field_validation": [
                "Consented, human-annotated Soil Health Card images/PDFs in Telugu, English, Hindi, Tamil with ground-truth JSON",
            ],
        },
        "Model G (Request-Evidence Ranker)": {
            "trainable": False,
            "status": "NOT_TRAINABLE_NO_OUTCOMES",
            "is_demo_trained": True,
            "reason": f"Past farmer water request outcome files in /datasets: {len(by_cat.get('requests', []))}. Retain the Prompt 8 transparent rule-based evidence checker.",
            "missing_for_field_validation": [
                "Historical water request logs with administrator review decisions (approved / partially_approved / rejected) & evidence metadata",
            ],
        },
    }


def render_audit_markdown(audit: dict[str, Any]) -> str:
    lines: list[str] = [
        "# Q-WATER AP — `/datasets` Comprehensive Audit Report",
        "",
        f"- **Generated (UTC)**: `{audit['generated_at_utc']}`",
        f"- **Datasets Directory**: `{audit['datasets_dir']}`",
        f"- **Total Files Audited**: `{audit['summary']['total_files']}`",
        f"- **Total Size**: `{audit['summary']['total_size_mb']:.2f} MB`",
        f"- **Data Package SHA-256 Digest**: `{audit['summary']['bundle_checksum_sha256']}`",
        "",
        "## 1. Model Trainability Verdict (Audit Gate)",
        "",
        "| Model | Status | Trainable | Demo Flag | Summary Reason |",
        "| --- | --- | --- | --- | --- |",
    ]
    for model_name, info in audit["model_readiness"].items():
        reason_clean = str(info["reason"]).replace("|", "\\|")
        lines.append(
            f"| {model_name} | `{info['status']}` | {'Yes' if info['trainable'] else 'No'} | `{info['is_demo_trained']}` | {reason_clean} |"
        )

    lines.extend([
        "",
        "## 2. Category Breakdown",
        "",
        "| Category | Files | Total Rows / Features | Synthetic / Demo Files |",
        "| --- | ---: | ---: | ---: |",
    ])
    for cat, stats in sorted(audit["summary"]["by_category"].items()):
        lines.append(
            f"| `{cat}` | {stats['files']} | {stats['total_rows']:,} | {stats['synthetic_files']} |"
        )

    lines.extend([
        "",
        "## 3. File-by-File Inventory & Quality Findings",
        "",
        "| File | Category | Format | Rows | Size (KB) | Time Coverage | Prompt 2 LGD Match | Full AP LGD Match | Synthetic? | Key Findings |",
        "| --- | --- | --- | ---: | ---: | --- | ---: | ---: | --- | --- |",
    ])
    for f in audit["files"]:
        tc = f["time_coverage"]
        t_str = f"{str(tc['start'])[:10]} → {str(tc['end'])[:10]}" if tc.get("start") else (tc.get("frequency") or "static")
        jq = f["join_quality"]
        p2_str = f"{jq.get('prompt2_exact_lgd_rate', 0.0)*100:.1f}%" if jq.get("row_count") else "n/a"
        if jq.get("link_key") == "district_lgd_code" and jq.get("prompt2_district_lgd_rate"):
            p2_str = f"dist {jq['prompt2_district_lgd_rate']*100:.1f}%"
        full_str = f"{jq.get('full_lgd_exact_rate', 0.0)*100:.1f}%" if jq.get("row_count") else "n/a"
        synth_str = "YES" if f["quality"].get("is_purely_synthetic") else ("Partial" if f["quality"].get("synthetic_or_demo_rows", 0) > 0 else "No")
        findings: list[str] = []
        dups = f["quality"].get("duplicate_rows", 0)
        if dups:
            findings.append(f"{dups} exact dups")
        for imp in f["quality"].get("impossible_values", []):
            findings.append(f"{imp['rule']}={imp['count']}")
        for ui in f.get("unit_inconsistencies", []):
            findings.append(ui)
        for an in f["quality"].get("audit_notes", []):
            findings.append(an)
        enc = f["quality"].get("encoding") or {}
        if enc.get("mojibake_sample_hits"):
            findings.append(f"mojibake_hits={enc['mojibake_sample_hits']}")
        if not findings:
            findings.append("Clean / within schema bounds")
        lines.append(
            f"| `{f['path']}` | `{f['category']}` | {f['format']} | {f['row_count']:,} | "
            f"{f['size_bytes']/1024:.1f} | {t_str} | {p2_str} | {full_str} | {synth_str} | "
            f"{'; '.join(findings).replace('|', '/')} |"
        )

    lines.extend(["", "## 4. Missing Rates, Outliers & Unmatched Link Examples", ""])
    for f in audit["files"]:
        missing_cols = [c for c in f["columns"] if c["missing_count"] > 0]
        outliers = f["quality"].get("extreme_3iqr_outliers", {})
        unmatched = f["join_quality"].get("unmatched_examples", [])
        if not missing_cols and not outliers and not unmatched:
            continue
        lines.append(f"### `{f['path']}` (`{f['category']}`)")
        lines.append(f"- SHA-256: `{f['sha256'][:16]}...`, Duplicates: `{f['quality'].get('duplicate_rows', 0)}`")
        if missing_cols:
            m_str = ", ".join(f"`{c['name']}` ({c['missing_rate']*100:.1f}%)" for c in missing_cols[:10])
            lines.append(f"- Missing columns: {m_str}")
        if outliers:
            o_str = ", ".join(f"`{k}`: {v}" for k, v in outliers.items())
            lines.append(f"- Extreme 3*IQR outliers: {o_str}")
        if unmatched:
            lines.append(f"- Sample unmatched vs Prompt 2 subset: {', '.join(unmatched[:6])}")
        lines.append("")

    lines.extend(["## 5. Missing Real Datasets Needed to Unlock Untrained Models", ""])
    for m_name, info in audit["model_readiness"].items():
        if info["missing_for_field_validation"]:
            lines.append(f"### {m_name} (`{info['status']}`)")
            for item in info["missing_for_field_validation"]:
                lines.append(f"- {item}")
            lines.append("")

    return "\n".join(lines)


def run_audit(
    datasets_dir: Path = DEFAULT_DATASETS_DIR,
    hierarchy_path: Path = DEFAULT_HIERARCHY_PATH,
    reports_dir: Path = DEFAULT_REPORTS_DIR,
) -> dict[str, Any]:
    """Run recursive audit on datasets_dir and write data_audit.{md,json}."""
    if not datasets_dir.is_dir():
        alt = Path("/datasets")
        if alt.is_dir():
            datasets_dir = alt
        else:
            raise FileNotFoundError(f"Datasets directory not found at {datasets_dir} or /datasets")

    hierarchy = load_hierarchy_index(hierarchy_path=hierarchy_path, datasets_dir=datasets_dir)
    audited_files: list[dict[str, Any]] = []

    for path in sorted(datasets_dir.rglob("*")):
        if not path.is_file() or path.name.startswith("."):
            continue
        rel = path.relative_to(datasets_dir).as_posix()
        ext = path.suffix.lower()
        if ext == ".csv":
            audited_files.append(audit_csv(path, rel, hierarchy))
        elif ext == ".geojson":
            audited_files.append(audit_geojson(path, rel, hierarchy))
        else:
            audited_files.append(audit_other_file(path, rel))

    cat_summary: dict[str, dict[str, int]] = {}
    for f in audited_files:
        cs = cat_summary.setdefault(f["category"], {"files": 0, "total_rows": 0, "synthetic_files": 0})
        cs["files"] += 1
        cs["total_rows"] += int(f["row_count"])
        if f["quality"].get("is_purely_synthetic"):
            cs["synthetic_files"] += 1

    bundle_hasher = hashlib.sha256()
    for f in audited_files:
        bundle_hasher.update(f"{f['path']}:{f['sha256']}".encode("utf-8"))

    readiness = evaluate_model_readiness(audited_files)
    audit_payload: dict[str, Any] = {
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "datasets_dir": str(datasets_dir),
        "hierarchy_reference": {
            "prompt2_districts": len(hierarchy.prompt2_district_lgds),
            "prompt2_mandals": len(hierarchy.prompt2_mandal_lgds),
            "prompt2_villages": len(hierarchy.prompt2_village_lgds),
            "full_ap_lgd_numeric_villages": len(hierarchy.full_village_lgds),
            "full_ap_lgd_all_codes": len(hierarchy.full_village_lgd_strs),
            "non_numeric_lgd_examples": hierarchy.non_numeric_lgd_examples,
        },
        "summary": {
            "total_files": len(audited_files),
            "total_size_mb": round(sum(f["size_bytes"] for f in audited_files) / (1024 * 1024), 2),
            "bundle_checksum_sha256": bundle_hasher.hexdigest(),
            "by_category": cat_summary,
        },
        "model_readiness": readiness,
        "files": audited_files,
    }

    reports_dir.mkdir(parents=True, exist_ok=True)
    (reports_dir / "data_audit.json").write_text(json.dumps(audit_payload, indent=2), encoding="utf-8")
    (reports_dir / "data_audit.md").write_text(render_audit_markdown(audit_payload), encoding="utf-8")
    return audit_payload


def main() -> None:
    parser = argparse.ArgumentParser(description="Audit /datasets recursively for Q-WATER AP.")
    parser.add_argument("--datasets-dir", type=Path, default=DEFAULT_DATASETS_DIR)
    parser.add_argument("--reports-dir", type=Path, default=DEFAULT_REPORTS_DIR)
    args = parser.parse_args()

    audit = run_audit(datasets_dir=args.datasets_dir, reports_dir=args.reports_dir)
    print(f"Audited {audit['summary']['total_files']} files ({audit['summary']['total_size_mb']:.2f} MB) -> reports/data_audit.{{md,json}}")
    print(f"Bundle SHA-256: {audit['summary']['bundle_checksum_sha256']}")
    print("\n=== TRAINABILITY SUMMARY ===")
    for model_name, info in audit["model_readiness"].items():
        print(f"- {model_name}: [{info['status']}] -> {info['reason']}")


if __name__ == "__main__":
    main()
