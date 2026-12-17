"""Spatial join utilities: LGD lookup, AP 13->26 district polygon mapping, fuzzy matching & unmatched export."""

from __future__ import annotations

import difflib
import json
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import pandas as pd
from shapely.geometry import MultiPolygon, Point, Polygon, shape
from shapely.prepared import PreparedGeometry, prep

REPO_ROOT = Path(__file__).resolve().parents[3]
DEFAULT_DATASETS_DIR = REPO_ROOT / "datasets"
DEFAULT_HIERARCHY_PATH = REPO_ROOT / "frontend" / "public" / "data" / "hierarchy.json"
DEFAULT_REPORTS_DIR = REPO_ROOT / "reports"

# Canonical AP district name -> Prompt 2 district_lgd_code
DISTRICT_NAME_ALIASES: dict[str, int] = {
    "anantapur": 502,
    "ananthapuramu": 502,
    "chittoor": 503,
    "ysr kadapa": 504,
    "ysr": 504,
    "cuddapah": 504,
    "east godavari": 505,
    "guntur": 506,
    "krishna": 510,
    "kurnool": 511,
    "spsr nellore": 515,
    "nellore": 515,
    "sri potti sriramulu nellore": 515,
    "prakasam": 517,
    "srikakulam": 519,
    "visakhapatnam": 520,
    "vizianagaram": 521,
    "west godavari": 523,
    "parvathipuram manyam": 743,
    "anakapalli": 744,
    "alluri sitharama raju": 745,
    "kakinada": 746,
    "dr br ambedkar konaseema": 747,
    "konaseema": 747,
    "eluru": 748,
    "ntr": 749,
    "bapatla": 750,
    "palnadu": 751,
    "tirupati": 752,
    "annamayya": 753,
    "sri sathya sai": 754,
    "nandyal": 755,
}

# Dataset district_lgd (542..554 / 742..755) or old 502..523 -> canonical Prompt 2 LGD
PII_STRIP_COLUMNS = {"full_name", "mobile", "phone", "email", "farmer_name", "aadhaar", "ip_address"}


def _norm_text(val: Any) -> str:
    if val is None or (isinstance(val, float) and pd.isna(val)):
        return ""
    s = re.sub(r"[^a-z0-9]+", " ", str(val).strip().lower())
    return re.sub(r"\s+", " ", s).strip()


def _norm_station_as_village(val: Any) -> str:
    if val is None or (isinstance(val, float) and pd.isna(val)):
        return ""
    s = str(val).strip()
    s = re.sub(r"\([^)]*\)", " ", s)
    s = re.sub(r"[-_\s]+(gw|pz|ob|dwlr|\d+)(?:[-_\s]+(gw|pz|\d+))?$", "", s, flags=re.I)
    s = re.sub(r"\b(rain|lock|srg|revenue|project|dam|reservoir|barrage|mandal)\b", " ", s, flags=re.I)
    return _norm_text(s)


def canonicalize_district_lgd(raw_code: Any, raw_name: Any = None) -> int | None:
    """Resolve raw district name or code (13-erstwhile or 26-district census code) to Prompt 2 district LGD."""
    if raw_name is not None and not (isinstance(raw_name, float) and pd.isna(raw_name)):
        norm = _norm_text(raw_name)
        if norm in DISTRICT_NAME_ALIASES:
            return DISTRICT_NAME_ALIASES[norm]
        close = difflib.get_close_matches(norm, list(DISTRICT_NAME_ALIASES.keys()), n=1, cutoff=0.82)
        if close:
            return DISTRICT_NAME_ALIASES[close[0]]
    if raw_code is not None and not (isinstance(raw_code, float) and pd.isna(raw_code)):
        s = str(raw_code).strip()
        if re.fullmatch(r"\d+", s):
            c = int(s)
            if c in set(DISTRICT_NAME_ALIASES.values()):
                return c
    return None


@dataclass
class DistrictPolygonLookup:
    polygons: list[tuple[int, str, PreparedGeometry]]

    def resolve_point(self, lat: float, lon: float) -> tuple[int, str] | None:
        pt = Point(lon, lat)
        for lgd, name, pgeom in self.polygons:
            if pgeom.contains(pt):
                return lgd, name
        return None


