"""Tests for /datasets audit, schema validation, Parquet storage, causality/leakage, reproducibility & inference fallback."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from pathlib import Path

import numpy as np
import pandas as pd
import pytest
from httpx import AsyncClient
from sklearn.ensemble import GradientBoostingRegressor, RandomForestRegressor
from sqlalchemy import select

from app.demand.demo_seed import seed_demo_demand
from app.ml.inference import FAO56_BASELINE_VERSION, load_model_bundle, predict_demand_with_fallback
from ml.audit_datasets import run_audit
from ml.explain import compute_tree_shap_values
from ml.models.common import evaluate_acceptance
from ml.models.model_a_demand import DEMAND_FEATURE_COLS, train_model_a_demand
from ml.pipeline.features import build_rainfall_monthly_table
from ml.pipeline.leakage import (
    assert_causal_lag_invariance,
    assert_chronological_split_integrity,
    assert_spatial_group_disjoint,
)
from ml.pipeline.loaders import LoadedDatasets
from ml.pipeline.schemas import GROUNDWATER_SCHEMA, cusecs_to_cumecs, normalize_season, parse_ist_to_utc
from ml.pipeline.storage import PARQUET_MAGIC, read_feature_parquet, write_feature_parquet
from ml.run_all import run_pipeline_and_training
from tests.conftest import create_test_official, login_official


def test_parquet_roundtrip_and_data_version_hash(tmp_path: Path) -> None:
    df = pd.DataFrame(
        {
            "village_lgd_code": [589072, 589725],
            "village_name": ["మల్లవిల్లి", "Manginapudi"],
            "period_start_at": pd.to_datetime(["2024-07-01T00:00:00Z", "2024-07-08T00:00:00Z"], utc=True),
            "rainfall_mm": [12.5, float("nan")],
            "is_demo": [False, True],
        }
    )
    pq_path = tmp_path / "sample.parquet"
    manifest = write_feature_parquet(
        df,
        pq_path,
        table_name="test_tbl",
        input_checksums={"src.csv": "abc123"},
    )
    raw = pq_path.read_bytes()
    assert raw.startswith(PARQUET_MAGIC) and raw.endswith(PARQUET_MAGIC)
    assert len(manifest["data_version_hash"]) == 64

    df_back, meta_back = read_feature_parquet(pq_path)
    assert len(df_back) == 2
    assert list(df_back["village_lgd_code"]) == [589072, 589725]
    assert list(df_back["village_name"]) == ["మల్లవిల్లి", "Manginapudi"]
    assert np.isclose(df_back["rainfall_mm"].iloc[0], 12.5)
    assert np.isnan(df_back["rainfall_mm"].iloc[1])
    assert meta_back["data_version_hash"] == manifest["data_version_hash"]


def test_schema_units_season_and_timezone_normalization() -> None:
    # Exact 1 cumec == 35.3146667 cusecs
    assert abs(cusecs_to_cumecs(35.3146667) - 1.0) < 1e-5
    assert normalize_season("Perennial") == ["kharif", "rabi", "zaid"]
    assert normalize_season("Kharif") == ["kharif"]

    ts = parse_ist_to_utc(pd.Series(["01-07-2024 06:00", "2024-07-01T12:00:00+05:30"]), dayfirst=True)
    # 06:00 IST == 00:30 UTC
    assert ts.iloc[0].hour == 0 and ts.iloc[0].minute == 30
    assert ts.iloc[1].hour == 6 and ts.iloc[1].minute == 30

    gw_df = pd.DataFrame(
        {
            "station": ["StnA", "StnB"],
            "district_lgd_code": [510, 510],
            "observed_at": ts,
            "depth_m": [8.4, 250.0],  # 250.0 exceeds physical max 150.0 m
            "latitude": [16.5, 16.6],
            "longitude": [80.9, 81.0],
        }
    )
    res = GROUNDWATER_SCHEMA.validate(gw_df)
    assert not res.passed
    assert len(res.valid_df) == 1
    assert res.violations["depth_m.le(150.0)"] == 1


def test_causal_rainfall_feature_builder_hand_checked(tmp_path: Path) -> None:
    # Hand-checked 4-month series for district 510: [10, 20, 30, 40]
    rain_m = pd.DataFrame(
        {
            "district_lgd_code": [510, 510, 510, 510],
            "year": [2024, 2024, 2024, 2024],
            "month": [6, 7, 8, 9],
            "rainfall_mm": [10.0, 20.0, 30.0, 40.0],
            "rain_days_recorded": [2.0, 4.0, 6.0, 8.0],
            "active_stations": [3, 3, 3, 3],
            "period_start_at": pd.to_datetime(["2024-06-01", "2024-07-01", "2024-08-01", "2024-09-01"], utc=True),
            "season": ["kharif", "kharif", "kharif", "kharif"],
            "is_demo": [False, False, False, False],
        }
    )
    dummy = LoadedDatasets(
        rainfall_daily_clean=pd.DataFrame(),
        rainfall_monthly_district=rain_m,
        groundwater_clean=pd.DataFrame(),
        groundwater_quarterly_station=pd.DataFrame(),
        crop_kc_stages=pd.DataFrame(),
        district_sowing_calendars=pd.DataFrame(),
        village_crop_areas=pd.DataFrame(),
        canal_hydraulics=pd.DataFrame(),
        canal_losses=pd.DataFrame(),
        village_outlet_mapping=pd.DataFrame(),
        village_population=pd.DataFrame(),
        input_checksums={"r.csv": "chk"},
        cleaning_reports={},
        join_stats={},
    )
    feat_df, _ = build_rainfall_monthly_table(dummy, features_dir=tmp_path)
    # Row 0 (June) cannot see anything -> lag1m = NaN; Row 3 (Sept) sees lag1m=30, roll3m=(10+20+30)/3=20.0
    assert np.isnan(feat_df["rain_lag1m_mm"].iloc[0])
    assert np.isclose(feat_df["rain_lag1m_mm"].iloc[3], 30.0)
    assert np.isclose(feat_df["rain_roll3m_mean_mm"].iloc[3], 20.0)
    assert_causal_lag_invariance(
        feat_df,
        group_col="district_lgd_code",
        time_col="period_start_at",
        raw_col="rainfall_mm",
        lag_col="rain_lag1m_mm",
    )

    # Perturb future month (Sept -> 999.0) and verify June..Aug features stay bit-identical
    rain_m2 = rain_m.copy()
    rain_m2.loc[3, "rainfall_mm"] = 999.0
    dummy.rainfall_monthly_district = rain_m2
    feat_df2, _ = build_rainfall_monthly_table(dummy, features_dir=tmp_path)
    pd.testing.assert_frame_equal(
        feat_df.iloc[:3].drop(columns=["rainfall_mm"]),
        feat_df2.iloc[:3].drop(columns=["rainfall_mm"]),
    )


def test_leakage_split_integrity_and_shap_additivity() -> None:
    base = datetime(2024, 1, 1, tzinfo=timezone.utc)
    df = pd.DataFrame(
        {
            "period_start_at": [base + timedelta(days=7 * i) for i in range(9)],
            "village_lgd_code": [589072, 589073, 589074] * 3,
            "season": ["kharif"] * 9,
            "year": [2024] * 9,
        }
    )
    tr, va, te = df.iloc[:4], df.iloc[4:6], df.iloc[6:]
    bounds = assert_chronological_split_integrity(tr, va, te)
    assert bounds["train_end"] < bounds["test_start"]

    # Overlapping timestamp fails
    with pytest.raises(AssertionError, match="Temporal leakage"):
        assert_chronological_split_integrity(df.iloc[:5], va, te)

    # Spatial group overlap fails
    tr_sp = pd.DataFrame({"village_lgd_code": [589072], "season": ["kharif"], "year": [2024]})
    te_sp = pd.DataFrame({"village_lgd_code": [589072], "season": ["kharif"], "year": [2024]})
    with pytest.raises(AssertionError, match="Spatial/group leakage"):
        assert_spatial_group_disjoint(tr_sp, te_sp)

    # Exact Tree SHAP additivity on RF + GBR
    rng = np.random.default_rng(42)
    X = rng.normal(size=(30, 4))
    y = 3.0 * X[:, 0] - 1.5 * X[:, 1] + X[:, 2]
    for model in (
        RandomForestRegressor(n_estimators=8, max_depth=3, random_state=42).fit(X, y),
        GradientBoostingRegressor(n_estimators=10, max_depth=3, random_state=42).fit(X, y),
    ):
        base_v, phi = compute_tree_shap_values(model, X[:10])
        err = np.max(np.abs((base_v + phi.sum(axis=1)) - model.predict(X[:10])))
        assert err < 1e-6


def test_acceptance_gate_and_reproducibility(tmp_path: Path) -> None:
    acc_fail = evaluate_acceptance(
        model_mae=105.0,
        baselines={"clim": {"mae": 108.0}},
        cv_maes=[90.0, 110.0, 120.0],  # std=15.27 > margin 3.0
    )
    assert acc_fail.accepted is False
    assert acc_fail.verdict == "no_better_than_baseline"

    acc_pass = evaluate_acceptance(
        model_mae=70.0,
        baselines={"clim": {"mae": 108.0}},
        cv_maes=[68.0, 71.0, 72.0],  # std=2.08 < margin 38.0
    )
    assert acc_pass.accepted is True
    assert acc_pass.verdict == "adds_value"

    # Reproducibility test on synthetic feature dataframe
    rng = np.random.default_rng(42)
    rows = []
    start = datetime(2022, 3, 1, tzinfo=timezone.utc)
    for w in range(45):
        for v in (589072, 589725, 589575, 580601, 580602):
            row = {col: 1.0 for col in DEMAND_FEATURE_COLS}
            row.update(
                {
                    "village_lgd_code": v,
                    "district_lgd_code": 510,
                    "season": "kharif" if w % 3 == 0 else ("rabi" if w % 3 == 1 else "zaid"),
                    "year": 2022 + (w // 18),
                    "period_index": (w % 14) + 1,
                    "period_start_at": start + timedelta(days=w * 7),
                    "season_idx": float(w % 3),
                    "dom_crop_idx": 1.0,
                    "area_ha": 250.0 + float(v % 50),
                    "kc_weighted": 0.9,
                    "application_efficiency": 0.7,
                    "paddy_share": 0.5,
                    "clim_et0_mm_day": 4.5,
                    "clim_rain_mm": 12.0,
                    "rain_lag1w_mm": float(rng.uniform(0, 35)),
                    "fao56_net_lag1w_m3": 12000.0 + float(rng.uniform(-1000, 1000)),
                    "fao56_net_m3": 12500.0 + 40.0 * w,
                    "target_m3": 12500.0 + 40.0 * w,
                }
            )
            rows.append(row)
    df = pd.DataFrame(rows)
    r1 = train_model_a_demand(
        df,
        data_version_hash="h1",
        version_tag="seed-a",
        artifacts_dir=tmp_path / "a1",
        reports_dir=tmp_path / "r1",
        fast_mode=True,
    )
    r2 = train_model_a_demand(
        df,
        data_version_hash="h1",
        version_tag="seed-b",
        artifacts_dir=tmp_path / "a2",
        reports_dir=tmp_path / "r2",
        fast_mode=True,
    )
    assert r1["test_metrics"]["mae"] == r2["test_metrics"]["mae"]
    assert r1["test_metrics"]["r2"] == r2["test_metrics"]["r2"]


def test_inference_validation_and_fao56_fallback(tmp_path: Path) -> None:
    X = np.array([[4.0, 10.0, 200.0], [5.0, 20.0, 250.0], [6.0, 5.0, 300.0], [4.5, 15.0, 220.0]])
    y = np.array([15000.0, 19000.0, 25000.0, 17000.0])
    rf = RandomForestRegressor(n_estimators=10, random_state=42).fit(X, y)
    meta = {
        "model_key": "demand_rf",
        "version": "vtest",
        "feature_names": ["et0_mm_day", "rainfall_mm", "area_ha"],
        "feature_ranges": {
            "et0_mm_day": {"min": 3.5, "max": 7.0, "mean": 4.9, "std": 0.8},
            "rainfall_mm": {"min": 0.0, "max": 50.0, "mean": 12.5, "std": 6.0},
            "area_ha": {"min": 100.0, "max": 500.0, "mean": 242.0, "std": 40.0},
        },
        "conformal_q80_pad": 500.0,
    }
    import joblib

    bundle_path = tmp_path / "model.joblib"
    joblib.dump({"model": rf, "metadata": meta}, bundle_path)
    loaded = load_model_bundle(bundle_path)
    assert loaded is not None
    model_obj, loaded_meta = loaded

    # 1. Valid in-range inputs produce blended output + conformal uncertainty
    ok_res = predict_demand_with_fallback(
        features={"et0_mm_day": 5.0, "rainfall_mm": 12.0, "area_ha": 240.0},
        fao56_baseline_m3=18000.0,
        active_model=model_obj,
        model_metadata=loaded_meta,
    )
    assert ok_res.method == "blended"
    assert ok_res.model_version == "demand_rf:vtest"
    assert ok_res.is_fallback is False
    assert ok_res.uncertainty_low_m3 <= ok_res.uncertainty_high_m3

    # 2. Out-of-range rainfall (999 mm > 50 mm max) triggers safe fallback to FAO-56
    oor_res = predict_demand_with_fallback(
        features={"et0_mm_day": 5.0, "rainfall_mm": 999.0, "area_ha": 240.0},
        fao56_baseline_m3=18000.0,
        active_model=model_obj,
        model_metadata=loaded_meta,
    )
    assert oor_res.method == "FAO-56"
    assert oor_res.model_version == FAO56_BASELINE_VERSION
    assert oor_res.is_fallback is True
    assert oor_res.predicted_m3 == 18000.0
    assert "rainfall_mm" in oor_res.out_of_range_features

    # 3. Missing feature triggers safe fallback
    miss_res = predict_demand_with_fallback(
        features={"et0_mm_day": 5.0, "area_ha": 240.0},
        fao56_baseline_m3=18000.0,
        active_model=model_obj,
        model_metadata=loaded_meta,
    )
    assert miss_res.method == "FAO-56"
    assert miss_res.is_fallback is True
    assert "rainfall_mm" in miss_res.missing_features


def test_real_datasets_fast_pipeline_end_to_end(tmp_path: Path) -> None:
    ds_dir = Path(__file__).resolve().parents[2] / "datasets"
    if not ds_dir.is_dir():
        pytest.skip("Real /datasets directory not present in environment.")
    out = run_pipeline_and_training(
        datasets_dir=ds_dir,
        reports_dir=tmp_path / "reports",
        features_dir=tmp_path / "features",
        artifacts_dir=tmp_path / "registry",
        fast_mode=True,
        skip_db=True,
    )
    assert Path(out["summary_md"]).is_file()
    assert len(out["trained_reports"]) == 3
    assert len(out["untrained_reports"]) == 5
    # Verify Model B / D / F / G remain strictly untrained
    untrained_keys = {u["model_key"] for u in out["untrained_reports"]}
    assert "water_stress_estimator" in untrained_keys
    assert "canal_loss_calibrator" in untrained_keys
    # Verify real-dataset rainfall record warning exists
    rain_rep = next(r for r in out["trained_reports"] if r["model_key"] == "rainfall_trend_lr")
    assert rain_rep["is_demo_trained"] is False
    assert "< 20 years" in rain_rep["label_warning"]


@pytest.mark.asyncio
async def test_demand_and_models_api_expose_method_version_and_validation(
    test_app, test_settings, client: AsyncClient
) -> None:
    _app, _sm, db = test_app
    admin, totp = await create_test_official(
        db, test_settings, email="mlcheck@qwater.ap.gov.in", role_id="analyst", district_scopes=[510]
    )
    await seed_demo_demand(db, region_lgd=510, season="kharif", year=2025, settings=test_settings)
    await db.commit()

    csrf = await login_official(client, email=admin.email, totp_secret=totp)
    _ = csrf

    dem_resp = await client.get("/api/v1/demand/villages/589725?season=kharif&scenario=normal")
    assert dem_resp.status_code == 200
    body = dem_resp.json()
    assert body["calculation_method"] == "FAO-56"
    assert body["model_version"] == FAO56_BASELINE_VERSION
    assert body["uncertainty_high_m3"] >= body["uncertainty_low_m3"]
    assert body["periods"][0]["demand_method"] == "FAO-56"

    mod_resp = await client.get("/api/v1/models")
    assert mod_resp.status_code == 200
    mbody = mod_resp.json()
    assert "validation_summary" in mbody
    assert "active_baseline_note" in mbody
