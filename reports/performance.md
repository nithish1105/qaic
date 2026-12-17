# Q-WATER AP — Performance & Load-Testing Report

**Version:** `0.4.0` · **Measured Date:** `2026-12-17`  
**Host Tooling Note:** Neither the `lighthouse` CLI nor `k6` CLI is installed on this local macOS host (`which lighthouse k6` absent). Instead, frontend performance, bundle transfer, and Core Web Vitals were directly measured against the compiled Next.js `0.4.0` production server (`next start -p 3005`) using headless Google Chrome + Chrome DevTools Protocol (`scripts/measure_frontend_perf.mjs`), and backend concurrency & IoT throughput were measured directly using `asyncio` + `httpx` (`scripts/load_test.py`), alongside a committed `scripts/load_test_k6.js` script for CI/container runners.

---

## 1. Frontend Optimizations & Measured Core Web Vitals

### Implemented Optimizations
- **Adaptive 3D Rendering & Offscreen/Hidden Pause (`device-capabilities.ts`, `scene-backdrop.tsx`, `water-canvas.tsx`, `water-world-scene.tsx`)**:
  - Added `document.hidden` (`visibilitychange`) and `IntersectionObserver` pausing (`frameloop={paused ? "never" : "always"}`), automatic SVG fallback under `prefers-reduced-motion: reduce`, tighter DPR caps (`[1, 1.75]` high tier / `[1, 1.2]` lite tier), delta clamping (`<= 0.05s`), and an automatic slow-frame DPR step-down (`setDpr(1)`) if 18 consecutive frames exceed `45 ms`.
- **Dynamic Code-Splitting (`FarmerShell.tsx`, `AdminCommandPalette.tsx`, `AdminOverviewView.tsx`)**:
  - Converted `FarmerVoiceAssistant` and `AdminAssistantPanel` to `next/dynamic(..., { ssr: false })` so voice/assistant bundles do not load until requested. `MapCanvas` on `/admin` stays lazy-loaded behind user interaction.
- **Compiler & HTTP Caching (`frontend/next.config.ts`)**:
  - Enabled `compress: true`, `images.formats: ["image/avif", "image/webp"]`, `experimental.optimizePackageImports` (`lucide-react`, `recharts`, `d3`, `@tanstack/react-table`), and long-lived stale-while-revalidate `Cache-Control` headers (`max-age=86400, stale-while-revalidate=604800`) on `/data/*`, `/pmtiles/*`, `/maplibre-gl-worker.mjs`, `/manifest.webmanifest`, and `/icon.svg`.

### Measured Cold-Cache Chromium CDP Results (Next.js Production Build + FastAPI `:8000`)

| Route | Viewport | JS Reqs | JS Transferred (KB) | Decoded JS (KB) | TTFB (ms) | FCP (ms) | LCP (ms) | CLS | Console Errors |
|---|---|---|---|---|---|---|---|---|---|
| `/` Public Landing | 1366x860 | 15 | 572.3 | 1932.6 | 106 | 184 | 1560 | 0.0033 | 0 |
| `/login` Sign-In *(warm shared)* | 1366x860 | 12 | 18.0 | 614.5 | 17 | 84 | 84 | 0 | 0 |
| `/offline` Offline PWA *(warm shared)* | 1366x860 | 12 | 4.7 | 563.9 | 9 | 56 | 56 | 0 | 0 |
| `/map` Public GIS Map *(warm shared)* | 1366x860 | 18 | 371.4 | 1857.5 | 18 | 92 | 224 | 0.0069 | 0 |
| `/farmer` Farmer Portal *(cold)* | 360x800 | 15 | 202.8 | 648.8 | 9 | 68 | 224 | 0.0008 | 0 |
| `/admin` Admin Overview *(cold)* | 1366x860 | 17 | 214.5 | 685.2 | 12 | 180 | 180 | 0.0002 | 0 |

**Honest Budget Assessment:**
- On `/farmer` (360px mobile), `LCP` is `224 ms` and `CLS` is `0.0008`, with `0` console errors; cold-load transferred JS is **202.8 KB** (~52.8 KB above the aspirational `<150 KB` initial budget due to the baseline Next.js App Router + React 19 + `next-intl` client runtime chunks). Total static build chunks across all 34 routes (`frontend/.next/static/chunks`) equal 80 files totaling 5,557.3 KB raw on disk, loaded selectively per route.
- Numeric **Lighthouse 0–100 scores** were not produced because the `lighthouse` CLI is not installed locally; CI workflow `.github/workflows/ci.yml` includes a Lighthouse gate hook once run in an environment with Lighthouse installed.

