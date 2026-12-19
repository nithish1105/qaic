# Q-WATER AP — Complete QAIC Readiness, Validation & Submission Report

**Project:** `Q-WATER AP` (Quantum-Assisted Water Allocation & Telemetry Platform for Andhra Pradesh)  
**Target QAIC Milestone:** **Level 2 Verified (Classical Quantum Simulator Execution) + Documented Level 3 QPU Pathway**  
**Report Date:** 2026-12-18  
**Hardware Guard Status:** `ENABLE_QUANTUM_HARDWARE_PROVIDER=false` (`QuantumHardwareProvider.check_available()` returns disabled in `staging`/`production` and local defaults)

> **Operational & Scientific Honesty Notice**  
> 1. **Production Authority:** All full-network irrigation allocation plans in `Q-WATER AP` are computed by the classical exact **HiGHS MILP/LP** engine (`server/app/optimizer/classical_milp.py`). Dam, barrage, and canal gate operations remain strictly under authorized human control.  
> 2. **Quantum Track Boundary:** The QUBO + QAOA engine executes on classical simulators (`StatevectorSampler` and noisy `AerSamplerV2`) over reduced sub-instances ($\le 24$ qubits). **No current quantum speed or solution-quality advantage is claimed.**

---

## 1. Executive Summary & QAIC Scorecard

Every phase across the **41-point QAIC Development Checklist** and all **7 Final Submission Folder deliverables** is complete at **Level 2 (Simulator Verified)**, with all code, tests, executed Colab/Qiskit notebook outputs, gate/SWAP profiling, noise degradation metrics, and Level-3 QPU transition engineering unified in the repository.

```mermaid
flowchart LR
    D["FAO-56 Demand & Network Graph"] --> M["Production HiGHS MILP (Full District)"]
    D --> R["Sub-Network Reducer (<= 24 Qubits)"]
    R --> Q["Self-Written QUBO + Slack Bits"]
    Q --> H["Ising SparsePauliOp & QAOAAnsatz"]
    H --> S1["Ideal StatevectorSampler"]
    H --> S2["Noisy AerSamplerV2"]
    H --> T["Heavy-Hex Coupling & SWAP Check"]
    S1 --> P["Feasibility Repair & MILP Benchmark"]
    S2 --> P
    M --> A["Admin Approval & Farmer Read-Only Portal"]
```

| QAIC Audit Section | Status | Completion | Key Evidence |
| :--- | :---: | :---: | :--- |
| **Phase 1: Understand the Problem** (`#1–#5`) | Complete | `5 / 5` | [`01_problem_statement.md`](./01_problem_statement.md) |
| **Phase 2: Math & Classical Formulation** (`#6–#11`) | Complete | `6 / 6` | [`02_mathematical_and_qubo_formulation.md`](./02_mathematical_and_qubo_formulation.md), `classical_milp.py` |
| **Phase 3: Quantum Suitability** (`#12–#16`) | Complete | `5 / 5` | [`../qubo-qaoa.md`](../qubo-qaoa.md), [`../QUBO.md`](../QUBO.md) reconciled, [`../limitations.md`](../limitations.md) |
| **Phase 4: Quantum Math Formulation** (`#17–#22`) | Complete | `6 / 6` | `build_allocation_qubo()`, `qubo_to_ising_op()`, `estimate_qubit_count()` |
| **Phase 5: Actual Quantum Implementation** (`#23–#28`) | Complete | `6 / 6` | `qiskit==2.6.3` `QAOA`, `COBYLA`/`SPSA`, bitstring histograms & `decode_and_repair_bitstring()` |
| **Phase 6: Validation & Hardware Readiness** (`#29–#35`) | Complete (Level 2 + L3 Plan) | `7 / 7` | 1Q/2Q gate counts, heavy-hex SWAP checks, Ideal vs. Noisy Aer comparison, [`06_validation_and_noise_report.md`](./06_validation_and_noise_report.md), [`07_level3_hardware_pathway.md`](./07_level3_hardware_pathway.md) |
| **Phase 7: Website Integration** (`#36–#41`) | Complete | `6 / 6` | [`QuantumLabPanel.tsx`](../../frontend/src/components/optimizer/QuantumLabPanel.tsx) + FastAPI `/api/v1/optimizer/qubo/*` |
| **Final Submission Folder** (`01–07`) | Complete | `7 / 7` | [`docs/qaic-submission/`](./README.md) + [`QWATER_AP_QAOA_Colab.ipynb`](../../notebooks/QWATER_AP_QAOA_Colab.ipynb) |

