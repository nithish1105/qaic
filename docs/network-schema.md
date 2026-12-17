# Q-WATER AP — Water Network Schema & Physical Graph Reference

This document defines the physical directed water network schema implemented in [network.py](file:///Users/nithishkumarreddy/Documents/qaic/server/app/models/network.py) and migrated via [002_water_network.py](file:///Users/nithishkumarreddy/Documents/qaic/server/migrations/versions/002_water_network.py). Every entity tracks strict provenance (`source_id`, `source_quality`, and `is_demo`) so real Andhra Pradesh Water Resources Department (APWRD) / Central Water Commission (CWC) assets can replace synthetic demonstration networks without code changes.

## Entity Relationship Diagram

```mermaid
erDiagram
    data_sources ||--o{ reservoirs : "provenance"
    data_sources ||--o{ canals : "provenance"
    data_sources ||--o{ canal_nodes : "provenance"
    data_sources ||--o{ canal_edges : "provenance"
    data_sources ||--o{ outlets : "provenance"
    data_sources ||--o{ command_areas : "provenance"
    data_sources ||--o{ village_source_links : "provenance"
    data_sources ||--o{ transfer_links : "provenance"
    data_sources ||--o{ legal_constraints : "provenance"

    basins ||--o{ sub_basins : "contains"
    basins ||--o{ reservoirs : "stores_in"
    basins ||--o{ canal_nodes : "locates"
    districts ||--o{ reservoirs : "scoped_to"
    districts ||--o{ canal_nodes : "scoped_to"
    districts ||--o{ command_areas : "scoped_to"

    reservoirs ||--o{ canals : "supplies"
    reservoirs ||--o{ canal_nodes : "anchored_at"
    reservoirs ||--o{ transfer_links : "transfers_from_to"

    canals ||--o{ canals : "parent_canal"
    canals ||--o{ canal_nodes : "has_vertex"
    canals ||--o{ canal_edges : "composed_of"
    canals ||--o{ outlets : "branches_to"
    canals ||--o{ command_areas : "irrigates"

    canal_nodes ||--o{ canal_edges : "from_to_directed"
    canal_nodes ||--o{ outlets : "node_anchor"
    canal_nodes ||--o{ transfer_links : "from_to_link_node"

    outlets ||--o{ command_areas : "delivers_to"
    outlets ||--o{ village_source_links : "supplies"
    villages ||--o{ canal_nodes : "village_demand_point"
    villages ||--o{ village_source_links : "attributed_source"
```

## Internal SI Units & Conversion Policy

The backend stores all hydraulic quantities internally in **SI units**:

| Quantity | Canonical DB Unit | Conversion Helpers (`units.py`) |
| --- | --- | --- |
| Volume | Cubic meters (`m3`), plus synced `*_mcm` (`1 MCM = 1e6 m3`) | `tmc_to_m3`, `m3_to_tmc`, `tmc_to_mcm`, `mcm_to_tmc`, `mcm_to_m3`, `m3_to_mcm`, `acre_feet_to_m3`, `m3_to_acre_feet`, `convert_volume_to_m3` |
| Flow rate | Cubic meters per second (`m3/s` / `cumecs`) | `cusecs_to_m3s`, `m3s_to_cusecs`, `convert_flow_to_m3s` |
| Area | Hectares (`ha`) | `acres_to_hectares`, `hectares_to_acres` |

Exact conversion constants defined in [units.py](file:///Users/nithishkumarreddy/Documents/qaic/server/app/network/units.py):
- `CUBIC_FEET_TO_M3 = 0.3048 ** 3 = 0.028316846592 m3`
- `TMC_TO_M3 = 1_000_000_000.0 * CUBIC_FEET_TO_M3 = 28_316_846.592 m3`
- `ACRE_FOOT_TO_M3 = 43_560.0 * CUBIC_FEET_TO_M3 = 1_233.48183754752 m3`
- `ACRE_TO_HECTARES = 0.40468564224 ha`

## Provenance & Transparency Flags

Every physical network table (`reservoirs`, `canals`, `canal_nodes`, `canal_edges`, `outlets`, `command_areas`, `village_source_links`, `transfer_links`, `legal_constraints`) enforces:

- `source_quality`: `verified` | `digitized_unverified` | `demo_synthetic`
- `is_demo`: boolean (`true` for synthetic demo entities, `false` for imported/official data)
- `source_id`: foreign key to `data_sources` (stores provider name, license, URL, notes, and SHA-256 checksum on import)

## Directed Graph Node & Edge Taxonomy

### `canal_nodes.node_type`
- Prompt 4 standard types: `reservoir`, `barrage`, `canal_junction`, `regulator`, `outlet`, `village_demand_point`, `river_gauge`, `transfer_pump_station`
- Legacy Prompt 3 compatibility types retained in check constraint: `headworks`, `bifurcation`, `escape`, `tail`
- Source origins recognized by validation: `SOURCE_NODE_TYPES = {'reservoir', 'barrage', 'headworks'}`
- Demand sinks recognized by validation: `DEMAND_NODE_TYPES = {'village_demand_point', 'outlet'}`

Key columns on `canal_nodes`: `id`, `canal_id`, `node_code` (unique), `name_en`, `name_te`, `node_type`, `elevation_m`, `chainage_km`, `max_release_m3s`, `reach_position` (`head` | `middle` | `tail`), `documented_cycle_allowed`, `reservoir_id`, `outlet_id`, `village_lgd_code`, `basin_id`, `district_lgd_code`, `location` (`POINT`, SRID 4326).

### `canal_edges.edge_type`
- Edge classes: `river_reach`, `main_canal`, `branch_canal`, `distributary`, `minor`, `link_canal`, `pipeline`, `outlet_supply`
- Lining classes (`lining_status`): `lined`, `unlined`, `partially_lined`, `partial`, `unknown`
- Key hydraulic columns on `canal_edges`:
  - `from_node_id`, `to_node_id` (`from_node_id <> to_node_id` check constraint)
  - `capacity_cumecs` (`m3/s`), `minimum_flow_m3s` (`m3/s`), `length_km`
  - `loss_coefficient` (`[0.0, 1.0]`), `loss_source`, `loss_confidence`
  - `travel_time_hours`, `is_active`, `seasonal_availability`, `documented_cycle`
  - `geometry` (`LINESTRING`, SRID 4326)

### `reservoirs` Storage Curve & Releases
Key columns: `code`, `name_en`, `name_te`, `basin_id`, `sub_basin_id`, `district_lgd_code`, `elevation_m`, `full_reservoir_level_m`, `dead_storage_mcm`, `live_capacity_mcm`, `dead_storage_m3`, `live_storage_m3`, `max_release_rate_m3s`, `storage_curve` (JSON array of `{ level_m, area_ha, storage_mcm }` level-area-capacity points), `location` (`POINT`, SRID 4326).

### `outlets` & `command_areas`
- `outlets`: `outlet_code`, `name_en`, `canal_id`, `node_id`, `design_discharge_cumecs` (`m3/s`), `command_area_ha`, `location` (`POINT`, SRID 4326).
- `command_areas`: `code`, `name_en`, `outlet_id`, `canal_id`, `district_lgd_code`, `ayacut_ha`, `gross_command_area_ha`, `culturable_command_area_ha`, `geometry` (`MULTIPOLYGON`, SRID 4326).

### `village_source_links`
Maps each real LGD `village_lgd_code` to one or more `outlet_id`, `canal_id`, `reservoir_id` sources with `priority_order`, `share_fraction` (`[0.0, 1.0]`), and `reach_position` (`head` | `middle` | `tail`).

### `transfer_links`
Represents inter-basin or inter-reservoir transfers (for example, Godavari-to-Krishna lift links): `code`, `name_en`, `from_reservoir_id`, `to_reservoir_id`, `to_canal_id`, `from_node_id`, `to_node_id`, `max_transfer_mcm_day`, `max_transfer_m3s`, `energy_cost_kwh_mcm`, `loss_fraction` (`[0.0, 1.0]`).

### `legal_constraints`
Encodes hard institutional and ecological caps/reserves enforced downstream by the optimization engine:
- `constraint_type`: `tribunal_award` | `agreement` | `environmental_flow` | `drinking_water_reserve`
- `applies_to_type`: `node` | `edge` | `basin` | `transfer_link` | `reservoir`
- `applies_to_id`: target entity ID or code
- `limit_value_si` (canonical SI `m3` or `m3/s`), `original_limit_value`, `original_unit` (e.g. `tmc`, `cusecs`, `mcm`, `m3/s`), `period`, `source_document`, `notes`.
