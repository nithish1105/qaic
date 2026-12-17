# Q-WATER AP Geospatial Data Pipeline

This directory converts open Indian administrative boundaries, official LGD codes, multilingual labels, and India-WRIS hydrological layers into static **PMTiles** vector archives, a compact **hierarchy.json** index, and per-district lookup boundaries served directly from `frontend/public/data/` with no tile server required.

## Open Data Sources (Zero Fabricated Boundaries)

| Dataset | Source | Licence / Notes | Target Filename in `/data/raw` |
| --- | --- | --- | --- |
| State boundary (`state_lgd=28`) | [Local Government Directory (LGD)](https://lgdirectory.gov.in) via [Bharatlas `lgd_states`](https://bharatlas.com/api/v1/layers/lgd_states) | `CC0-1.0 / CC-BY-4.0` | `lgd_ap_state.geojson` |
| 26 reorganized AP districts | [Bharatlas `lgd_districts`](https://bharatlas.com/api/v1/layers/lgd_districts) (`where=state_lgd=28`) | `CC0-1.0 / CC-BY-4.0` | `lgd_ap_districts.geojson` |
| Sub-districts / Mandals (`Subdt_LGD`) | [Andhra-Prdesh-Mandals](https://github.com/support26/Andhra-Prdesh-Mandals) / [DataMeet](https://github.com/datameet/maps) | Open community / LGD-coded (`670` mandals) | `ap_subdistricts.geojson` |
| Village polygons (full state or sample district) | [Bharatlas `lgd_villages`](https://bharatlas.com/api/v1/layers/lgd_villages) (`LGD_Villages.parquet` or `where=dist_lgd=510`) / [SHRUG](https://www.devdatalab.org/shrug) | `CC0-1.0`; Krishna sample (`dist_lgd=510`, 491 polygons) bundled in `/data/sample` | `lgd_krishna_villages.geojson` or `LGD_Villages.parquet` |
| Rivers & tributaries | [CWC India-WRIS `wris_rivers`](https://bharatlas.com/api/v1/layers/wris_rivers) + [Natural Earth 10m Rivers](https://github.com/nvkelso/natural-earth-vector) | `CC0-1.0` / Public Domain | `wris_ap_rivers.geojson`, `ne_10m_rivers.geojson` |
| Major & medium irrigation canals | [CWC India-WRIS `wris_canals`](https://data.bharatlas.com/water/canals/WRIS_Canals.geojson) (`state='AP'`) | `CC0-1.0` (`407` AP canal segments) | `wris_canals.geojson` |
| Dams, barrages & reservoirs | [CWC India-WRIS `wris_dams`](https://data.bharatlas.com/water/irrigation/WRIS_Dams.geojson) & `wris_reservoirs` | `CC0-1.0` (`165` dams, `195` reservoir waterbodies) | `wris_dams.geojson`, `wris_ap_reservoirs.geojson` |
| River basins / command extents | [CWC India-WRIS `wris_basin`](https://data.bharatlas.com/water/hydro-boundaries/WRIS_Basin.geojson) | `CC0-1.0` (`bacode` `03`, `04`, `09`, `16`, `17`) | `wris_basin.geojson` |
| Multilingual names (EN / TE / HI / TA) | [Wikidata SPARQL](https://query.wikidata.org/) | `CC0-1.0` | `wikidata_*.json` |

## Where to Place Raw Downloads (`/data/raw`)

Place downloaded raw files inside `/data/raw/` (gitignored):

```text
data/raw/
├── lgd_ap_state.geojson
├── lgd_ap_districts.geojson
├── ap_subdistricts.geojson
├── lgd_krishna_villages.geojson   # or full LGD_Villages.parquet for all ~15,443 AP villages
├── wris_ap_rivers.geojson
├── ne_10m_rivers.geojson
├── wris_canals.geojson
├── wris_dams.geojson
├── wris_ap_reservoirs.geojson
├── wris_basin.geojson
├── wikidata_ap_districts.json
├── wikidata_ap_mandals.json
└── wikidata_krishna_villages.json
```

### Example Download Commands (Full State Villages)

To upgrade from the bundled single-district sample (Krishna, LGD `510`) to all ~15,443 Andhra Pradesh villages:

```sh
curl -fsSL "https://data.bharatlas.com/admin/villages/LGD_Villages.parquet" -o data/raw/LGD_Villages.parquet
curl -fsSL "https://bharatlas.com/api/v1/layers/lgd_districts/export?format=geojson&where=state_lgd%3D28" -o data/raw/lgd_ap_districts.geojson
curl -fsSL "https://data.bharatlas.com/water/canals/WRIS_Canals.geojson" -o data/raw/wris_canals.geojson
curl -fsSL "https://data.bharatlas.com/water/irrigation/WRIS_Dams.geojson" -o data/raw/wris_dams.geojson
```

## Build Commands

### 1. Zero-Dependency Node Pipeline (Recommended / Out of the Box)

Reads `/data/raw/` when present, or automatically falls back to `/data/sample/` (bundled Krishna district + all 26 AP districts + 670 mandals + WRIS hydrology):

```sh
node scripts/build_tiles.mjs
```

Or from `frontend/`:

```sh
npm run build:geo
```

### 2. Full-Scale Python (`geopandas` + `tippecanoe`) Pipeline

When `LGD_Villages.parquet` (all 15,443 AP village polygons) is placed in `/data/raw/` and `tippecanoe` + `geopandas` are installed:

```sh
python3 scripts/build_tiles.py
```

## Generated Artifacts (`frontend/public/data/`)

- `ap-admin.pmtiles`: `districts` (`z4–z10`), `mandals` (`z6–z12`), `villages` (`minzoom: 9`, `z9–z13`), `village_points` (`z9–z13`).
- `ap-hydro.pmtiles`: `command_areas` (`z4–z10`), `rivers` (`z4–z12`), `canals` (`z5–z13`), `reservoirs` (`z6–z13`).
- `hierarchy.json`: State → District → Mandal → Village hierarchy tree with official LGD codes, EN/TE/HI/TA names, centroids, bounding boxes, and area.
- `reservoirs.geojson`: Point markers for glowing AP dam/barrage markers.
- `lookup/`: Lightweight simplified polygons split per district (`districts.geojson`, `mandals/<dist>.geojson`, `villages/<dist>.geojson`) so client-side Turf.js point-in-polygon never loads all village polygons upfront.
