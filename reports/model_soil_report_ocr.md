# Model Report — Model F: Soil Health Card OCR Pipeline

- **Status**: `not_trained_no_real_images`
- **Model Key**: `soil_report_ocr`
- **Decision**: Not trained because `/datasets` does not contain usable labels or series.

## Reason (From Dataset Audit)

Zero real Soil Health Card scans or annotated ground-truth labels exist in /datasets.

## Production Fallback Retained

Prompt 8 OCR pipeline remains marked 'demo-validated only' based on server/ml/ocr_eval synthetic fixtures.

## Required Real Data to Unlock Training

- Consented real Soil Health Card scans across Telugu, English, Hindi, and Tamil with human-verified ground-truth JSON