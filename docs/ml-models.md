# Q-WATER AP — ML Refinement, Forecasting & Water-Stress Models

Machine learning components reside in [server/app/ml/](file:///Users/nithishkumarreddy/Documents/qaic/server/app/ml/pipeline.py) and operate strictly **downstream of and side-by-side with** the FAO-56 physics baseline. They never auto-publish or replace physics demand without explicit human review.

---

## 1. Model Suite

1. **Random Forest Irrigation Refinement (`demand_rf`)**
   - **Algorithm**: `scikit-learn` `RandomForestRegressor` (`n_estimators=120, max_depth=8`).
   - **Features (`FEATURE_COLUMNS`)**: `et0_mm_day`, `rainfall_mm`, `ndvi_mean`, `soil_moisture_index`, `paddy_share`, `week_index`, `delivery_loss_factor`, `groundwater_depth_m`.
   - **Target**: Measured canal/outlet delivery volume when available; otherwise **synthetic FAO-56-derived labels** flagged `training_mode="demo_trained_synthetic"` (`is_demo_trained=true`) with mandatory UI warning **"Demo-trained: not field validated"**.
2. **Weekly Rainfall Linear Trend Baseline (`rainfall_trend_lr`)**
   - **Algorithm**: `scikit-learn` `LinearRegression` evaluating intra-seasonal precipitation slope against chronological week index.
3. **Seasonal Reservoir Inflow Baseline (`inflow_seasonal`)**
   - **Algorithm**: `statsmodels` `SimpleExpSmoothing` tracking inflow autocorrelation as a classical reference baseline.
4. **Composite Village Water-Stress Index (`VillageStressIndex`)**
   - Default mode is **explicit rule-based** (`calculation_mode="rule_based"`) defined in [stress.py](file:///Users/nithishkumarreddy/Documents/qaic/server/app/ml/stress.py):
     $$\text{WSI} = \text{clip}\!\left(0.35\,D_{\text{rain}} + 0.25\,(1 - \text{SMI}) + 0.25\,\text{NDVI}_{\text{def}} + 0.15\,G_{\text{decline}},\; 0,\; 1\right)$$
     where categories map to `low` (`<0.30`), `moderate` (`0.30–0.55`), `high` (`0.55–0.75`), and `critical` (`>=0.75`). Data freshness is flagged `stale` whenever the latest rain/EO/groundwater timestamp exceeds 14 days.

---

## 2. Anti-Leakage & Time-Aware Validation

Random row shuffling across weeks leaks future seasonal anomalies into training. [features.py](file:///Users/nithishkumarreddy/Documents/qaic/server/app/ml/features.py) enforces:
- **Strict Chronological Holdout (`chronological_train_test_split`)**: First 75% of time periods train, final 25% test.
- **Temporal Leakage Guard (`assert_no_temporal_leakage`)**: Raises `ValueError` if $\max(t_{\text{train}}) \ge \min(t_{\text{test}})$.
- **Rolling Time-Series CV (`build_time_series_cv_indices`)**: `TimeSeriesSplit` over unique sorted timestamps.
- **Regional Group CV (`build_region_cv_indices`)**: `GroupKFold` grouped by `mandal_lgd_code` to prevent spatial village autocorrelation leakage.
- **Saved Metrics**: `mae`, `rmse`, `r2`, `bias`, `time_cv_mae`, `region_cv_mae`.

---

## 3. Explainability, Drift Monitoring & Governance

- **Plain-Language Explanations (`explain_demand_prediction`)**: Stores per-village top 3 feature z-score × importance drivers (`ml_explanation_json`) and renders `"Why this demand?"` comparing ML against FAO-56 physics.
- **Drift Detection (`check_feature_drift`)**: Flags any incoming feature mean exceeding $2.5\sigma$ or falling outside `[min, max]` of `training_baseline_stats_json`.
- **Human Activation Gate**: Trained models always register with `is_active=false`. Activation requires `POST /api/v1/models/{model_id}/activate` by `analyst` or `water_admin` (forbidden `403` for `super_admin`, `auditor`, `farmer`), generating an immutable `audit_logs` entry.
