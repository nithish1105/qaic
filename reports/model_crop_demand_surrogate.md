# Model Report — Crop-Water Net Irrigation Requirement Surrogate (Random Forest & GBR)

- **Model Key**: `demand_rf` (`v=ds-4e2de4b5`)
- **Status**: `rejected` | **Verdict**: `no_better_than_baseline`
- **Demo / Field Validated**: `is_demo_trained=True` — FAO-56-derived labels: not field validated (synthetic crop acreage + real 2022–2024 rainfall)
- **Data Window**: `2022-02-28T18:30:00+00:00` -> `2025-02-27T18:30:00+00:00`
- **Data Version Hash**: `ff3ca840827e4fbd1474193ef3c32579961d3dba05623f344c656df88825feb4`
- **Git Commit**: `unknown` | **Seed**: `42`

## 1. Split & Row Counts

- **total_rows**: `10602`
- **train_rows**: `6522`
- **val_rows**: `1818`
- **test_rows**: `2262`
- **chronological_boundaries**: `{'train_end': '2024-01-09T18:30:00+00:00', 'test_start': '2024-08-04T18:30:00+00:00', 'val_start': '2024-01-16T18:30:00+00:00', 'val_end': '2024-07-28T18:30:00+00:00'}`
- **time_series_cv_maes**: `[15303.26, 28789.2, 13045.41, 6844.96, 14134.21]`
- **spatial_cv_maes**: `[16645.67, 19666.09, 18297.08, 22729.17]`

## 2. Held-Out Test Performance vs. Baselines

| Candidate / Baseline | MAE | RMSE | R2 | Signed Bias | Safe MAPE (%) |
| --- | ---: | ---: | ---: | ---: | ---: |
| Random Forest Regressor (Candidate) | 15770.506 | 29580.693 | 0.8914 | -3367.871 | 29.04% |
| Gradient Boosting Regressor (Comparison) | 16514.605 | 28767.717 | 0.8973 | -2682.884 | 34.98% |
| Baseline: FAO-56 Climatology | 50235.853 | 76988.472 | 0.2646 | -44379.375 | 36.79% |
| Baseline: Seasonal Mean (Village-Season) | 51012.908 | 66823.691 | 0.446 | -18955.111 | 68.04% |
| Baseline: 1-Week Persistence | 20290.106 | 41921.798 | 0.7819 | 851.439 | 35.35% |
| Reference: FAO-56 Realized-Weather Oracle | 0.0 | 0.0 | 1.0 | 0.0 | 0.00% |

- **Best Baseline**: `Baseline: 1-Week Persistence` (MAE=`20290.106`)
- **Held-out Margin**: `4519.6` vs CV fold noise `8052.413` -> Accepted=`False`
- **Test 95% Bootstrap CI**: MAE `[12887.612, 18524.374]`, RMSE `[24404.222, 33536.581]`

### Error Analysis (Held-Out Test)

- **By Canal Reach**: `head`: MAE=14057.65 m3, bias=-3138.6, `middle`: MAE=16763.5 m3, bias=-2915.5, `tail`: MAE=16371.22 m3, bias=-4103.8
- **By Season**: `kharif`: MAE=22462.91 m3, bias=-3587.8, `rabi`: MAE=10332.92 m3, bias=-3189.2
- **Conformal 80% Interval Coverage on Test**: `78.6%` (conformal pad=`0.0 m3`)
- **Spatial Disjoint Hold-Out Test (20% unseen villages)**: MAE=`15512.132`, R2=`0.8685`

### Top Tree SHAP Drivers (Mean |SHAP| m3/week)

| Feature | Mean |SHAP| (m3/wk) | Share (%) | RF Importance |
| --- | ---: | ---: | ---: |
| `fao56_net_lag1w_m3` | 62155.2675 | 66.3% | 79.6% |
| `rain_lag1w_mm` | 5510.9092 | 5.9% | 2.7% |
| `period_index` | 3687.1667 | 3.9% | 4.8% |
| `clim_rain_mm` | 3162.0122 | 3.4% | 1.1% |
| `area_ha` | 2670.8587 | 2.9% | 1.2% |
| `growth_stage_idx` | 2245.7089 | 2.4% | 1.0% |
| `application_efficiency` | 2241.4397 | 2.4% | 0.5% |
| `kc_weighted` | 1966.1712 | 2.1% | 1.3% |

