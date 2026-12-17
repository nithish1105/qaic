# Q-WATER AP — `/datasets` Comprehensive Audit Report

- **Generated (UTC)**: `2026-12-11T14:49:09.132602+00:00`
- **Datasets Directory**: `/Users/nithishkumarreddy/Documents/qaic/datasets`
- **Total Files Audited**: `35`
- **Total Size**: `134.60 MB`
- **Data Package SHA-256 Digest**: `4e2de4b52f01c56ddcf06c22c3fe5e1d5ce8d398ff1c593f3863e7cd90bf62e3`

## 1. Model Trainability Verdict (Audit Gate)

| Model | Status | Trainable | Demo Flag | Summary Reason |
| --- | --- | --- | --- | --- |
| Model A (Crop-Water Demand) | `TRAINABLE_SURROGATE` | Yes | `True` | No metered irrigation delivery labels or historical daily weather (temp/wind/humidity/solar) exist in /datasets, and village_crop_acreage.csv carries *_SYNTHETIC_STATE_TEMPLATE. However, real rainfall stations + real FAO-56/ANGRAU crop Kc/calendars + canal network exist, supporting a clearly labelled FAO-56-derived surrogate model driven by real rainfall observations (temperature/ET0 climatology inferred and documented). |
| Model B (Water-Stress Estimator) | `NOT_TRAINABLE_KEEP_RULE_BASED` | No | `True` | Zero real stress labels (yield loss, drought declarations, or crop-condition reports) exist in /datasets. NDVI/satellite files=0, soil files=0. Per protocol, do NOT train a supervised model; retain the transparent Prompt 5 rule-based WSI. |
| Model C (Rainfall & Reservoir-Inflow Trend) | `TRAINABLE_RAINFALL_REAL_ONLY_NO_INFLOW` | Yes | `False` | Real rainfall observations exist (17,935 station rows from 2021-01-02 to 2025-12-19), allowing seasonal rainfall trend + Dry/Normal/Wet percentile estimation (with explicit <20-year record warning: ~4.9 years available). Reservoir time-series files: 0 (only 8 static FRL anchors in reservoir_storage_curves.csv); therefore NO reservoir-inflow ML model is trained from /datasets. |
| Model D (Canal Loss & Delivery Calibration) | `NOT_TRAINABLE_MISSING_PAIRED_GAUGES` | No | `True` | Canal flow files (2 CSVs) are 100% synthetic (720 rows tagged *_SYNTHETIC_DEMO) and record single-point regulator/outlet flows without paired real upstream-vs-downstream reach discharge gauges. |
| Model E (Groundwater Trend & Forecasting) | `TRAINABLE_REAL_OBSERVATIONS` | Yes | `False` | Real AP Groundwater Department series exists: 45,003 rows (2021-01-01 to 2023-07-02) across 13 erstwhile AP districts, supporting Mann-Kendall trend + Sen's slope + seasonal baseline + short-horizon forecasting with uncertainty. Actual span stops mid-2023 despite filename 2021_2025; station density & join gaps are explicitly documented. |
| Model F (Soil Report OCR) | `NOT_TRAINABLE_NO_REAL_IMAGES` | No | `True` | Real soil report images/ground-truth files in /datasets: 0. Zero real reports present; existing Prompt 8 synthetic benchmark remains demo-validated only. |
| Model G (Request-Evidence Ranker) | `NOT_TRAINABLE_NO_OUTCOMES` | No | `True` | Past farmer water request outcome files in /datasets: 0. Retain the Prompt 8 transparent rule-based evidence checker. |

## 2. Category Breakdown

| Category | Files | Total Rows / Features | Synthetic / Demo Files |
| --- | ---: | ---: | ---: |
| `boundaries` | 4 | 36,812 | 0 |
| `canal flow` | 2 | 720 | 2 |
| `canal network` | 11 | 761 | 0 |
| `crop area` | 3 | 1,325 | 1 |
| `groundwater` | 1 | 45,003 | 0 |
| `other` | 12 | 297 | 2 |
| `rainfall` | 2 | 17,935 | 0 |

## 3. File-by-File Inventory & Quality Findings

