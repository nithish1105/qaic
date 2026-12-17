"""ML demand refinement, rainfall/inflow trend baselines, explainability, drift checks, and registry."""

from __future__ import annotations

import math
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import joblib
import numpy as np
import pandas as pd
from sklearn.ensemble import RandomForestRegressor
from sklearn.linear_model import LinearRegression
from sklearn.metrics import mean_absolute_error, r2_score, root_mean_squared_error
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from statsmodels.tsa.holtwinters import SimpleExpSmoothing

from app.core.config import get_settings
from app.ml.features import (
    FEATURE_COLUMNS,
    assert_no_temporal_leakage,
    build_feature_dataframe,
    build_region_cv_indices,
    build_time_series_cv_indices,
    chronological_train_test_split,
    compute_baseline_stats,
)
from app.models.agriculture import VillageCropArea
from app.models.demand import MLModelRegistry, VillageDemandPeriod
from app.models.regions import Village
from app.models.timeseries import GroundwaterObservation, RainfallObservation, ReservoirObservation, SatelliteObservation


@dataclass(frozen=True)
class TrainedModelReport:
    model_key: str
    version: str
    metrics: dict[str, Any]
    is_demo_trained: bool


def evaluate_regression_metrics(y_true: np.ndarray, y_pred: np.ndarray) -> dict[str, float]:
    """Compute MAE, RMSE, R2, and signed bias."""
    if len(y_true) == 0:
        return {"mae": 0.0, "rmse": 0.0, "r2": 0.0, "bias": 0.0}
    mae = float(mean_absolute_error(y_true, y_pred))
    rmse = float(root_mean_squared_error(y_true, y_pred))
    r2 = float(r2_score(y_true, y_pred)) if len(y_true) >= 2 and float(np.std(y_true)) > 1e-8 else 0.0
    bias = float(np.mean(y_pred - y_true))
    return {
        "mae": round(mae, 2),
        "rmse": round(rmse, 2),
        "r2": round(r2, 4),
        "bias": round(bias, 2),
    }


def explain_demand_prediction(
    *,
    feature_row: dict[str, float],
    baseline_stats: dict[str, dict[str, float]],
    feature_importance: dict[str, float],
    fao56_field_m3: float,
    ml_pred_m3: float,
) -> dict[str, Any]:
    """Generate top contributing features & plain-language explanation for a prediction."""
    contributions: list[dict[str, Any]] = []
    human_labels = {
        "et0_mm_day": "Reference ET0 evapotranspiration",
        "rainfall_mm": "Weekly rainfall",
        "ndvi_mean": "Sentinel-2 NDVI crop vigor",
        "soil_moisture_index": "Soil moisture index",
        "paddy_share": "Paddy cropped area share",
        "week_index": "Crop growth stage week",
        "delivery_loss_factor": "Canal conveyance loss multiplier",
        "groundwater_depth_m": "Groundwater depth",
    }
    for fname, imp in feature_importance.items():
        stats = baseline_stats.get(fname) or {"mean": 0.0, "std": 1.0}
        val = float(feature_row.get(fname, stats["mean"]))
        z = (val - stats["mean"]) / max(1e-6, stats["std"])
        score = abs(z) * float(imp)
        direction = "above" if z >= 0.25 else ("below" if z <= -0.25 else "near")
        contributions.append(
            {
                "feature": fname,
                "label": human_labels.get(fname, fname),
                "value": round(val, 3),
                "baseline_mean": round(stats["mean"], 3),
                "importance": round(float(imp), 4),
                "z_score": round(z, 2),
                "impact_score": round(score, 4),
                "direction": direction,
            }
        )
    contributions.sort(key=lambda c: c["impact_score"], reverse=True)
    top = contributions[:3]
    reasons = [f"{c['label']} ({c['direction']} seasonal norm: {c['value']})" for c in top]
    delta_pct = ((ml_pred_m3 - fao56_field_m3) / max(1.0, fao56_field_m3)) * 100.0
    summary = (
        f"ML prediction differs from FAO-56 physics baseline by {delta_pct:+.1f}%, driven mainly by: "
        + "; ".join(reasons)
        + "."
    )
    return {"top_features": top, "summary": summary, "delta_vs_fao56_pct": round(delta_pct, 2)}


