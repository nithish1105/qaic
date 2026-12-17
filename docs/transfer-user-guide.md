# Q-WATER AP — Transfer Scenarios User Guide (Officials & Analysts)

> **Important Notice:** **Scenario analysis only. Water transfer decisions and operations remain with authorized authorities.** No screen in the Transfer Scenarios workspace opens gates, activates lift pumps, or executes water diversions.

---

## 1. Purpose of This Workspace

Under `/admin/transfers`, officials evaluate **if, when, and how much** water transfer from the **Godavari Basin** to the **Krishna Basin** is legally permissible, hydrologically safe for **both** basins, and practically helpful after accounting for conveyance losses and carry-over security.

- **"No transfer" is always a first-class baseline scenario** so decision-makers see whether local conservation or canal scheduling already suffices before considering diversion.
- **Equal care on both basins:** Every number shown for Krishna shortage relief is paired side-by-side with its impact on Godavari storage, delta/environmental flow margin, and donor deficit.
- **Uncertainty ranges, not single point promises:** Results across the $3 \times 3$ Godavari–Krishna inflow matrix (`dry`, `normal`, `wet`) are displayed with range bounds (`[min – max]`) alongside probability-weighted expectations and worst-case risk outcomes.
- **Units:** Volumes are displayed cleanly in **TMC**, **MCM**, and **m³**, and link flows in **cusecs** and **m³/s** (`1 TMC = 28.316847 MCM`, `1 cusec = 0.0283168 m³/s`).

---

## 2. Role Permissions

| Role | Capabilities in `/admin/transfers` |
| --- | --- |
| `analyst` | Build new scenario sets, select links/presets/weights, run scenarios & sensitivity sweeps, compare scenarios, inspect legal compliance. Cannot mark *"recommended for discussion"* or issue official Decision Brief PDFs. |
| `water_admin` | All analyst capabilities within assigned district/project scope, plus **Mark "Recommended for Discussion"** (mandatory documented rationale), **Record "Presented to Authority"**, and **Generate 1-Page Decision Brief PDF**. |
| `auditor` | Read-only inspection of scenarios, inputs/assumptions, legal compliance, provenance flags, and immutable audit ledger entries. |
| `super_admin` | Read-only overview and audit oversight of scenario sets within the admin portal. |
| `farmer` | Blocked (`403 Forbidden`) from transfer scenario APIs and screens. Farmers only receive an optional plain-language notice if an **approved** district irrigation schedule includes Godavari link support. |

---

## 3. Step-by-Step Workflow

### 3.1 Explore the Dual-Basin Landing Split View
- **Left Panel (Godavari Donor Basin):** Headworks storage, reservoir reserve %, essential environmental/delta compliance, and inflow scenario.
- **Center Corridor:** Animated flow conduit (`Polavaram / Pattiseema -> Prakasam Barrage / KEB`) whose flow rate scales proportionally to the selected scenario's weekly diversion (`0 flow` dashed track for `No transfer`). Switch between the animated corridor schematic, live geographic `<MapCanvas />`, and logical `<NetworkSchematicFlow />`.
- **Right Panel (Krishna Recipient Basin):** Recipient barrage storage, seasonal unmet demand change, tail-end reach satisfaction improvement, and fairness Gini.

### 3.2 Build & Run a Scenario Family
1. Open the **Scenario Builder** step panel.
2. Select **Planning Horizon** (`4` to `12` weeks), **Hydrological Mode** (`Single Inflow Pair`, `3x3 Matrix`, or `Minimax Robust`), **Transfer Link**, and **Policy Objective Preset** (`Balanced`, `Protect Source Basin`, `Maximize Shortage Relief`, `Low Transfer Cost`, or `Custom Weights` + optional **Lexicographic** 3-stage priority).
3. Optionally enter a manual weekly diversion profile (`User Defined` in TMC/MCM/cusecs) to stress-test a proposed pumping schedule against hard constraints.
4. Click **Run Pre-Check & Launch Scenario Set**. If legal constraints are missing, network links are missing, or basin demand/inflow is absent, blocking diagnostics appear before solving.
5. The engine automatically generates and solves **5 scenarios**:
   - **No Transfer** (baseline, $\tau \equiv 0$)
   - **Conservative Transfer** ($\le 35\%$ link capacity + extra donor buffer)
   - **Moderate Transfer** ($\le 65\%$ link capacity)
   - **Recommended Transfer** (solver optimum under chosen policy weights & hard legal/protection limits)
   - **User-Defined Profile** (evaluated against hard constraints; flagged `infeasible` with exact blocking constraint & recovery delta if unsafe)

### 3.3 Compare Scenarios, Trade-Offs, and Tipping Points
- **Comparison Board:** Inspect paired **Value-of-Transfer** gains and costs vs `No Transfer` using colorblind-safe badges paired with explicit `+Gain` / `-Cost` text labels.
- **Weekly Timeline:** Track week-by-week link diversions alongside Godavari and Krishna reservoir trajectories and minimum reserve floors.
- **Pareto Trade-Off Frontier:** Plot **Godavari Storage Security (%)** (horizontal) against **Krishna Shortage Relief (%)** (vertical) to visualize policy trade-offs directly.
- **Sensitivity & Tipping Points:** Inspect inflow drops (`-10%` to `-30%`), link capacity reductions, and demand surges to locate the exact inflow threshold where transfer ceases to be safe for Godavari or stops improving Krishna.

### 3.4 Legal Check, Decision Brief PDF & Governance Recording
1. Inspect the **Legal & Constraint Compliance** tab to confirm every tribunal award, ecological flow, and drinking reserve shows `PASS` with its cited `source_document`. Any missing constraint category displays **`constraint_not_defined`** and blocks `"feasible"` labeling.
2. When ready for stakeholder discussion, a `water_admin` records a mandatory written rationale via **Mark Recommended for Discussion** (logged immutably in `allocation_approvals` and `audit_logs`), optionally records **Presented to Authority**, and exports the **One-Page Decision Brief PDF** carrying demo/estimated disclaimers and source references.