| File | Category | Format | Rows | Size (KB) | Time Coverage | Prompt 2 LGD Match | Full AP LGD Match | Synthetic? | Key Findings |
| --- | --- | --- | ---: | ---: | --- | ---: | ---: | --- | --- |
| `AP_Member2_Guide_Submission_Package/Member2_AP_Infrastructure_Dataset_Report.docx` | `other` | docx | 0 | 42.7 | documentation | n/a | n/a | No | Clean / within schema bounds |
| `AP_Member2_Guide_Submission_Package/Member2_AP_Infrastructure_Dataset_Report.pdf` | `other` | pdf | 0 | 12.4 | documentation | n/a | n/a | No | Clean / within schema bounds |
| `AP_Member2_Guide_Submission_Package/barrages.geojson` | `canal network` | geojson | 3 | 3.1 | static spatial inventory | 0.0% | 0.0% | No | Clean / within schema bounds |
| `AP_Member2_Guide_Submission_Package/canals.geojson` | `canal network` | geojson | 13 | 9.6 | static spatial inventory | 0.0% | 0.0% | No | Mixed volumetric flow units (cusecs and cumecs); 13/13 GeoJSON features have null geometry |
| `AP_Member2_Guide_Submission_Package/drains.geojson` | `canal network` | geojson | 3 | 2.4 | static spatial inventory | 0.0% | 0.0% | No | 3/3 GeoJSON features have null geometry |
| `AP_Member2_Guide_Submission_Package/infrastructure_sources.txt` | `other` | txt | 135 | 7.5 | documentation | n/a | n/a | No | Clean / within schema bounds |
| `AP_Member2_Guide_Submission_Package/reservoir_storage_curves.csv` | `canal network` | csv | 8 | 1.5 | static | 0.0% | 0.0% | No | Contains MCM values in table rows while data_note cites BCM; not full elevation-area-capacity curves |
| `AP_Member2_Guide_Submission_Package/reservoirs.geojson` | `canal network` | geojson | 8 | 7.8 | static spatial inventory | 0.0% | 0.0% | No | 7/8 GeoJSON features have null geometry |
| `LGD_Villages.geojson` | `boundaries` | geojson | 18,050 | 91420.1 | static spatial inventory | 2.7% | 96.9% | No | 178 exact dups |
| `b3b73a8e-31e1-4017-9de3-f94e91e17200.csv` | `rainfall` | csv | 15,919 | 2641.7 | 2021-01-02 → 2025-11-22 | 0.0% | 0.0% | No | Zero-rainfall days omitted (min=0.10 mm across 15,919 rows); active-window zero-filling required before averaging. |
| `districts.geojson` | `boundaries` | geojson | 26 | 7991.3 | static spatial inventory | 3.9% | 100.0% | No | Clean / within schema bounds |
| `gwl_manual_quarterly_andhra_pradesh_gw_ap_2021_2025.csv` | `groundwater` | csv | 45,003 | 6318.7 | 2021-01-01 → 2023-07-02 | 0.0% | 0.2% | No | Filename says 2021_2025 but actual timestamps stop at 2023-07-02 (45,003 rows across 13 erstwhile districts).; 4 negative depth readings (artesian/above-GL or datum offset); clamped/flagged, never treated as recharge. |
| `mandals.geojson` | `boundaries` | geojson | 686 | 26921.5 | static spatial inventory | 3.6% | 100.0% | No | Clean / within schema bounds |
| `member3_ap_178_canals/ayacut_commands.geojson` | `canal network` | geojson | 178 | 172.4 | static spatial inventory | 4.5% | 98.9% | No | Clean / within schema bounds |
| `member3_ap_178_canals/canal_hydraulics.csv` | `canal network` | csv | 178 | 29.9 | static | 0.0% | 0.0% | No | Clean / within schema bounds |
| `member3_ap_178_canals/canal_losses.csv` | `canal network` | csv | 6 | 1.5 | static | 0.0% | 0.0% | No | Clean / within schema bounds |
| `member3_ap_178_canals/environmental_constraints.csv` | `canal network` | csv | 8 | 1.5 | static | 0.0% | 0.0% | No | Clean / within schema bounds |
| `member3_ap_178_canals/sluice_outlets.geojson` | `canal network` | geojson | 178 | 108.4 | static spatial inventory | 4.5% | 98.9% | No | Clean / within schema bounds |
| `member3_ap_178_canals/source_document_register.csv` | `other` | csv | 4 | 0.9 | static | 0.0% | 0.0% | No | Clean / within schema bounds |
| `member3_ap_178_canals/tribunal_awards/GWDT_award_abstract_AP.txt` | `other` | txt | 1 | 0.1 | documentation | n/a | n/a | No | Clean / within schema bounds |
| `member3_ap_178_canals/tribunal_awards/KWDT_award_abstract_AP.txt` | `other` | txt | 1 | 0.2 | documentation | n/a | n/a | No | Clean / within schema bounds |
| `member3_ap_178_canals/tribunal_awards/VWDT_award_abstract_AP.txt` | `other` | txt | 1 | 0.1 | documentation | n/a | n/a | No | Clean / within schema bounds |
| `member3_ap_178_canals/village_outlet_mapping.csv` | `canal network` | csv | 178 | 24.3 | static | 4.5% | 98.9% | No | Clean / within schema bounds |
| `member5_ap_statewide_dataset/agriculture_sources.txt` | `other` | txt | 53 | 3.0 | documentation | n/a | n/a | No | Clean / within schema bounds |
| `member5_ap_statewide_dataset/canal_observations.csv` | `canal flow` | csv | 570 | 66.8 | 2024-07-01 → 2024-07-30 | 0.0% | 0.0% | YES | Canal/outlet telemetry in cusecs; Member 3 design capacities in cumecs (requires 1 cumec = 35.3147 cusecs normalization) |
| `member5_ap_statewide_dataset/crop_kc_stages.csv` | `crop area` | csv | 25 | 2.5 | static | 0.0% | 0.0% | No | Clean / within schema bounds |
| `member5_ap_statewide_dataset/district_sowing_calendars.csv` | `crop area` | csv | 130 | 12.9 | static | dist 100.0% | 0.0% | No | Clean / within schema bounds |
| `member5_ap_statewide_dataset/drinking_water_norms.csv` | `other` | csv | 6 | 0.7 | static | 0.0% | 0.0% | No | Clean / within schema bounds |
| `member5_ap_statewide_dataset/industrial_demand.csv` | `other` | csv | 12 | 1.7 | static | dist 100.0% | 0.0% | YES | Clean / within schema bounds |
| `member5_ap_statewide_dataset/livestock_demand.csv` | `other` | csv | 6 | 0.5 | static | 0.0% | 0.0% | No | Clean / within schema bounds |
| `member5_ap_statewide_dataset/outlet_observations.csv` | `canal flow` | csv | 150 | 21.6 | 2024-07-01 → 2024-07-15 | 10.0% | 100.0% | YES | Canal/outlet telemetry in cusecs; Member 3 design capacities in cumecs (requires 1 cumec = 35.3147 cusecs normalization) |
| `member5_ap_statewide_dataset/village_crop_acreage.csv` | `crop area` | csv | 1,170 | 111.1 | static | 3.9% | 100.0% | YES | Clean / within schema bounds |
| `member5_ap_statewide_dataset/village_population.csv` | `other` | csv | 78 | 8.8 | static | 3.9% | 100.0% | YES | Clean / within schema bounds |
| `rainfall_tel_hr_andhra_pradesh_gw_ap_2021_2025.csv` | `rainfall` | csv | 2,016 | 351.2 | 2021-10-28 → 2025-12-19 | 0.0% | 0.0% | No | Clean / within schema bounds |
| `village_lgd_mapping.csv` | `boundaries` | csv | 18,050 | 1525.1 | static | 2.7% | 96.9% | No | 178 exact dups |

