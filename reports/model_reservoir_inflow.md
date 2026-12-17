# Model Report — Model C (Sub-model): Reservoir Inflow Trend & Forecasting

- **Status**: `not_trained_no_time_series`
- **Model Key**: `reservoir_inflow_seasonal`
- **Decision**: Not trained because `/datasets` does not contain usable labels or series.

## Reason (From Dataset Audit)

Zero reservoir time series exist in /datasets. AP_Member2/reservoir_storage_curves.csv has only 8 static FRL reference rows (explicitly noted in infrastructure_sources.txt).

## Production Fallback Retained

Prompt 6 & Prompt 9 optimizers continue using scenario inflows marked is_demo=True until NWDP/APWRIMS historical reservoir CSVs are ingested.

## Required Real Data to Unlock Training

- Daily/weekly reservoir inflow, outflow, and live storage CSVs (e.g., Srisailam, Nagarjuna Sagar, Polavaram, Somasila)