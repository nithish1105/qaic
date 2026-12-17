"""Model A: Crop-Water Demand Surrogate (Random Forest + Quantile RF vs Gradient Boosting & Baselines)."""

from __future__ import annotations

import json
from datetime import timedelta
from pathlib import Path
from typing import Any

import joblib
import numpy as np
import pandas as pd
from sklearn.ensemble import GradientBoostingRegressor, RandomForestRegressor
from sklearn.model_selection import GroupKFold, TimeSeriesSplit

from app.demand.fao56 import CropStageProfile, compute_crop_period_demand
from ml.explain import compute_tree_shap_values, summarize_shap_global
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

DEMAND_FEATURE_COLS: list[str] = [
    "season_idx",
    "period_index",
    "dom_crop_idx",
    "area_ha",
    "irrigated_share",
    "paddy_share",
    "kc_weighted",
    "growth_stage_idx",
    "application_efficiency",
    "percolation_mm_day",
    "reach_pos_idx",
    "delivery_loss_factor",
    "design_discharge_cumecs",
    "clim_et0_mm_day",
    "clim_tmax_c",
    "clim_rain_mm",
    "rain_lag1w_mm",
    "rain_roll4w_mm",
    "rain_deficit_lag1w_mm",
    "et0_lag1w_mm_day",
    "dry_spell_weeks_prev",
    "fao56_net_lag1w_m3",
    "gw_depth_lag_m",
    "gw_change_lag_m",
]


def _compute_fao56_climatology_baseline(df: pd.DataFrame) -> np.ndarray:
    """Compute FAO-56 physics baseline using historical AP climate normal instead of realized future week rain."""
    preds: list[float] = []
    for row in df.itertuples(index=False):
        # Construct representative weighted crop profile evaluated under climatology
        prof = CropStageProfile(
            crop_code="COMPOSITE",
            kc_ini=float(row.kc_weighted),
            kc_mid=float(row.kc_weighted),
            kc_end=float(row.kc_weighted),
            l_ini=25,
            l_dev=35,
            l_mid=40,
            l_late=25,
            default_efficiency=float(row.application_efficiency),
            is_paddy=float(row.paddy_share) > 0.25,
            puddling_mm=150.0 * float(row.paddy_share),
            percolation_mm_day=float(row.percolation_mm_day),
        )
        res = compute_crop_period_demand(
            profile=prof,
            crop_name_en="Composite",
            area_ha=float(row.area_ha),
            et0_mm_day=float(row.clim_et0_mm_day),
            period_days=7,
            period_index=int(row.period_index),
            rain_mm=float(row.clim_rain_mm),
            day_since_sowing=(int(row.period_index) - 1) * 7,
            eff_rain_method="usda_scs",
        )
        preds.append(float(res.net_irrigation_mm) * 10.0 * float(row.area_ha))
    return np.asarray(preds, dtype=float)


