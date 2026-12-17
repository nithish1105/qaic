# Q-WATER AP — Modeling Assumptions, Scope & Audit Gate

- **Audit Reference**: [`reports/data_audit.md`](./data_audit.md) (`bundle SHA-256: 4e2de4b52f01c56ddcf06c22c3fe5e1d5ce8d398ff1c593f3863e7cd90bf62e3`)
- **Policy**: Every dataset limitation, unit conversion, spatial approximation, and fallback rule below was determined directly from `/datasets` prior to building the pipeline or training any model.

---

## 1. Trainable vs. Non-Trainable Gate Decisions

| Model | Decision | Ground Truth Status | Justification from `/datasets` |
| --- | --- | --- | --- |
| **Model A — Crop-Water Demand (RF + HGBR Comparison)** | **Train as Surrogate** (`is_demo=True`, labelled *"FAO-56-derived labels: not field validated"*) | **No metered irrigation target** | `/datasets` contains zero metered village/farm irrigation volumes and zero daily weather (Tmax, Tmin, RH, wind, solar). It contains real 2021–2025 rainfall (`b3b73a8e` + `rainfall_tel_hr`), real FAO-56/ANGRAU crop parameters (`crop_kc_stages.csv`, `district_sowing_calendars.csv`), and Member 5 synthetic template crop areas (`village_crop_acreage.csv`, tagged `_SYNTHETIC_STATE_TEMPLATE`). Therefore Model A is trained strictly as a **surrogate** around FAO-56 physics forced by real rainfall + seasonal weather climatology, clearly flagged `is_demo=True` / `FAO-56-derived labels: not field validated`. |
| **Model B — Water-Stress Estimator** | **Do NOT train supervised ML** — Keep Prompt 5 rule-based WSI | **Zero stress/yield labels** | Zero crop-yield loss, drought declaration, Sentinel-2 NDVI, or soil tables exist in `/datasets`. Supervised training is strictly skipped. |
| **Model C — Rainfall Trend & Scenario Quantiles (LR / SARIMAX / ETS / Quantiles)** | **Train Rainfall ONLY (Real 2021–2025 data)**; **Do NOT train Reservoir Inflow** | **Real rainfall (~4.9 yrs); Zero reservoir time series** | `b3b73a8e-31e1-4017-9de3-f94e91e17200.csv` (15,919 rows) + `rainfall_tel_hr` (2,016 rows) provide real 2021–2025 AP rainfall (`is_demo=False`). **Explicit `< 20 years` warning attached**: only ~4.9 years exist (recommended >=20 years for stable climate percentiles). `reservoir_storage_curves.csv` holds only 8 static FRL anchors (`infrastructure_sources.txt` confirms no inflow time series are embedded); hence no reservoir-inflow model is trained. |
| **Model D — Canal Loss & Delivery Calibration** | **Do NOT train** | **No paired flow gauges** | `canal_observations.csv` and `outlet_observations.csv` are 100% synthetic (`*_SYNTHETIC_DEMO`) and contain unpaired regulator/outlet snapshots rather than paired upstream/downstream reach discharges. Retain Prompt 4 / Member 3 design loss norms. |
| **Model E — Groundwater Trend & Level Forecasting** | **Train on Real APGW Data** (`is_demo=False`) | **Real piezometer series (2021-01 to 2023-07)** | `gwl_manual_quarterly_andhra_pradesh_gw_ap_2021_2025.csv` contains 45,003 real measurements across 1,230 stations in 13 erstwhile districts (`RL_MSL` 100% null; depth below ground level available). Fits Mann-Kendall + Sen's slope, seasonal profile, and short-horizon forecast with uncertainty intervals. Does **not** output recharge volumes (confined to Prompt 10 WTF module). |
| **Model F — Soil Report OCR** | **Do NOT train / re-benchmark** | **Zero real soil images/labels** | No real Soil Health Card scans or human annotations exist in `/datasets`. Existing Prompt 8 OCR evaluator stays `demo-validated only`. |
| **Model G — Request-Evidence Ranker** | **Do NOT train** | **Zero historical request outcomes** | No past farmer water-request logs or admin review decisions exist in `/datasets`. Keep Prompt 8 rule-based checker. |

---

## 2. Cleaning, Spatial Join & Physical Assumptions

1. **Zero-Rainfall Day Bias Correction (`b3b73a8e-31e1-4017-9de3-f94e91e17200.csv`)**
   - Raw NWDP manual daily CSV stores **only positive rainy-day entries** (`min = 0.1 mm`). Simply averaging recorded rows would dramatically inflate mean rainfall.
   - **Rule**: For each active station-month between each station's first and last observed acquisition timestamp, unrecorded calendar days inside the active observation window are treated as `0.0 mm` when aggregating weekly/monthly station rainfall totals. Extreme positive values (`> 350 mm/day`) or negative values (`< 0 mm`) are flagged/masked and counted in pipeline stats—never silently dropped.
   - **Date coverage note**: Daily observations drop sharply in `2024` (`985` rows) and `2025` (`77` rows) compared with `2021` (`7,174` rows). Spatial coverage shrinks in late years, which is accounted for by weighting/grouping per district-month and holding out recent full periods chronologically.

