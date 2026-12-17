"""Integration & unit tests: time-aware ML anti-leakage, offline fixtures (GeoTIFF/NetCDF/JSON/CSV), and RBAC."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from pathlib import Path

import numpy as np
import pandas as pd
import pytest
import rasterio
import xarray as xr
from httpx import ASGITransport, AsyncClient
from rasterio.transform import from_origin
from sqlalchemy import select

from app.demand.demo_seed import seed_demo_demand
from app.ingestion.crops_csv import import_village_crop_areas_csv
from app.ingestion.rainfall import extract_chirps_geotiff_for_villages
from app.ingestion.satellite import extract_ndvi_geotiff_for_villages
from app.ingestion.weather import parse_era5_netcdf_file, run_nasa_power_connector
from app.ml.features import (
    assert_no_temporal_leakage,
    build_feature_dataframe,
    build_region_cv_indices,
    build_time_series_cv_indices,
    chronological_train_test_split,
)
from app.models.operations import AuditLog
from app.models.regions import Village
from tests.conftest import create_test_farmer, create_test_official, login_farmer, login_official


def test_time_aware_ml_split_and_temporal_leakage_guard() -> None:
    base = datetime(2025, 7, 1, tzinfo=timezone.utc)
    rows = []
    for w in range(12):
        for v_idx, mandal in enumerate([5034, 5035, 5036]):
            rows.append(
                {
                    "village_lgd_code": 589700 + v_idx,
                    "mandal_lgd_code": mandal,
                    "period_start_at": base + timedelta(days=w * 7),
                    "et0_mm_day": 4.5 + 0.1 * w,
                    "rainfall_mm": 15.0 + w,
                }
            )
    df = build_feature_dataframe(rows)
    split = chronological_train_test_split(df, train_fraction=0.75)
    assert not split.train_df.empty and not split.test_df.empty
    assert_no_temporal_leakage(split.train_df, split.test_df)

    # Verify shuffling/leaking a future sample into train triggers leakage error
    bad_train = pd.concat([split.train_df, split.test_df.iloc[[0]]], ignore_index=True)
    with pytest.raises(ValueError, match="Temporal leakage"):
        assert_no_temporal_leakage(bad_train, split.test_df)

    ts_folds = build_time_series_cv_indices(df, n_splits=3)
    assert len(ts_folds) == 3
    for tr_idx, val_idx in ts_folds:
        assert df.iloc[tr_idx]["period_start_at"].max() < df.iloc[val_idx]["period_start_at"].min()

    reg_folds = build_region_cv_indices(df, group_col="mandal_lgd_code", n_splits=3)
    assert len(reg_folds) == 3
    for tr_idx, val_idx in reg_folds:
        assert set(df.iloc[tr_idx]["mandal_lgd_code"]).isdisjoint(set(df.iloc[val_idx]["mandal_lgd_code"]))


@pytest.mark.asyncio
async def test_recorded_fixtures_connectors_no_live_network(test_app, test_settings, tmp_path: Path) -> None:
    _app, _sm, db = test_app
    village = (await db.execute(select(Village).where(Village.lgd_code == 589725))).scalar_one()

    # 1. NASA POWER recorded fixture JSON with one missing sentinel (-999)
    nasa_fixture = {
        "properties": {
            "parameter": {
                "T2M_MIN": {"20250701": 24.0, "20250702": 24.5},
                "T2M_MAX": {"20250701": 33.0, "20250702": 34.0},
                "RH2M": {"20250701": 72.0, "20250702": -999.0},
                "WS2M": {"20250701": 2.3, "20250702": 2.1},
                "ALLSKY_SFC_SW_DWN": {"20250701": 19.5, "20250702": 20.1},
            }
        },
        "meta": {"is_demo": False},
    }
    res_np = await run_nasa_power_connector(
        db,
        district_lgd_code=510,
        latitude_deg=16.5,
        longitude_deg=80.7,
        start_date=datetime(2025, 7, 1, tzinfo=timezone.utc).date(),
        end_date=datetime(2025, 7, 2, tzinfo=timezone.utc).date(),
        settings=test_settings,
        fixture_payload=nasa_fixture,
    )
    assert res_np.records_ingested == 2
    assert res_np.missing_fields_count == 1
    assert res_np.is_demo is False

    # 2. ERA5 NetCDF file via xarray (Kelvin -> Celsius + ET0)
    nc_path = tmp_path / "era5_sample.nc"
    ds = xr.Dataset(
        data_vars={
            "t2m_min": (("time",), [297.15, 298.15]),  # 24C, 25C
            "t2m_max": (("time",), [306.15, 307.15]),  # 33C, 34C
            "rh": (("time",), [70.0, 68.0]),
            "wind_speed": (("time",), [2.4, 2.2]),
            "ssrd_mj": (("time",), [19.2, 20.4]),
        },
        coords={"time": pd.to_datetime(["2025-07-03", "2025-07-04"])},
    )
    ds.to_netcdf(nc_path)
    era_rows = parse_era5_netcdf_file(nc_path, district_lgd_code=510, latitude_deg=16.5, is_demo=False)
    assert len(era_rows) == 2
    assert era_rows[0].temp_min_c == pytest.approx(24.0, abs=0.05)
    assert era_rows[0].et0_mm_day is not None and era_rows[0].et0_mm_day > 3.0

    # 3. CHIRPS GeoTIFF + Sentinel-2 NDVI GeoTIFF sampled via rasterio
    transform = from_origin(80.0, 17.5, 0.25, 0.25)
    chirps_tif = tmp_path / "chirps_sample.tif"
    rain_arr = np.full((10, 10), 28.4, dtype=np.float32)
    with rasterio.open(
        chirps_tif, "w", driver="GTiff", height=10, width=10, count=1, dtype="float32", crs="EPSG:4326", transform=transform
    ) as dst:
        dst.write(rain_arr, 1)
    chirps_obs = extract_chirps_geotiff_for_villages(
        chirps_tif, villages=[village], obs_date=datetime(2025, 7, 1, tzinfo=timezone.utc).date()
    )
    assert len(chirps_obs) == 1
    assert chirps_obs[0].rainfall_mm == pytest.approx(28.4, abs=0.1)

    ndvi_tif = tmp_path / "s2_ndvi.tif"
    ndvi_arr = np.full((10, 10), 0.64, dtype=np.float32)
    with rasterio.open(
        ndvi_tif, "w", driver="GTiff", height=10, width=10, count=1, dtype="float32", crs="EPSG:4326", transform=transform
    ) as dst:
        dst.write(ndvi_arr, 1)
    sat_obs = extract_ndvi_geotiff_for_villages(
        ndvi_tif, villages=[village], obs_date=datetime(2025, 7, 1, tzinfo=timezone.utc).date()
    )
    assert len(sat_obs) == 1
    assert sat_obs[0].ndvi_mean == pytest.approx(0.64, abs=0.01)

    # 4. Crop CSV validated upload + error detection
    csv_ok = (
        "village_lgd_code,season,crop_code,year,area_ha,irrigated_area_ha,source\n"
        "589725,kharif,PADDY_KHARIF,2025,180.0,175.0,Test Dept\n"
        "9999999,kharif,PADDY_KHARIF,2025,50.0,45.0,Invalid Village\n"
    )
    rep = await import_village_crop_areas_csv(db, csv_text=csv_ok, is_demo=False)
    assert rep.inserted == 1
    assert len(rep.errors) == 1
    assert "unknown village_lgd_code=9999999" in rep.errors[0]


@pytest.mark.asyncio
async def test_demand_stress_models_rbac_and_audit(test_app, test_settings) -> None:
    app, _sm, db = test_app

    # Seed Krishna (510) demand & ML models
    await seed_demo_demand(db, region_lgd=510, season="kharif", year=2025, seed=42, settings=test_settings)

    _, sa_totp = await create_test_official(db, test_settings, email="demsa@qwater.ap", role_id="super_admin")
    _, wa_totp = await create_test_official(db, test_settings, email="demwa@qwater.ap", role_id="water_admin", district_scopes=[510])
    _, an_totp = await create_test_official(db, test_settings, email="deman@qwater.ap", role_id="analyst")
    _, au_totp = await create_test_official(db, test_settings, email="demau@qwater.ap", role_id="auditor")
    await create_test_farmer(db, test_settings, mobile="9555555555", village_lgd_code=589725, verification_status="verified")

    transport = ASGITransport(app=app)
    async with (
        AsyncClient(transport=transport, base_url="http://t") as c_sa,
        AsyncClient(transport=transport, base_url="http://t") as c_wa,
        AsyncClient(transport=transport, base_url="http://t") as c_an,
        AsyncClient(transport=transport, base_url="http://t") as c_au,
        AsyncClient(transport=transport, base_url="http://t") as c_f,
    ):
        h_sa = await login_official(c_sa, email="demsa@qwater.ap", totp_secret=sa_totp)
        h_wa = await login_official(c_wa, email="demwa@qwater.ap", totp_secret=wa_totp)
        h_an = await login_official(c_an, email="deman@qwater.ap", totp_secret=an_totp)
        h_au = await login_official(c_au, email="demau@qwater.ap", totp_secret=au_totp)
        h_f = await login_farmer(c_f, mobile="9555555555")

        # Farmer gets simplified own-village demand, 403 on other villages & admin summary/edit
        f_own = await c_f.get("/api/v1/demand/villages/589725")
        assert f_own.status_code == 200
        assert f_own.json()["is_farmer_simplified"] is True
        assert "need about" in f_own.json()["simplified_farmer"]["plain_message"].lower()

        f_other = await c_f.get("/api/v1/demand/villages/590200")
        assert f_other.status_code == 403
        f_reg = await c_f.get("/api/v1/demand/regions/510/summary")
        assert f_reg.status_code == 403
        # Water admin scoped to Krishna (510) cannot query Guntur (506) village
        assert (await c_wa.get("/api/v1/demand/villages/590200")).status_code == 403

        # Analyst reads regional demand summary, stress summary, models, data-health
        reg_res = await c_an.get("/api/v1/demand/regions/510/summary", params={"season": "kharif", "scenario": "normal"})
        assert reg_res.status_code == 200
        assert reg_res.json()["total_demand_m3"] > 0
        assert len(reg_res.json()["villages"]) >= 1

        stress_res = await c_an.get("/api/v1/stress/villages/589725")
        assert stress_res.status_code == 200
        assert stress_res.json()["calculation_mode"] == "rule_based"
        assert "WSI" in stress_res.json()["formula_text"]

        models_res = await c_an.get("/api/v1/models")
        assert models_res.status_code == 200
        model_items = models_res.json()["items"]
        assert len(model_items) >= 2
        assert all(m["is_active"] is False for m in model_items)  # Never auto-published
        target_model_id = model_items[0]["id"]

        # Super admin & auditor & farmer CANNOT activate models; analyst & water_admin CAN
        assert (await c_sa.post(f"/api/v1/models/{target_model_id}/activate", headers=h_sa)).status_code == 403
        assert (await c_au.post(f"/api/v1/models/{target_model_id}/activate", headers=h_au)).status_code == 403
        assert (await c_f.post(f"/api/v1/models/{target_model_id}/activate", headers=h_f)).status_code == 403

        act_res = await c_an.post(f"/api/v1/models/{target_model_id}/activate", headers=h_an)
        assert act_res.status_code == 200
        assert act_res.json()["is_active"] is True

        # Crop edits require DEMAND_WRITE (auditor/analyst/farmer get 403, water_admin succeeds & audits)
        edit_payload = {"default_efficiency": 0.48}
        assert (await c_au.put("/api/v1/demand/crops/PADDY_KHARIF", json=edit_payload, headers=h_au)).status_code == 403
        assert (await c_an.put("/api/v1/demand/crops/PADDY_KHARIF", json=edit_payload, headers=h_an)).status_code == 403

        upd = await c_wa.put("/api/v1/demand/crops/PADDY_KHARIF", json=edit_payload, headers=h_wa)
        assert upd.status_code == 200
        assert upd.json()["default_efficiency"] == pytest.approx(0.48)

        # Queued recompute job allowed for analyst/water_admin, forbidden for auditor/farmer
        assert (await c_au.post("/api/v1/demand/recompute", json={"season": "kharif"}, headers=h_au)).status_code == 403
        job_res = await c_an.post("/api/v1/demand/recompute", json={"season": "kharif", "district_lgd_code": 510}, headers=h_an)
        assert job_res.status_code == 202
        job_id = job_res.json()["id"]

        st_res = await c_an.get(f"/api/v1/demand/recompute/{job_id}")
        assert st_res.status_code == 200
        assert st_res.json()["status"] in {"queued", "running", "completed"}

        # Audit entries recorded for model activation & crop edit
        aud_crop = (await db.execute(select(AuditLog).where(AuditLog.action == "demand.crop_update"))).scalars().all()
        aud_mod = (await db.execute(select(AuditLog).where(AuditLog.action == "models.activate"))).scalars().all()
        assert len(aud_crop) == 1
        assert len(aud_mod) == 1
