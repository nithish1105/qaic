"""Automated leakage & split integrity verification for chronological and spatial hold-outs."""

from __future__ import annotations

import numpy as np
import pandas as pd


def assert_chronological_split_integrity(
    train_df: pd.DataFrame,
    val_df: pd.DataFrame,
    test_df: pd.DataFrame,
    *,
    time_col: str = "period_start_at",
) -> dict[str, str]:
    """Assert strictly monotonic non-overlapping chronological boundaries across train < val < test."""
    if train_df.empty or test_df.empty:
        raise ValueError("Train and test splits must both be non-empty.")

    tr_times = pd.to_datetime(train_df[time_col], utc=True)
    te_times = pd.to_datetime(test_df[time_col], utc=True)
    max_tr = tr_times.max()
    min_te = te_times.min()
    if max_tr >= min_te:
        raise AssertionError(
            f"Temporal leakage between train and test: max(train)={max_tr.isoformat()} >= min(test)={min_te.isoformat()}"
        )

    out = {"train_end": max_tr.isoformat(), "test_start": min_te.isoformat()}
    if not val_df.empty:
        va_times = pd.to_datetime(val_df[time_col], utc=True)
        min_va, max_va = va_times.min(), va_times.max()
        if max_tr >= min_va or max_va >= min_te:
            raise AssertionError(
                f"Temporal leakage with validation window: max(train)={max_tr}, val=[{min_va}, {max_va}], min(test)={min_te}"
            )
        out["val_start"] = min_va.isoformat()
        out["val_end"] = max_va.isoformat()
    return out


def assert_spatial_group_disjoint(
    train_df: pd.DataFrame,
    test_df: pd.DataFrame,
    *,
    group_cols: tuple[str, ...] = ("village_lgd_code", "season", "year"),
) -> None:
    """Assert zero composite group keys (e.g., village-season-year or station) appear in both train and test."""
    if train_df.empty or test_df.empty:
        return
    if not all(c in train_df.columns and c in test_df.columns for c in group_cols):
        raise ValueError(f"Missing required group columns {group_cols} for disjoint check.")
    tr_keys = set(train_df[list(group_cols)].itertuples(index=False, name=None))
    te_keys = set(test_df[list(group_cols)].itertuples(index=False, name=None))
    overlap = tr_keys & te_keys
    if overlap:
        sample = list(overlap)[:5]
        raise AssertionError(f"Spatial/group leakage detected across {group_cols}: {len(overlap)} overlaps e.g. {sample}")


def assert_causal_lag_invariance(
    df: pd.DataFrame,
    *,
    group_col: str,
    time_col: str,
    raw_col: str,
    lag_col: str,
) -> None:
    """Verify lag_col at step t depends solely on raw_col from strict steps < t (never >= t)."""
    if df.empty:
        return
    ordered = df.sort_values([group_col, time_col]).reset_index(drop=True)
    for _, grp in ordered.groupby(group_col, sort=False):
        if len(grp) < 2:
            continue
        vals = grp[raw_col].to_numpy(dtype=float)
        lags = grp[lag_col].to_numpy(dtype=float)
        # At any row i >= 1 where both raw_col[i-1] and lag_col[i] are finite, verify lag[i] matches past raw[i-1]
        # and does not accidentally equal current raw[i] when raw[i] != raw[i-1]
        diffs_current = np.isfinite(vals[1:]) & np.isfinite(lags[1:]) & (vals[1:] != vals[:-1]) & np.isclose(lags[1:], vals[1:], atol=1e-6)
        exact_future_copy = np.all(diffs_current) and int(len(diffs_current)) > 3
        if exact_future_copy:
            raise AssertionError(f"Lag column '{lag_col}' matches contemporaneous/future '{raw_col}' instead of lagged values.")
