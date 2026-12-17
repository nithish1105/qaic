# Model Report — Model B: Village Water-Stress Estimator

- **Status**: `not_trained_keep_rule_based`
- **Model Key**: `water_stress_estimator`
- **Decision**: Not trained because `/datasets` does not contain usable labels or series.

## Reason (From Dataset Audit)

Zero real stress labels (yield loss, drought declarations, or crop condition reports), 0 Sentinel-2 NDVI files, and 0 soil moisture files exist in /datasets.

## Production Fallback Retained

Keep Prompt 5 transparent weighted rule-based WSI: WSI = clip(0.35*Rain_Deficit + 0.25*(1-SMI) + 0.25*NDVI_Deficit + 0.15*GW_Decline, 0, 1).

## Required Real Data to Unlock Training

- Village/mandal crop yield loss or drought declaration ground-truth labels
- Sentinel-2 NDVI & Soil Moisture Index multi-year time series