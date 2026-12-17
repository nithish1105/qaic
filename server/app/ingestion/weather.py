"""Pluggable meteorology connectors: NASA POWER, Copernicus ERA5, and IMD file-based weather."""

from __future__ import annotations

import json
import math
import random
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import httpx
import pandas as pd
import xarray as xr
from sqlalchemy import delete
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings, get_settings
from app.demand.fao56 import WeatherDayInput, compute_et0_penman_monteith
from app.ingestion.base import ConnectorResult, log_ingestion_run, sha256_text, upsert_data_source
from app.models.timeseries import WeatherObservation


def parse_nasa_power_payload(
    payload: dict[str, Any],
    *,
    district_lgd_code: int,
    latitude_deg: float,
    is_demo: bool = False,
    source_label: str = "NASA POWER Agroclimatology",
) -> tuple[list[WeatherObservation], int]:
    """Parse NASA POWER JSON daily parameter payload into WeatherObservation ORM rows."""
    params = ((payload.get("properties") or {}).get("parameter")) or {}
    tmin_map: dict[str, float] = params.get("T2M_MIN") or {}
    tmax_map: dict[str, float] = params.get("T2M_MAX") or {}
    rh_map: dict[str, float] = params.get("RH2M") or {}
    wind_map: dict[str, float] = params.get("WS2M") or {}
    solar_map: dict[str, float] = params.get("ALLSKY_SFC_SW_DWN") or {}

    dates = sorted(set(tmin_map.keys()) | set(tmax_map.keys()))
    rows: list[WeatherObservation] = []
    missing_count = 0
    for dkey in dates:
        if len(dkey) != 8 or not dkey.isdigit():
            continue
        obs_d = date(int(dkey[:4]), int(dkey[4:6]), int(dkey[6:8]))
        tmin = tmin_map.get(dkey)
        tmax = tmax_map.get(dkey)
        rh = rh_map.get(dkey)
        wind = wind_map.get(dkey)
        solar = solar_map.get(dkey)
        # NASA POWER sentinel missing value is typically -999
        tmin = None if tmin is None or tmin <= -900 else float(tmin)
        tmax = None if tmax is None or tmax <= -900 else float(tmax)
        rh = None if rh is None or rh <= -900 else float(rh)
        wind = None if wind is None or wind <= -900 else float(wind)
        solar = None if solar is None or solar <= -900 else float(solar)
        if None in (tmin, tmax, rh, wind, solar):
            missing_count += 1
        et0_val: float | None = None
        if tmin is not None and tmax is not None:
            et0_res = compute_et0_penman_monteith(
                WeatherDayInput(
                    obs_date=obs_d,
                    temp_min_c=tmin,
                    temp_max_c=tmax,
                    humidity_pct=rh,
                    wind_speed_ms=wind,
                    solar_radiation_mj_m2=solar,
                    latitude_deg=latitude_deg,
                )
            )
            et0_val = et0_res.et0_mm_day
        rows.append(
            WeatherObservation(
                district_lgd_code=district_lgd_code,
                observed_at=datetime.combine(obs_d, datetime.min.time(), tzinfo=timezone.utc),
                temp_min_c=tmin,
                temp_max_c=tmax,
                humidity_pct=rh,
                wind_speed_ms=wind,
                solar_radiation_mj_m2=solar,
                et0_mm_day=et0_val,
                source=source_label,
                quality="demo_synthetic" if is_demo else "measured",
                is_demo=is_demo,
            )
        )
    return rows, missing_count


