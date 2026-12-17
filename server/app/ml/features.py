"""Feature matrix construction, time-aware chronological splits, and leakage prevention checks."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

import numpy as np
import pandas as pd
from sklearn.model_selection import GroupKFold, TimeSeriesSplit

FEATURE_COLUMNS: list[str] = [
    "et0_mm_day",
    "rainfall_mm",
    "ndvi_mean",
    "soil_moisture_index",
    "paddy_share",
    "week_index",
    "delivery_loss_factor",
    "groundwater_depth_m",
]


@dataclass(frozen=True)
class TimeSplitResult:
    train_df: pd.DataFrame
    test_df: pd.DataFrame
    cutoff_timestamp: str


def build_feature_dataframe(rows: list[dict[str, Any]]) -> pd.DataFrame:
    """Build strictly time-ordered feature dataframe without shuffling."""
    df = pd.DataFrame(rows)
    if df.empty:
        return df
    df["period_start_at"] = pd.to_datetime(df["period_start_at"], utc=True)
    df = df.sort_values(["period_start_at", "village_lgd_code"], ascending=[True, True]).reset_index(drop=True)
    return df


def chronological_train_test_split(df: pd.DataFrame, *, train_fraction: float = 0.75) -> TimeSplitResult:
    """Split purely by chronological order so future observations never leak into training."""
    if df.empty:
        return TimeSplitResult(train_df=df.copy(), test_df=df.copy(), cutoff_timestamp="")
    ordered = df.sort_values("period_start_at").reset_index(drop=True)
    unique_times = np.sort(ordered["period_start_at"].unique())
    if len(unique_times) < 2:
        return TimeSplitResult(
            train_df=ordered.copy(),
            test_df=ordered.iloc[0:0].copy(),
            cutoff_timestamp=str(unique_times[0]),
        )
    split_idx = max(1, min(len(unique_times) - 1, int(len(unique_times) * train_fraction)))
    cutoff = pd.Timestamp(unique_times[split_idx])
    train_df = ordered[ordered["period_start_at"] < cutoff].reset_index(drop=True)
    test_df = ordered[ordered["period_start_at"] >= cutoff].reset_index(drop=True)
    return TimeSplitResult(train_df=train_df, test_df=test_df, cutoff_timestamp=cutoff.isoformat())


def assert_no_temporal_leakage(train_df: pd.DataFrame, test_df: pd.DataFrame) -> None:
    """Assert every training timestamp strictly precedes every test timestamp."""
    if train_df.empty or test_df.empty:
        return
    max_train = pd.to_datetime(train_df["period_start_at"]).max()
    min_test = pd.to_datetime(test_df["period_start_at"]).min()
    if max_train >= min_test:
        raise ValueError(
            f"Temporal leakage detected: max(train)={max_train.isoformat()} >= min(test)={min_test.isoformat()}."
        )


def build_time_series_cv_indices(df: pd.DataFrame, *, n_splits: int = 3) -> list[tuple[np.ndarray, np.ndarray]]:
    """TimeSeriesSplit over distinct chronological periods (zero random mixing)."""
    ordered = df.sort_values("period_start_at").reset_index(drop=True)
    unique_times = np.sort(ordered["period_start_at"].unique())
    if len(unique_times) < 3:
        return []
    k = min(n_splits, len(unique_times) - 1)
    splitter = TimeSeriesSplit(n_splits=k)
    folds: list[tuple[np.ndarray, np.ndarray]] = []
    for tr_t_idx, val_t_idx in splitter.split(unique_times):
        tr_times = set(unique_times[tr_t_idx])
        val_times = set(unique_times[val_t_idx])
        tr_mask = ordered["period_start_at"].isin(tr_times).to_numpy()
        val_mask = ordered["period_start_at"].isin(val_times).to_numpy()
        folds.append((np.where(tr_mask)[0], np.where(val_mask)[0]))
    return folds


def build_region_cv_indices(df: pd.DataFrame, *, group_col: str = "mandal_lgd_code", n_splits: int = 3) -> list[tuple[np.ndarray, np.ndarray]]:
    """Spatial cross-validation folds grouped by mandal/district to prevent village autocorrelation."""
    if group_col not in df.columns:
        return []
    unique_groups = df[group_col].nunique(dropna=True)
    if unique_groups < 2:
        return []
    k = min(n_splits, int(unique_groups))
    gkf = GroupKFold(n_splits=k)
    return list(gkf.split(df, groups=df[group_col]))


def compute_baseline_stats(df: pd.DataFrame, feature_cols: list[str]) -> dict[str, dict[str, float]]:
    """Compute per-feature training min/max/mean/std for drift detection and explanation."""
    stats: dict[str, dict[str, float]] = {}
    for col in feature_cols:
        series = df[col].astype(float)
        stats[col] = {
            "mean": round(float(series.mean()), 4),
            "std": round(float(max(1e-6, series.std(ddof=0))), 4),
            "min": round(float(series.min()), 4),
            "max": round(float(series.max()), 4),
        }
    return stats