---

## 2. Complete 41-Point QAIC Checklist Audit

### Phase 1 — Understand the Problem (`#1–#5`)
| No. | Check | Status | Implementation & Evidence |
| :-: | :--- | :---: | :--- |
| 1 | Real-world problem? | Complete | Equitable seasonal canal water allocation across head/middle/tail reaches in Andhra Pradesh under supply scarcity and conveyance losses ([`01_problem_statement.md`](./01_problem_statement.md)). |
| 2 | Who will use it? | Complete | Public officials (`super_admin`, `water_admin`, `analyst`, `auditor`) and farmers (`farmer`) with RBAC scoping. |
| 3 | What is the input? | Complete | Directed canal graph (`water_nodes`, `water_edges`), FAO-56 crop demand scenarios (`dry`/`normal`/`wet`), reservoir storage curves, statutory constraints, and approved farmer petitions (`builder.py`). |
| 4 | What is the output? | Complete | Weekly village allocations ($\text{m}^3$), canal edge flows, deficits, Max–Min/Head–Tail/Gini fairness metrics, dual shadow prices, rule-based explanations, and PDF briefs. |
| 5 | Why is it important? | Complete | Prevents tail-end village deprivation while safeguarding priority drinking-water and ecological flows under explicit human approval. |

### Phase 2 — Mathematical and Classical Formulation (`#6–#11`)
| No. | Check | Status | Implementation & Evidence |
| :-: | :--- | :---: | :--- |
| 6 | Computational problem? | Complete | Constrained network flow MILP/LP (`full network`) paired with discrete combinatorial resource allocation QUBO (`reduced sub-instance`). |
| 7 | Variables? | Complete | Continuous flows, deliveries, deficits, releases, storages, inter-basin transfers, plus optional binary warabandi gate variables ([`../optimization-model.md`](../optimization-model.md)). |
| 8 | Objective function? | Complete | Selectable weighted and lexicographic formulations balancing priority unmet demand, reach equity (`Max–Min`, `Head–Tail`, `Gini`), conveyance losses, carryover storage, and transfer penalty. |
| 9 | Constraints? | Complete | Mass balance with losses, edge capacity/flow bounds, reservoir storage equations, carryover floors, hard `legal_constraints`, and donor-basin protection. |
| 10 | Classical method? | Complete | `HighsMilpSolver` in [`classical_milp.py`](../../server/app/optimizer/classical_milp.py) (`highspy==1.16.1`), plus `solve_discrete_milp_exact()`, `solve_qubo_brute_force()`, `solve_qubo_simulated_annealing()`, and `solve_discrete_greedy()` in [`quantum_qubo.py`](../../server/app/optimizer/quantum_qubo.py). |
| 11 | Classical result? | Complete | Exact MILP solves 9–16 qubit discrete sub-instances to proven `0.00%` optimality gap in `1.27–13.81 ms` and matches exhaustive $2^n$ brute-force QUBO ground truth. |

### Phase 3 — Quantum Suitability (`#12–#16`)
| No. | Check | Status | Implementation & Evidence |
| :-: | :--- | :---: | :--- |
| 12 | Suitable for quantum? | Complete | Discrete allocation tiers paired with all-to-all quadratic equity variance $\sum_{i<j}(d_i - d_j)^2$ and discrete canal rotation choices naturally map to Ising $Z_i Z_j$ couplings. |
| 13 | Which algorithm? | Complete | Variational **QAOA** (`reps = p_depth`, configurable `1..4`) with `COBYLA` / `SPSA` outer classical optimization. |
| 14 | Why this algorithm? | Complete | Gate-model variational eigensolver directly suited for diagonal QUBO/Ising cost Hamiltonians on NISQ simulators without fault-tolerant QRAM assumptions. |
| 15 | Quantum input? | Complete | `ReducedQuantumProblem` built by `build_reduced_problem()` (`2–10` villages, `2–4` tiers, `1–2` periods, discretized `supply_units` per period). |
| 16 | Limitations? | Complete | Explicit `max_qaoa_qubits = 24`, simulator-only notice, no quantum advantage statement, and reconciled [`../QUBO.md`](../QUBO.md) + [`../qubo-qaoa.md`](../qubo-qaoa.md) + [`../limitations.md`](../limitations.md). |

