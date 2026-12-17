"""Pluggable rainfall connectors: CHIRPS (GeoTIFF via rasterio) and IMD gridded file importer."""

from __future__ import annotations

import math
import random
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import numpy as np
import pandas as pd
import rasterio
from sqlalchemy import delete
from sqlalchemy.ext.asyncio import AsyncSession

from app.ingestion.base import ConnectorResult, log_ingestion_run, sha256_text, upsert_data_source
from app.models.regions import Village
from app.models.timeseries import RainfallObservation


def extract_chirps_geotiff_for_villages(
    tif_path: Path,
    *,
    villages: list[Village],
    obs_date: date,
    is_demo: bool = False,
) -> list[RainfallObservation]:
    """Sample zonal / point pixel rainfall values [mm] from a CHIRPS GeoTIFF raster via rasterio."""
    rows: list[RainfallObservation] = []
    with rasterio.open(tif_path) as src:
        band = src.read(1)
        nodata = src.nodata
        for v in villages:
            if v.centroid_lon is None or v.centroid_lat is None:
                continue
            r, c = src.index(v.centroid_lon, v.centroid_lat)
            if 0 <= r < band.shape[0] and 0 <= c < band.shape[1]:
                val = float(band[r, c])
                if nodata is not None and math.isclose(val, float(nodata)):
                    continue
                if np.isnan(val) or val < 0:
                    continue
                rows.append(
                    RainfallObservation(
                        district_lgd_code=v.district_lgd_code,
                        mandal_lgd_code=v.mandal_lgd_code,
                        village_lgd_code=v.lgd_code,
                        observed_at=datetime.combine(obs_date, datetime.min.time(), tzinfo=timezone.utc),
                        rainfall_mm=round(val, 2),
                        source=f"CHIRPS GeoTIFF ({tif_path.name})",
                        quality="demo_synthetic" if is_demo else "measured",
                        is_demo=is_demo,
                    )
                )
    return rows


def generate_offline_chirps_series(
    *,
    villages: list[Village],
    start_date: date,
    num_days: int,
    seed: int = 42,
) -> list[RainfallObservation]:
    """Generate deterministic coastal AP monsoon rainfall records when CHIRPS live/GeoTIFF unavailable."""
    rows: list[RainfallObservation] = []
    for v in villages:
        rng = random.Random(seed + v.lgd_code)
        for i in range(num_days):
            d = start_date + timedelta(days=i)
            doy = d.timetuple().tm_yday
            # SW Monsoon peaks ~July-Sept (doy 185-270), NE cyclone peaks Oct (doy 280-310)
            monsoon_prob = 0.28 + 0.22 * max(0.0, math.sin((doy - 155) / 140.0 * math.pi))
            if rng.random() < monsoon_prob:
                mm = round(max(1.5, rng.gammavariate(1.6, 8.5)), 2)
            else:
                mm = 0.0
            rows.append(
                RainfallObservation(
                    district_lgd_code=v.district_lgd_code,
                    mandal_lgd_code=v.mandal_lgd_code,
                    village_lgd_code=v.lgd_code,
                    observed_at=datetime.combine(d, datetime.min.time(), tzinfo=timezone.utc),
                    rainfall_mm=mm,
                    source="CHIRPS Demo Offline Climatology",
                    quality="demo_synthetic",
                    is_demo=True,
                )
            )
    return rows


async def run_chirps_connector(
    db: AsyncSession,
    *,
    villages: list[Village],
    start_date: date,
    end_date: date,
    tif_path: Path | None = None,
    seed: int = 42,
) -> ConnectorResult:
    """Ingest CHIRPS rainfall from GeoTIFF if provided, else deterministic demo AP monsoon records."""
    v_codes = [v.lgd_code for v in villages]
    if tif_path is not None and tif_path.exists():
        rows = extract_chirps_geotiff_for_villages(tif_path, villages=villages, obs_date=start_date, is_demo=False)
        is_demo = False
        checksum = sha256_text(tif_path.read_bytes())
        notes = f"Extracted CHIRPS GeoTIFF pixel values for {len(rows)} villages."
    else:
        days = max(1, (end_date - start_date).days + 1)
        rows = generate_offline_chirps_series(villages=villages, start_date=start_date, num_days=days, seed=seed)
        is_demo = True
        checksum = sha256_text(f"chirps-demo-{seed}-{start_date}-{end_date}-{len(villages)}")
        notes = "Generated deterministic offline AP CHIRPS-style daily rainfall series."

    if rows and v_codes:
        await db.execute(
            delete(RainfallObservation).where(
                RainfallObservation.village_lgd_code.in_(v_codes),
                RainfallObservation.observed_at >= datetime.combine(start_date, datetime.min.time(), tzinfo=timezone.utc),
                RainfallObservation.observed_at <= datetime.combine(end_date, datetime.max.time(), tzinfo=timezone.utc),
            )
        )
        db.add_all(rows)
        await db.flush()

    src = await upsert_data_source(
        db,
        name="CHIRPS v2.0 Daily Gridded Rainfall",
        provider="UC Santa Barbara Climate Hazards Center",
        license_str="Public Domain (Creative Commons CC0 / Attribution)",
        url="https://data.chc.ucsb.edu/products/CHIRPS-2.0/",
        checksum_sha256=checksum,
        notes=notes,
    )
    res = ConnectorResult(
        connector_key="chirps",
        source_name=src.name,
        status="demo_fallback" if is_demo else "success",
        records_ingested=len(rows),
        missing_fields_count=0,
        quality_badge="demo_synthetic" if is_demo else "measured",
        is_demo=is_demo,
        checksum_sha256=checksum,
        notes=notes,
    )
    await log_ingestion_run(db, res, source_id=src.id)
    return res


def parse_imd_rainfall_csv(csv_path: Path) -> tuple[list[RainfallObservation], int]:
    """Import IMD 0.25 deg gridded daily rainfall table CSV (district_lgd_code, date, rainfall_mm)."""
    df = pd.read_csv(csv_path)
    rows: list[RainfallObservation] = []
    missing = 0
    for _, rec in df.iterrows():
        obs_d = pd.to_datetime(rec["date"]).date()
        if pd.isna(rec.get("rainfall_mm")):
            missing += 1
            continue
        rows.append(
            RainfallObservation(
                district_lgd_code=int(rec["district_lgd_code"]),
                village_lgd_code=int(rec["village_lgd_code"]) if not pd.isna(rec.get("village_lgd_code")) else None,
                observed_at=datetime.combine(obs_d, datetime.min.time(), tzinfo=timezone.utc),
                rainfall_mm=float(rec["rainfall_mm"]),
                source=f"IMD Rainfall File ({csv_path.name})",
                quality="measured",
                is_demo=False,
            )
        )
    return rows, missing