## 4. Missing Rates, Outliers & Unmatched Link Examples

### `AP_Member2_Guide_Submission_Package/barrages.geojson` (`canal network`)
- SHA-256: `e2cb60b32f1d0ab0...`, Duplicates: `0`
- Missing columns: `official_asset_code` (33.3%), `purpose` (66.7%), `ayacut_acres` (66.7%), `year_of_completion` (33.3%), `type` (33.3%), `height_m` (33.3%), `length_m` (33.3%), `gross_storage_mcm` (33.3%), `live_storage_mcm` (33.3%), `spillway_design_discharge_cumecs` (33.3%)

### `AP_Member2_Guide_Submission_Package/canals.geojson` (`canal network`)
- SHA-256: `8ea4a5a4d5c22318...`, Duplicates: `0`
- Missing columns: `local_name_telugu` (100.0%), `design_discharge_cumecs` (100.0%), `lining_status` (76.9%), `command_area_ha` (84.6%), `command_area_note` (84.6%), `districts` (61.5%), `parent_asset` (76.9%), `data_scope_note` (30.8%), `design_discharge_cusecs` (23.1%), `command_area_acres` (76.9%)

### `AP_Member2_Guide_Submission_Package/reservoir_storage_curves.csv` (`canal network`)
- SHA-256: `63477d6547967a66...`, Duplicates: `0`
- Missing columns: `area_ha` (100.0%)

