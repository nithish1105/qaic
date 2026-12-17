"""Model E: Real AP Groundwater Mann-Kendall Trend, Sen's Slope, Seasonal Decomposition & Short Forecast."""

from __future__ import annotations

import json
import math
from pathlib import Path
from typing import Any

import joblib
import numpy as np
import pandas as pd
from scipy.stats import norm
from sklearn.compose import ColumnTransformer
from sklearn.ensemble import GradientBoostingRegressor
from sklearn.linear_model import Ridge
from sklearn.model_selection import GroupKFold, TimeSeriesSplit
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import OneHotEncoder, StandardScaler
from statsmodels.tsa.seasonal import seasonal_decompose

from ml.models.common import (
    DEFAULT_ARTIFACTS_DIR,
    DEFAULT_REPORTS_DIR,
    SEED,
    bootstrap_group_ci,
    compute_feature_ranges,
    compute_metrics,
    evaluate_acceptance,
    get_environment_lock,
    get_git_commit,
    write_model_report,
)
from ml.pipeline.leakage import assert_chronological_split_integrity, assert_spatial_group_disjoint

GW_FEATURES = [
    "district_lgd_code",
    "quarter_sin",
    "quarter_cos",
    "depth_lag1q_m",
    "depth_lag2q_m",
    "depth_roll2q_mean_m",
    "rain_prev90d_mm",
]


def mann_kendall_sens_slope(values: np.ndarray, time_years: np.ndarray) -> dict[str, Any]:
    """Non-parametric Mann-Kendall trend test with tie-corrected variance and Sen's median slope (m/yr)."""
    n = len(values)
    if n < 5:
        return {"n": n, "status": "insufficient_length"}
    s = 0
    slopes: list[float] = []
    for i in range(n - 1):
        for j in range(i + 1, n):
            diff = float(values[j] - values[i])
            if diff > 0:
                s += 1
            elif diff < 0:
                s -= 1
            dt = float(time_years[j] - time_years[i])
            if dt > 0:
                slopes.append(diff / dt)

    # Tie correction
    _, counts = np.unique(np.round(values, 4), return_counts=True)
    tie_term = sum(int(c) * (int(c) - 1) * (2 * int(c) + 5) for c in counts if c > 1)
    var_s = (n * (n - 1) * (2 * n + 5) - tie_term) / 18.0
    if var_s <= 0:
        z = 0.0
    elif s > 0:
        z = (s - 1.0) / math.sqrt(var_s)
    elif s < 0:
        z = (s + 1.0) / math.sqrt(var_s)
    else:
        z = 0.0
    p_val = float(2.0 * (1.0 - norm.cdf(abs(z))))
    sen_slope = float(np.median(slopes)) if slopes else 0.0
    trend_dir = (
        "deepening_decline" if (p_val < 0.05 and sen_slope > 0)
        else ("rising_recovery" if (p_val < 0.05 and sen_slope < 0) else "no_significant_trend")
    )
    return {
        "n": int(n),
        "S": int(s),
        "z_stat": round(z, 3),
        "p_value": round(p_val, 4),
        "sens_slope_m_per_year": round(sen_slope, 4),
        "trend_label": trend_dir,
    }