---

## 2. Database Slow-Query Analysis & Index Migration (`009_performance_and_ops.py`)

Measured with `scripts/analyze_queries.py` (`EXPLAIN QUERY PLAN` against `server/qwater_dev.db`) **before** and **after** running `alembic upgrade head` (`009_performance_and_ops`):

| Query | Before Migration 009 | After Migration 009 |
|---|---|---|
| Q1: Village weekly demand period lookup | `SEARCH ... sqlite_autoindex_...` (missing `scenario`) | `SEARCH ... USING INDEX ix_vdp_village_season_scen_type_idx (5 cols)` |
| Q2: District seasonal stress index summary | `SCAN village_stress_indices` | `SEARCH ... USING INDEX ix_vsi_season_year_dist` |
| Q3: Admin triage requests by status + recency | `SCAN water_requests` + `TEMP B-TREE FOR ORDER BY` | `SEARCH ... USING INDEX ix_water_req_status_created` |
| Q4: IoT device readings series by device + metric | `SCAN sensor_readings` + `TEMP B-TREE FOR ORDER BY` | `SEARCH ... USING INDEX ix_sensor_readings_dev_metric_time` |
| Q5: IoT QC queue (`quality`, `review_status`) | `SCAN sensor_readings` | `SEARCH ... USING INDEX ix_sensor_readings_quality_review` |
| Q6: Groundwater station hydrograph | `SCAN groundwater_observations` + `TEMP B-TREE` | `SEARCH ... USING INDEX ix_gw_obs_station_time` |
| Q7: Audit log filter by action sorted by time | `TEMP B-TREE FOR ORDER BY` | `SEARCH ... USING COVERING INDEX ix_audit_logs_action_time` |
| Q8: Notifications per user sorted by time | `TEMP B-TREE FOR ORDER BY` | `SEARCH ... USING INDEX ix_notif_user_created` |
| Q9: Allocation runs by status sorted by time | `SCAN allocation_runs` + `TEMP B-TREE` | `SEARCH ... USING INDEX ix_alloc_runs_status_created` |
| Q10: Public village directory sorted by name | `TEMP B-TREE FOR ORDER BY` | `SEARCH ... USING COVERING INDEX ix_villages_dist_name` |

**Result:** **10 / 10** hot queries eliminated full table scans (`SCAN`) and temporary B-tree sorts (`TEMP B-TREE FOR ORDER BY`).

---

## 3. Backend Caching, ETag & Concurrency Load Test (`scripts/load_test.py`)

Added Redis read-through caching with prefix invalidation (`server/app/services/read_cache.py`) and weak `ETag` + `Cache-Control` `304 Not Modified` support across `/api/v1/regions/*`, `/api/v1/demand/regions/{lgd}/summary`, and `/api/v1/groundwater/trends` (with explicit cache invalidation on CSV imports, demand recompute jobs, and IoT telemetry ingestion).

### Measured Benchmark Comparison (`scripts/load_test.py`, SQLite + FakeRedis ASGI)

| Workload | Before Caching & Indexes | After Caching & Indexes | Error Rate |
|---|---|---|---|
| **500 Concurrent Read Requests** (`/regions/public/villages`, `/version`, `/health`) | 548.9 req/s · **p50 173.22 ms** · p95 430.59 ms · p99 645.00 ms | **776.2 req/s (+41%)** · **p50 52.62 ms (-70%)** · p95 350.50 ms · p99 555.25 ms | **0 / 500 (0.0%)** |
| **Farmer Dashboard Read (`/farmer/dashboard`)** | p50 10.04 ms | **p50 10.16 ms** | **0.0%** |
| **Farmer Request Submissions (20 requests)** | 51.1 req/s · p50 12.85 ms · p95 14.29 ms | **52.2 req/s · p50 12.67 ms · p95 13.39 ms** | **0 / 20 (0.0%)** |
| **IoT Telemetry Burst (625 readings, 25x25 batches)** | 1510.2 readings/s · p50 58.42 ms · p95 86.91 ms | **1408.8 readings/s** · p50 58.52 ms · p95 104.52 ms | **0 / 625 (0.0%)** |

*(Note: Both runs exceed the `500 readings/s` IoT ingestion throughput target under zero errors. Multi-worker production throughput against PostgreSQL 16 + TimescaleDB + standalone Redis over TCP is expected to scale beyond local single-file SQLite write locking, though Postgres multi-process benchmarks should be run on target hardware as noted in `/docs/release-checklist.md`.)*
