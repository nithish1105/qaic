# Q-WATER AP — Graph Validation & Reach Classification Rules

The optimization solver depends on a physically consistent directed graph. The validation engine in [validate.py](file:///Users/nithishkumarreddy/Documents/qaic/server/app/network/validate.py) uses **NetworkX** to verify directionality, capacity, conveyance losses, source reachability, cycles, spatial snapping, and outlet mass balance.

## Validation Severity Model

- **Errors (`severity="error"`)**: Set `ValidationReport.is_valid = false`. By default, `import-network` rolls back staged database imports when any error occurs.
- **Warnings (`severity="warning"`)**: Flag hydrologic, spatial, or operational anomalies for human engineering review while keeping `is_valid = true` (provided zero errors exist).

---

## Rule Catalogue

| Code | Severity | Exact Condition & Threshold | Resolution |
| --- | --- | --- | --- |
| `BROKEN_DIRECTION` | `error` | Edge has missing `from_node_id`, missing `to_node_id`, or `from_node_id == to_node_id` (self-loop). | Repair node references or remove invalid edge. |
| `MISSING_CAPACITY` | `error` | Edge has `capacity_cumecs is None` or `capacity_cumecs <= 0` (m3/s). | Populate positive SI capacity (or convert from `cusecs` via importer). |
| `MISSING_LOSS_COEFFICIENT` | `error` | Edge has `loss_coefficient is None` or outside `[0.0, 1.0]`. | Assign verified seepage/evaporation fraction (for example `0.02` lined, `0.08` unlined). |
| `UNREACHABLE_VILLAGE` | `error` | Any `canal_nodes` row with `node_type == 'village_demand_point'` has no directed path from any active source node (`reservoir`, `barrage`, `headworks`). Appends `village_lgd_code` to `unserved_villages`. | Connect incoming active edges from an upstream outlet/distributary linked to a source. |
| `DEMAND_COMPONENT_NO_SOURCE` | `error` | A weakly-connected graph component contains at least one demand node (`village_demand_point` or `outlet`) and zero source nodes (`reservoir`, `barrage`, `headworks`). | Link the isolated component to a feeder reservoir/barrage or inter-basin pump link. |
| `ILLEGAL_CYCLE` | `error` | `nx.simple_cycles(graph)` detects a directed cycle where NOT all cycle edges have `documented_cycle == True`. | Fix reversed `from_node_id` / `to_node_id` directionality, or mark legitimate return/conjunctive loops. |
| `DOCUMENTED_CYCLE` | `warning` | Directed cycle exists where every edge in the cycle has `documented_cycle == True` (return flow or conjunctive re-use loop). | Informational review warning. |
| `GEOMETRY_SNAP_MISMATCH` | `warning` | Haversine distance between a `LineString` edge's start vertex and `from_node` location, OR end vertex and `to_node` location, exceeds **`250.0 meters`** (`snap_tolerance_m = 250.0`). | Snap canal line endpoints to node coordinates or re-locate misplaced node points. |
| `CAPACITY_CONTINUITY` | `warning` | At any non-source intermediate node with incoming and outgoing active edges and positive upstream inflow total, `max(downstream_capacity) > 1.05 * sum(upstream_capacity)` (exceeds **+5%** tolerance). | Audit tributary inflow, typographical unit mix-up (`cusecs` vs `m3/s`), or bottleneck data. |
| `OUTLET_MASS_BALANCE_EXCEEDANCE` | `warning` | For any canal with positive `design_capacity_cumecs`, the sum of attached `outlets.design_discharge_cumecs` exceeds **`1.10 * design_capacity_cumecs`** (exceeds **+10%** tolerance). | Verify rotational warabandi design duty vs continuous peak outlet sum. |

---

## Feasible Path Analysis & Cumulative Conveyance Loss

Given origin `from_node_id` and target `to_node_id` (via `GET /api/v1/network/paths`), `compute_feasible_paths`:

1. Enumerates simple directed paths (`nx.all_simple_paths`, cutoff `24` hops, evaluating up to `max_paths * 3` candidates).
2. Computes exact multiplicative conveyance delivery along each path's edges $e_1, \dots, e_k$:
   $$\text{delivery\_fraction} = \prod_{i=1}^{k} (1 - l_i), \qquad \text{cumulative\_loss} = 1 - \text{delivery\_fraction}$$
3. Computes physical bottlenecks and totals:
   - `bottleneck_capacity_m3s = min(capacity_cumecs across path edges)` (or `0.0` if any edge capacity is `<= 0`)
   - `total_travel_time_hours = sum(travel_time_hours)`
   - `total_length_km = sum(length_km)`
4. Ranks candidate paths ascending by `(cumulative_loss, hop_count, -bottleneck_capacity_m3s)` and returns the top `max_paths` options.

---

## Head / Middle / Tail Reach Classification

`classify_head_tail` (exposed at `GET /api/v1/network/head-tail`) computes equitable reach labels for every `village_demand_point`:

1. Finds the minimum-loss feasible path from any source node (`reservoir`, `barrage`, `headworks`) to derive `distance_from_source_km` and `cumulative_loss`.
2. Uses explicit `reach_position` on the node or `village_source_links` row if populated; otherwise normalizes hydraulic distance across `[min_dist, max_dist]` as ratio $r \in [0, 1]$:
   - `head`: $r \le 0.333$
   - `middle`: $0.333 < r \le 0.667$
   - `tail`: $r > 0.667$