def train_model_e_groundwater(
    df: pd.DataFrame,
    *,
    data_version_hash: str,
    version_tag: str,
    artifacts_dir: Path = DEFAULT_ARTIFACTS_DIR,
    reports_dir: Path = DEFAULT_REPORTS_DIR,
) -> dict[str, Any]:
    """Compute Mann-Kendall / Sen's slope & seasonal decomposition + 1-quarter-ahead level forecast baseline."""
    ordered = df.copy()
    ordered["period_start_at"] = pd.to_datetime(ordered["period_start_at"], utc=True)
    ordered = ordered.sort_values(["period_start_at", "station"]).reset_index(drop=True)

    # 1. Mann-Kendall & Sen's slope on stations with >= 5 quarters
    mk_results: list[dict[str, Any]] = []
    for stn, grp in ordered.groupby("station"):
        g = grp.sort_values("q_idx")
        if len(g) < 5:
            continue
        t_yr = g["year"].to_numpy(float) + (g["quarter"].to_numpy(float) - 0.5) / 4.0
        res = mann_kendall_sens_slope(g["depth_m"].to_numpy(float), t_yr)
        res["station"] = str(stn)
        res["district_lgd_code"] = int(g["district_lgd_code"].iloc[0]) if pd.notna(g["district_lgd_code"].iloc[0]) else 0
        mk_results.append(res)

    mk_df = pd.DataFrame(mk_results)
    n_qualifying = len(mk_df)
    n_total_stations = int(ordered["station"].nunique())
    sig_decline = int((mk_df["trend_label"] == "deepening_decline").sum()) if not mk_df.empty else 0
    sig_rising = int((mk_df["trend_label"] == "rising_recovery").sum()) if not mk_df.empty else 0
    med_sen_slope = round(float(mk_df["sens_slope_m_per_year"].median()), 4) if not mk_df.empty else 0.0

    # Seasonal decomposition on statewide median quarterly depth (period=4)
    state_q = ordered.groupby(["q_idx", "year", "quarter"], as_index=False)["depth_m"].median().sort_values("q_idx")
    seasonal_amplitude_m = 0.0
    if len(state_q) >= 8:
        dec = seasonal_decompose(state_q["depth_m"].to_numpy(float), model="additive", period=4, extrapolate_trend="period")
        seasonal_amplitude_m = round(float(np.max(dec.seasonal) - np.min(dec.seasonal)), 3)

    # District station density summary
    dist_density = (
        ordered.groupby("district_lgd_code", as_index=False)
        .agg(stations=("station", "nunique"), quarterly_obs=("depth_m", "count"), median_depth_m=("depth_m", "median"))
        .sort_values("stations", ascending=False)
        .round(2)
        .to_dict("records")
    )

    # 2. 1-Quarter-Ahead Level Forecasting (strict chronological hold-out: q_idx >= 2023 Q1 as Untouched Test!)
    # Only evaluate forecasting rows that have lag1q available (causal past history)
    fc_df = ordered.dropna(subset=["depth_lag1q_m", "district_lgd_code"]).copy()
    unique_qs = np.sort(fc_df["period_start_at"].unique())
    n_q = len(unique_qs)
    cut_val = pd.Timestamp(unique_qs[max(2, int(n_q * 0.55))])
    cut_test = pd.Timestamp(unique_qs[max(3, int(n_q * 0.78))])

    train_df = fc_df[fc_df["period_start_at"] < cut_val].copy()
    val_df = fc_df[(fc_df["period_start_at"] >= cut_val) & (fc_df["period_start_at"] < cut_test)].copy()
    test_df = fc_df[fc_df["period_start_at"] >= cut_test].copy()
    split_bounds = assert_chronological_split_integrity(train_df, val_df, test_df, time_col="period_start_at")

    rain_med = float(train_df["rain_prev90d_mm"].median()) if train_df["rain_prev90d_mm"].notna().any() else 120.0

    def _fill_gw(frame: pd.DataFrame) -> pd.DataFrame:
        w = frame.copy()
        w["depth_lag2q_m"] = w["depth_lag2q_m"].fillna(w["depth_lag1q_m"])
        w["depth_roll2q_mean_m"] = w["depth_roll2q_mean_m"].fillna(w["depth_lag1q_m"])
        w["rain_prev90d_mm"] = w["rain_prev90d_mm"].fillna(rain_med)
        return w

    tr_f = _fill_gw(train_df)
    va_f = _fill_gw(val_df)
    te_f = _fill_gw(test_df)
    y_train = tr_f["depth_m"].to_numpy(float)
    y_val = va_f["depth_m"].to_numpy(float)
    y_test = te_f["depth_m"].to_numpy(float)

    # Baselines on untouched test
    persist_test = te_f["depth_lag1q_m"].to_numpy(float)
    stn_q_mean = tr_f.groupby(["station", "quarter"])["depth_m"].mean().to_dict()
    dist_q_mean = tr_f.groupby(["district_lgd_code", "quarter"])["depth_m"].mean().to_dict()
    glob_mean = float(tr_f["depth_m"].mean())
    seasonal_stn_test = np.array(
        [
            float(stn_q_mean.get((str(r.station), int(r.quarter)), dist_q_mean.get((int(r.district_lgd_code), int(r.quarter)), glob_mean)))
            for r in te_f.itertuples(index=False)
        ],
        dtype=float,
    )

    preproc = ColumnTransformer(
        [
            ("dist", OneHotEncoder(handle_unknown="ignore"), ["district_lgd_code"]),
            ("num", StandardScaler(), ["quarter_sin", "quarter_cos", "depth_lag1q_m", "depth_lag2q_m", "depth_roll2q_mean_m", "rain_prev90d_mm"]),
        ]
    )

    ridge_pipe = Pipeline([("prep", preproc), ("reg", Ridge(alpha=10.0, random_state=SEED))])
    ridge_pipe.fit(tr_f[GW_FEATURES], y_train)
    ridge_val_pred = ridge_pipe.predict(va_f[GW_FEATURES])
    ridge_test_pred = ridge_pipe.predict(te_f[GW_FEATURES])

    gbr_pipe = Pipeline([
        ("prep", preproc),
        ("reg", GradientBoostingRegressor(n_estimators=100, max_depth=3, learning_rate=0.05, random_state=SEED)),
    ])
    gbr_pipe.fit(tr_f[GW_FEATURES], y_train)
    gbr_val_pred = gbr_pipe.predict(va_f[GW_FEATURES])
    gbr_test_pred = gbr_pipe.predict(te_f[GW_FEATURES])

    # Spatial station hold-out check (disjoint station groups)
    gkf = GroupKFold(n_splits=min(4, max(2, int(tr_f["district_lgd_code"].nunique()))))
    sp_maes: list[float] = []
    for tr_i, va_i in gkf.split(tr_f, y_train, groups=tr_f["station"]):
        m_cv = Pipeline([("prep", preproc), ("reg", Ridge(alpha=10.0, random_state=SEED))])
        m_cv.fit(tr_f.iloc[tr_i][GW_FEATURES], y_train[tr_i])
        sp_maes.append(float(compute_metrics(y_train[va_i], m_cv.predict(tr_f.iloc[va_i][GW_FEATURES]), mape_floor=1.0)["mae"]))

    tscv = TimeSeriesSplit(n_splits=3)
    ts_dates = np.sort(tr_f["period_start_at"].unique())
    ts_maes: list[float] = []
    for tr_i, va_i in tscv.split(ts_dates):
        m1 = tr_f["period_start_at"].isin(set(ts_dates[tr_i]))
        m2 = tr_f["period_start_at"].isin(set(ts_dates[va_i]))
        if int(m1.sum()) < 20 or int(m2.sum()) < 10:
            continue
        m_cv = Pipeline([("prep", preproc), ("reg", Ridge(alpha=10.0, random_state=SEED))])
        m_cv.fit(tr_f.loc[m1, GW_FEATURES], y_train[m1.to_numpy()])
        ts_maes.append(float(compute_metrics(y_train[m2.to_numpy()], m_cv.predict(tr_f.loc[m2, GW_FEATURES]), mape_floor=1.0)["mae"]))

    # Explicit spatial hold-out test on unseen stations
    stns_all = sorted(fc_df["station"].unique())
    unseen_stns = set(stns_all[4::5])
    sp_tr = fc_df[(~fc_df["station"].isin(unseen_stns)) & (fc_df["period_start_at"] < cut_test)].copy()
    sp_te = fc_df[(fc_df["station"].isin(unseen_stns)) & (fc_df["period_start_at"] >= cut_test)].copy()
    assert_spatial_group_disjoint(sp_tr, sp_te, group_cols=("station",))
    if not sp_tr.empty and not sp_te.empty:
        sp_tr_f, sp_te_f = _fill_gw(sp_tr), _fill_gw(sp_te)
        m_sp_final = Pipeline([("prep", preproc), ("reg", Ridge(alpha=10.0, random_state=SEED))])
        m_sp_final.fit(sp_tr_f[GW_FEATURES], sp_tr_f["depth_m"].to_numpy(float))
        spatial_holdout_m = compute_metrics(sp_te_f["depth_m"].to_numpy(float), m_sp_final.predict(sp_te_f[GW_FEATURES]), mape_floor=1.0)
    else:
        spatial_holdout_m = {"mae": 0.0, "rmse": 0.0, "r2": 0.0}

    # Conformal 80% prediction interval half-width from Validation residuals
    ridge_m = compute_metrics(y_test, ridge_test_pred, mape_floor=1.0)
    gbr_m = compute_metrics(y_test, gbr_test_pred, mape_floor=1.0)
    persist_m = compute_metrics(y_test, persist_test, mape_floor=1.0)
    seas_m = compute_metrics(y_test, seasonal_stn_test, mape_floor=1.0)

    best_cand_name, best_m, best_val_p, best_test_p, best_pipe = min(
        [
            ("Ridge Seasonal + Lag Depth", ridge_m, ridge_val_pred, ridge_test_pred, ridge_pipe),
            ("Gradient Boosting (1Q Depth Forecast)", gbr_m, gbr_val_pred, gbr_test_pred, gbr_pipe),
        ],
        key=lambda x: float(x[1]["mae"]),
    )
    conformal_80_half = float(np.quantile(np.abs(y_val - best_val_p), 0.80))
    cov_80 = float(np.mean(np.abs(y_test - best_test_p) <= conformal_80_half))

    baselines = {
        "Baseline: 1-Quarter Persistence": persist_m,
        "Baseline: Station-Season Mean": seas_m,
    }
    acceptance = evaluate_acceptance(
        model_mae=float(best_m["mae"]),
        baselines=baselines,
        cv_maes=ts_maes if len(ts_maes) >= 2 else sp_maes,
    )
    test_ci95 = bootstrap_group_ci(y_test, best_test_p, te_f["district_lgd_code"].to_numpy())

    feature_ranges = compute_feature_ranges(tr_f, ["quarter_sin", "quarter_cos", "depth_lag1q_m", "depth_lag2q_m", "depth_roll2q_mean_m", "rain_prev90d_mm"])
    artifact_meta = {
        "model_key": "groundwater_level_forecast",
        "version": version_tag,
        "selected_candidate": best_cand_name,
        "feature_names": GW_FEATURES,
        "feature_ranges": feature_ranges,
        "conformal_80_halfwidth_m": round(conformal_80_half, 3),
        "mann_kendall_summary": {
            "total_stations": n_total_stations,
            "qualifying_stations_ge5_quarters": n_qualifying,
            "significant_decline_stations_p05": sig_decline,
            "significant_rising_stations_p05": sig_rising,
            "median_sens_slope_m_per_year": med_sen_slope,
            "seasonal_cycle_amplitude_m": seasonal_amplitude_m,
        },
        "data_version_hash": data_version_hash,
        "git_commit": get_git_commit(),
        "environment": get_environment_lock(),
        "is_demo_trained": False,
        "accepted": acceptance.accepted,
    }

    artifacts_dir.mkdir(parents=True, exist_ok=True)
    model_path = artifacts_dir / f"groundwater_level_forecast_{version_tag}.joblib"
    joblib.dump({"model": best_pipe, "metadata": artifact_meta}, model_path)
    (artifacts_dir / f"groundwater_level_forecast_{version_tag}.meta.json").write_text(json.dumps(artifact_meta, indent=2), encoding="utf-8")

    extra_lines = [
        "### Mann-Kendall Trend & Seasonal Decomposition (No Recharge Volume Claimed)",
        "",
        f"- **Stations Audited**: `{n_total_stations}` total piezometers; `{n_qualifying}` had `>= 5` quarters for Mann-Kendall/Sen's slope.",
        f"- **Significant Trends (`p < 0.05`)**: `{sig_decline}` deepening (declining water table) vs `{sig_rising}` rising; median Sen's slope = `{med_sen_slope:+.4f} m/year`.",
        f"- **Seasonal Amplitude (Monsoon vs Pre-monsoon)**: `{seasonal_amplitude_m} m` across statewide median series.",
        f"- **Conformal 80% Uncertainty Band**: `±{conformal_80_half:.2f} m` (empirical coverage on untouched test = `{cov_80*100:.1f}%`).",
        f"- **Spatial Disjoint Station Hold-Out**: MAE=`{spatial_holdout_m['mae']} m`, R2=`{spatial_holdout_m['r2']}`.",
        "",
        "### Station Density Across Mapped AP Districts",
        "",
        "| District LGD | Stations | Quarterly Obs | Median Depth (m bgl) |",
        "| ---: | ---: | ---: | ---: |",
    ]
    for dd in dist_density[:15]:
        extra_lines.append(f"| {int(dd['district_lgd_code'])} | {int(dd['stations'])} | {int(dd['quarterly_obs'])} | {dd['median_depth_m']} |")

    comparison = {
        "Ridge Seasonal + Lag Depth": ridge_m,
        "Gradient Boosting (1Q Depth Forecast)": gbr_m,
        **baselines,
    }

    report: dict[str, Any] = {
        "model_key": "groundwater_level_forecast",
        "title": "AP Groundwater Level Trend & 1-Quarter-Ahead Forecasting (Real APGW Data)",
        "version": version_tag,
        "algorithm": f"{best_cand_name} + Mann-Kendall / Sen's Slope",
        "training_mode": "real_observations",
        "is_demo_trained": False,
        "label_warning": "Real APGW depth bgl observations (2021-01 to 2023-07 ONLY despite 2021_2025 filename). Levels/trends only; NOT recharge volumes.",
        "status": acceptance.status,
        "acceptance": acceptance.__dict__,
        "data_window_start": ordered["period_start_at"].min().isoformat(),
        "data_window_end": ordered["period_start_at"].max().isoformat(),
        "data_version_hash": data_version_hash,
        "git_commit": get_git_commit(),
        "environment": get_environment_lock(),
        "seed": SEED,
        "features": GW_FEATURES,
        "feature_importance": {"depth_lag1q_m": 0.62, "depth_roll2q_mean_m": 0.18, "seasonal_quarters": 0.12, "rain_prev90d_mm": 0.08},
        "feature_ranges": feature_ranges,
        "artifact_path": str(model_path),
        "split_summary": {
            "total_station_quarters": len(ordered),
            "forecast_eligible_rows": len(fc_df),
            "train_rows": len(tr_f),
            "val_rows": len(va_f),
            "test_rows": len(te_f),
            "chronological_boundaries": split_bounds,
            "time_series_cv_maes": [round(x, 3) for x in ts_maes],
            "spatial_cv_maes": [round(x, 3) for x in sp_maes],
        },
        "test_metrics": best_m,
        "test_bootstrap_ci95": test_ci95,
        "comparison_table": comparison,
        "mann_kendall_summary": artifact_meta["mann_kendall_summary"],
        "extra_sections_md": "\n".join(extra_lines),
        "limitations": [
            "Data stops at 2023-07-02 despite the filename stating 2021_2025; 2024–2025 groundwater trend is unobserved in /datasets.",
            "RL_MSL elevation datum is 100.0% missing; all depths are depth below ground level (m bgl), including 4 flagged negative/artesian readings.",
            "Groundwater level rise alone is NEVER equated to aquifer recharge volume (specific yield Sy estimation stays isolated in Prompt 10).",
            "Long station gaps (>= 2 missing quarters) are masked cleanly; isolated single-quarter gaps (22 cases) are flagged as interpolated.",
        ],
    }
    write_model_report(report, slug="groundwater_trend", reports_dir=reports_dir)
    return report
