# Q-WATER AP — Legal & Tribunal Constraints Entry Guide

> **Policy Rule:** Q-WATER AP **never invents tribunal limits or interstate allocations**. Every legal ceiling, minimum environmental flow, and drinking-water reserve enforced by the optimizer and Transfer Scenario Module must originate in the database `legal_constraints` table with a verifiable `source_document` reference.

---

## 1. Required Constraint Categories for Inter-Basin Feasibility

Before any Godavari–Krishna transfer scenario can be labeled **`feasible`**, the active `legal_constraints` dataset must define **at least one** record in each of the following three governance categories:

1. **Inter-Basin Transfer Ceiling (`tribunal_award` or `agreement`)**
   - `applies_to_type`: `'transfer_link'` (referencing the active `TransferLink.id` or `TransferLink.code`) or `'basin'`.
   - Purpose: Caps cumulative seasonal/annual transfer volume (e.g., GWDT / KWDT diversion ceiling in **TMC** or **MCM**).
2. **Source-Basin Environmental / Downstream Flow (`environmental_flow`)**
   - `applies_to_type`: `'reservoir'` or `'edge'` on the donor (Godavari) side.
   - Purpose: Guarantees estuarine/downstream ecological minimum release (in **cusecs** or **m³/s**) before upstream surplus can be pumped.
3. **Basin Drinking-Water Reserve (`drinking_water_reserve`)**
   - `applies_to_type`: `'reservoir'` or `'basin'`.
   - Purpose: Reserves protected municipal drinking storage above dead storage throughout the planning horizon (in **TMC** or **MCM**).

If **any** of these required constraint categories is absent, the transfer engine marks the compliance check as **`constraint_not_defined`** and blocks the scenario from reaching `"feasible"` status.

---

## 2. Schema Fields & Unit Conversions

Every record in `legal_constraints` stores both canonical SI metrics and the exact original statutory text & unit:

| Field | Accepted Values / Units | Notes |
| --- | --- | --- |
| `code` | Unique string (`<= 64` chars) | e.g., `GWDT-AP-POLAVARAM-80TMC` |
| `title` | Descriptive title (`<= 200` chars) | Plain-language legal summary |
| `constraint_type` | `tribunal_award`, `agreement`, `environmental_flow`, `drinking_water_reserve` | Enforced directly inside HiGHS MILP/LP constraints |
| `applies_to_type` | `transfer_link`, `reservoir`, `edge`, `node`, `basin` | Target hydraulic entity |
| `applies_to_id` | UUID or canonical entity code | Resolved dynamically by the builder |
| `original_limit_value` | Positive float | Value exactly as written in the Gazette / Tribunal Order |
| `original_unit` | `TMC`, `MCM`, `m3`, `acre_feet`, `cusecs`, `m3/s`, `cumecs` | Converted deterministically to SI `limit_value_si` (`m3` or `m3/s`) |
| `period` | `annual`, `seasonal_kharif`, `seasonal_rabi`, `weekly`, `continuous` | `annual` volume caps scale cleanly by horizon length $T / 52$ |
| `source_document` | Required citation string | Gazette notification, Tribunal clause, G.O. Ms. number, or Award page |
| `source_quality` | `verified`, `digitized_unverified`, `demo_synthetic` | Surfaced directly on UI compliance badges & Decision Brief PDF |
| `is_demo` | `true` / `false` | Must be `true` for synthetic placeholders; set `false` only for verified APWRD statutory orders |

---

## 3. Entering & Updating Real Constraints Safely

1. **Via the Admin Portal (`/admin/network` -> Constraints Panel):**
   - Authorized `water_admin` users can add, inspect, and update legal constraints using the **Constraint Editor Panel** (`POST /api/v1/network/constraints`, `PATCH /api/v1/network/constraints/{id}`).
   - Enter the exact statutory unit (`TMC`, `cusecs`, `MCM`, etc.) and cite the official `source_document`.
2. **Via API / Audited Scripts:**
   - Every creation, update, or deletion writes a before/after entry in `audit_logs` (`network.constraint_created`, `network.constraint_updated`, `network.constraint_deleted`).
3. **When Real Documents Are Pending:**
   - Leave demo records flagged `is_demo=true` and `source_quality="demo_synthetic"`, or run scenarios without unverified bounds to verify that Q-WATER AP transparently blocks `"feasible"` status via `"constraint_not_defined"`.