### `AP_Member2_Guide_Submission_Package/reservoirs.geojson` (`canal network`)
- SHA-256: `c4bfa48e4dc2a260...`, Duplicates: `0`
- Missing columns: `hydel_mw` (12.5%), `latitude` (87.5%), `longitude` (87.5%), `dead_storage` (100.0%), `gross_capacity` (100.0%), `maximum_release` (100.0%), `official_asset_code` (87.5%)

### `LGD_Villages.geojson` (`boundaries`)
- SHA-256: `3afaa5298d876ba8...`, Duplicates: `178`
- Missing columns: `village_name` (0.1%), `village_lgd` (3.1%)
- Sample unmatched vs Prompt 2 subset: non_numeric:804064N003, non_numeric:804064N005, non_numeric:804064N004, non_numeric:804064N002, LGD 586463, LGD 586445

### `b3b73a8e-31e1-4017-9de3-f94e91e17200.csv` (`rainfall`)
- SHA-256: `883c6285e9d21945...`, Duplicates: `0`
- Extreme 3*IQR outliers: `Manual Daily Rainfall (mm)`: 382

### `districts.geojson` (`boundaries`)
- SHA-256: `dce6c9f1feb591c8...`, Duplicates: `0`
- Sample unmatched vs Prompt 2 subset: LGD 580978, LGD 581320, LGD 586112, LGD 587433, LGD 588756, LGD 590004

### `gwl_manual_quarterly_andhra_pradesh_gw_ap_2021_2025.csv` (`groundwater`)
- SHA-256: `2f098d2ee0dad2f2...`, Duplicates: `0`
- Missing columns: `RL_MSL` (100.0%)
- Extreme 3*IQR outliers: `Groundwater Level Quarterly Manual (meter)`: 1523
- Sample unmatched vs Prompt 2 subset: Khambampadu, Cheravalli_1, cheravalli_2, Rudravaram (APCBTMP), Ramasingaram, Matsyapuri

### `mandals.geojson` (`boundaries`)
- SHA-256: `b74672032189fd54...`, Duplicates: `0`
- Sample unmatched vs Prompt 2 subset: LGD 579132, LGD 579206, LGD 579279, LGD 579307, LGD 579317, LGD 579925

### `member3_ap_178_canals/ayacut_commands.geojson` (`canal network`)
- SHA-256: `0183763086a94ce8...`, Duplicates: `0`
- Extreme 3*IQR outliers: `ayacut_ha`: 12
- Sample unmatched vs Prompt 2 subset: LGD 580601, LGD 580602, LGD 581201, LGD 581801, LGD 583601, LGD 584201

### `member3_ap_178_canals/canal_hydraulics.csv` (`canal network`)
- SHA-256: `d789b5126fe79730...`, Duplicates: `0`
- Missing columns: `loss_coefficient` (61.2%)
- Extreme 3*IQR outliers: `design_discharge_cumecs`: 8

### `member3_ap_178_canals/canal_losses.csv` (`canal network`)
- SHA-256: `4f041f22a28f2c06...`, Duplicates: `0`
- Missing columns: `loss_coefficient_km` (16.7%)

### `member3_ap_178_canals/sluice_outlets.geojson` (`canal network`)
- SHA-256: `e15a588abf03953a...`, Duplicates: `0`
- Extreme 3*IQR outliers: `design_discharge_cumecs`: 8, `ayacut_ha`: 12
- Sample unmatched vs Prompt 2 subset: LGD 580601, LGD 580602, LGD 581201, LGD 581801, LGD 583601, LGD 584201

