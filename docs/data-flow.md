# Q-WATER AP — End-to-End Data Flow

```mermaid
flowchart TD
    S1["Administrative Boundaries & LGD JSON/PMTiles"] --> DB[("PostGIS / SQLite Store")]
    S2["Weather / Rainfall / Sentinel-2 / Crop CSV"] --> Conn["Pluggable Connectors + Validation"]
    S3["IoT Sensors & Gateways (MQTT / HTTP)"] --> QC["Schema, Bounds, Drift & Calibration Pipeline"]
    S4["Farmer Requests & Soil Health Card Scans"] --> San["Pillow EXIF Strip + PDF Sanitizer + OCR"]

    Conn --> DB
    QC --> DB
    San --> DB

    DB --> FAO["FAO-56 Penman-Monteith Demand Engine (Dry/Normal/Wet)"]
    FAO --> ML["Surrogate / Trend ML Models (Manual Activation Only)"]
    FAO --> Opt["HiGHS MILP Primary Optimizer (+ QAOA Simulator Research Track)"]
    DB --> Opt

    Opt -->|"Status: completed_pending_approval"| Rev["water_admin Co-Sign & Safety Checks"]
    Rev -->|"Immutable Approval Record"| Pub["Published Schedule (Read-Only Farmer View + Official PDF)"]
    Rev --> Audit["SHA-256 Append-Only Audit Ledger"]
```

## Provenance & Flagging Rules

- Every weather observation, demand series, stress index, IoT reading, reservoir gauge, optimizer run, and report carries explicit provenance flags (`is_demo`, `quality` / `quality_flag`, `source`).
- **FAO-56 physics calculations** (`et0_mm_day`, `etc_mm`, `effective_rainfall_mm`, `field_demand_m3`, `at_source_demand_m3`) remain the deterministic source of truth; ML demand models and OCR extractions never override baseline records silently.
- Every published village allocation originates strictly from a human-signed `AllocationApproval` row; requests approved via the admin triage queue enter subsequent optimizer runs as labelled `"Approved additional requests"` components rather than mutating historical schedules.