### Phase 4 — Quantum Mathematical Formulation (`#17–#22`)
| No. | Check | Status | Implementation & Evidence |
| :-: | :--- | :---: | :--- |
| 17 | How many qubits? | Complete | $n = N_v T L + \sum_t \lceil \log_2(B_t + 1) \rceil$ computed by `estimate_qubit_count()`: e.g., `9` (`3V×2L`), `12` (`4V×2L`), `14` (`5V×2L`), `16` (`4V×3L`), capped at `MAX_QAOA_QUBITS=24`. |
| 18 | How to encode variables? | Complete | One-hot village-tier qubits $q_{v,t,l} \in \{0,1\}$ penalized by $\lambda_{\text{onehot}} = 4.0\, S_{\text{obj}}$ plus binary power-of-two slack qubits $s_{t,k}$ penalized by $\lambda_{\text{supply}} = 2.5\, S_{\text{obj}}$. |
| 19 | Initial quantum state? | Complete | Uniform superposition $\lvert +\rangle^{\otimes n} = H^{\otimes n}\lvert 0\rangle^{\otimes n}$ initialized in `qaoa_ansatz`. |
| 20 | What gates are required? | Complete | Transpiled to native basis `["rz", "sx", "x", "cx"]` (from ansatz ops `rx, ry, rz, h, x, cx, rzz, cp`). |
| 21 | Is entanglement required? | Complete | Yes — two-qubit `cx` / `rzz` entangling operations realize pairwise reach fairness and quadratic supply-capacity couplings. |
| 22 | Measurement strategy? | Complete | Z-basis computational bitstring sampling (`64–2048` shots) decoded into allocations and checked before/after repair by `decode_and_repair_bitstring()`. |

### Phase 5 — Actual Quantum Implementation (`#23–#28`)
| No. | Check | Status | Implementation & Evidence |
| :-: | :--- | :---: | :--- |
| 23 | Is the circuit constructed? | Complete | Qiskit `QAOA` (`qiskit-algorithms==0.4.0`) + `generate_preset_pass_manager` transpilation inside [`qaoa_runner.py`](../../server/app/optimizer/qaoa_runner.py). |
| 24 | Is the algorithm implemented? | Complete | Self-written `qubo_to_ising_op()` generating `SparsePauliOp` (`chars[n - 1 - i] = "Z"`), variational `QAOA` cost/mixer evolution, `COBYLA`/`SPSA` optimization loop with `n_restarts`. |
| 25 | Is the circuit executed? | Complete | Executed on Qiskit `StatevectorSampler` or `AerSamplerV2` (`AerSimulator`) synchronously via `/api/v1/optimizer/qubo/run` and queued via `run_optimizer_job` when `solver_mode="qaoa_sim"`. |
| 26 | Are results generated? | Complete | Sampled eigenstates stored as top-12 `bitstring_histogram` entries and full convergence history in `QuantumExperimentRun`. |
| 27 | Are probabilities calculated? | Complete | Sampled probability mass aggregated into `raw_feasibility_rate` (pre-repair), `repaired_feasibility_rate` (post-repair), and `mean_qubo_energy` ($\langle \hat{H}_C \rangle$). |
| 28 | Is the result meaningful? | Complete | Every bitstring maps deterministically back to village $\text{m}^3$ allocations and unpenalized objective `evaluate_true_discrete_objective()`. |

### Phase 6 — Validation and Hardware Readiness (`#29–#35`)
| No. | Check | Status | Implementation & Verified Evidence |
| :-: | :--- | :---: | :--- |
| 29 | Compare with classical result? | Complete | Side-by-side comparison vs. exact `HiGHS` MILP, $2^n$ brute force (when tractable), Simulated Annealing, and Greedy baselines on every experiment and in [`benchmark.py`](../../server/app/optimizer/benchmark.py). |
| 30 | Is the result reproducible? | Complete | Fixed random seeds and deterministic transpiler seed (`seed_transpiler=seed`) verified by `test_qaoa_statevector_and_noisy_shots_deterministic_and_honest()`. |
| 31 | Is circuit depth evaluated? | Complete | Reports both logical transpiled depth (`circuit_depth`) and heavy-hex routed depth (`routed_coupling_depth`). |
| 32 | Are gate counts evaluated? | **Complete** | `analyze_circuit_gates_and_routing()` extracts native `count_ops()`: `single_qubit_gates`, `two_qubit_gates`, `total_gates`, and full `gate_counts` op dictionary. |
| 33 | Are hardware limits considered? | **Complete** | Heavy-hex coupling transpilation (`CouplingMap.from_heavy_hex`) measures SWAP insertion overhead (`routed_swap_gates`, `routed_two_qubit_gates`), quantifying **`7.0×–8.7×` depth inflation** and **`2.2×–2.3×` CX inflation** on 9–16Q instances. |
| 34 | Is noise considered? | **Complete** | `compare_noisy=True` runs matched-seed `StatevectorSampler` vs. `AerSamplerV2` depolarizing noise (`0.8%` 1Q / `2.5%` 2Q), logging energy shift (`+120.73`), raw feasibility drop (`23.83%` $\to$ `3.12%`), and bitstring flattening. |
| 35 | Future hardware plan? | **Complete** | [`07_level3_hardware_pathway.md`](./07_level3_hardware_pathway.md) specifies `qiskit-ibm-runtime` `SamplerV2` integration behind `QuantumHardwareProvider`, coherence/$T_2$ bounds, $XY$-mixer/slack elimination, ZNE + Pauli twirling, and Benders/ADMM basin decomposition. |

