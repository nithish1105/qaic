# 01 — Problem Statement: Equitable Irrigation Allocation in Andhra Pradesh Canal Networks

**Project:** `Q-WATER AP` (Quantum-Assisted Water Allocation & Telemetry Platform for Andhra Pradesh)  
**Track / Level:** QAIC Prototype Submission — **Level 2 Verified (Classical Simulator) with Documented Level 3 QPU Pathway**  
**Primary Users:** District Water Administrators (`water_admin`), Basin Analysts (`analyst`), Public Auditors (`auditor`), and Canal-Command Farmers (`farmer`)

---

## 1. Real-World Domain Challenge
Across Andhra Pradesh's major canal commands (including the **Krishna Delta / Prakasam Barrage** and **Godavari–Krishna** inter-basin corridor), seasonal irrigation demand exceeds available reservoir storage and distributary canal capacity during deficit or delayed-monsoon periods.

Manual and static proportional allocation tables suffer from three recurring operational failures:
1. **Structural Head–Tail Inequity:** Head-reach villages withdraw nearly 100% of crop demand while tail-reach villages suffer severe moisture stress and unmet demand, especially when canal conveyance losses ($\approx 10\text{–}30\%$) compound downstream.
2. **Physical & Legal Safety Constraints:** Operational recommendations must simultaneously respect per-edge canal flow capacities, network mass balance, minimum environmental & downstream flows, priority drinking-water and livestock reserves, carryover reservoir storage floors, and statutory tribunal awards.
3. **Disconnected Supply–Demand Planning:** Static schedules rarely adjust dynamically for crop-specific evapotranspiration (FAO-56 $\text{ET}_c = K_c \cdot \text{ET}_0$), rainfall scenarios (dry / normal / wet), or validated farmer distress requests.

---

## 2. Inputs & Outputs
| Dimension | Description | Source in `Q-WATER AP` |
|---|---|---|
| **Spatial Topology** | Directed canal & distributary graph with conveyance loss coefficients, head/middle/tail reach classifications, and link capacities | `water_nodes`, `water_edges`, `village_water_paths` (`server/app/network/`) |
| **Village Crop Demand** | Weekly & monthly net/gross irrigation demand ($\text{m}^3$) computed via FAO-56 Penman–Monteith $\text{ET}_0$, crop coefficients $K_c$, effective rainfall, and priority non-agricultural reserves | `demand_engine` (`server/app/demand/`) |
| **Supply & Hydrology** | Reservoir storage curves, dead/FRL bounds, dry/normal/wet inflows, tribunal/environmental hard constraints | `reservoirs`, `legal_constraints`, `water_observations` |
| **Production Output** | Village-level weekly allocations ($\text{m}^3$), edge flows, deficit ratios, shadow prices, reach fairness metrics (Max–Min, Head–Tail Gap, Gini), and plain-language binding-constraint explanations | Classical `HiGHS` MILP/LP (`server/app/optimizer/`) |
| **Experimental Quantum Track** | Reduced discrete sub-network ($2\text{–}10$ villages, discrete tiers, $1\text{–}2$ periods, $\le 24$ qubits) solved via QUBO + QAOA on Qiskit simulators and benchmarked directly against exact MILP | `quantum_qubo.py`, `qaoa_runner.py`, `notebooks/QWATER_AP_QAOA_Colab.ipynb` |

---

## 3. Why Optimization & Quantum Exploration Matter Here
- **Production Operations:** Classical LP/MILP via `HiGHS` solves full 48-village × multi-week continuous/mixed-integer canal allocations to guaranteed global optimality in milliseconds and remains the **exclusive production engine** backing administrator approvals.
- **Why Investigate Quantum Optimization (QUBO/QAOA)?** When irrigation scheduling incorporates discrete **warabandi gate rotation**, **on/off pump & inter-basin link switching**, or **tiered ration states** alongside **quadratic pairwise equity variance** $\sum_{v_1 < v_2} (d_{v_1} - d_{v_2})^2$, the resulting formulation becomes a combinatorial Mixed-Integer Quadratic Program (MIQP / QUBO). Investigating QUBO encodings and QAOA circuit resource scaling establishes concrete qubit, gate-count, heavy-hex SWAP, and noise boundaries years ahead of utility-scale fault-tolerant QPUs.
- **Strict Non-Advancement Policy:** `Q-WATER AP` makes **zero claims of current quantum advantage** and executes all quantum workloads strictly on simulators (`ENABLE_QUANTUM_HARDWARE_PROVIDER=false`), while enforcing that humans authorize every water allocation (`Recommendations only. Dam and canal operations remain under authorized human control.`).
