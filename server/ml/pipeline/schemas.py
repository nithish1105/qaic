"""Declarative Pandera-style schema validation, unit normalization, and cleaning audit tracking."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, timezone
from typing import Any, Callable
from zoneinfo import ZoneInfo

import numpy as np
import pandas as pd

IST = ZoneInfo("Asia/Kolkata")
CUSECS_TO_CUMECS = 0.028316846592  # 1 ft^3/s in m^3/s (exact international foot)

# Prompt 5 canonical season schedules (start month, start day, weeks)
SEASON_DEFINITIONS: dict[str, tuple[int, int, int]] = {
    "kharif": (7, 1, 18),
    "rabi": (11, 15, 16),
    "zaid": (3, 1, 14),
}


def cusecs_to_cumecs(val: float) -> float:
    return float(val) * CUSECS_TO_CUMECS


def normalize_season(raw_season: str) -> list[str]:
    """Normalize Member 5 / CSV season strings onto Prompt 5 seasons cleanly (never silently dropping Perennial)."""
    s = str(raw_season).strip().lower()
    if s in {"kharif", "rabi", "zaid"}:
        return [s]
    if s == "perennial":
        return ["kharif", "rabi", "zaid"]
    raise ValueError(f"Unsupported crop season value: {raw_season!r}")


def month_to_ap_season(month: int) -> str:
    """Map calendar month (1..12) to Andhra Pradesh agricultural season."""
    if 6 <= month <= 10:
        return "kharif"
    if month >= 11 or month <= 2:
        return "rabi"
    return "zaid"


def parse_ist_to_utc(series: pd.Series, *, dayfirst: bool = False) -> pd.Series:
    """Parse timestamps consistently with Asia/Kolkata timezone normalization when naive, stored as UTC."""
    if series.empty:
        return pd.Series([], dtype="datetime64[ns, UTC]")
    try:
        parsed = pd.to_datetime(series, format="mixed", dayfirst=dayfirst, errors="coerce")
        if getattr(parsed.dt, "tz", None) is not None:
            return parsed.dt.tz_convert(timezone.utc)
        return parsed.dt.tz_localize(IST).dt.tz_convert(timezone.utc)
    except (ValueError, TypeError):
        out: list[pd.Timestamp] = []
        for raw in series:
            if pd.isna(raw) or str(raw).strip() == "":
                out.append(pd.NaT)
                continue
            val = pd.to_datetime(str(raw).strip(), format="mixed", dayfirst=dayfirst, errors="coerce")
            if pd.isna(val):
                out.append(pd.NaT)
            elif val.tzinfo is None:
                out.append(val.tz_localize(IST).tz_convert(timezone.utc))
            else:
                out.append(val.tz_convert(timezone.utc))
        return pd.Series(out, index=series.index, dtype="datetime64[ns, UTC]")


@dataclass
class CleaningCounters:
    dataset_name: str
    raw_rows: int = 0
    retained_rows: int = 0
    dropped_invalid_timestamp: int = 0
    dropped_future_timestamp: int = 0
    dropped_duplicates: int = 0
    quarantined_out_of_range: int = 0
    imputed_zero_dry_days: int = 0
    interpolated_short_gaps: int = 0
    masked_long_gaps: int = 0
    negative_flagged: int = 0
    unit_conversions: int = 0
    fuzzy_matched_rows: int = 0
    unmatched_rows: int = 0
    schema_violations: dict[str, int] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "dataset_name": self.dataset_name,
            "raw_rows": self.raw_rows,
            "retained_rows": self.retained_rows,
            "dropped_invalid_timestamp": self.dropped_invalid_timestamp,
            "dropped_future_timestamp": self.dropped_future_timestamp,
            "dropped_duplicates": self.dropped_duplicates,
            "quarantined_out_of_range": self.quarantined_out_of_range,
            "imputed_zero_dry_days": self.imputed_zero_dry_days,
            "interpolated_short_gaps": self.interpolated_short_gaps,
            "masked_long_gaps": self.masked_long_gaps,
            "negative_flagged": self.negative_flagged,
            "unit_conversions": self.unit_conversions,
            "fuzzy_matched_rows": self.fuzzy_matched_rows,
            "unmatched_rows": self.unmatched_rows,
            "schema_violations": self.schema_violations,
        }


@dataclass(frozen=True)
class ColumnCheck:
    name: str
    required: bool = True
    nullable: bool = False
    kind: str = "any"  # "numeric" | "int" | "str" | "datetime" | "bool" | "any"
    min_val: float | None = None
    max_val: float | None = None
    allowed_values: set[Any] | None = None
    custom_fn: Callable[[pd.Series], pd.Series] | None = None


@dataclass
class ValidationResult:
    valid_df: pd.DataFrame
    rejected_df: pd.DataFrame
    violations: dict[str, int]
    passed: bool


class TableSchema:
    """Pandera-compatible strict schema validator logging every column violation deterministically."""

    def __init__(self, name: str, columns: list[ColumnCheck], *, unique_keys: list[str] | None = None) -> None:
        self.name = name
        self.columns = columns
        self.unique_keys = unique_keys or []

    def validate(self, df: pd.DataFrame) -> ValidationResult:
        if df.empty:
            return ValidationResult(valid_df=df.copy(), rejected_df=df.copy(), violations={}, passed=True)

        bad_mask = pd.Series(False, index=df.index)
        violations: dict[str, int] = {}

        for spec in self.columns:
            if spec.name not in df.columns:
                if spec.required:
                    raise ValueError(f"[{self.name}] Missing required column: {spec.name}")
                continue

            s = df[spec.name]
            col_bad = pd.Series(False, index=df.index)

            if not spec.nullable:
                null_mask = s.isna()
                if spec.kind == "str":
                    null_mask = null_mask | (s.astype(str).str.strip() == "")
                n_null = int(null_mask.sum())
                if n_null:
                    violations[f"{spec.name}.not_null"] = n_null
                    col_bad |= null_mask

            if spec.kind in {"numeric", "int"}:
                num = pd.to_numeric(s, errors="coerce")
                non_num = s.notna() & num.isna()
                if int(non_num.sum()):
                    violations[f"{spec.name}.dtype_numeric"] = int(non_num.sum())
                    col_bad |= non_num
                if spec.min_val is not None:
                    low = num.notna() & (num < spec.min_val)
                    if int(low.sum()):
                        violations[f"{spec.name}.ge({spec.min_val})"] = int(low.sum())
                        col_bad |= low
                if spec.max_val is not None:
                    high = num.notna() & (num > spec.max_val)
                    if int(high.sum()):
                        violations[f"{spec.name}.le({spec.max_val})"] = int(high.sum())
                        col_bad |= high
            elif spec.kind == "datetime":
                dt = pd.to_datetime(s, errors="coerce", utc=True)
                bad_dt = s.notna() & dt.isna()
                if int(bad_dt.sum()):
                    violations[f"{spec.name}.datetime"] = int(bad_dt.sum())
                    col_bad |= bad_dt

            if spec.allowed_values is not None:
                bad_set = s.notna() & (~s.isin(spec.allowed_values))
                if int(bad_set.sum()):
                    violations[f"{spec.name}.isin"] = int(bad_set.sum())
                    col_bad |= bad_set

            if spec.custom_fn is not None:
                custom_ok = spec.custom_fn(s).fillna(False).astype(bool)
                bad_custom = ~custom_ok
                if int(bad_custom.sum()):
                    violations[f"{spec.name}.custom"] = int(bad_custom.sum())
                    col_bad |= bad_custom

            bad_mask |= col_bad

        if self.unique_keys and all(k in df.columns for k in self.unique_keys):
            dup_mask = df.duplicated(subset=self.unique_keys, keep="first")
            if int(dup_mask.sum()):
                violations[f"unique({','.join(self.unique_keys)})"] = int(dup_mask.sum())
                bad_mask |= dup_mask

        valid_df = df.loc[~bad_mask].reset_index(drop=True)
        rejected_df = df.loc[bad_mask].reset_index(drop=True)
        return ValidationResult(
            valid_df=valid_df,
            rejected_df=rejected_df,
            violations=violations,
            passed=len(rejected_df) == 0,
        )


RAINFALL_SCHEMA = TableSchema(
    "rainfall_cleaned",
    [
        ColumnCheck("station", kind="str"),
        ColumnCheck("district_lgd_code", kind="int", min_val=400, max_val=999),
        ColumnCheck("observed_at", kind="datetime"),
        ColumnCheck("rainfall_mm", kind="numeric", min_val=0.0, max_val=600.0),
        ColumnCheck("latitude", kind="numeric", nullable=True, min_val=12.0, max_val=20.0),
        ColumnCheck("longitude", kind="numeric", nullable=True, min_val=76.0, max_val=86.0),
    ],
)

GROUNDWATER_SCHEMA = TableSchema(
    "groundwater_cleaned",
    [
        ColumnCheck("station", kind="str"),
        ColumnCheck("district_lgd_code", kind="int", min_val=400, max_val=999),
        ColumnCheck("observed_at", kind="datetime"),
        ColumnCheck("depth_m", kind="numeric", min_val=-2.0, max_val=150.0),
        ColumnCheck("latitude", kind="numeric", nullable=True, min_val=12.0, max_val=20.0),
        ColumnCheck("longitude", kind="numeric", nullable=True, min_val=76.0, max_val=86.0),
    ],
)

CROP_AREA_SCHEMA = TableSchema(
    "village_crop_areas_cleaned",
    [
        ColumnCheck("village_lgd_code", kind="int", min_val=100000, max_val=999999),
        ColumnCheck("season", kind="str", allowed_values={"kharif", "rabi", "zaid"}),
        ColumnCheck("crop_code", kind="str"),
        ColumnCheck("year", kind="int", min_val=2000, max_val=2050),
        ColumnCheck("area_ha", kind="numeric", min_val=0.0, max_val=50000.0),
        ColumnCheck("irrigated_area_ha", kind="numeric", min_val=0.0, max_val=50000.0),
    ],
)

DEMAND_FEATURE_SCHEMA = TableSchema(
    "demand_features",
    [
        ColumnCheck("village_lgd_code", kind="int", min_val=100000, max_val=999999),
        ColumnCheck("district_lgd_code", kind="int", min_val=400, max_val=999),
        ColumnCheck("season", kind="str", allowed_values={"kharif", "rabi", "zaid"}),
        ColumnCheck("year", kind="int", min_val=2000, max_val=2050),
        ColumnCheck("period_index", kind="int", min_val=1, max_val=53),
        ColumnCheck("period_start_at", kind="datetime"),
        ColumnCheck("et0_mm_day", kind="numeric", min_val=0.5, max_val=15.0),
        ColumnCheck("rainfall_mm", kind="numeric", min_val=0.0, max_val=1500.0),
        ColumnCheck("rain_lag1w_mm", kind="numeric", min_val=0.0, max_val=1500.0),
        ColumnCheck("rain_roll4w_mm", kind="numeric", min_val=0.0, max_val=3000.0),
        ColumnCheck("area_ha", kind="numeric", min_val=0.0, max_val=50000.0),
        ColumnCheck("kc_weighted", kind="numeric", min_val=0.1, max_val=1.6),
        ColumnCheck("fao56_net_m3", kind="numeric", min_val=0.0),
        ColumnCheck("target_m3", kind="numeric", min_val=0.0),
    ],
    unique_keys=["village_lgd_code", "season", "year", "period_index"],
)


def season_start_date(season: str, year: int) -> date:
    m, d, _ = SEASON_DEFINITIONS.get(season, (7, 1, 18))
    return date(year, m, d)
