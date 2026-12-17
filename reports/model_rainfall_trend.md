# Model Report — Andhra Pradesh Monthly Rainfall Trend & Scenario Quantiles (Real Station Data)

- **Model Key**: `rainfall_trend_lr` (`v=ds-4e2de4b5`)
- **Status**: `rejected` | **Verdict**: `no_better_than_baseline`
- **Demo / Field Validated**: `is_demo_trained=False` — WARNING: Only 4.91 years (2021-01-01 -> 2025-12-01) exist (< 20 years WMO climate normal minimum); Dry/Normal/Wet percentiles carry wide sampling uncertainty.
- **Data Window**: `2021-01-01T00:00:00+00:00` -> `2025-12-01T00:00:00+00:00`
- **Data Version Hash**: `b5d2b38d1c9127201934962215dff3c766421d6189c68317b4e67b9ea5fa6552`
- **Git Commit**: `unknown` | **Seed**: `42`

## 1. Split & Row Counts

- **total_rows**: `748`
- **train_rows**: `618`
- **val_rows**: `86`
- **test_rows**: `44`
- **chronological_boundaries**: `{'train_end': '2024-01-01T00:00:00+00:00', 'test_start': '2025-01-01T00:00:00+00:00', 'val_start': '2024-02-01T00:00:00+00:00', 'val_end': '2024-12-01T00:00:00+00:00'}`
- **time_series_cv_maes**: `[42.13, 66.01, 74.5]`

## 2. Held-Out Test Performance vs. Baselines

| Candidate / Baseline | MAE | RMSE | R2 | Signed Bias | Safe MAPE (%) |
| --- | ---: | ---: | ---: | ---: | ---: |
| Linear Ridge (Seasonal Harmonics + Lags) | 103.183 | 184.831 | -0.0538 | -26.194 | 120.26% |
| Holt-Winters / ETS | 116.086 | 182.22 | -0.0242 | -1.134 | 97.86% |
| SARIMAX(1,0,0)(0,1,0,12) | 121.37 | 214.395 | -0.4179 | 6.087 | 121.84% |
| Baseline: District-Month Climatology | 108.203 | 194.589 | -0.168 | -39.711 | 106.55% |
| Baseline: 1-Month Persistence | 142.391 | 248.136 | -0.8993 | 9.294 | 171.23% |

- **Best Baseline**: `Baseline: District-Month Climatology` (MAE=`108.203`)
- **Held-out Margin**: `5.02` vs CV fold noise `16.781` -> Accepted=`False`
- **Test 95% Bootstrap CI**: MAE `[35.542, 159.866]`, RMSE `[50.352, 263.336]`

### Climate Record Warning & Quantile Scenario Evaluation

> **CRITICAL RECORD LENGTH NOTICE**: WARNING: Only 4.91 years (2021-01-01 -> 2025-12-01) exist (< 20 years WMO climate normal minimum); Dry/Normal/Wet percentiles carry wide sampling uncertainty.

- **Reservoir Inflow Companion Check**: **0** reservoir inflow time series exist in `/datasets`; reservoir-inflow trend model was **NOT trained**.
- **Selected Candidate**: `Linear Ridge (Seasonal Harmonics + Lags)` | Statewide OLS trend slope: `+4.03 mm/month per year` (short 2021–2025 window).
- **Skill Score vs Climatology**: Ridge=`0.0464`, ETS=`-0.0729`, SARIMAX=`-0.1217`
- **Scenario Quantile Pinball Loss (Test)**: Dry P20=`27.6019`, Normal P50=`50.7796`, Wet P80=`67.7848` | Monotonicity=`100.0%`

## 3. Valid Input Ranges & Drift Guardrails

| Feature | Min | Max | Mean | Std |
| --- | ---: | ---: | ---: | ---: |
| `month_sin` | -1.0 | 1.0 | 0.0057 | 0.7031 |
| `month_cos` | -1.0 | 1.0 | -0.0057 | 0.7111 |
| `rain_lag1m_mm` | 0.0 | 874.5 | 76.7234 | 98.4551 |
| `rain_lag2m_mm` | 0.0 | 874.5 | 76.4347 | 95.549 |
| `rain_roll3m_mean_mm` | 0.0 | 474.8333 | 73.7206 | 71.8055 |
| `prior_same_month_mean_mm` | 0.0 | 705.0 | 79.7504 | 95.1848 |

## 4. Limitations (Plain Language)

- WARNING: Only 4.91 years (2021-01-01 -> 2025-12-01) exist (< 20 years WMO climate normal minimum); Dry/Normal/Wet percentiles carry wide sampling uncertainty.
- Zero reservoir inflow time series exist in /datasets (only 8 static FRL anchors in reservoir_storage_curves.csv); reservoir-inflow forecasting was NOT trained.
- Manual daily station coverage drops sharply in 2024 (985 rows) and 2025 (77 rows) vs 2021 (7,174 rows), increasing late-period spatial sampling variance.
- Raw NWDP CSV records omit zero-rain dry days; active-station dry days were reconstructed within active station spans with dark gaps > 2 months masked.