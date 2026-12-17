# Assistive Evidence Checker & Queue Fairness Protocol

> **Core Governance Rule:** The Evidence Checker (`server/app/services/evidence.py`) produces **assistive, rule-based indicators only**. It never approves, rejects, or penalizes requests automatically, and never uses accusatory language toward farmers.

---

## 1. Cross-Check Signals Combined

When a farmer submits an additional water request (or an administrator clicks **Re-run** in `/admin/requests`), Q-WATER AP computes:

1. **FAO-56 Demand vs Current Approved Plan Gap (`fao56_gap`)**:
   - Compares weekly FAO-56 baseline crop + reserve demand (`VillageDemandPeriod`) against the village's latest approved release (`AllocationResult`).
2. **Earth Observation & Weather Conditions (`eo_weather`)**:
   - Reads Sentinel-2 surface soil-moisture index & NDVI anomaly (`SatelliteObservation`), composite stress (`VillageStressIndex`), and 14-day rainfall (`RainfallObservation`).
   - Explicitly reports `unavailable` if no recent readings exist rather than guessing.
3. **Canal Reach & Gauge Flow Context (`canal_reach`)**:
   - Checks head/middle/tail classification (`VillageSourceLink`) and observed canal gauge flows (`CanalObservation`) against design capacity.
4. **Linked Soil Health Card Context (`soil_report`)**:
   - Uses verified or farmer-confirmed soil texture (e.g., faster-draining sandy/red soils) and EC values strictly as **supporting context** — never penalizes missing soil cards.
5. **Reach-Level Corroboration (`reach_cluster`)**:
   - Counts active requests submitted over the past 14 days in the same village or feeder canal so officers spot shared upstream canal blockages or tail-end shortages.

---

## 2. Neutral Clarification Flags & Word Guard

- Review helpers (`neutral_review_flags`) highlight items such as high volume relative to typical weekly crop gap or same-day duplicate requests using strictly neutral prompts (e.g., *"Requested volume is higher than typical weekly crop gap — ask farmer to confirm affected acreage or duration"*).
- Unit tests (`assert_neutral_wording` & `FORBIDDEN_ACCUSATORY_TERMS`) verify that no accusatory terms appear anywhere in generated evidence payloads.
- Officers may use **`needs_more_info`** to send a polite clarification question directly back to the farmer's guided request card.

---

## 3. Fairness & Bias Monitoring

`compute_evidence_fairness_audit` aggregates request volumes, approval rates, and mean evidence alignment scores across:
- **Canal Reach:** `head` vs `middle` vs `tail`
- **Farmer Language:** `en`, `te`, `hi`, `ta`
- **Village Size:** `< 6 km²`, `6–15 km²`, `> 15 km²`

If approval rates differ by `> 25%` across groups with at least 2 requests, `/admin/requests` surfaces an advisory disparity check prompt so supervisors can review triage criteria equitably.
