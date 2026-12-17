# Soil Health Card OCR & Image Quality-Gate Pipeline

> **Validation Status:** **Demo-validated only** on a synthetic AP Soil Health Card evaluation set (`/server/ml/ocr_eval/`). Do not treat OCR output as ground truth without farmer confirmation and irrigation/agriculture officer review.

---

## 1. Architecture (`server/app/ocr/`)

1. **Image Quality Gate (`quality.py`)**:
   - Inspects uploaded PNG/JPEG images (and PDF validity) *before* OCR runs:
     - `low_resolution`: rejects tiny images (`min(w, h) < 300px`).
     - `too_dark`: detects under-exposed photos (`mean_luminance < 55`).
     - `blurry`: measures high-frequency discrete Laplacian edge response (`p99.5` gradient sharpness) so white-paper cards pass cleanly while motion-blurred photos are caught immediately.
     - `glare`: detects blown-out saturated light patches washing out ink contrast.
     - `cropped_edges`: detects card text pressed against outer boundaries.
   - Returns **localized retake tips** in English, Telugu (`te`), Hindi (`hi`), and Tamil (`ta`). Farmers can retake a photo right away or choose manual field entry.

2. **Preprocessing (`preprocess.py`)**:
   - Fixes camera EXIF orientation, runs document-safe contrast stretch (`p0.2..p99.5` so sparse-ink white cards keep crisp anti-aliasing), light median denoising when noisy, and projection-variance deskewing (`-8°..+8°`).

3. **Pluggable `OCRProvider` Interface (`providers.py`)**:
   - Default zero-dependency backend: **`LocalStructuredOCRProvider`**:
     - PDF uploads: extracts uncompressed and FlateDecode (`zlib`) text streams cleanly with normalized line spans.
     - Raster uploads: removes border/frame lines (`_strip_border_lines`), segments horizontal text bands preserving letter descenders (`p`, `y`, `g`), and matches connected glyphs against multi-size FreeType bitmaps via cosine similarity + aspect/baseline checks.
   - Optional drop-in backends configured via env vars (`OCR_PROVIDER`):
     - `TesseractOCRProvider` (`tesseract` CLI TSV output)
     - `PaddleOCRProvider` hook pattern
     - `CloudOCRProvider` (authenticated HTTP endpoint)

4. **Field Parser & Plausibility Checks (`extractor.py`)**:
   - Extracts `ph`, `ec_ds_m`, `organic_carbon_pct`, `nitrogen_kg_ha`, `phosphorus_kg_ha`, `potassium_kg_ha`, `zinc_ppm`, `soil_texture`, `sample_id`, `sample_date`, `lab_name`, `village_name`, `survey_no`.
   - Emits normalized bounding boxes (`ocr_boxes_json`) and per-field confidence scores (`ocr_field_confidences_json`) so the Admin queue (`/admin/soil-reports`) renders clickable boxes over the card image alongside farmer-edited values vs raw OCR.
   - Flags non-blocking agronomic plausibility warnings (e.g., `pH` outside `3.5–10.5`, sample older than 12 months) and SHA-256 / Sample ID duplicate warnings.

---

## 2. Benchmark Metrics (Demo-Validated Synthetic Suite)

Run:
```bash
cd server && PYTHONPATH=. .venv/bin/python -m ml.ocr_eval.benchmark
```

Measured across 14 controlled synthetic AP Soil Health Cards (clean PNG, FlateDecode PDF, `±2.8°` skew + Gaussian noise, low-contrast scans, and 5 quality defects):
- **Quality Gate Accuracy:** `100.0%` (`14/14`) across sharp vs blur/glare/dark/low-res/cropped samples.
- **Overall Field Extraction Accuracy:** `81.5%` (`66/81` fields across clean, skewed+noisy, low-contrast, and PDF cards).
- **Per-field Breakdown:** `ph: 100%`, `ec_ds_m: 88.9%`, `organic_carbon_pct: 88.9%`, `potassium_kg_ha: 88.9%`, `nitrogen_kg_ha: 77.8%`, `phosphorus_kg_ha: 77.8%`, `soil_texture: 77.8%`, `sample_id: 77.8%`, `sample_date: 55.6%`.

**Caveats:** Lower scores occur on skewed+noisy specimens (`±2.8°` + Gaussian noise). Handwritten field laboratory cards, folded damp paper, or non-Latin handwritten notes require manual confirmation and officer verification (`water_admin`).
