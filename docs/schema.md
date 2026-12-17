# Q-WATER AP — Database Schema (`server/`)

Q-WATER AP uses **PostgreSQL 16** with **PostGIS** (SRID `4326`) and **TimescaleDB** in Docker/production deployments, plus a dialect-aware SQLAlchemy 2.0 `GeoColumn` abstraction allowing automated tests and unconfigured local development to run cleanly against `sqlite+aiosqlite`.

**Never hardcode district, mandal, or village counts.** Administrative boundaries use official Local Government Directory (**LGD**) integer codes (`lgd_code`) as natural primary keys. Every geometry column carries an explicit `geometry_quality` provenance flag (`"polygon"` or `"approximate_point"`), and every telemetry observation row carries `source`, `quality`, `is_demo`, and `ingested_at`.

## Entity Relationship Diagram

```mermaid
erDiagram
    data_sources ||--o{ basins : "tracks"
    data_sources ||--o{ districts : "tracks"
    data_sources ||--o{ mandals : "tracks"
    data_sources ||--o{ villages : "tracks"

    basins ||--o{ sub_basins : "contains"
    basins ||--o{ reservoirs : "feeds"

    districts ||--o{ mandals : "contains"
    mandals ||--o{ villages : "contains"
    districts ||--o{ villages : "aggregates"

    reservoirs ||--o{ canals : "supplies"
    canals ||--o{ canal_nodes : "has"
    canals ||--o{ canal_edges : "connects"
    canals ||--o{ outlets : "branches"
    outlets ||--o{ command_areas : "irrigates"
    villages ||--o{ village_source_links : "linked_to"
    reservoirs ||--o{ transfer_links : "transfers"

    crops ||--o{ crop_coefficients : "stage_kc"
    crops ||--o{ crop_calendars : "schedule"
    villages ||--o{ village_crop_areas : "cultivated"
    crops ||--o{ village_crop_areas : "crop_area"

    roles ||--o{ users : "assigned_to"
    villages ||--o{ users : "farmer_home"
    users ||--o{ user_region_scopes : "scoped_to"
    districts ||--o{ user_region_scopes : "restricts"
    users ||--o{ sessions : "authenticates"

    users ||--o{ allocation_runs : "initiates"
    allocation_runs ||--o{ allocation_results : "produces"
    villages ||--o{ allocation_results : "receives"
    allocation_runs ||--o{ allocation_approvals : "human_signoff"
    users ||--o{ allocation_approvals : "approved_by"

    users ||--o{ water_requests : "submits"
    villages ||--o{ water_requests : "targets"
    water_requests ||--o{ request_attachments : "attaches"
    request_attachments ||--o{ ocr_extractions : "parsed_by"

    users ||--o{ notifications : "receives"
    users ||--o{ audit_logs : "actor"
```

## Schema Domains

### 1. Administrative, Hydrological & Provenance (`app/models/regions.py`)
- `data_sources`: Provenance metadata (`name`, `provider`, `license`, `url`, `checksum_sha256`, `ingested_at`).
- `basins` & `sub_basins`: River basin polygons (`MULTIPOLYGON`, SRID `4326`, GiST indexed).
- `districts`, `mandals`, `villages`: Official LGD `lgd_code` natural primary keys, localized names (`name_en`, `name_te`, `name_hi`, `name_ta`), `centroid_lat`, `centroid_lon`, `centroid` (`POINT`, SRID `4326`), `bbox_json`, `area_sq_km`, `geometry` (`MULTIPOLYGON`, SRID `4326`), and `geometry_quality` (`"polygon"` | `"approximate_point"`).

### 2. Water Infrastructure & Directed Network (`app/models/network.py`)
- `reservoirs`: Capacity curve JSON reference (`capacity_curve_ref`), `full_reservoir_level_m`, `dead_storage_mcm`, `live_capacity_mcm`, `location` (`POINT`, SRID `4326`), linked `basin_id`, `sub_basin_id`, `district_lgd_code`.
- `canals`: `hierarchy_type` (`main | branch | distributary | minor`), `parent_canal_id`, `design_capacity_cumecs`, `length_km`, `lining_status`, `geometry` (`LINESTRING`, SRID `4326`).
- `canal_nodes` & `canal_edges`: Directed hydraulic graph with `CheckConstraint("from_node_id <> to_node_id")`, `capacity_cumecs`, `loss_coefficient`, `travel_time_hours`.
- `outlets`, `command_areas`, `village_source_links`, `transfer_links`: Command polygon attribution and inter-reservoir/inter-basin transfer constraints.

### 3. Agriculture & Soil (`app/models/agriculture.py`)
- `crops`, `crop_coefficients` (FAO-56 `stage` `initial | development | mid | late`, `kc_value`, `duration_days`, `ky_stress_factor`), `crop_calendars`, `village_crop_areas`, and `soil_profiles`.

### 4. Time-Series Observations (`app/models/timeseries.py`)
- `reservoir_observations`, `canal_observations`, `rainfall_observations`, `weather_observations`, `groundwater_observations`, `sensor_readings`.
- Converted into **TimescaleDB hypertables** keyed on `observed_at` automatically in `migrations/versions/001_foundation_schema.py` whenever the `timescaledb` PostgreSQL extension is available (falling back gracefully to composite `(entity, observed_at)` indexes otherwise).
- Every observation carries `source`, `quality`, `is_demo`, and `ingested_at`.

### 5. Identity, Operations & Append-Only Governance (`app/models/auth.py`, `app/models/operations.py`)
- `roles`: Fixed RBAC catalog (`super_admin`, `water_admin`, `analyst`, `auditor`, `farmer`).
- `users`: Supports email + Argon2id password + mandatory encrypted TOTP (`totp_secret_encrypted`, `totp_enabled`) for officials, and Fernet-encrypted mobile (`mobile_encrypted`) + keyed HMAC-SHA256 blind index (`mobile_hash`) + `village_lgd_code` linkage + `verification_status` (`pending | verified | rejected`) for farmers.
- `user_region_scopes`: Restricts officials to specific `district` LGD codes or `project_code`s.
- `sessions`: Refresh-token hash (`SHA-256`) + `token_family_id` enabling single-use rotation, reuse family revocation, session listing, and "log out everywhere".
- `otp_attempts`, `idempotency_keys`.
- `allocation_runs`, `allocation_results`, and **immutable** `allocation_approvals`: Separates optimizer runs from mandatory named human sign-off with a SHA-256 `signature_hash`.
- `water_requests`, `request_attachments` (metadata referencing files stored outside web root), `ocr_extractions`, `notifications`.
- **Append-only** `audit_logs`: Tamper-evident SHA-256 hash chain (`prev_hash` -> `entry_hash`). Both PostgreSQL and SQLite database triggers (`trg_audit_logs_immutable` / `trg_allocation_approvals_immutable`) reject any `UPDATE` or `DELETE`.