def generate_offline_ap_weather_fixture(
    *,
    district_lgd_code: int,
    start_date: date,
    num_days: int,
    seed: int = 42,
    latitude_deg: float = 16.3,
) -> dict[str, Any]:
    """Generate deterministic Krishna/coastal AP daily meteorology matching NASA POWER structure."""
    rng = random.Random(seed + district_lgd_code)
    tmin_m: dict[str, float] = {}
    tmax_m: dict[str, float] = {}
    rh_m: dict[str, float] = {}
    ws_m: dict[str, float] = {}
    sw_m: dict[str, float] = {}
    for i in range(num_days):
        d = start_date + timedelta(days=i)
        doy = d.timetuple().tm_yday
        key = d.strftime("%Y%m%d")
        seasonal = math.cos(2.0 * math.pi * (doy - 140) / 365.0)
        tmin = 23.0 + 3.2 * seasonal + rng.uniform(-0.8, 0.8)
        tmax = tmin + 7.2 + 1.8 * math.cos(2.0 * math.pi * (doy - 125) / 365.0) + rng.uniform(-0.9, 0.9)
        rh = min(92.0, max(40.0, 68.0 - 12.0 * math.cos(2.0 * math.pi * (doy - 230) / 365.0) + rng.uniform(-4.0, 4.0)))
        ws = max(0.8, 2.2 + 0.6 * math.sin(2.0 * math.pi * doy / 180.0) + rng.uniform(-0.3, 0.3))
        sw = max(12.5, 19.8 - 2.4 * math.sin(2.0 * math.pi * (doy - 190) / 365.0) + rng.uniform(-1.5, 1.5))
        tmin_m[key] = round(tmin, 2)
        tmax_m[key] = round(tmax, 2)
        rh_m[key] = round(rh, 1)
        ws_m[key] = round(ws, 2)
        sw_m[key] = round(sw, 2)
    return {
        "type": "Feature",
        "properties": {
            "parameter": {
                "T2M_MIN": tmin_m,
                "T2M_MAX": tmax_m,
                "RH2M": rh_m,
                "WS2M": ws_m,
                "ALLSKY_SFC_SW_DWN": sw_m,
            }
        },
        "meta": {"is_demo": True, "note": "Offline deterministic Krishna/AP climatology fixture"},
    }


async def run_nasa_power_connector(
    db: AsyncSession,
    *,
    district_lgd_code: int,
    latitude_deg: float,
    longitude_deg: float,
    start_date: date,
    end_date: date,
    settings: Settings | None = None,
    fixture_payload: dict[str, Any] | None = None,
) -> ConnectorResult:
    """Ingest NASA POWER meteorology (live HTTP when enabled, otherwise offline demo/fixture)."""
    cfg = settings or get_settings()
    is_demo = True
    payload: dict[str, Any] | None = fixture_payload
    notes = "Using offline deterministic AP weather fixture."

    if payload is None and cfg.enable_live_external_connectors:
        url = (
            f"{cfg.nasa_power_base_url}"
            f"?parameters=T2M_MIN,T2M_MAX,RH2M,WS2M,ALLSKY_SFC_SW_DWN"
            f"&community=AG&longitude={longitude_deg:.4f}&latitude={latitude_deg:.4f}"
            f"&start={start_date:%Y%m%d}&end={end_date:%Y%m%d}&format=JSON"
        )
        try:
            async with httpx.AsyncClient(timeout=20.0) as client:
                resp = await client.get(url)
                resp.raise_for_status()
                payload = resp.json()
                is_demo = False
                notes = f"Fetched live NASA POWER point telemetry ({latitude_deg:.2f}, {longitude_deg:.2f})."
        except Exception as exc:
            notes = f"NASA POWER live request unavailable ({type(exc).__name__}); using offline demo fallback."

    if payload is None:
        days = max(1, (end_date - start_date).days + 1)
        payload = generate_offline_ap_weather_fixture(
            district_lgd_code=district_lgd_code,
            start_date=start_date,
            num_days=days,
            latitude_deg=latitude_deg,
        )
    elif fixture_payload is not None:
        is_demo = bool((fixture_payload.get("meta") or {}).get("is_demo", False))
        notes = "Loaded recorded NASA POWER fixture payload."

    rows, missing = parse_nasa_power_payload(
        payload,
        district_lgd_code=district_lgd_code,
        latitude_deg=latitude_deg,
        is_demo=is_demo,
        source_label="NASA POWER Demo Fixture" if is_demo else "NASA POWER API",
    )

    if rows:
        await db.execute(
            delete(WeatherObservation).where(
                WeatherObservation.district_lgd_code == district_lgd_code,
                WeatherObservation.observed_at >= datetime.combine(start_date, datetime.min.time(), tzinfo=timezone.utc),
                WeatherObservation.observed_at <= datetime.combine(end_date, datetime.max.time(), tzinfo=timezone.utc),
            )
        )
        db.add_all(rows)
        await db.flush()

    checksum = sha256_text(json.dumps(payload, sort_keys=True))
    src = await upsert_data_source(
        db,
        name="NASA POWER Agroclimatology",
        provider="NASA Langley Research Center POWER Project",
        license_str="NASA Open Data / Public Domain (Credit NASA LARC)",
        url=cfg.nasa_power_base_url,
        checksum_sha256=checksum,
        notes=notes,
    )
    res = ConnectorResult(
        connector_key="nasa_power",
        source_name=src.name,
        status="demo_fallback" if is_demo else "success",
        records_ingested=len(rows),
        missing_fields_count=missing,
        quality_badge="demo_synthetic" if is_demo else "measured",
        is_demo=is_demo,
        checksum_sha256=checksum,
        notes=notes,
    )
    await log_ingestion_run(db, res, source_id=src.id)
    return res