def load_district_polygons(datasets_dir: Path = DEFAULT_DATASETS_DIR) -> DistrictPolygonLookup:
    path = datasets_dir / "districts.geojson"
    if not path.is_file():
        return DistrictPolygonLookup(polygons=[])
    raw = json.loads(path.read_text(encoding="utf-8", errors="replace"))
    polys: list[tuple[int, str, PreparedGeometry]] = []
    for feat in raw.get("features", []):
        props = feat.get("properties") or {}
        d_name = str(props.get("district") or "").strip()
        d_code = canonicalize_district_lgd(props.get("district_lgd"), d_name)
        geom_obj = feat.get("geometry")
        if d_code is None or geom_obj is None:
            continue
        shp = shape(geom_obj)
        if isinstance(shp, (Polygon, MultiPolygon)):
            polys.append((d_code, d_name, prep(shp)))
    return DistrictPolygonLookup(polygons=polys)


@dataclass
class VillageLookup:
    prompt2_lgds: set[int]
    full_lgd_to_info: dict[int, dict[str, Any]]
    district_name_to_lgd: dict[tuple[int, str], int]
    global_name_to_lgd: dict[str, int]
    district_lookup: DistrictPolygonLookup


def load_village_lookup(
    *,
    hierarchy_path: Path = DEFAULT_HIERARCHY_PATH,
    datasets_dir: Path = DEFAULT_DATASETS_DIR,
) -> VillageLookup:
    p2_lgds: set[int] = set()
    full_info: dict[int, dict[str, Any]] = {}
    dist_name_map: dict[tuple[int, str], int] = {}
    global_name_map: dict[str, int] = {}

    if hierarchy_path.is_file():
        data = json.loads(hierarchy_path.read_text(encoding="utf-8"))
        for dist in data.get("state", {}).get("districts", []):
            d_lgd = int(dist["lgdCode"])
            for mandal in dist.get("mandals", []):
                m_lgd = int(mandal["lgdCode"])
                for v in mandal.get("villages", []):
                    v_lgd = int(v["lgdCode"])
                    v_en = str((v.get("name") or {}).get("en") or "")
                    p2_lgds.add(v_lgd)
                    full_info[v_lgd] = {
                        "village_lgd_code": v_lgd,
                        "village_name": v_en,
                        "mandal_lgd_code": m_lgd,
                        "district_lgd_code": d_lgd,
                        "in_prompt2": True,
                    }
                    norm = _norm_text(v_en)
                    if norm:
                        dist_name_map.setdefault((d_lgd, norm), v_lgd)
                        global_name_map.setdefault(norm, v_lgd)

    lgd_csv = datasets_dir / "village_lgd_mapping.csv"
    if lgd_csv.is_file():
        df = pd.read_csv(
            lgd_csv,
            usecols=["district", "district_lgd", "mandal", "mandal_lgd", "village_name", "village_lgd"],
            low_memory=False,
        )
        for row in df.itertuples(index=False):
            raw_v = str(row.village_lgd).strip() if pd.notna(row.village_lgd) else ""
            if not re.fullmatch(r"\d+", raw_v):
                continue
            v_lgd = int(raw_v)
            d_lgd = canonicalize_district_lgd(row.district_lgd, row.district) or 0
            raw_m = str(row.mandal_lgd).strip() if pd.notna(row.mandal_lgd) else ""
            m_lgd = int(raw_m) if re.fullmatch(r"\d+", raw_m) else 0
            v_name = str(row.village_name) if pd.notna(row.village_name) else ""
            if v_lgd not in full_info:
                full_info[v_lgd] = {
                    "village_lgd_code": v_lgd,
                    "village_name": v_name,
                    "mandal_lgd_code": m_lgd,
                    "district_lgd_code": d_lgd,
                    "in_prompt2": False,
                }
            norm = _norm_text(v_name)
            if norm and d_lgd:
                dist_name_map.setdefault((d_lgd, norm), v_lgd)
            if norm:
                global_name_map.setdefault(norm, v_lgd)

    return VillageLookup(
        prompt2_lgds=p2_lgds,
        full_lgd_to_info=full_info,
        district_name_to_lgd=dist_name_map,
        global_name_to_lgd=global_name_map,
        district_lookup=load_district_polygons(datasets_dir),
    )


