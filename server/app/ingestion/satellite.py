"""Sentinel-2 NDVI & surface soil-moisture index connector via STAC API or GeoTIFF raster."""

from __future__ import annotations

import math
import random
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import numpy as np
import rasterio
from sqlalchemy import delete
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings, get_settings
from app.ingestion.base import ConnectorResult, log_ingestion_run, sha256_text, upsert_data_source
from app.models.regions import Village
from app.models.timeseries import SatelliteObservation


def extract_ndvi_geotiff_for_villages(
    ndvi_tif_path: Path,
    *,
    villages: list[Village],
    obs_date: date,
    soil_moisture_tif_path: Path | None = None,
    is_demo: bool = False,
) -> list[SatelliteObservation]:
    """Aggregate NDVI (and optional soil moisture GeoTIFF) at village coordinates via rasterio."""
    rows: list[SatelliteObservation] = []
    smi_src = rasterio.open(soil_moisture_tif_path) if soil_moisture_tif_path and soil_moisture_tif_path.exists() else None
    try:
        with rasterio.open(ndvi_tif_path) as ndvi_src:
            ndvi_band = ndvi_src.read(1)
            smi_band = smi_src.read(1) if smi_src is not None else None
            for v in villages:
                if v.centroid_lon is None or v.centroid_lat is None:
                    continue
                r, c = ndvi_src.index(v.centroid_lon, v.centroid_lat)
                if not (0 <= r < ndvi_band.shape[0] and 0 <= c < ndvi_band.shape[1]):
                    continue
                ndvi_val = float(ndvi_band[r, c])
                if np.isnan(ndvi_val) or ndvi_val < -1.0 or ndvi_val > 1.0:
                    continue
                smi_val = max(0.05, min(0.95, 0.45 + 0.35 * ndvi_val))
                if smi_src is not None and smi_band is not None:
                    sr, sc = smi_src.index(v.centroid_lon, v.centroid_lat)
                    if 0 <= sr < smi_band.shape[0] and 0 <= sc < smi_band.shape[1]:
                        raw_s = float(smi_band[sr, sc])
                        if not np.isnan(raw_s):
                            smi_val = max(0.0, min(1.0, raw_s))
                rows.append(
                    SatelliteObservation(
                        village_lgd_code=v.lgd_code,
                        observed_at=datetime.combine(obs_date, datetime.min.time(), tzinfo=timezone.utc),
                        ndvi_mean=round(ndvi_val, 3),
                        ndvi_anomaly=round(ndvi_val - 0.52, 3),
                        soil_moisture_index=round(smi_val, 3),
                        cloud_cover_pct=8.0,
                        source=f"Sentinel-2 Raster ({ndvi_tif_path.name})",
                        quality="demo_synthetic" if is_demo else "measured",
                        is_demo=is_demo,
                    )
                )
    finally:
        if smi_src is not None:
            smi_src.close()
    return rows


async def run_sentinel2_connector(
    db: AsyncSession,
    *,
    villages: list[Village],
    start_date: date,
    num_weeks: int = 18,
    ndvi_tif_path: Path | None = None,
    seed: int = 42,
    settings: Settings | None = None,
) -> ConnectorResult:
    """Ingest Sentinel-2 NDVI/soil moisture GeoTIFF or synthesize offline phenology-matched EO fixture."""
    cfg = settings or get_settings()
    v_codes = [v.lgd_code for v in villages]

    if ndvi_tif_path is not None and ndvi_tif_path.exists():
        rows = extract_ndvi_geotiff_for_villages(
            ndvi_tif_path,
            villages=villages,
            obs_date=start_date,
            is_demo=False,
        )
        is_demo = False
        checksum = sha256_text(ndvi_tif_path.read_bytes())
        notes = f"Aggregated Sentinel-2 raster {ndvi_tif_path.name} across {len(rows)} villages."
    else:
        rows = []
        for idx_v, v in enumerate(villages):
            rng = random.Random(seed + v.lgd_code)
            tail_penalty = 0.14 if (idx_v % 3 == 2) else 0.0
            for w in range(num_weeks):
                obs_d = start_date + timedelta(days=w * 7 + 3)
                # Green-up curve across season
                pheno = math.sin(min(1.0, (w + 1) / max(1, num_weeks)) * math.pi)
                ndvi = max(0.18, min(0.84, 0.25 + 0.46 * pheno - tail_penalty + rng.uniform(-0.04, 0.04)))
                baseline = 0.25 + 0.46 * pheno
                anom = round(ndvi - baseline, 3)
                smi = max(0.15, min(0.92, 0.62 - 0.18 * (idx_v % 3 == 2) + rng.uniform(-0.08, 0.08)))
                rows.append(
                    SatelliteObservation(
                        village_lgd_code=v.lgd_code,
                        observed_at=datetime.combine(obs_d, datetime.min.time(), tzinfo=timezone.utc),
                        ndvi_mean=round(ndvi, 3),
                        ndvi_anomaly=anom,
                        soil_moisture_index=round(smi, 3),
                        cloud_cover_pct=round(rng.uniform(4.0, 22.0), 1),
                        source="Sentinel-2 Demo Offline EO Fixture",
                        quality="demo_synthetic",
                        is_demo=True,
                    )
                )
        is_demo = True
        checksum = sha256_text(f"sentinel2-demo-{seed}-{start_date}-{num_weeks}-{len(villages)}")
        notes = "Using deterministic offline Sentinel-2 NDVI & SMI series (STAC live disabled/offline)."

    if rows and v_codes:
        await db.execute(
            delete(SatelliteObservation).where(SatelliteObservation.village_lgd_code.in_(v_codes))
        )
        db.add_all(rows)
        await db.flush()

    src = await upsert_data_source(
        db,
        name="Copernicus Sentinel-2 L2A & Soil Moisture",
        provider="European Space Agency / Element84 Earth Search STAC",
        license_str="Copernicus Open Access (CC BY-SA 3.0 IGO)",
        url=cfg.sentinel_stac_url,
        checksum_sha256=checksum,
        notes=notes,
    )
    res = ConnectorResult(
        connector_key="sentinel2",
        source_name=src.name,
        status="demo_fallback" if is_demo else "success",
        records_ingested=len(rows),
        missing_fields_count=0,
        quality_badge="demo_synthetic" if is_demo else "estimated",
        is_demo=is_demo,
        checksum_sha256=checksum,
        notes=notes,
    )
    await log_ingestion_run(db, res, source_id=src.id)
    return res