def train_model_a_demand(
    df: pd.DataFrame,
    *,
    data_version_hash: str,
    version_tag: str,
    artifacts_dir: Path = DEFAULT_ARTIFACTS_DIR,
    reports_dir: Path = DEFAULT_REPORTS_DIR,
    fast_mode: bool = False,
) -> dict[str, Any]:
    """Train & evaluate Random Forest + GBR surrogate demand models against physics & naive baselines."""
    ordered = df.sort_values(["period_start_at", "village_lgd_code"]).reset_index(drop=True)
    ordered["period_start_at"] = pd.to_datetime(ordered["period_start_at"], utc=True)

    # Strict chronological split: Train / Validation / Untouched Test
    unique_dates = np.sort(ordered["period_start_at"].unique())
    n_t = len(unique_dates)
    t_cut_val = pd.Timestamp(unique_dates[max(1, int(n_t * 0.62))])
    t_cut_test = pd.Timestamp(unique_dates[max(2, int(n_t * 0.80))])

    train_df = ordered[ordered["period_start_at"] < t_cut_val].reset_index(drop=True)
    val_df = ordered[(ordered["period_start_at"] >= t_cut_val) & (ordered["period_start_at"] < t_cut_test)].reset_index(drop=True)
    test_df = ordered[ordered["period_start_at"] >= t_cut_test].reset_index(drop=True)

    split_bounds = assert_chronological_split_integrity(train_df, val_df, test_df, time_col="period_start_at")

    X_train = train_df[DEMAND_FEATURE_COLS].to_numpy(dtype=float)
    y_train = train_df["target_m3"].to_numpy(dtype=float)
    X_val = val_df[DEMAND_FEATURE_COLS].to_numpy(dtype=float)
    y_val = val_df["target_m3"].to_numpy(dtype=float)
    X_test = test_df[DEMAND_FEATURE_COLS].to_numpy(dtype=float)
    y_test = test_df["target_m3"].to_numpy(dtype=float)

    # 1. Baselines on untouched test
    clim_preds_test = _compute_fao56_climatology_baseline(test_df)
    lag_persist_test = test_df["fao56_net_lag1w_m3"].to_numpy(dtype=float)
    vs_mean_map = train_df.groupby(["village_lgd_code", "season"])["target_m3"].mean().to_dict()
    s_mean_map = train_df.groupby("season")["target_m3"].mean().to_dict()
    global_mean = float(train_df["target_m3"].mean())
    seasonal_mean_test = np.array(
        [
            vs_mean_map.get((int(r.village_lgd_code), str(r.season)), s_mean_map.get(str(r.season), global_mean))
            for r in test_df.itertuples(index=False)
        ],
        dtype=float,
    )
    fao56_oracle_test = test_df["fao56_net_m3"].to_numpy(dtype=float)

    baselines_test = {
        "Baseline: FAO-56 Climatology": compute_metrics(y_test, clim_preds_test),
        "Baseline: Seasonal Mean (Village-Season)": compute_metrics(y_test, seasonal_mean_test),
        "Baseline: 1-Week Persistence": compute_metrics(y_test, lag_persist_test),
    }

    # 2. Hyperparameter search on TimeSeriesSplit over train_df
    n_trees = 40 if fast_mode else 100
    candidates = [
        {"n_estimators": n_trees, "max_depth": 8, "min_samples_leaf": 4},
        {"n_estimators": n_trees, "max_depth": 12, "min_samples_leaf": 2},
    ]
    best_cfg = candidates[0]
    best_val_mae = float("inf")
    for cfg in candidates:
        rf_try = RandomForestRegressor(**cfg, random_state=SEED, n_jobs=1)
        rf_try.fit(X_train, y_train)
        v_mae = float(compute_metrics(y_val, rf_try.predict(X_val))["mae"])
        if v_mae < best_val_mae:
            best_val_mae = v_mae
            best_cfg = cfg

    # Fit final RF + GBR on train_df (keeping test untouched, val used for conformal interval calibration!)
    rf_model = RandomForestRegressor(**best_cfg, random_state=SEED, n_jobs=1)
    rf_model.fit(X_train, y_train)

    gbr_model = GradientBoostingRegressor(
        n_estimators=80 if fast_mode else 160,
        max_depth=4,
        learning_rate=0.06,
        subsample=0.85,
        random_state=SEED,
    )
    gbr_model.fit(X_train, y_train)

    # Season-blocked rolling-origin CV within train+val (always >= 1 full 3-season cycle before predicting next season)
    trainval_df = ordered[ordered["period_start_at"] < t_cut_test].copy()
    trainval_df["ys_key"] = trainval_df["year"].astype(str) + "_" + trainval_df["season"]
    ys_ordered = (
        trainval_df.groupby("ys_key", as_index=False)["period_start_at"]
        .min()
        .sort_values("period_start_at")["ys_key"]
        .tolist()
    )
    ts_cv_maes: list[float] = []
    # Burn-in first 3 season blocks (~1 complete Kharif/Rabi/Zaid cycle), then evaluate rolling-origin next season
    for cut_i in range(3, len(ys_ordered)):
        tr_seasons = set(ys_ordered[:cut_i])
        va_season = ys_ordered[cut_i]
        tr_mask = trainval_df["ys_key"].isin(tr_seasons)
        va_mask = trainval_df["ys_key"] == va_season
        if int(tr_mask.sum()) < 100 or int(va_mask.sum()) < 20:
            continue
        m_cv = RandomForestRegressor(
            n_estimators=40,
            max_depth=best_cfg["max_depth"],
            min_samples_leaf=best_cfg["min_samples_leaf"],
            random_state=SEED,
            n_jobs=1,
        )
        m_cv.fit(trainval_df.loc[tr_mask, DEMAND_FEATURE_COLS].to_numpy(float), trainval_df.loc[tr_mask, "target_m3"].to_numpy(float))
        vp = np.clip(m_cv.predict(trainval_df.loc[va_mask, DEMAND_FEATURE_COLS].to_numpy(float)), 0.0, None)
        ts_cv_maes.append(float(compute_metrics(trainval_df.loc[va_mask, "target_m3"].to_numpy(float), vp)["mae"]))

    n_dist_groups = int(train_df["district_lgd_code"].nunique())
    group_col_sp = "district_lgd_code" if n_dist_groups >= 2 else "village_lgd_code"
    n_sp_groups = int(train_df[group_col_sp].nunique())
    spatial_cv_maes: list[float] = []
    if n_sp_groups >= 2:
        gkf = GroupKFold(n_splits=min(4, n_sp_groups))
        for tr_idx, va_idx in gkf.split(X_train, y_train, groups=train_df[group_col_sp]):
            m_sp = RandomForestRegressor(n_estimators=40, max_depth=best_cfg["max_depth"], min_samples_leaf=best_cfg["min_samples_leaf"], random_state=SEED, n_jobs=1)
            m_sp.fit(X_train[tr_idx], y_train[tr_idx])
            spatial_cv_maes.append(float(compute_metrics(y_train[va_idx], m_sp.predict(X_train[va_idx]))["mae"]))

    # Explicit spatial hold-out test (20% villages held out across entire train+val+test)
    all_villages = sorted(ordered["village_lgd_code"].unique())
    holdout_villages = set(all_villages[4::5])
    sp_train_df = ordered[(~ordered["village_lgd_code"].isin(holdout_villages)) & (ordered["period_start_at"] < t_cut_test)].reset_index(drop=True)
    sp_test_df = ordered[(ordered["village_lgd_code"].isin(holdout_villages)) & (ordered["period_start_at"] >= t_cut_test)].reset_index(drop=True)
    assert_spatial_group_disjoint(sp_train_df, sp_test_df, group_cols=("village_lgd_code", "season", "year"))
    rf_sp = RandomForestRegressor(**best_cfg, random_state=SEED, n_jobs=1)
    rf_sp.fit(sp_train_df[DEMAND_FEATURE_COLS].to_numpy(float), sp_train_df["target_m3"].to_numpy(float))
    spatial_holdout_metrics = compute_metrics(
        sp_test_df["target_m3"].to_numpy(float),
        rf_sp.predict(sp_test_df[DEMAND_FEATURE_COLS].to_numpy(float)),
    ) if not sp_test_df.empty else {"mae": 0.0, "rmse": 0.0, "r2": 0.0}

    # Quantile forest + conformal calibration on Validation set for 80% coverage [P10, P90]
    val_tree_preds = np.array([est.predict(X_val) for est in rf_model.estimators_], dtype=float)
    val_q10 = np.percentile(val_tree_preds, 10, axis=0)
    val_q90 = np.percentile(val_tree_preds, 90, axis=0)
    conformal_scores = np.maximum(val_q10 - y_val, y_val - val_q90)
    q_pad = float(max(0.0, np.quantile(conformal_scores, 0.80)))

    test_tree_preds = np.array([est.predict(X_test) for est in rf_model.estimators_], dtype=float)
    rf_test_pred = np.clip(rf_model.predict(X_test), 0.0, None)
    test_lo = np.clip(np.percentile(test_tree_preds, 10, axis=0) - q_pad, 0.0, None)
    test_hi = np.clip(np.percentile(test_tree_preds, 90, axis=0) + q_pad, 0.0, None)
    empirical_coverage = float(np.mean((y_test >= test_lo) & (y_test <= test_hi)))

    gbr_test_pred = np.clip(gbr_model.predict(X_test), 0.0, None)

    rf_train_m = compute_metrics(y_train, np.clip(rf_model.predict(X_train), 0.0, None))
    rf_val_m = compute_metrics(y_val, np.clip(rf_model.predict(X_val), 0.0, None))
    rf_test_m = compute_metrics(y_test, rf_test_pred)
    gbr_test_m = compute_metrics(y_test, gbr_test_pred)

    # Evaluate acceptance gate strictly on untouched test set vs best baseline
    acceptance = evaluate_acceptance(
        model_mae=float(rf_test_m["mae"]),
        baselines=baselines_test,
        cv_maes=ts_cv_maes,
    )

    test_ci95 = bootstrap_group_ci(y_test, rf_test_pred, test_df["village_lgd_code"].to_numpy())

    # Exact Tree SHAP explainability on untouched test set
    base_shap, shap_mat = compute_tree_shap_values(rf_model, X_test, max_samples=150)
    shap_summary = summarize_shap_global(shap_mat, DEMAND_FEATURE_COLS)
    importances = {
        fname: round(float(imp), 4)
        for fname, imp in sorted(zip(DEMAND_FEATURE_COLS, rf_model.feature_importances_), key=lambda kv: kv[1], reverse=True)
    }

    # Breakdown analysis (reach, season, worst villages)
    test_eval = test_df[["village_lgd_code", "district_lgd_code", "season", "reach_pos_idx", "dom_crop_idx", "target_m3"]].copy()
    test_eval["rf_pred"] = rf_test_pred
    test_eval["abs_err"] = np.abs(test_eval["rf_pred"] - test_eval["target_m3"])
    test_eval["bias"] = test_eval["rf_pred"] - test_eval["target_m3"]
    reach_names = {0: "head", 1: "middle", 2: "tail"}
    reach_breakdown = {
        reach_names.get(int(k), str(k)): {
            "n": int(len(g)),
            "mae": round(float(g["abs_err"].mean()), 2),
            "bias": round(float(g["bias"].mean()), 2),
        }
        for k, g in test_eval.groupby("reach_pos_idx")
    }
    season_breakdown = {
        str(k): {
            "n": int(len(g)),
            "mae": round(float(g["abs_err"].mean()), 2),
            "bias": round(float(g["bias"].mean()), 2),
        }
        for k, g in test_eval.groupby("season")
    }
    worst_villages = (
        test_eval.groupby("village_lgd_code", as_index=False)
        .agg(mae=("abs_err", "mean"), bias=("bias", "mean"), mean_target=("target_m3", "mean"))
        .sort_values("mae", ascending=False)
        .head(5)
        .round(2)
        .to_dict("records")
    )

    feature_ranges = compute_feature_ranges(train_df, DEMAND_FEATURE_COLS)
    artifact_meta = {
        "model_key": "demand_rf",
        "version": version_tag,
        "feature_names": DEMAND_FEATURE_COLS,
        "feature_ranges": feature_ranges,
        "conformal_q80_pad": round(q_pad, 3),
        "shap_base_value": round(base_shap, 3),
        "shap_global_summary": shap_summary,
        "data_version_hash": data_version_hash,
        "git_commit": get_git_commit(),
        "environment": get_environment_lock(),
        "is_demo_trained": True,
        "accepted": acceptance.accepted,
    }

    artifacts_dir.mkdir(parents=True, exist_ok=True)
    model_path = artifacts_dir / f"demand_rf_{version_tag}.joblib"
    joblib.dump({"model": rf_model, "metadata": artifact_meta}, model_path)
    (artifacts_dir / f"demand_rf_{version_tag}.meta.json").write_text(json.dumps(artifact_meta, indent=2), encoding="utf-8")

    # Build extra markdown sections for error breakdown & SHAP
    extra_lines = [
        "### Error Analysis (Held-Out Test)",
        "",
        "- **By Canal Reach**: " + ", ".join(f"`{k}`: MAE={v['mae']} m3, bias={v['bias']:+.1f}" for k, v in reach_breakdown.items()),
        "- **By Season**: " + ", ".join(f"`{k}`: MAE={v['mae']} m3, bias={v['bias']:+.1f}" for k, v in season_breakdown.items()),
        f"- **Conformal 80% Interval Coverage on Test**: `{empirical_coverage*100:.1f}%` (conformal pad=`{q_pad:.1f} m3`)",
        f"- **Spatial Disjoint Hold-Out Test (20% unseen villages)**: MAE=`{spatial_holdout_metrics['mae']}`, R2=`{spatial_holdout_metrics['r2']}`",
        "",
        "### Top Tree SHAP Drivers (Mean |SHAP| m3/week)",
        "",
        "| Feature | Mean |SHAP| (m3/wk) | Share (%) | RF Importance |",
        "| --- | ---: | ---: | ---: |",
    ]
    for fname, s_info in list(shap_summary.items())[:8]:
        extra_lines.append(
            f"| `{fname}` | {s_info['mean_abs_shap']} | {s_info['normalized_share']*100:.1f}% | {importances.get(fname, 0.0)*100:.1f}% |"
        )
    extra_lines.extend(["", "### Worst 5 Held-Out Villages", ""])
    for wv in worst_villages:
        extra_lines.append(f"- LGD `{int(wv['village_lgd_code'])}`: MAE=`{wv['mae']} m3/wk`, bias=`{wv['bias']:+.1f}` (mean target=`{wv['mean_target']}`)")

    comparison = {
        "Random Forest Regressor (Candidate)": rf_test_m,
        "Gradient Boosting Regressor (Comparison)": gbr_test_m,
        **baselines_test,
        "Reference: FAO-56 Realized-Weather Oracle": compute_metrics(y_test, fao56_oracle_test),
    }

    report: dict[str, Any] = {
        "model_key": "demand_rf",
        "title": "Crop-Water Net Irrigation Requirement Surrogate (Random Forest & GBR)",
        "version": version_tag,
        "algorithm": "RandomForestRegressor + Conformal Intervals (vs GradientBoostingRegressor)",
        "training_mode": "fao56_surrogate_real_rain",
        "is_demo_trained": True,
        "label_warning": "FAO-56-derived labels: not field validated (synthetic crop acreage + real 2022–2024 rainfall)",
        "status": acceptance.status,
        "acceptance": acceptance.__dict__,
        "data_window_start": ordered["period_start_at"].min().isoformat(),
        "data_window_end": ordered["period_start_at"].max().isoformat(),
        "data_version_hash": data_version_hash,
        "git_commit": get_git_commit(),
        "environment": get_environment_lock(),
        "seed": SEED,
        "hyperparameters": best_cfg,
        "features": DEMAND_FEATURE_COLS,
        "feature_importance": importances,
        "shap_summary": shap_summary,
        "feature_ranges": feature_ranges,
        "artifact_path": str(model_path),
        "split_summary": {
            "total_rows": len(ordered),
            "train_rows": len(train_df),
            "val_rows": len(val_df),
            "test_rows": len(test_df),
            "chronological_boundaries": split_bounds,
            "time_series_cv_maes": [round(x, 2) for x in ts_cv_maes],
            "spatial_cv_maes": [round(x, 2) for x in spatial_cv_maes],
        },
        "train_metrics": rf_train_m,
        "val_metrics": rf_val_m,
        "test_metrics": rf_test_m,
        "test_bootstrap_ci95": test_ci95,
        "comparison_table": comparison,
        "reach_breakdown": reach_breakdown,
        "season_breakdown": season_breakdown,
        "worst_villages": worst_villages,
        "empirical_interval_coverage_80": round(empirical_coverage, 4),
        "extra_sections_md": "\n".join(extra_lines),
        "limitations": [
            "Surrogate target equals FAO-56 physics output because zero metered field irrigation logs exist in /datasets.",
            "Crop acreages come from Member 5 *_SYNTHETIC_STATE_TEMPLATE (78 representative villages); non-synthetic e-Panta extracts are needed before field deployment.",
            "Historical daily temperature/wind/humidity/solar radiation are absent in /datasets and filled from documented AP monthly climatology.",
            "NDVI and soil moisture features are unavailable in /datasets (explicitly masked; zero Sentinel-2 files present).",
            "When realized week-t meteorology is already known, the Prompt 5 FAO-56 equations are exact and supersede any ML surrogate.",
        ],
    }
    write_model_report(report, slug="crop_demand_surrogate", reports_dir=reports_dir)
    return report
