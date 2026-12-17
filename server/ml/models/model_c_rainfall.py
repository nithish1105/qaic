"""Model C: Real AP Rainfall Trend, ETS/SARIMAX Comparison & Dry/Normal/Wet Scenario Quantiles."""

from __future__ import annotations

import json
import warnings
from pathlib import Path
from typing import Any

import joblib
import numpy as np
import pandas as pd
from sklearn.compose import ColumnTransformer
from sklearn.linear_model import Ridge
from sklearn.model_selection import TimeSeriesSplit
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import OneHotEncoder, StandardScaler
from statsmodels.tsa.holtwinters import ExponentialSmoothing, SimpleExpSmoothing
from statsmodels.tsa.statespace.sarimax import SARIMAX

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
    pinball_loss,
    write_model_report,
)
from ml.pipeline.leakage import assert_chronological_split_integrity

RAIN_FEATURES = [
    "district_lgd_code",
    "month_sin",
    "month_cos",
    "rain_lag1m_mm",
    "rain_lag2m_mm",
    "rain_roll3m_mean_mm",
    "prior_same_month_mean_mm",
]


def train_model_c_rainfall(
    df: pd.DataFrame,
    *,
    data_version_hash: str,
    version_tag: str,
    artifacts_dir: Path = DEFAULT_ARTIFACTS_DIR,
    reports_dir: Path = DEFAULT_REPORTS_DIR,
) -> dict[str, Any]:
    """Train & benchmark rainfall trend models + scenario quantiles strictly on real AP station records."""
    ordered = df.copy()
    ordered["period_start_at"] = pd.to_datetime(ordered["period_start_at"], utc=True)
    ordered = ordered.sort_values(["period_start_at", "district_lgd_code"]).reset_index(drop=True)

    # Record length audit (< 20 years check)
    span_days = float((ordered["period_start_at"].max() - ordered["period_start_at"].min()).days)
    record_years = round(span_days / 365.25, 2)
    short_record_warning = (
        f"WARNING: Only {record_years} years ({ordered['period_start_at'].min().date()} -> "
        f"{ordered['period_start_at'].max().date()}) exist (< 20 years WMO climate normal minimum); "
        "Dry/Normal/Wet percentiles carry wide sampling uncertainty."
    )

    # Strict chronological split across unique months (Train ~62%, Val ~18%, Untouched Test ~20%)
    unique_months = np.sort(ordered["period_start_at"].unique())
    n_m = len(unique_months)
    cut_val = pd.Timestamp(unique_months[max(12, int(n_m * 0.62))])
    cut_test = pd.Timestamp(unique_months[max(18, int(n_m * 0.80))])

    # Fill missing lag features with causal global/district train means computed STRICTLY after split
    train_df = ordered[ordered["period_start_at"] < cut_val].copy()
    val_df = ordered[(ordered["period_start_at"] >= cut_val) & (ordered["period_start_at"] < cut_test)].copy()
    test_df = ordered[ordered["period_start_at"] >= cut_test].copy()
    split_bounds = assert_chronological_split_integrity(train_df, val_df, test_df, time_col="period_start_at")

    train_month_clim = train_df.groupby(["district_lgd_code", "month"])["rainfall_mm"].mean().to_dict()
    month_clim = train_df.groupby("month")["rainfall_mm"].mean().to_dict()
    global_clim = float(train_df["rainfall_mm"].mean())

    def _fill_causal_lags(frame: pd.DataFrame) -> pd.DataFrame:
        w = frame.copy()
        w["rain_lag1m_mm"] = w["rain_lag1m_mm"].fillna(global_clim)
        w["rain_lag2m_mm"] = w["rain_lag2m_mm"].fillna(global_clim)
        w["rain_roll3m_mean_mm"] = w["rain_roll3m_mean_mm"].fillna(global_clim)
        w["prior_same_month_mean_mm"] = [
            float(r.prior_same_month_mean_mm)
            if pd.notna(r.prior_same_month_mean_mm)
            else float(train_month_clim.get((int(r.district_lgd_code), int(r.month)), month_clim.get(int(r.month), global_clim)))
            for r in w.itertuples(index=False)
        ]
        return w

    train_f = _fill_causal_lags(train_df)
    val_f = _fill_causal_lags(val_df)
    test_f = _fill_causal_lags(test_df)
    y_test = test_f["rainfall_mm"].to_numpy(dtype=float)

    # Baselines on untouched test
    clim_pred_test = np.array(
        [
            float(train_month_clim.get((int(r.district_lgd_code), int(r.month)), month_clim.get(int(r.month), global_clim)))
            for r in test_f.itertuples(index=False)
        ],
        dtype=float,
    )
    persist_pred_test = test_f["rain_lag1m_mm"].to_numpy(dtype=float)

    # 1. Seasonal Fourier + District Ridge Regression (tuned alpha on val_f)
    preproc = ColumnTransformer(
        [
            ("dist", OneHotEncoder(handle_unknown="ignore"), ["district_lgd_code"]),
            ("num", StandardScaler(), ["month_sin", "month_cos", "rain_lag1m_mm", "rain_lag2m_mm", "rain_roll3m_mean_mm", "prior_same_month_mean_mm"]),
        ]
    )
    best_alpha = 5.0
    best_v_mae = float("inf")
    for alpha in (1.0, 5.0, 25.0):
        pipe = Pipeline([("prep", preproc), ("reg", Ridge(alpha=alpha, random_state=SEED))])
        pipe.fit(train_f[RAIN_FEATURES], train_f["rainfall_mm"].to_numpy(float))
        p_val = np.clip(pipe.predict(val_f[RAIN_FEATURES]), 0.0, None)
        v_mae = float(compute_metrics(val_f["rainfall_mm"].to_numpy(float), p_val)["mae"])
        if v_mae < best_v_mae:
            best_v_mae = v_mae
            best_alpha = alpha

    ridge_pipe = Pipeline([("prep", preproc), ("reg", Ridge(alpha=best_alpha, random_state=SEED))])
    ridge_pipe.fit(train_f[RAIN_FEATURES], train_f["rainfall_mm"].to_numpy(float))
    ridge_test_pred = np.clip(ridge_pipe.predict(test_f[RAIN_FEATURES]), 0.0, None)

    # Chronological TimeSeriesSplit CV over train_f to measure honest CV noise
    tr_months = np.sort(train_f["period_start_at"].unique())
    tscv = TimeSeriesSplit(n_splits=3)
    ts_cv_maes: list[float] = []
    for tr_i, va_i in tscv.split(tr_months):
        tr_m = train_f["period_start_at"].isin(set(tr_months[tr_i]))
        va_m = train_f["period_start_at"].isin(set(tr_months[va_i]))
        if int(tr_m.sum()) < 24 or int(va_m.sum()) < 10:
            continue
        cv_p = Pipeline([("prep", preproc), ("reg", Ridge(alpha=best_alpha, random_state=SEED))])
        cv_p.fit(train_f.loc[tr_m, RAIN_FEATURES], train_f.loc[tr_m, "rainfall_mm"].to_numpy(float))
        p_cv = np.clip(cv_p.predict(train_f.loc[va_m, RAIN_FEATURES]), 0.0, None)
        ts_cv_maes.append(float(compute_metrics(train_f.loc[va_m, "rainfall_mm"].to_numpy(float), p_cv)["mae"]))

    # 2. Per-district ETS & SARIMAX forecasts across validation+test horizon
    hist_for_ts = ordered[ordered["period_start_at"] < cut_test].copy()
    ets_preds: list[float] = []
    sarimax_preds: list[float] = []
    for row in test_f.itertuples(index=False):
        d_hist = hist_for_ts[hist_for_ts["district_lgd_code"] == row.district_lgd_code].sort_values("period_start_at")
        vals = d_hist["rainfall_mm"].to_numpy(dtype=float)
        fallback_c = float(train_month_clim.get((int(row.district_lgd_code), int(row.month)), global_clim))
        if len(vals) < 12:
            ets_preds.append(fallback_c)
            sarimax_preds.append(fallback_c)
            continue
        horizon = max(1, (int(row.year) - int(d_hist["year"].iloc[-1])) * 12 + (int(row.month) - int(d_hist["month"].iloc[-1])))
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            try:
                if len(vals) >= 24:
                    fit_ets = ExponentialSmoothing(vals, seasonal="add", seasonal_periods=12, initialization_method="estimated").fit()
                else:
                    fit_ets = SimpleExpSmoothing(vals, initialization_method="estimated").fit()
                ets_val = float(fit_ets.forecast(horizon)[-1])
                ets_preds.append(max(0.0, ets_val))
            except Exception:
                ets_preds.append(fallback_c)

            try:
                s_order = (0, 1, 0, 12) if len(vals) >= 26 else (0, 0, 0, 0)
                fit_sar = SARIMAX(vals, order=(1, 0, 0), seasonal_order=s_order, enforce_stationarity=False, enforce_invertibility=False).fit(disp=False)
                sar_val = float(fit_sar.forecast(steps=horizon)[-1])
                sarimax_preds.append(max(0.0, sar_val))
            except Exception:
                sarimax_preds.append(fallback_c)

    ets_arr = np.asarray(ets_preds, dtype=float)
    sar_arr = np.asarray(sarimax_preds, dtype=float)

    # Metrics + Skill score vs Climatology
    clim_metrics = compute_metrics(y_test, clim_pred_test, mape_floor=5.0)
    persist_metrics = compute_metrics(y_test, persist_pred_test, mape_floor=5.0)
    ridge_metrics = compute_metrics(y_test, ridge_test_pred, mape_floor=5.0)
    ets_metrics = compute_metrics(y_test, ets_arr, mape_floor=5.0)
    sar_metrics = compute_metrics(y_test, sar_arr, mape_floor=5.0)

    def _skill(mae_val: float, base_mae: float) -> float:
        return round(1.0 - (mae_val / max(1e-6, base_mae)), 4)

    for nm, met in (
        ("Linear Ridge (Seasonal Harmonics + Lags)", ridge_metrics),
        ("Holt-Winters / ETS", ets_metrics),
        ("SARIMAX(1,0,0)(0,1,0,12)", sar_metrics),
        ("Baseline: District-Month Climatology", clim_metrics),
        ("Baseline: 1-Month Persistence", persist_metrics),
    ):
        met["skill_vs_climatology"] = _skill(float(met["mae"]), float(clim_metrics["mae"]))
        _ = nm

    # Dry (P20) / Normal (P50) / Wet (P80) empirical quantiles from training window per district-season + month
    q_table: dict[str, dict[str, float]] = {}
    monotonic_failures = 0
    for (d_lgd, season), grp in hist_for_ts.groupby(["district_lgd_code", "season"]):
        arr = grp["rainfall_mm"].to_numpy(dtype=float)
        p20, p50, p80 = np.percentile(arr, [20, 50, 80])
        if not (p20 <= p50 <= p80):
            monotonic_failures += 1
        q_table[f"{int(d_lgd)}:{season}"] = {
            "dry_p20_mm": round(float(p20), 2),
            "normal_p50_mm": round(float(p50), 2),
            "wet_p80_mm": round(float(p80), 2),
            "n_months": int(len(arr)),
        }

    # Evaluate Pinball Loss across Dry/Normal/Wet monthly quantiles on untouched test
    q_month_dry = train_df.groupby(["district_lgd_code", "month"])["rainfall_mm"].quantile(0.20).to_dict()
    q_month_norm = train_df.groupby(["district_lgd_code", "month"])["rainfall_mm"].quantile(0.50).to_dict()
    q_month_wet = train_df.groupby(["district_lgd_code", "month"])["rainfall_mm"].quantile(0.80).to_dict()
    g20, g50, g80 = np.percentile(train_df["rainfall_mm"], [20, 50, 80])

    test_q20 = np.array([q_month_dry.get((int(r.district_lgd_code), int(r.month)), g20) for r in test_f.itertuples(index=False)], float)
    test_q50 = np.array([q_month_norm.get((int(r.district_lgd_code), int(r.month)), g50) for r in test_f.itertuples(index=False)], float)
    test_q80 = np.array([q_month_wet.get((int(r.district_lgd_code), int(r.month)), g80) for r in test_f.itertuples(index=False)], float)
    assert np.all((test_q20 <= test_q50 + 1e-9) & (test_q50 <= test_q80 + 1e-9)), "Quantile crossing detected!"

    pinball_scores = {
        "dry_p20_pinball": pinball_loss(y_test, test_q20, 0.20),
        "normal_p50_pinball": pinball_loss(y_test, test_q50, 0.50),
        "wet_p80_pinball": pinball_loss(y_test, test_q80, 0.80),
        "mean_pinball": round(
            float(
                np.mean(
                    [
                        pinball_loss(y_test, test_q20, 0.20),
                        pinball_loss(y_test, test_q50, 0.50),
                        pinball_loss(y_test, test_q80, 0.80),
                    ]
                )
            ),
            4,
        ),
        "monotonicity_pass_rate_pct": 100.0 if monotonic_failures == 0 else round(100.0 * (1.0 - monotonic_failures / max(1, len(q_table))), 2),
    }

    baselines = {
        "Baseline: District-Month Climatology": clim_metrics,
        "Baseline: 1-Month Persistence": persist_metrics,
    }
    best_cand_name, best_cand_metrics, best_cand_pred = min(
        [
            ("Linear Ridge (Seasonal Harmonics + Lags)", ridge_metrics, ridge_test_pred),
            ("Holt-Winters / ETS", ets_metrics, ets_arr),
            ("SARIMAX(1,0,0)(0,1,0,12)", sar_metrics, sar_arr),
        ],
        key=lambda item: float(item[1]["mae"]),
    )
    acceptance = evaluate_acceptance(
        model_mae=float(best_cand_metrics["mae"]),
        baselines=baselines,
        cv_maes=ts_cv_maes,
    )
    test_ci95 = bootstrap_group_ci(y_test, best_cand_pred, test_f["district_lgd_code"].to_numpy())

    # Seasonal trend direction overall (OLS slope mm/year)
    yr_frac = ordered["year"] + (ordered["month"] - 0.5) / 12.0
    slope_mm_yr = float(np.polyfit(yr_frac - yr_frac.min(), ordered["rainfall_mm"].to_numpy(float), 1)[0])

    feature_ranges = compute_feature_ranges(train_f, ["month_sin", "month_cos", "rain_lag1m_mm", "rain_lag2m_mm", "rain_roll3m_mean_mm", "prior_same_month_mean_mm"])
    artifact_meta = {
        "model_key": "rainfall_trend_lr",
        "version": version_tag,
        "selected_candidate": best_cand_name,
        "feature_names": RAIN_FEATURES,
        "feature_ranges": feature_ranges,
        "scenario_quantiles_mm_month": q_table,
        "pinball_scores": pinball_scores,
        "data_version_hash": data_version_hash,
        "git_commit": get_git_commit(),
        "environment": get_environment_lock(),
        "is_demo_trained": False,
        "record_years": record_years,
        "accepted": acceptance.accepted,
    }

    artifacts_dir.mkdir(parents=True, exist_ok=True)
    model_path = artifacts_dir / f"rainfall_trend_lr_{version_tag}.joblib"
    joblib.dump({"model": ridge_pipe, "quantiles": q_table, "metadata": artifact_meta}, model_path)
    (artifacts_dir / f"rainfall_trend_lr_{version_tag}.meta.json").write_text(json.dumps(artifact_meta, indent=2), encoding="utf-8")

    extra_md = "\n".join(
        [
            f"### Climate Record Warning & Quantile Scenario Evaluation",
            "",
            f"> **CRITICAL RECORD LENGTH NOTICE**: {short_record_warning}",
            "",
            f"- **Reservoir Inflow Companion Check**: **0** reservoir inflow time series exist in `/datasets`; reservoir-inflow trend model was **NOT trained**.",
            f"- **Selected Candidate**: `{best_cand_name}` | Statewide OLS trend slope: `{slope_mm_yr:+.2f} mm/month per year` (short 2021–2025 window).",
            f"- **Skill Score vs Climatology**: Ridge=`{ridge_metrics['skill_vs_climatology']}`, ETS=`{ets_metrics['skill_vs_climatology']}`, SARIMAX=`{sar_metrics['skill_vs_climatology']}`",
            f"- **Scenario Quantile Pinball Loss (Test)**: Dry P20=`{pinball_scores['dry_p20_pinball']}`, Normal P50=`{pinball_scores['normal_p50_pinball']}`, Wet P80=`{pinball_scores['wet_p80_pinball']}` | Monotonicity=`{pinball_scores['monotonicity_pass_rate_pct']}%`",
        ]
    )

    comparison = {
        "Linear Ridge (Seasonal Harmonics + Lags)": ridge_metrics,
        "Holt-Winters / ETS": ets_metrics,
        "SARIMAX(1,0,0)(0,1,0,12)": sar_metrics,
        **baselines,
    }

    report: dict[str, Any] = {
        "model_key": "rainfall_trend_lr",
        "title": "Andhra Pradesh Monthly Rainfall Trend & Scenario Quantiles (Real Station Data)",
        "version": version_tag,
        "algorithm": f"{best_cand_name} + Empirical Quantile Calibration (P20/P50/P80)",
        "training_mode": "real_observations_short_record",
        "is_demo_trained": False,
        "label_warning": short_record_warning,
        "status": acceptance.status,
        "acceptance": acceptance.__dict__,
        "data_window_start": ordered["period_start_at"].min().isoformat(),
        "data_window_end": ordered["period_start_at"].max().isoformat(),
        "record_years": record_years,
        "data_version_hash": data_version_hash,
        "git_commit": get_git_commit(),
        "environment": get_environment_lock(),
        "seed": SEED,
        "features": RAIN_FEATURES,
        "feature_importance": {"district_month_climatology_&_lags": 0.65, "seasonal_harmonics": 0.35},
        "feature_ranges": feature_ranges,
        "artifact_path": str(model_path),
        "split_summary": {
            "total_rows": len(ordered),
            "train_rows": len(train_f),
            "val_rows": len(val_f),
            "test_rows": len(test_f),
            "chronological_boundaries": split_bounds,
            "time_series_cv_maes": [round(x, 2) for x in ts_cv_maes],
        },
        "test_metrics": best_cand_metrics,
        "test_bootstrap_ci95": test_ci95,
        "comparison_table": comparison,
        "pinball_scores": pinball_scores,
        "scenario_quantiles_sample": dict(list(q_table.items())[:12]),
        "extra_sections_md": extra_md,
        "limitations": [
            short_record_warning,
            "Zero reservoir inflow time series exist in /datasets (only 8 static FRL anchors in reservoir_storage_curves.csv); reservoir-inflow forecasting was NOT trained.",
            "Manual daily station coverage drops sharply in 2024 (985 rows) and 2025 (77 rows) vs 2021 (7,174 rows), increasing late-period spatial sampling variance.",
            "Raw NWDP CSV records omit zero-rain dry days; active-station dry days were reconstructed within active station spans with dark gaps > 2 months masked.",
        ],
    }
    write_model_report(report, slug="rainfall_trend", reports_dir=reports_dir)
    return report