### Worst 5 Held-Out Villages

- LGD `587803`: MAE=`65907.31 m3/wk`, bias=`-4137.9` (mean target=`155691.21`)
- LGD `595003`: MAE=`45337.14 m3/wk`, bias=`+21128.6` (mean target=`54979.9`)
- LGD `593203`: MAE=`43439.0 m3/wk`, bias=`-8205.6` (mean target=`107811.9`)
- LGD `595001`: MAE=`41826.18 m3/wk`, bias=`+22004.5` (mean target=`50538.87`)
- LGD `595002`: MAE=`41626.53 m3/wk`, bias=`+22059.1` (mean target=`50250.64`)

## 3. Valid Input Ranges & Drift Guardrails

| Feature | Min | Max | Mean | Std |
| --- | ---: | ---: | ---: | ---: |
| `season_idx` | 0.0 | 2.0 | 0.8399 | 0.8218 |
| `period_index` | 1.0 | 18.0 | 8.2833 | 4.7687 |
| `dom_crop_idx` | 0.0 | 20.0 | 12.0492 | 5.7837 |
| `area_ha` | 86.67 | 1087.56 | 510.8163 | 230.1255 |
| `irrigated_share` | 0.2559 | 1.0 | 0.7993 | 0.1994 |
| `paddy_share` | 0.0 | 0.6316 | 0.1831 | 0.1975 |
| `kc_weighted` | 0.3 | 1.1814 | 0.7758 | 0.1727 |
| `growth_stage_idx` | 1.0 | 4.0 | 1.7757 | 0.7494 |
| `application_efficiency` | 0.6942 | 0.9 | 0.7808 | 0.0521 |
| `percolation_mm_day` | 0.0 | 1.579 | 0.4577 | 0.4938 |
| `reach_pos_idx` | 0.0 | 2.0 | 1.0 | 0.7996 |
| `delivery_loss_factor` | 1.0417 | 1.2821 | 1.1418 | 0.0987 |
| `design_discharge_cumecs` | 1.2 | 123.89 | 15.7631 | 22.3675 |
| `clim_et0_mm_day` | 3.437 | 7.175 | 4.7477 | 1.1616 |
| `clim_tmax_c` | 29.4 | 39.2 | 33.1763 | 2.9536 |
| `clim_rain_mm` | 0.0 | 107.506 | 16.3151 | 19.9132 |
| `rain_lag1w_mm` | 0.0 | 476.0 | 13.6558 | 30.3623 |
| `rain_roll4w_mm` | 0.0 | 874.5 | 50.9027 | 87.2829 |
| `rain_deficit_lag1w_mm` | 0.0 | 107.506 | 8.4284 | 15.3425 |
| `et0_lag1w_mm_day` | 3.437 | 7.175 | 4.733 | 1.1529 |
| `dry_spell_weeks_prev` | 0.0 | 17.0 | 3.6408 | 4.4864 |
| `fao56_net_lag1w_m3` | 0.0 | 525656.61 | 125722.2413 | 98885.7987 |
| `gw_depth_lag_m` | 1.13 | 16.92 | 5.6354 | 2.8548 |
| `gw_change_lag_m` | -6.72 | 4.6 | 0.2008 | 1.459 |

## 4. Limitations (Plain Language)

- Surrogate target equals FAO-56 physics output because zero metered field irrigation logs exist in /datasets.
- Crop acreages come from Member 5 *_SYNTHETIC_STATE_TEMPLATE (78 representative villages); non-synthetic e-Panta extracts are needed before field deployment.
- Historical daily temperature/wind/humidity/solar radiation are absent in /datasets and filled from documented AP monthly climatology.
- NDVI and soil moisture features are unavailable in /datasets (explicitly masked; zero Sentinel-2 files present).
- When realized week-t meteorology is already known, the Prompt 5 FAO-56 equations are exact and supersede any ML surrogate.