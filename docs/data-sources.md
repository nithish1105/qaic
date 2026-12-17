# Q-WATER AP — External Data Sources, Connectors, Licences & Provenance

All external climate, rainfall, Earth observation, and crop datasets connect via pluggable ingestion modules in [server/app/ingestion/](file:///Users/nithishkumarreddy/Documents/qaic/server/app/ingestion/base.py). Live external HTTP access is **optional** (`ENABLE_LIVE_EXTERNAL_CONNECTORS=false` by default); offline execution automatically uses deterministic bundled fixtures stamped `is_demo=true` and `quality_badge="demo_synthetic"`.

**Zero hardcoded credentials:** API keys and URLs must be provided via environment variables only (see `.env.example`).

---

## Connector & Source Registry

| Connector Key | Source / Provider | Variables & Cadence | Licence & Attribution | Rate Limits & Operational Notes |
| --- | --- | --- | --- | --- |
| `nasa_power` | **NASA POWER Agroclimatology API** (`nasa.gov`) | Daily `T2M_MIN`, `T2M_MAX`, `RH2M`, `WS2M`, `ALLSKY_SFC_SW_DWN` | Public Domain / NASA Open Data (credit NASA Langley Research Center) | Subject to NASA POWER fair-use throttling; cache point grids by district & batch queries per season. |
| `era5` | **ECMWF Copernicus ERA5 Reanalysis** (`cds.climate.copernicus.eu`) | Daily/hourly `t2m_min`, `t2m_max`, `rh`, `wind_speed`, `ssrd` (`xarray` NetCDF) | Copernicus Products Licence (attribution mandatory) | Requires `CDSAPI_URL` and `CDSAPI_KEY` env vars; asynchronous CDS queue takes minutes per regional NetCDF request. |
| `imd_weather` | **India Meteorological Department (IMD)** gridded/station CSV | Daily `tmin_c`, `tmax_c`, `rh_pct`, `wind_ms`, `solar_mj_m2` | IMD Data Supply Licence (non-commercial research / government MoU required) | File-based ingestion (`parse_imd_weather_csv`); no open unauthenticated real-time public REST API. |
| `chirps` | **CHIRPS v2.0 Daily Gridded Rainfall** (`UCSB CHC`) | Daily GeoTIFF (`0.05°`) rainfall (`mm/day`) sampled via `rasterio` | Public Domain / CC0 with UCSB attribution | Large raster downloads; schedule nightly/weekly batch fetch via Arq worker rather than per-request API calls. |
| `imd_rain` | **IMD 0.25° Gridded Daily Rainfall** | Daily rainfall (`mm`) NetCDF/CSV | IMD Gridded Data Licence | Requires IMD dissemination agreement before production redistribution. |
| `sentinel2` | **Copernicus Sentinel-2 L2A & Soil Moisture** (Element84 Earth Search STAC / local GeoTIFF) | `NDVI` mean, `NDVI` anomaly, `Soil Moisture Index` (`rasterio` raster sampling) | Copernicus Open Access (CC BY-SA 3.0 IGO) | Optional `SENTINEL_STAC_URL` & `SENTINEL_API_TOKEN`; cloud-free filtering (`cloud_cover_pct`) required before aggregation. |
| `crop_csv` | **Village Sown/Irrigated Crop Acreage CSV** | `village_lgd_code`, `season`, `crop_code`, `year`, `area_ha`, `irrigated_area_ha`, `source` | Andhra Pradesh Agriculture Dept / Revenue Adangal | Validated against official LGD village keys; downloadable template via `GET /api/v1/demand/crops/template.csv`. |

---

## Environment Variables (`.env` / Deployment Secrets)

```sh
ENABLE_LIVE_EXTERNAL_CONNECTORS=false
NASA_POWER_BASE_URL=https://power.larc.nasa.gov/api/temporal/daily/point
CDSAPI_URL=
CDSAPI_KEY=
SENTINEL_STAC_URL=https://earth-search.aws.element84.com/v1
SENTINEL_API_TOKEN=
```

Every connector execution persists an immutable SHA-256 checksum (`checksum_sha256`), quality badge (`measured`, `modelled`, `estimated`, `demo_synthetic`), `missing_fields_count`, and `is_demo` flag to `data_sources` and `ingestion_runs`, surfaced in `GET /api/v1/demand/data-health`.