### Phase 7 — Website Integration (`#36–#41`)
| No. | Check | Status | Implementation & Evidence |
| :-: | :--- | :---: | :--- |
| 36 | Existing website retained? | Complete | Existing Q-WATER AP public map, admin portal, and farmer portal preserved without breaking APIs. |
| 37 | Accepts real inputs? | **Complete** |[`QuantumLabPanel.tsx`](../../frontend/src/components/optimizer/QuantumLabPanel.tsx) exposes village count, tiers, periods, QAOA depth $p$, **Supply Budget Ratio** (`supplyRatio`), **Fairness Weight** (`fairnessWeight`), optimizer, simulator mode, shots, noise toggle, and side-by-side comparison toggle over district database villages. |
| 38 | Quantum backend connected? | Complete | UI calls `POST /api/v1/optimizer/qubo/preview`, `POST /api/v1/optimizer/qubo/run`, `GET /api/v1/optimizer/qubo/experiments`, and `POST /api/v1/optimizer/benchmarks`. |
| 39 | Simulation outputs displayed? | Complete | Displays MILP/QAOA/SA/Greedy KPIs, raw $\to$ post-repair feasibility, convergence line chart, QUBO matrix heatmap, top bitstring table, **Circuit Gate Profile & Heavy-Hex Topology Check**, and **Ideal vs. Noisy Comparison**. |
| 40 | Classical comparison displayed? | Complete | KPI cards + multi-solver optimality gap and runtime benchmark suite with CSV export. |
| 41 | Limitations explained? | Complete | Persistent *"Experimental Research Module — Classical Simulator Only"* notice, generated `honest_conclusion`, and [`../limitations.md`](../limitations.md). |

---

## 3. Empirical Simulator & Validation Results (Observed Runs)

All numbers below were generated directly by `qiskit==2.6.3`, `qiskit-aer==0.18.4`, `qiskit-algorithms==0.4.0`, `qiskit-optimization==0.7.0`, `highspy==1.16.1`, and `numpy==2.5.5` via [`QWATER_AP_QAOA_Colab.ipynb`](../../notebooks/QWATER_AP_QAOA_Colab.ipynb).

### A. 12-Qubit Krishna Sub-Network (`4V × 2L × 1T`, `p = 2`, `COBYLA`, `seed = 42`, `supply_ratio = 0.72`)
- **Ground-Truth Equivalence:** Exact HiGHS MILP and exhaustive $2^{12}$ brute-force QUBO both achieved objective **`0.384733`** (`5.53 ms` MILP vs `904.2 ms` QAOA), outperforming Greedy (`0.446696`, `+16.11%`) and Simulated Annealing (`0.557548`, `+44.92%`).
- **Logical vs. Heavy-Hex Topology:** Logical circuit required depth `39` (`288` 1Q gates: `228 rz + 60 sx`, and `264` `cx` gates = `552` total native gates). Routing onto a 19-qubit heavy-hex `CouplingMap` inserted **`117` SWAP gates**, raising 2Q `cx` gates to **`571`** (`2.2×`) and circuit depth to **`340`** (`8.7×`).
- **Ideal Statevector vs. Noisy Aer (`512` shots, `0.8%` 1Q / `2.5%` 2Q depolarizing noise):**
  - Mean sampled QUBO expectation energy $\langle \hat{H}_C \rangle$: **`226.2973` (Ideal) $\to$ `347.0256` (Noisy)** (`+120.7283` shift).
  - Pre-repair constraint feasibility: **`23.83%` (Ideal) $\to$ `3.12%` (Noisy)** (`-20.71` percentage points).
  - Top bitstring concentration dropped from `1.76%` (`000001010101`) to `0.59%` (`000011101001`).
  - Post-repair feasibility recovered to **`100.0%`** in both modes (`0.00%` repaired optimality gap at 12 qubits).