def parse_era5_netcdf_file(
    nc_path: Path,
    *,
    district_lgd_code: int,
    latitude_deg: float,
    is_demo: bool = False,
) -> list[WeatherObservation]:
    """Read an ERA5 NetCDF dataset via xarray and convert daily fields to WeatherObservation rows."""
    ds = xr.open_dataset(nc_path)
    try:
        df = ds.to_dataframe().reset_index()
    finally:
        ds.close()

    rows: list[WeatherObservation] = []
    time_col = "time" if "time" in df.columns else ("valid_time" if "valid_time" in df.columns else df.columns[0])
    for _, rec in df.iterrows():
        ts = pd.to_datetime(rec[time_col])
        obs_d = ts.date()
        # Handle Kelvin if >= 150
        t_min_raw = float(rec["t2m_min"]) if "t2m_min" in df.columns else float(rec["t2m"]) - 4.0
        t_max_raw = float(rec["t2m_max"]) if "t2m_max" in df.columns else float(rec["t2m"]) + 4.0
        t_min = t_min_raw - 273.15 if t_min_raw > 150 else t_min_raw
        t_max = t_max_raw - 273.15 if t_max_raw > 150 else t_max_raw
        rh = float(rec["rh"]) if "rh" in df.columns else 65.0
        wind = float(rec["wind_speed"]) if "wind_speed" in df.columns else 2.1
        solar = float(rec["ssrd_mj"]) if "ssrd_mj" in df.columns else 19.0
        et0 = compute_et0_penman_monteith(
            WeatherDayInput(
                obs_date=obs_d,
                temp_min_c=t_min,
                temp_max_c=t_max,
                humidity_pct=rh,
                wind_speed_ms=wind,
                solar_radiation_mj_m2=solar,
                latitude_deg=latitude_deg,
            )
        ).et0_mm_day
        rows.append(
            WeatherObservation(
                district_lgd_code=district_lgd_code,
                observed_at=datetime.combine(obs_d, datetime.min.time(), tzinfo=timezone.utc),
                temp_min_c=round(t_min, 2),
                temp_max_c=round(t_max, 2),
                humidity_pct=round(rh, 1),
                wind_speed_ms=round(wind, 2),
                solar_radiation_mj_m2=round(solar, 2),
                et0_mm_day=et0,
                source="ECMWF ERA5 Reanalysis",
                quality="demo_synthetic" if is_demo else "modelled",
                is_demo=is_demo,
            )
        )
    return rows


