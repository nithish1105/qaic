# Q-WATER AP — Data Audit, Retraining & Model Governance Guide

This guide explains how Q-WATER AP inspects raw datasets in `/datasets`, validates and transforms data into reproducible Parquet feature tables, benchmarks ML candidates against FAO-56 physics and naive baselines, and enforces human-in-the-loop activation.

---

## 1. Quick Commands

| Task | Command | Purpose |
| --- | --- | --- |
| **Dataset Audit Only** | `cd server && .venv/bin/python -m ml.audit_datasets` | Scans `/datasets` recursively and generates `reports/data_audit.{md,json}`. |
| **Full Reproducible Training** | `make train` | Runs Audit -> Cleaning & Spatial Join -> Parquet Features -> Training/Validation -> Model & Summary Reports -> Registry sync (inactive). |
| **Fast CI Pipeline** | `make train-fast` | Runs Audit -> Pipeline (18-village sample) -> Validation & Reports (`--fast --skip-db`). |
| **Backend Tests** | `cd server && .venv/bin/pytest -q` | Runs FAO-56 physics, anti-leakage, inference fallback, RBAC, and integration tests. |

---

## 2. Adding New Real Datasets Safely

1. Place new raw files inside `/datasets/` (for example, `datasets/weather/`, `datasets/reservoirs/`, `datasets/crops/`, `datasets/soil/`).
   - **Never commit raw datasets or personal data to git** (`/datasets/` and `reports/unmatched_*.csv` are excluded in `.gitignore`).
2. Run **Step 1 Audit first**:
   ```bash
   cd server && .venv/bin/python -m ml.audit_datasets
   ```
3. Inspect [`reports/data_audit.md`](../reports/data_audit.md):
   - Verify SHA-256 checksum, row counts, duplicate count, missing-value rates, unit warnings, and LGD join coverage.
   - Check the **Model Trainability Verdict** table (`TRAINABLE_REAL_OBSERVATIONS`, `TRAINABLE_SURROGATE`, or `NOT_TRAINABLE_*`).
4. Review and update [`reports/assumptions.md`](../reports/assumptions.md) if new cleaning limits, crop calendars, or unit mappings are required.

---

## 3. Reading Validation Reports & Acceptance Criteria

Every trained model produces `/reports/model_<slug>.md` and `.json`, plus the unified summary [`reports/training_summary.md`](../reports/training_summary.md).

### Key Sections in `model_*.md`
- **Status & Verdict**:
  - `registered` (`adds_value`): Held-out test MAE beat the best baseline (e.g., FAO-56 Climatology, Seasonal Mean, Persistence, or District-Month Climatology) by strictly more than cross-validation fold noise (`improvement > cv_noise`).
  - `rejected` (`no_better_than_baseline` or `worse`): Failed to beat baselines beyond CV variance. The baseline remains active in production.
  - `not_trained_*`: Dataset audit confirmed missing labels or time series; rule-based / physics method retained.
- **Demo / Surrogate Flag (`is_demo_trained`)**:
  - Models trained on real station measurements (`rainfall_trend_lr`, `groundwater_level_forecast`) set `is_demo_trained=False` while still noting record-length caveats (e.g., `< 20 years`).
  - Models relying on FAO-56 synthetic labels or template crop acreages (`demand_rf`) are strictly marked `is_demo_trained=True` (`"FAO-56-derived labels: not field validated"`).
- **Split Design**: Chronological `train < val < untouched test` boundaries plus disjoint spatial hold-out metrics (unseen villages or stations).
- **Valid Input Ranges**: Training min/max/mean/std bounds used at inference time to reject out-of-distribution inputs.

---

## 4. Activating a Validated Model (Human-Only Gate)

Even when a candidate passes acceptance checks and is added to `ml_model_registry` with artifacts in `server/ml_artifacts/registry/`:
1. **Registration never auto-activates** (`is_active=False`).
2. Authorized **`analyst`** or **`water_admin`** users inspect the **Model Registry** tab inside `/admin` -> **Demand and Stress** (showing test MAE, baseline comparisons, verdict, and drift status).
3. Only after clicking **Activate Model Version** (`POST /api/v1/models/{id}/activate`, audited) will `/api/v1/demand/villages/{lgd_code}` invoke `app/ml/inference.py`.
4. **Safety Fallback (`app/ml/inference.py`)**: If any input feature is missing, `NaN`, or outside training bounds (`min..max` or `|z| > 3.5`), inference automatically reverts to `method="FAO-56"` (`fao56-physics-v1`) and records `inference_fallback_reason` in the API response.

---

## 5. Datasets Needed to Unlock Untrained Models

| Untrained Component | Exact Real Data Required |
| --- | --- |
| **Model A (Field Validation)** | Daily `Tmin`, `Tmax`, `RH`, wind speed, solar radiation (NASA POWER / IMD / ERA5) + non-synthetic e-Panta village crop acreages + metered outlet/canal water delivery logs. |
| **Model B (Water-Stress Estimator)** | Village-level drought declarations / crop yield loss reports + multi-year Sentinel-2 NDVI and soil moisture series. |
| **Model C (Reservoir Inflow)** | 20+ years historical daily/monthly IMD gridded rainfall + daily APWRIMS/NWDP reservoir inflow, outflow, and live storage CSVs. |
| **Model D (Canal Loss Calibration)** | Paired upstream head-regulator vs downstream distributary/outlet measured flow logs per canal reach. |
| **Model F (Soil Report OCR)** | Consented human-annotated Soil Health Card scans/PDFs in Telugu, English, Hindi, and Tamil. |
| **Model G (Request Ranker)** | Historical farmer extra-water request logs with administrator decisions and field verification outcomes. |
