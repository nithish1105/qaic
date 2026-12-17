# Q-WATER AP — Combined Model Training & Validation Summary

- **Generated (UTC)**: `2026-12-11T14:54:08.767882+00:00`
- **Dataset Bundle SHA-256**: `4e2de4b52f01c56ddcf06c22c3fe5e1d5ce8d398ff1c593f3863e7cd90bf62e3`
- **Git Commit**: `unknown` | **Seed**: `42`

> **Acceptance Gate Rule**: A candidate model is registered ONLY if its held-out test MAE improves upon the best baseline by strictly more than its cross-validation fold noise (`improvement > cv_noise`). Registration does NOT auto-activate (`is_active=False`).

| Model | Status | Verdict | Demo Flag | Test MAE | Best Baseline (MAE) | Margin vs CV Noise | Notes |
| --- | --- | --- | --- | ---: | --- | ---: | --- |
| **Crop-Water Net Irrigation Requirement Surrogate (Random Forest & GBR)** (`demand_rf`) | `rejected` | `no_better_than_baseline` | `True` | 15770.506 | Baseline: 1-Week Persistence (20290.106) | +4519.600 (noise 8052.413) | FAO-56-derived labels: not field validated (synthetic crop acreage + real 2022–2024 rainfall) |
| **Andhra Pradesh Monthly Rainfall Trend & Scenario Quantiles (Real Station Data)** (`rainfall_trend_lr`) | `rejected` | `no_better_than_baseline` | `False` | 103.183 | Baseline: District-Month Climatology (108.203) | +5.020 (noise 16.781) | WARNING: Only 4.91 years (2021-01-01 -> 2025-12-01) exist (< 20 years WMO climate normal minimum); Dry/Normal/Wet percentiles carry wide sampling uncertainty. |
| **AP Groundwater Level Trend & 1-Quarter-Ahead Forecasting (Real APGW Data)** (`groundwater_level_forecast`) | `rejected` | `no_better_than_baseline` | `False` | 1.539 | Baseline: 1-Quarter Persistence (1.5) | -0.039 (noise 0.432) | Real APGW depth bgl observations (2021-01 to 2023-07 ONLY despite 2021_2025 filename). Levels/trends only; NOT recharge volumes. |
| **Model B: Village Water-Stress Estimator** (`water_stress_estimator`) | `not_trained_keep_rule_based` | `not_trained` | `True` | n/a | n/a | n/a | Zero real stress labels (yield loss, drought declarations, or crop condition reports), 0 Sentinel-2 NDVI files, and 0 soil moisture files exist in /datasets. |
| **Model C (Sub-model): Reservoir Inflow Trend & Forecasting** (`reservoir_inflow_seasonal`) | `not_trained_no_time_series` | `not_trained` | `True` | n/a | n/a | n/a | Zero reservoir time series exist in /datasets. AP_Member2/reservoir_storage_curves.csv has only 8 static FRL reference rows (explicitly noted in infrastructure_sources.txt). |
| **Model D: Canal Loss & Delivery Calibration** (`canal_loss_calibrator`) | `not_trained_missing_paired_gauges` | `not_trained` | `True` | n/a | n/a | n/a | Both canal flow CSVs in /datasets (canal_observations.csv, outlet_observations.csv) carry *_SYNTHETIC_DEMO tags and lack paired real upstream-vs-downstream reach discharge series. |
| **Model F: Soil Health Card OCR Pipeline** (`soil_report_ocr`) | `not_trained_no_real_images` | `not_trained` | `True` | n/a | n/a | n/a | Zero real Soil Health Card scans or annotated ground-truth labels exist in /datasets. |
| **Model G: Farmer Request Evidence Ranker** (`request_evidence_ranker`) | `not_trained_no_outcomes` | `not_trained` | `True` | n/a | n/a | n/a | Zero historical water request decision logs (approved / partially_approved / rejected) exist in /datasets. |