async def run_era5_connector(
    db: AsyncSession,
    *,
    district_lgd_code: int,
    latitude_deg: float = 16.3,
    nc_path: Path | None = None,
    settings: Settings | None = None,
) -> ConnectorResult:
    """Ingest ERA5 reanalysis NetCDF when supplied (or record offline mock/status)."""
    cfg = settings or get_settings()
    if nc_path is not None and nc_path.exists():
        rows = parse_era5_netcdf_file(
            nc_path,
            district_lgd_code=district_lgd_code,
            latitude_deg=latitude_deg,
            is_demo=False,
        )
        db.add_all(rows)
        await db.flush()
        checksum = sha256_text(nc_path.read_bytes())
        src = await upsert_data_source(
            db,
            name="Copernicus ERA5 Reanalysis",
            provider="ECMWF Copernicus Climate Data Store",
            license_str="Copernicus Products Licence (Attribution required)",
            url=cfg.cdsapi_url or "https://cds.climate.copernicus.eu/",
            checksum_sha256=checksum,
        )
        res = ConnectorResult(
            connector_key="era5",
            source_name=src.name,
            status="success",
            records_ingested=len(rows),
            missing_fields_count=0,
            quality_badge="modelled",
            is_demo=False,
            checksum_sha256=checksum,
            notes=f"Parsed NetCDF {nc_path.name}",
        )
        await log_ingestion_run(db, res, source_id=src.id)
        return res

    src = await upsert_data_source(
        db,
        name="Copernicus ERA5 Reanalysis",
        provider="ECMWF Copernicus Climate Data Store",
        license_str="Copernicus Products Licence (Attribution required)",
        url=cfg.cdsapi_url or "https://cds.climate.copernicus.eu/",
        notes="Offline demo mode (set CDSAPI_URL and CDSAPI_KEY or supply NetCDF file).",
    )
    res = ConnectorResult(
        connector_key="era5",
        source_name=src.name,
        status="demo_fallback",
        records_ingested=0,
        missing_fields_count=0,
        quality_badge="demo_synthetic",
        is_demo=True,
        checksum_sha256=sha256_text("era5-offline"),
        notes="ERA5 reanalysis waiting for CDSAPI credentials or local NetCDF.",
    )
    await log_ingestion_run(db, res, source_id=src.id)
    return res


def parse_imd_weather_csv(
    csv_path: Path,
    *,
    district_lgd_code: int,
    latitude_deg: float = 16.3,
) -> tuple[list[WeatherObservation], int]:
    """File-based IMD gridded / station daily meteorology CSV importer."""
    df = pd.read_csv(csv_path)
    rows: list[WeatherObservation] = []
    missing = 0
    for _, rec in df.iterrows():
        obs_d = pd.to_datetime(rec["date"]).date()
        tmin = None if pd.isna(rec.get("tmin_c")) else float(rec["tmin_c"])
        tmax = None if pd.isna(rec.get("tmax_c")) else float(rec["tmax_c"])
        rh = None if pd.isna(rec.get("rh_pct")) else float(rec["rh_pct"])
        wind = None if pd.isna(rec.get("wind_ms")) else float(rec["wind_ms"])
        solar = None if pd.isna(rec.get("solar_mj_m2")) else float(rec["solar_mj_m2"])
        if None in (tmin, tmax, rh, wind):
            missing += 1
        et0_val: float | None = None
        if tmin is not None and tmax is not None:
            et0_val = compute_et0_penman_monteith(
                WeatherDayInput(
                    obs_date=obs_d,
                    temp_min_c=tmin,
                    temp_max_c=tmax,
                    humidity_pct=rh,
                    wind_speed_ms=wind,
                    solar_radiation_mj_m2=solar,
                    latitude_deg=latitude_deg,
                )
            ).et0_mm_day
        rows.append(
            WeatherObservation(
                district_lgd_code=district_lgd_code,
                observed_at=datetime.combine(obs_d, datetime.min.time(), tzinfo=timezone.utc),
                temp_min_c=tmin,
                temp_max_c=tmax,
                humidity_pct=rh,
                wind_speed_ms=wind,
                solar_radiation_mj_m2=solar,
                et0_mm_day=et0_val,
                source="IMD Gridded Weather File",
                quality="measured",
                is_demo=False,
            )
        )
    return rows, missing