def check_feature_drift(
    *,
    feature_rows: list[dict[str, float]],
    baseline_stats: dict[str, dict[str, float]],
) -> dict[str, Any]:
    """Flag out-of-range features or >2.5 sigma shift relative to training data distribution."""
    if not feature_rows or not baseline_stats:
        return {"drift_detected": False, "out_of_range_features": [], "checked_rows": len(feature_rows)}
    df = pd.DataFrame(feature_rows)
    flagged: list[dict[str, Any]] = []
    for col, stats in baseline_stats.items():
        if col not in df.columns:
            continue
        cur_mean = float(df[col].mean())
        z = abs(cur_mean - stats["mean"]) / max(1e-6, stats["std"])
        out_range = cur_mean < stats["min"] or cur_mean > stats["max"]
        if z > 2.5 or out_range:
            flagged.append(
                {
                    "feature": col,
                    "current_mean": round(cur_mean, 3),
                    "train_range": [stats["min"], stats["max"]],
                    "z_score": round(z, 2),
                }
            )
    return {
        "drift_detected": len(flagged) > 0,
        "out_of_range_features": flagged,
        "checked_rows": len(feature_rows),
    }


async def train_and_register_models(
    db: AsyncSession,
    *,
    season: str = "kharif",
    year: int = 2025,
    version_tag: str | None = None,
    trained_by_user_id: str | None = None,
) -> list[TrainedModelReport]:
    """Train Random Forest demand, Linear Regression rainfall trend, and Seasonal Inflow models cleanly."""
    vtag = version_tag or datetime.now(timezone.utc).strftime("v%Y%m%d%H%M")
    artifacts_dir = Path(get_settings().ml_artifacts_dir)
    artifacts_dir.mkdir(parents=True, exist_ok=True)

    # Gather normal-scenario weekly physics baseline rows
    demand_rows = list(
        (
            await db.execute(
                select(VillageDemandPeriod).where(
                    VillageDemandPeriod.season == season,
                    VillageDemandPeriod.year == year,
                    VillageDemandPeriod.period_type == "weekly",
                    VillageDemandPeriod.scenario == "normal",
                )
            )
        )
        .scalars()
        .all()
    )
    if len(demand_rows) < 6:
        return []

    villages = {v.lgd_code: v for v in (await db.execute(select(Village))).scalars().all()}
    sat_rows = list((await db.execute(select(SatelliteObservation))).scalars().all())
    gw_rows = list((await db.execute(select(GroundwaterObservation))).scalars().all())
    vca_rows = list(
        (await db.execute(select(VillageCropArea).where(VillageCropArea.season == season, VillageCropArea.year == year)))
        .scalars()
        .all()
    )

    # Index latest/closest EO and GW per village
    sat_by_village: dict[int, list[SatelliteObservation]] = {}
    for s in sat_rows:
        if s.village_lgd_code is not None:
            sat_by_village.setdefault(s.village_lgd_code, []).append(s)

    gw_by_village: dict[int, list[GroundwaterObservation]] = {}
    for g in gw_rows:
        if g.village_lgd_code is not None:
            gw_by_village.setdefault(g.village_lgd_code, []).append(g)

    paddy_share_by_village: dict[int, float] = {}
    area_tot_by_v: dict[int, float] = {}
    for vca in vca_rows:
        area_tot_by_v[vca.village_lgd_code] = area_tot_by_v.get(vca.village_lgd_code, 0.0) + float(vca.area_ha)
    for row in demand_rows:
        paddy_area = sum(
            float(c.get("area_ha", 0.0))
            for c in (row.crop_breakdown_json or [])
            if "PADDY" in str(c.get("crop_code", "")).upper()
        )
        paddy_share_by_village[row.village_lgd_code] = paddy_area / max(1.0, row.total_area_ha)

    feature_records: list[dict[str, Any]] = []
    rng = np.random.default_rng(42)
    for r in demand_rows:
        v = villages.get(r.village_lgd_code)
        sats = sat_by_village.get(r.village_lgd_code, [])
        ndvi = float(np.mean([s.ndvi_mean for s in sats])) if sats else 0.55
        smi = float(np.mean([s.soil_moisture_index for s in sats])) if sats else 0.50
        gws = gw_by_village.get(r.village_lgd_code, [])
        gw_depth = float(np.mean([g.depth_to_water_m for g in gws])) if gws else 8.5

        # Synthetic target when field metering absent: FAO-56 field demand adjusted slightly by SMI & NDVI
        field_factor = 1.0 + 0.08 * (0.55 - smi) + 0.04 * (ndvi - 0.55) + float(rng.normal(0.0, 0.025))
        target_m3 = max(0.0, r.field_demand_m3 * field_factor)

        feature_records.append(
            {
                "demand_id": r.id,
                "village_lgd_code": r.village_lgd_code,
                "mandal_lgd_code": v.mandal_lgd_code if v else 0,
                "district_lgd_code": r.district_lgd_code,
                "period_start_at": r.period_start_at,
                "et0_mm_day": float(r.et0_mm_day),
                "rainfall_mm": float(r.rainfall_mm),
                "ndvi_mean": ndvi,
                "soil_moisture_index": smi,
                "paddy_share": paddy_share_by_village.get(r.village_lgd_code, 0.65),
                "week_index": float(r.period_index),
                "delivery_loss_factor": float(r.delivery_loss_factor),
                "groundwater_depth_m": gw_depth,
                "fao56_field_m3": float(r.field_demand_m3),
                "target_m3": target_m3,
            }
        )

    df = build_feature_dataframe(feature_records)
    split = chronological_train_test_split(df, train_fraction=0.75)
    assert_no_temporal_leakage(split.train_df, split.test_df)

    X_train = split.train_df[FEATURE_COLUMNS].to_numpy(dtype=float)
    y_train = split.train_df["target_m3"].to_numpy(dtype=float)
    X_test = split.test_df[FEATURE_COLUMNS].to_numpy(dtype=float) if not split.test_df.empty else X_train
    y_test = split.test_df["target_m3"].to_numpy(dtype=float) if not split.test_df.empty else y_train

    rf = RandomForestRegressor(n_estimators=120, max_depth=8, random_state=42, n_jobs=1)
    rf.fit(X_train, y_train)
    test_preds = rf.predict(X_test)
    holdout_metrics = evaluate_regression_metrics(y_test, test_preds)

    # Time-series CV across chronological periods
    ts_folds = build_time_series_cv_indices(df, n_splits=3)
    ts_maes: list[float] = []
    for tr_idx, val_idx in ts_folds:
        cv_rf = RandomForestRegressor(n_estimators=80, max_depth=8, random_state=42, n_jobs=1)
        cv_rf.fit(df.iloc[tr_idx][FEATURE_COLUMNS].to_numpy(float), df.iloc[tr_idx]["target_m3"].to_numpy(float))
        vp = cv_rf.predict(df.iloc[val_idx][FEATURE_COLUMNS].to_numpy(float))
        ts_maes.append(float(mean_absolute_error(df.iloc[val_idx]["target_m3"].to_numpy(float), vp)))

    # Spatial CV across mandals
    reg_folds = build_region_cv_indices(df, group_col="mandal_lgd_code", n_splits=3)
    reg_maes: list[float] = []
    for tr_idx, val_idx in reg_folds:
        cv_rf = RandomForestRegressor(n_estimators=80, max_depth=8, random_state=42, n_jobs=1)
        cv_rf.fit(df.iloc[tr_idx][FEATURE_COLUMNS].to_numpy(float), df.iloc[tr_idx]["target_m3"].to_numpy(float))
        vp = cv_rf.predict(df.iloc[val_idx][FEATURE_COLUMNS].to_numpy(float))
        reg_maes.append(float(mean_absolute_error(df.iloc[val_idx]["target_m3"].to_numpy(float), vp)))

    baseline_stats = compute_baseline_stats(split.train_df, FEATURE_COLUMNS)
    importances = {
        fname: round(float(imp), 4)
        for fname, imp in sorted(zip(FEATURE_COLUMNS, rf.feature_importances_), key=lambda kv: kv[1], reverse=True)
    }

    rf_metrics = {
        **holdout_metrics,
        "time_cv_folds": len(ts_folds),
        "time_cv_mae": round(float(np.mean(ts_maes)), 2) if ts_maes else holdout_metrics["mae"],
        "region_cv_folds": len(reg_folds),
        "region_cv_mae": round(float(np.mean(reg_maes)), 2) if reg_maes else holdout_metrics["mae"],
        "train_rows": int(len(split.train_df)),
        "test_rows": int(len(split.test_df)),
        "cutoff_timestamp": split.cutoff_timestamp,
    }

    rf_artifact = artifacts_dir / f"demand_rf_{vtag}.joblib"
    joblib.dump(rf, rf_artifact)

    row_by_id = {r.id: r for r in demand_rows}
    all_X = df[FEATURE_COLUMNS].to_numpy(dtype=float)
    all_preds = rf.predict(all_X)
    for rec, pred_val in zip(feature_records, all_preds):
        target_row = row_by_id[rec["demand_id"]]
        pred_f = round(float(pred_val), 2)
        target_row.ml_refined_m3 = pred_f
        target_row.ml_model_version = f"demand_rf:{vtag}"
        target_row.ml_explanation_json = explain_demand_prediction(
            feature_row={k: float(rec[k]) for k in FEATURE_COLUMNS},
            baseline_stats=baseline_stats,
            feature_importance=importances,
            fao56_field_m3=float(target_row.field_demand_m3),
            ml_pred_m3=pred_f,
        )

    # Models never auto-publish: register is_active=False until analyst/water_admin activates
    rf_reg = MLModelRegistry(
        model_key="demand_rf",
        title="Random Forest Crop-Water Refinement Model",
        version=vtag,
        algorithm="scikit-learn RandomForestRegressor (time-aware split)",
        training_mode="demo_trained_synthetic",
        is_demo_trained=True,
        is_active=False,
        data_window_start=pd.to_datetime(df["period_start_at"]).min().to_pydatetime(),
        data_window_end=pd.to_datetime(df["period_start_at"]).max().to_pydatetime(),
        feature_names_json=FEATURE_COLUMNS,
        training_baseline_stats_json=baseline_stats,
        metrics_json=rf_metrics,
        feature_importance_json=importances,
        artifact_path=str(rf_artifact),
        notes="Demo-trained: not field validated. Uses FAO-56 simulated response labels pending metered canal/outlet telemetry.",
        trained_by=trained_by_user_id,
    )
    db.add(rf_reg)

    reports = [
        TrainedModelReport(model_key="demand_rf", version=vtag, metrics=rf_metrics, is_demo_trained=True),
    ]

    # 2. Linear Regression Rainfall Trend Baseline
    rain_rows = list((await db.execute(select(RainfallObservation).order_by(RainfallObservation.observed_at.asc()))).scalars().all())
    if len(rain_rows) >= 14:
        rdf = pd.DataFrame(
            [{"dt": r.observed_at, "mm": r.rainfall_mm} for r in rain_rows]
        )
        rdf["week"] = pd.to_datetime(rdf["dt"], utc=True).dt.isocalendar().week.astype(int)
        weekly_r = rdf.groupby("week", as_index=False)["mm"].mean().sort_values("week")
        X_r = weekly_r[["week"]].to_numpy(float)
        y_r = weekly_r["mm"].to_numpy(float)
        cut_r = max(2, int(len(X_r) * 0.75))
        lr = LinearRegression()
        lr.fit(X_r[:cut_r], y_r[:cut_r])
        pred_r = lr.predict(X_r[cut_r:]) if cut_r < len(X_r) else lr.predict(X_r)
        true_r = y_r[cut_r:] if cut_r < len(y_r) else y_r
        lr_metrics = {
            **evaluate_regression_metrics(true_r, pred_r),
            "slope_mm_per_week": round(float(lr.coef_[0]), 4),
            "intercept": round(float(lr.intercept_), 3),
        }
        lr_reg = MLModelRegistry(
            model_key="rainfall_trend_lr",
            title="Weekly Rainfall OLS Linear Trend Baseline",
            version=vtag,
            algorithm="scikit-learn LinearRegression",
            training_mode="demo_trained_synthetic",
            is_demo_trained=True,
            is_active=False,
            data_window_start=pd.to_datetime(rdf["dt"]).min().to_pydatetime(),
            data_window_end=pd.to_datetime(rdf["dt"]).max().to_pydatetime(),
            feature_names_json=["week_of_year"],
            training_baseline_stats_json={"week_of_year": {"mean": float(X_r.mean()), "std": float(max(1.0, X_r.std())), "min": float(X_r.min()), "max": float(X_r.max())}},
            metrics_json=lr_metrics,
            feature_importance_json={"week_of_year": 1.0},
            notes="Classical baseline tracking intra-seasonal precipitation drift.",
            trained_by=trained_by_user_id,
        )
        db.add(lr_reg)
        reports.append(TrainedModelReport(model_key="rainfall_trend_lr", version=vtag, metrics=lr_metrics, is_demo_trained=True))

    # 3. Seasonal Reservoir Inflow Baseline (statsmodels SimpleExpSmoothing)
    res_obs = list((await db.execute(select(ReservoirObservation).order_by(ReservoirObservation.observed_at.asc()))).scalars().all())
    inflow_vals = np.array([float(r.inflow_cusecs or 1200.0) for r in res_obs], dtype=float)
    if len(inflow_vals) < 12:
        # Synthesize demo inflow series aligned with monsoon weeks for baseline benchmark
        inflow_vals = np.array([2800.0 + 1800.0 * math.sin(i / 4.0) + 120.0 * (i % 3) for i in range(18)], dtype=float)
    cut_in = max(4, int(len(inflow_vals) * 0.75))
    ses = SimpleExpSmoothing(inflow_vals[:cut_in], initialization_method="estimated").fit()
    preds_in = ses.forecast(max(1, len(inflow_vals) - cut_in))
    in_metrics = evaluate_regression_metrics(inflow_vals[cut_in:], np.asarray(preds_in, dtype=float))
    in_reg = MLModelRegistry(
        model_key="inflow_seasonal",
        title="Reservoir Inflow Exponential Smoothing Baseline",
        version=vtag,
        algorithm="statsmodels SimpleExpSmoothing",
        training_mode="demo_trained_synthetic",
        is_demo_trained=True,
        is_active=False,
        data_window_start=pd.to_datetime(df["period_start_at"]).min().to_pydatetime(),
        data_window_end=pd.to_datetime(df["period_start_at"]).max().to_pydatetime(),
        feature_names_json=["lagged_inflow_cusecs"],
        training_baseline_stats_json={"lagged_inflow_cusecs": {"mean": round(float(inflow_vals.mean()), 2), "std": round(float(max(1.0, inflow_vals.std())), 2), "min": round(float(inflow_vals.min()), 2), "max": round(float(inflow_vals.max()), 2)}},
        metrics_json=in_metrics,
        feature_importance_json={"lagged_inflow_cusecs": 1.0},
        notes="Classical seasonal inflow smoothing reference benchmark for Prompt 6 storage balance.",
        trained_by=trained_by_user_id,
    )
    db.add(in_reg)
    reports.append(TrainedModelReport(model_key="inflow_seasonal", version=vtag, metrics=in_metrics, is_demo_trained=True))

    await db.flush()
    return reports
