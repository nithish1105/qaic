# Model Report — Model D: Canal Loss & Delivery Calibration

- **Status**: `not_trained_missing_paired_gauges`
- **Model Key**: `canal_loss_calibrator`
- **Decision**: Not trained because `/datasets` does not contain usable labels or series.

## Reason (From Dataset Audit)

Both canal flow CSVs in /datasets (canal_observations.csv, outlet_observations.csv) carry *_SYNTHETIC_DEMO tags and lack paired real upstream-vs-downstream reach discharge series.

## Production Fallback Retained

Keep Member 3 CWC/APWRD design loss coefficients and flag missing 61.2% reach coefficients cleanly for human review.

## Required Real Data to Unlock Training

- Real paired upstream head-regulator & downstream reach discharge measurements