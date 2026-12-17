# Model Report — AP Groundwater Level Trend & 1-Quarter-Ahead Forecasting (Real APGW Data)

- **Model Key**: `groundwater_level_forecast` (`v=ds-4e2de4b5`)
- **Status**: `rejected` | **Verdict**: `no_better_than_baseline`
- **Demo / Field Validated**: `is_demo_trained=False` — Real APGW depth bgl observations (2021-01 to 2023-07 ONLY despite 2021_2025 filename). Levels/trends only; NOT recharge volumes.
- **Data Window**: `2021-01-01T00:00:00+00:00` -> `2023-07-01T00:00:00+00:00`
- **Data Version Hash**: `02461852c04737fc19c0655fcfbb873f356c2b73c1b72a8792cc6adff4ed118a`
- **Git Commit**: `unknown` | **Seed**: `42`

## 1. Split & Row Counts

- **total_station_quarters**: `13084`
- **forecast_eligible_rows**: `11842`
- **train_rows**: `6010`
- **val_rows**: `2370`
- **test_rows**: `3462`
- **chronological_boundaries**: `{'train_end': '2022-04-01T00:00:00+00:00', 'test_start': '2023-01-01T00:00:00+00:00', 'val_start': '2022-07-01T00:00:00+00:00', 'val_end': '2022-10-01T00:00:00+00:00'}`
- **time_series_cv_maes**: `[2.584, 1.844, 1.828]`
- **spatial_cv_maes**: `[1.693, 1.8, 1.763, 1.701]`

## 2. Held-Out Test Performance vs. Baselines

| Candidate / Baseline | MAE | RMSE | R2 | Signed Bias | Safe MAPE (%) |
| --- | ---: | ---: | ---: | ---: | ---: |
| Ridge Seasonal + Lag Depth | 1.69 | 2.827 | 0.902 | -0.533 | 28.62% |
| Gradient Boosting (1Q Depth Forecast) | 1.539 | 2.844 | 0.9009 | -0.472 | 23.50% |
| Baseline: 1-Quarter Persistence | 1.5 | 2.718 | 0.9094 | -0.897 | 23.22% |
| Baseline: Station-Season Mean | 2.01 | 4.117 | 0.7922 | -0.159 | 29.34% |

- **Best Baseline**: `Baseline: 1-Quarter Persistence` (MAE=`1.5`)
- **Held-out Margin**: `-0.039` vs CV fold noise `0.432` -> Accepted=`False`
- **Test 95% Bootstrap CI**: MAE `[1.249, 1.823]`, RMSE `[2.218, 3.366]`

### Mann-Kendall Trend & Seasonal Decomposition (No Recharge Volume Claimed)

- **Stations Audited**: `1230` total piezometers; `1203` had `>= 5` quarters for Mann-Kendall/Sen's slope.
- **Significant Trends (`p < 0.05`)**: `88` deepening (declining water table) vs `62` rising; median Sen's slope = `+0.1200 m/year`.
- **Seasonal Amplitude (Monsoon vs Pre-monsoon)**: `2.225 m` across statewide median series.
- **Conformal 80% Uncertainty Band**: `±2.24 m` (empirical coverage on untouched test = `82.9%`).
- **Spatial Disjoint Station Hold-Out**: MAE=`1.575 m`, R2=`0.902`.

### Station Density Across Mapped AP Districts

| District LGD | Stations | Quarterly Obs | Median Depth (m bgl) |
| ---: | ---: | ---: | ---: |
| 755 | 100 | 1023 | 3.82 |
| 754 | 77 | 762 | 6.28 |
| 504 | 74 | 719 | 4.5 |
| 751 | 74 | 800 | 4.04 |
| 517 | 73 | 783 | 7.4 |
| 752 | 71 | 781 | 3.68 |
| 502 | 69 | 732 | 6.11 |
| 753 | 59 | 646 | 5.51 |
| 515 | 58 | 638 | 4.22 |
| 748 | 56 | 591 | 14.5 |
| 749 | 50 | 550 | 3.6 |
| 503 | 49 | 536 | 6.72 |
| 511 | 43 | 455 | 4.85 |
| 510 | 43 | 473 | 7.36 |
| 745 | 38 | 410 | 8.68 |

## 3. Valid Input Ranges & Drift Guardrails

| Feature | Min | Max | Mean | Std |
| --- | ---: | ---: | ---: | ---: |
| `quarter_sin` | -1.0 | 1.0 | -0.0013 | 0.6327 |
| `quarter_cos` | -1.0 | 1.0 | -0.1997 | 0.7482 |
| `depth_lag1q_m` | 0.0 | 80.9 | 7.5778 | 9.0742 |
| `depth_lag2q_m` | 0.0 | 80.9 | 7.7664 | 9.2158 |
| `depth_roll2q_mean_m` | 0.0 | 80.725 | 7.6721 | 8.9873 |
| `rain_prev90d_mm` | 0.1111 | 1218.2 | 190.8177 | 215.9802 |

## 4. Limitations (Plain Language)

- Data stops at 2023-07-02 despite the filename stating 2021_2025; 2024–2025 groundwater trend is unobserved in /datasets.
- RL_MSL elevation datum is 100.0% missing; all depths are depth below ground level (m bgl), including 4 flagged negative/artesian readings.
- Groundwater level rise alone is NEVER equated to aquifer recharge volume (specific yield Sy estimation stays isolated in Prompt 10).
- Long station gaps (>= 2 missing quarters) are masked cleanly; isolated single-quarter gaps (22 cases) are flagged as interpolated.