### B. Multi-Size Scaling Sweep (`p = 1`, `seed = 42`)
| Instance | Qubits | MILP (ms) | QAOA Sim (ms) | QAOA Repaired Gap | SA Gap | Logical Depth | 1Q / 2Q Gates | Heavy-Hex Depth | Inserted SWAPs | Raw Feas. $\to$ Repaired |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| `3V × 2L × 1T` | 9 | `1.27` | `172.13` | `0.00%` | `74.87%` | 19 | `108 / 72` | 153 | 28 | `16.0% → 100.0%` |
| `4V × 2L × 1T` | 12 | `6.81` | `492.70` | `0.00%` | `44.12%` | 25 | `162 / 132` | 174 | 61 | `3.1% → 100.0%` |
| `5V × 2L × 1T` | 14 | `11.53` | `1526.37` | `0.00%` | `41.41%` | 29 | `203 / 182` | 237 | 77 | `3.5% → 100.0%` |
| `4V × 3L × 1T` | 16 | `13.81` | `6811.98` | `0.00%` | `41.67%` | 33 | `248 / 240` | 238 | 114 | `0.0% → 100.0%` |

---

## 4. Final Submission Folder Inventory (`01–07`)

| Item | Deliverable | Location |
| :-: | :--- | :--- |
| **01** | Problem Statement | [`docs/qaic-submission/01_problem_statement.md`](./01_problem_statement.md) |
| **02** | Mathematical & QUBO Formulation | [`docs/qaic-submission/02_mathematical_and_qubo_formulation.md`](./02_mathematical_and_qubo_formulation.md) |
| **03** | Classical Reference Implementation | [`server/app/optimizer/classical_milp.py`](../../server/app/optimizer/classical_milp.py), [`server/app/optimizer/quantum_qubo.py`](../../server/app/optimizer/quantum_qubo.py) |
| **04** | Quantum Algorithm Design | [`server/app/optimizer/qaoa_runner.py`](../../server/app/optimizer/qaoa_runner.py) |
| **05** | Executed Simulation Notebook | [`notebooks/QWATER_AP_QAOA_Colab.ipynb`](../../notebooks/QWATER_AP_QAOA_Colab.ipynb) |
| **06** | Validation & Noise Report | [`docs/qaic-submission/06_validation_and_noise_report.md`](./06_validation_and_noise_report.md) |
| **07** | Prototype UI & Level 3 Pathway | [`docs/qaic-submission/07_level3_hardware_pathway.md`](./07_level3_hardware_pathway.md), [`frontend/src/components/optimizer/QuantumLabPanel.tsx`](../../frontend/src/components/optimizer/QuantumLabPanel.tsx) |

---

## 5. Verification Record

| Check Command | Result | Scope & Details |
|---|---|---|
| `server/.venv/bin/pytest server/tests/test_quantum_qubo_qaoa_and_benchmarks.py -v` | **PASS (`4 passed` in `18.78s`)** | Ground-state MILP equivalence, repair, fixed-seed determinism, 1Q/2Q gate counts, heavy-hex depth, `compare_noisy=True`, `/qubo/preview`, `/qubo/run`, qubit limit 400 guard, `/benchmarks` CSV export. |
| `make verify` (`scripts/verify_all.py`) | **10/10 Local Gates PASS** (`5` external CLIs skipped) | Passed: 4-locale i18n (`939` keys each), Docker/K8s/Helm validation, `mypy app ml` (`160` files, 0 errors), full `pytest -q` (`68 passed in 83.04s`), OpenAPI export (`175` paths), audit chain integrity (`197` entries, intact), SQLite backup/restore, `tsc --noEmit`, `eslint .`, async load/IoT benchmark. Skipped (`not in PATH`): `docker`, `gitleaks`, `trivy`, `k6`, `lighthouse`. |
| `make gen-client` | **PASS** | Regenerated `frontend/src/lib/api/openapi.json` and `frontend/src/lib/api/schema.d.ts`. |
| `npm --prefix frontend run build` | **Cancelled after stalling (>2 min)** | Stalled inside Turbopack `Creating an optimized production build ...` on this host (`tsc --noEmit` and `eslint .` passed cleanly with 0 errors). |