2. **Groundwater Dataset Date Truncation & Negative Readings (`gwl_manual_quarterly_andhra_pradesh_gw_ap_2021_2025.csv`)**
   - Although named `2021_2025`, actual timestamps run **only from `2021-01-01` through `2023-07-02`** (zero rows in 2024–2025).
   - `RL_MSL` is `100.0%` missing; analysis uses measured depth below ground level (`Groundwater Level Quarterly Manual (meter)`).
   - Negative depth readings (`-0.58 m` to `< 0 m`, representing artesian pressure or collar datum offset) and extreme readings (`> 150 m`) are explicitly counted and flagged rather than silently deleted; physical range filter keeps `[-2.0 m, 150.0 m]` with outliers marked.
   - Because monitoring points drop in coverage across stations/quarters, Mann-Kendall trend + Sen's slope is restricted to stations with sufficient longitudinal span (`>= 5` distinct seasonal intervals / `>= 8` readings) and station density is reported explicitly per district.

3. **District LGD Re-coding Across AP Sources (`13` vs `26` Districts)**
   - Prompt 2 (`hierarchy.json`) & Member 5 use `502..523` (13 older districts) + `743..755` (`743=Parvathipuram Manyam`, `744=Anakapalli`, etc.).
   - `districts.geojson` & `village_lgd_mapping.csv` use `542..554` & `742..755` (`542=Srikakulam`, `547=Krishna`, `742=Parvathipuram Manyam`).
   - `b3b73a8e` & `gwl_manual` use the 13 erstwhile district codes (`502..523`).
   - **Rule**: Normalize all district identifiers canonically to **Prompt 2 LGD district codes** via a deterministic name/code crosswalk table AND use **point-in-polygon against `districts.geojson` (`shapely`)** when GPS coordinates `(Latitude, Longitude)` are present on weather/rainfall/groundwater stations so stations physically lying inside newly formed districts (e.g., NTR, Eluru, Kakinada, Palnadu) inherit the correct 26-district assignment where polygon checks resolve.

4. **Village LGD Joins & Non-Numeric Codes**
   - `village_lgd_mapping.csv` (`18,050` rows, `178` duplicate entries) contains `3.1%` blank codes and urban ward alphanumeric tokens (e.g., `804064N003`).
   - Prompt 2 `hierarchy.json` holds `527` seeded sample villages (mainly Krishna `510` / Guntur `506`), whereas `member5/village_crop_acreage.csv` (`78` template villages across 26 districts) and `member3/village_outlet_mapping.csv` (`178` outlets) cover statewide LGD codes.
   - **Rule**: Exact numeric LGD lookup against Prompt 2 + full `village_lgd_mapping.csv` first, then case/punctuation-normalized name + district fuzzy match (`difflib >= 0.88`, saved for review if ambiguous). Any remaining unmatched non-dash records go to `/reports/unmatched_*.csv` with personal identifiers excluded.

5. **Unit Normalization & SyntheticProvenance Isolation**
   - All volumetric flows normalized to SI `m^3/s` (`cumecs`): Member 5 `cusecs` converted using exact `1 ft^3/s = 0.0283168466 m^3/s`.
   - All water depths normalized to `mm` (rainfall, ET0, ETc, NIR) or `m` bgl (groundwater depth). Volumes normalized to `m^3`.
   - Member 5 `season == 'Perennial'` (`Sugarcane`, `Banana`, `Mango`, `Coconut`) is mapped across the `kharif`, `rabi`, and `zaid` model seasons cleanly during FAO-56 period computation (never silently dropped) using the crop's stage calendar.
   - Missing weather (`Tmin, Tmax, RH, wind, Rs`) for FAO-56 baseline calculation over the real 2021–2025 rainfall station windows is filled strictly using documented coastal/interior AP regional monthly climatology (anchored to the offline NASA POWER baseline parameters used in Prompt 5), flagged `et0_confidence="climatology_fallback"` and documented in every Model A report (`is_demo_trained=True`).

6. **Season Definitions & Timezone (Matching Prompt 5)**
   - Canonical timezone: **Asia/Kolkata (`IST`, `+05:30`)**, stored in UTC (`datetime[ns, UTC]`) for chronological splits.
   - **Kharif**: July 1 – ~18 weeks (`months 6–10` climatology; anchored on Prompt 5 `SEASON_START_MONTH_DAY["kharif"] = (7, 1, 18)`).
   - **Rabi**: Nov 15 – ~16 weeks (`SEASON_START_MONTH_DAY["rabi"] = (11, 15, 16)`).
   - **Zaid**: Mar 1 – ~14 weeks (`SEASON_START_MONTH_DAY["zaid"] = (3, 1, 14)`).

7. **Acceptance & Registration Rule**
   - Every trained model MUST be compared on an **untouched chronological / spatial held-out test set** against both physics (`FAO-56`) and simple naive baselines (`seasonal mean`, `persistence`, `climatology`).
   - Only models whose held-out test metric strictly improves over the best baseline by **more than CV standard error / fold spread (`cv_noise`)** are eligible for registration in `ml_model_registry` (with `is_active=False`!). Models failing that test are logged cleanly as **`rejected`** in `/reports/model_<name>.md` and `/reports/training_summary.md`, keeping the baseline active.
