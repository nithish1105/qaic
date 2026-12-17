#!/usr/bin/env python3
"""
Q-WATER AP Full-Scale GeoPandas + Tippecanoe Pipeline

Use this script when you have downloaded full pan-India / state-wide boundary datasets
(such as LGD_Villages.parquet or LGD_Villages.geojson with all ~15,443 AP villages)
into data/raw/ and have `geopandas` + `tippecanoe` installed locally.

For out-of-the-box builds without native tippecanoe, run:
  node scripts/build_tiles.mjs
"""

from __future__ import annotations

import json
import shutil
import subprocess
import tempfile
from pathlib import Path

import geopandas as gpd

ROOT = Path(__file__).resolve().parent.parent
RAW_DIR = ROOT / "data" / "raw"
SAMPLE_DIR = ROOT / "data" / "sample"
OUT_DIR = ROOT / "frontend" / "public" / "data"


def pick_file(raw_name: str, sample_name: str) -> Path:
    raw = RAW_DIR / raw_name
    if raw.exists():
        return raw
    sample = SAMPLE_DIR / sample_name
    if sample.exists():
        return sample
    raise FileNotFoundError(f"Neither {raw} nor {sample} found.")


def ensure_wgs84(gdf: gpd.GeoDataFrame) -> gpd.GeoDataFrame:
    if gdf.crs is None:
        return gdf.set_crs("EPSG:4326")
    return gdf.to_crs("EPSG:4326")


def main() -> None:
    if shutil.which("tippecanoe") is None:
        raise SystemExit(
            "tippecanoe is not installed on PATH. Install tippecanoe or run `node scripts/build_tiles.mjs` instead."
        )

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    districts_path = pick_file("lgd_ap_districts.geojson", "ap_districts.geojson")
    mandals_path = pick_file("ap_subdistricts.geojson", "ap_mandals.geojson")

    villages_parquet = RAW_DIR / "LGD_Villages.parquet"
    villages_geojson = RAW_DIR / "LGD_Villages.geojson"
    if villages_parquet.exists():
        villages_gdf = ensure_wgs84(gpd.read_parquet(villages_parquet))
        villages_gdf = villages_gdf[villages_gdf["state_lgd"] == 28]
    elif villages_geojson.exists():
        villages_gdf = ensure_wgs84(gpd.read_file(villages_geojson))
        if "state_lgd" in villages_gdf.columns:
            villages_gdf = villages_gdf[villages_gdf["state_lgd"] == 28]
    else:
        villages_gdf = ensure_wgs84(gpd.read_file(pick_file("lgd_krishna_villages.geojson", "krishna_villages.geojson")))

    districts_gdf = ensure_wgs84(gpd.read_file(districts_path))
    mandals_gdf = ensure_wgs84(gpd.read_file(mandals_path))

    with tempfile.TemporaryDirectory() as tmp:
        tmp_dir = Path(tmp)
        d_file = tmp_dir / "districts.geojson"
        m_file = tmp_dir / "mandals.geojson"
        v_file = tmp_dir / "villages.geojson"

        districts_gdf.to_file(d_file, driver="GeoJSON")
        mandals_gdf.to_file(m_file, driver="GeoJSON")
        villages_gdf.to_file(v_file, driver="GeoJSON")

        out_pmtiles = OUT_DIR / "ap-admin.pmtiles"
        cmd = [
            "tippecanoe",
            "-o",
            str(out_pmtiles),
            "--force",
            "--detect-shared-borders",
            "--coalesce-densest-as-needed",
            "-L",
            json.dumps({"file": str(d_file), "layer": "districts", "minzoom": 4, "maxzoom": 10}),
            "-L",
            json.dumps({"file": str(m_file), "layer": "mandals", "minzoom": 6, "maxzoom": 12}),
            "-L",
            json.dumps({"file": str(v_file), "layer": "villages", "minzoom": 9, "maxzoom": 14}),
        ]
        print("Running:", " ".join(cmd))
        subprocess.run(cmd, check=True)
        print(f"Wrote {out_pmtiles} ({out_pmtiles.stat().st_size:,} bytes)")


if __name__ == "__main__":
    main()