def strip_pii_columns(df: pd.DataFrame) -> pd.DataFrame:
    """Ensure personal identifiers are never exported to /reports artifacts."""
    drop_cols = [c for c in df.columns if c.lower() in PII_STRIP_COLUMNS]
    return df.drop(columns=drop_cols) if drop_cols else df


def join_station_locations(
    df: pd.DataFrame,
    lookup: VillageLookup,
    *,
    dataset_tag: str,
    reports_dir: Path = DEFAULT_REPORTS_DIR,
) -> tuple[pd.DataFrame, dict[str, int]]:
    """Assign canonical 26-district LGD codes via point-in-polygon + alias map, plus village LGD where matched."""
    work = df.copy()
    poly_cache: dict[tuple[float, float], tuple[int, str] | None] = {}
    canonical_dists: list[int | None] = []
    matched_villages: list[int | None] = []
    match_methods: list[str] = []
    ambiguous_rows: list[dict[str, Any]] = []

    lat_col = "Latitude" if "Latitude" in work.columns else ("latitude" if "latitude" in work.columns else None)
    lon_col = "Longitude" if "Longitude" in work.columns else ("longitude" if "longitude" in work.columns else None)
    dist_code_col = next((c for c in ("District LGD Code", "district_lgd_code", "district_lgd") if c in work.columns), None)
    dist_name_col = next((c for c in ("District", "district_name", "district") if c in work.columns), None)
    vil_col = next((c for c in ("village_lgd_code", "village_lgd", "Village") if c in work.columns), None)
    stn_col = next((c for c in ("Station", "station") if c in work.columns), None)

    dist_names_by_dist: dict[int, list[str]] = {}
    for d_lgd, v_norm in lookup.district_name_to_lgd:
        dist_names_by_dist.setdefault(d_lgd, []).append(v_norm)

    # Memoize normalized name lookups per district for speed across 45k+ rows
    fuzzy_cache: dict[tuple[int, str], tuple[int | None, str, list[str]]] = {}

    def _match_in_dist(d_code: int | None, norm_key: str, *, allow_fuzzy: bool) -> tuple[int | None, str, list[str]]:
        if not norm_key or d_code is None:
            return None, "unmatched_village", []
        if (d_code, norm_key) in lookup.district_name_to_lgd:
            return lookup.district_name_to_lgd[(d_code, norm_key)], "exact_name_in_district", []
        if not allow_fuzzy:
            return None, "unmatched_village", []
        ck = (d_code, norm_key)
        if ck not in fuzzy_cache:
            cands = difflib.get_close_matches(norm_key, dist_names_by_dist.get(d_code, []), n=2, cutoff=0.90)
            if len(cands) == 1:
                fuzzy_cache[ck] = (lookup.district_name_to_lgd[(d_code, cands[0])], "fuzzy_name_in_district", [])
            elif len(cands) >= 2:
                # If exact prefix or clear separation (>0.08 gap), accept top match; else mark ambiguous
                s1 = difflib.SequenceMatcher(None, norm_key, cands[0]).ratio()
                s2 = difflib.SequenceMatcher(None, norm_key, cands[1]).ratio()
                if s1 - s2 >= 0.08:
                    fuzzy_cache[ck] = (lookup.district_name_to_lgd[(d_code, cands[0])], "fuzzy_name_in_district", [])
                else:
                    fuzzy_cache[ck] = (None, "ambiguous_village", cands)
            else:
                fuzzy_cache[ck] = (None, "unmatched_village", [])
        return fuzzy_cache[ck]

    for idx, row in work.iterrows():
        lat_val = float(row[lat_col]) if lat_col and pd.notna(row[lat_col]) else None
        lon_val = float(row[lon_col]) if lon_col and pd.notna(row[lon_col]) else None

        # 1) Spatial point-in-polygon resolves exact 26-district LGD when GPS is valid
        resolved_d: int | None = None
        if lat_val is not None and lon_val is not None:
            key_pt = (round(lat_val, 4), round(lon_val, 4))
            if key_pt not in poly_cache:
                poly_cache[key_pt] = lookup.district_lookup.resolve_point(lat_val, lon_val)
            if poly_cache[key_pt] is not None:
                resolved_d = poly_cache[key_pt][0]  # type: ignore[index]

        # 2) Fallback to name/alias crosswalk
        if resolved_d is None:
            resolved_d = canonicalize_district_lgd(
                row[dist_code_col] if dist_code_col else None,
                row[dist_name_col] if dist_name_col else None,
            )
        canonical_dists.append(resolved_d)

        # 3) Village LGD lookup -> exact/fuzzy Village name -> Station-stem fallback inside district
        v_lgd_matched: int | None = None
        method = "unmatched_village"
        raw_v = str(row[vil_col]).strip() if (vil_col is not None and pd.notna(row[vil_col])) else ""
        if re.fullmatch(r"\d+", raw_v):
            v_cand = int(raw_v)
            if v_cand in lookup.full_lgd_to_info:
                v_lgd_matched = v_cand
                method = "exact_lgd"
        else:
            norm_v = _norm_text(raw_v) if raw_v not in {"-", "NA", "null", ""} else ""
            if norm_v:
                v_lgd_matched, method, cands = _match_in_dist(resolved_d, norm_v, allow_fuzzy=True)
                if method == "ambiguous_village":
                    ambiguous_rows.append(
                        {
                            "dataset": dataset_tag,
                            "row_index": int(idx) if isinstance(idx, (int, float)) else str(idx),
                            "raw_name": raw_v,
                            "district_lgd_code": resolved_d,
                            "candidate_1": cands[0],
                            "candidate_2": cands[1],
                        }
                    )
                    method = "unmatched_village"
            if v_lgd_matched is None and stn_col is not None and pd.notna(row[stn_col]):
                stn_norm = _norm_station_as_village(row[stn_col])
                if stn_norm:
                    v_lgd_matched, m_stn, _ = _match_in_dist(resolved_d, stn_norm, allow_fuzzy=False)
                    if v_lgd_matched is not None:
                        method = "station_name_in_district"
                    else:
                        v_lgd_matched, m_stn2, cands2 = _match_in_dist(resolved_d, stn_norm, allow_fuzzy=True)
                        if m_stn2 == "fuzzy_name_in_district":
                            method = "station_fuzzy_in_district"
                        elif m_stn2 == "ambiguous_village" and len(ambiguous_rows) < 200:
                            ambiguous_rows.append(
                                {
                                    "dataset": dataset_tag,
                                    "row_index": int(idx) if isinstance(idx, (int, float)) else str(idx),
                                    "raw_name": str(row[stn_col]),
                                    "district_lgd_code": resolved_d,
                                    "candidate_1": cands2[0],
                                    "candidate_2": cands2[1],
                                }
                            )
        matched_villages.append(v_lgd_matched)
        match_methods.append(method)

    work["district_lgd_code"] = pd.Series(canonical_dists, index=work.index).astype("Int64")
    work["matched_village_lgd"] = pd.Series(matched_villages, index=work.index).astype("Int64")
    work["village_join_method"] = match_methods

    reports_dir.mkdir(parents=True, exist_ok=True)
    if ambiguous_rows:
        pd.DataFrame(ambiguous_rows).drop_duplicates().to_csv(
            reports_dir / f"unmatched_{dataset_tag}_ambiguous_review.csv",
            index=False,
        )

    unmatched_df = strip_pii_columns(work.loc[work["village_join_method"] == "unmatched_village"].copy())
    if not unmatched_df.empty:
        # Summarize unique station/village combos cleanly rather than dumping redundant rows
        cols_keep = [
            c
            for c in ("Station", "station", "District", "district_lgd_code", "Village", "village_lgd_code", "Latitude", "Longitude")
            if c in unmatched_df.columns
        ]
        summary_unmatched = unmatched_df[cols_keep].drop_duplicates().head(500)
        summary_unmatched.to_csv(reports_dir / f"unmatched_{dataset_tag}.csv", index=False)

    stats = {
        "total_rows": len(work),
        "district_matched": int(work["district_lgd_code"].notna().sum()),
        "exact_village_lgd_or_name": int(
            work["village_join_method"].isin({"exact_lgd", "exact_name_in_district", "station_name_in_district"}).sum()
        ),
        "fuzzy_matched": int(
            work["village_join_method"].isin({"fuzzy_name_in_district", "station_fuzzy_in_district"}).sum()
        ),
        "ambiguous_flagged": len(ambiguous_rows),
        "unmatched_village_rows": int((work["village_join_method"] == "unmatched_village").sum()),
    }
    return work, stats