### `member3_ap_178_canals/village_outlet_mapping.csv` (`canal network`)
- SHA-256: `4ae70aa573b6af6b...`, Duplicates: `0`
- Extreme 3*IQR outliers: `design_discharge_cumecs`: 8, `ayacut_ha`: 12
- Sample unmatched vs Prompt 2 subset: LGD 580601, LGD 580602, LGD 581201, LGD 581801, LGD 583601, LGD 584201

### `member5_ap_statewide_dataset/outlet_observations.csv` (`canal flow`)
- SHA-256: `5a5b31bafd205247...`, Duplicates: `0`
- Sample unmatched vs Prompt 2 subset: LGD 580601, LGD 584201, LGD 586601, LGD 587801, LGD 588401, LGD 590801

### `member5_ap_statewide_dataset/village_crop_acreage.csv` (`crop area`)
- SHA-256: `0549daed2b15a36e...`, Duplicates: `0`
- Sample unmatched vs Prompt 2 subset: LGD 580601, LGD 580602, LGD 580603, LGD 581201, LGD 581202, LGD 581203

### `member5_ap_statewide_dataset/village_population.csv` (`other`)
- SHA-256: `7eab4db767d47b83...`, Duplicates: `0`
- Sample unmatched vs Prompt 2 subset: LGD 580601, LGD 580602, LGD 580603, LGD 581201, LGD 581202, LGD 581203

### `rainfall_tel_hr_andhra_pradesh_gw_ap_2021_2025.csv` (`rainfall`)
- SHA-256: `06b0b3715730a099...`, Duplicates: `0`
- Extreme 3*IQR outliers: `Telemetry Hourly Rainfall (mm)`: 150
- Sample unmatched vs Prompt 2 subset: Kurnool, Gandigunta-1

### `village_lgd_mapping.csv` (`boundaries`)
- SHA-256: `60f6d4a893183860...`, Duplicates: `178`
- Missing columns: `village_name` (0.1%), `village_lgd` (3.1%)
- Sample unmatched vs Prompt 2 subset: non_numeric:804064N003, non_numeric:804064N005, non_numeric:804064N004, non_numeric:804064N002, LGD 586463, LGD 586445

## 5. Missing Real Datasets Needed to Unlock Untrained Models

### Model A (Crop-Water Demand) (`TRAINABLE_SURROGATE`)
- Daily weather observations (Tmin, Tmax, RH, wind, solar radiation from NASA POWER / IMD / ERA5)
- Measured canal/outlet metered delivery volumes at village level (without _SYNTHETIC_DEMO)
- Non-synthetic e-Panta / Adangal village_crop_acreage extract across all villages

### Model B (Water-Stress Estimator) (`NOT_TRAINABLE_KEEP_RULE_BASED`)
- Labelled drought / crop-stress / yield-loss ground truth by village and season
- Sentinel-2 NDVI & soil moisture time series per village

### Model C (Rainfall & Reservoir-Inflow Trend) (`TRAINABLE_RAINFALL_REAL_ONLY_NO_INFLOW`)
- 20+ years (minimum 10–20+ yr) historical daily/monthly IMD gridded rainfall series
- Historical daily reservoir inflow/outflow/storage series (e.g., APWRIMS / NWDP Srisailam, Nagarjuna Sagar, Polavaram CSVs)

### Model D (Canal Loss & Delivery Calibration) (`NOT_TRAINABLE_MISSING_PAIRED_GAUGES`)
- Paired real upstream head-regulator and downstream reach/outlet discharge time series per canal reach

### Model E (Groundwater Trend & Forecasting) (`TRAINABLE_REAL_OBSERVATIONS`)
- 2024–2025 continuation and 10+ year decadal groundwater series for long-horizon trend stability
- Specific yield (Sy) & lithology per piezometer for hydrogeological recharge (handled separately in Prompt 10)

### Model F (Soil Report OCR) (`NOT_TRAINABLE_NO_REAL_IMAGES`)
- Consented, human-annotated Soil Health Card images/PDFs in Telugu, English, Hindi, Tamil with ground-truth JSON

### Model G (Request-Evidence Ranker) (`NOT_TRAINABLE_NO_OUTCOMES`)
- Historical water request logs with administrator review decisions (approved / partially_approved / rejected) & evidence metadata
