# Third-Party Software & Open Data Licences

This document inventories the major open-source libraries, models, and datasets integrated or supported by Q-WATER AP.

## 1. Frontend Packages (`/frontend/package.json`)
| Package | Purpose | Licence |
|---|---|---|
| `next`, `react`, `react-dom` | Application framework & UI runtime | MIT |
| `next-intl` | Multilingual routing & ICU message formatting (`en`/`te`/`hi`/`ta`) | MIT |
| `maplibre-gl`, `pmtiles` | Interactive GIS rendering & serverless vector tiles | BSD-3-Clause |
| `three`, `@react-three/fiber`, `@react-three/drei`, `@react-three/postprocessing` | Adaptive 3D hydro-topography scene | MIT |
| `framer-motion` | Reduced-motion-aware UI transitions | MIT |
| `@tanstack/react-query`, `@tanstack/react-table` | Query caching & virtualized/paginated admin tables | MIT |
| `recharts`, `d3` | Hydrographs, Sankey flow diagrams & Pareto charts | MIT / ISC |
| `lucide-react` | Accessible vector iconography | ISC |
| `zod`, `react-hook-form` | Form schema validation | MIT |
| `tailwindcss` | Styling utility framework | MIT |
| `@playwright/test`, `@axe-core/playwright` | Cross-browser E2E & WCAG AA accessibility audits | Apache-2.0 / MPL-2.0 |

## 2. Backend Packages (`/server/requirements.txt`)
| Package | Purpose | Licence |
|---|---|---|
| `fastapi`, `starlette`, `pydantic`, `pydantic-settings` | Async REST API & typed validation | MIT |
| `uvicorn`, `gunicorn` | ASGI application server | BSD-3-Clause / MIT |
| `sqlalchemy`, `alembic`, `asyncpg`, `aiosqlite`, `geoalchemy2` | Async ORM, PostGIS geometry & migrations | MIT |
| `redis`, `arq`, `fakeredis` | Async background job queue & read caching | MIT / BSD |
| `highspy`, `pulp` | Classical MILP optimization solver (HiGHS) | MIT |
| `qiskit`, `qiskit-aer`, `qiskit-algorithms`, `qiskit-optimization` | Quantum simulator research track (QAOA/QUBO) | Apache-2.0 |
| `numpy`, `scipy`, `pandas`, `scikit-learn`, `statsmodels`, `xarray` | Scientific computing, FAO-56 physics & ML baselines | BSD-3-Clause / Apache-2.0 |
| `Pillow`, `opencv-python-headless`, `pytesseract` (optional) | Image preprocessing, EXIF stripping & OCR interfaces | HPND / Apache-2.0 |
| `argon2-cffi`, `cryptography`, `pyjwt`, `pyotp` | Argon2id password hashing, Fernet PII, JWT, TOTP 2FA | MIT / Apache-2.0 |
| `fpdf2`, `openpyxl` | Official plan PDF & XLSX governance exports | LGPL-3.0 / MIT |

## 3. Geospatial & Climate Data Sources (Attribution)
- **Administrative Boundaries (Andhra Pradesh LGD)**: Census / LGD open spatial hierarchy reference (`lgd.gov.in`).
- **Basin & Reservoir Reference Hydrology**: Public India-WRIS (`indiawris.gov.in`) / CWC structural metadata when connected; bundled datasets clearly marked `is_demo=true`.
- **Meteorology & Satellite Indicators**: NASA POWER (`power.larc.nasa.gov`, public domain), Copernicus ERA5 (C3S licence attribution when enabled), CHIRPS (UCB/USGS open academic rainfall data), Sentinel-2 STAC (Copernicus open EO data).
