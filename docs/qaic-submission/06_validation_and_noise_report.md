# 06 — Empirical Simulator Validation, Gate/SWAP Profile & Noise Impact Report

> **Verification Scope:** Executed locally with `qiskit==2.6.3`, `qiskit-aer==0.18.4`, `qiskit-algorithms==0.4.0`, `qiskit-optimization==0.7.0`, `highspy==1.16.1`, and `numpy==2.5.5`. All quantum runs executed on classical simulators (`StatevectorSampler` and noisy `AerSamplerV2`; `ENABLE_QUANTUM_HARDWARE_PROVIDER=false`). Reproducible via [`../../notebooks/QWATER_AP_QAOA_Colab.ipynb`](../../notebooks/QWATER_AP_QAOA_Colab.ipynb).

---

## 1. Exact QUBO vs. MILP Ground-State Alignment (Phase 2/4 Equivalence)

On the canonical 4-village Krishna Delta sub-network (`[589701, 589702, 589703, 589704]` across head, middle, middle, tail reaches; total demand $615{,}000\;\text{m}^3$; $72\%$ supply factor $\implies 526{,}357\;\text{m}^3$ budget; $n_{\text{levels}}=2$, $n_{\text{periods}}=1$, `fairness_weight=0.45`, `loss_weight=0.08`):

| Metric / Solver | Observed Value | Notes |
|---|---|---|
| **QUBO Matrix Dimensions** | $12 \times 12$ ($8$ alloc + $4$ slack qubits), $100.0\%$ upper-triangular density | $\lambda_{\text{onehot}} = 8.00$, $\lambda_{\text{supply}} = 5.00$ |
| **Ising Cost Hamiltonian** | $12$ linear $Z_i$ + $66$ quadratic $Z_i Z_j$ ($78$ Pauli terms, offset $498.87$) | Converted via `qubo_to_ising_op()` |
| **Exact Discrete HiGHS MILP** | **Objective `0.384733`** (runtime `5.53 ms`, chosen level indices `[1, 0, 0, 1]`) | Proven global optimum |
| **Exhaustive $2^{12}$ Brute-Force QUBO** | **Objective `0.384733`** (`raw_energy=0.384700`, `raw_feasible=True`) | Zero penalty residue; exact match to MILP |
| **Greedy Heuristic** | Objective `0.446696` (`+16.11%` gap above MILP) | Suboptimal reach-unaware proportional heuristic |
| **Simulated Annealing (`700` sweeps)** | Objective `0.557548` (`+44.92%` gap above MILP) | Penalty barriers trap single-bit flips |

---

## 2. Variational Circuit Resource & Heavy-Hex Topology Routing Analysis (`p = 2` vs `p = 1`)

Using Qiskit transpilation (`analyze_circuit_gates_and_routing()` in `server/app/optimizer/qaoa_runner.py`), we measure both unrouted native gate counts (`rz`, `sx`, `x`, `cx`) and heavy-hex hardware-constrained routing (`CouplingMap.from_heavy_hex(3)`, 19 qubits):

| Configuration | Qubits | `p` | Logical Depth | 1Q Gates | 2Q (`cx`) Gates | Total Native Gates | Heavy-Hex Routed Depth | Inserted `SWAP`s | Heavy-Hex Routed `cx`s |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| `3V × 2L × 1T` | 9 | 1 | 19 | 108 | 72 | 180 | 153 (`8.1×`) | 28 | 156 (`2.2×`) |
| `4V × 2L × 1T` | 12 | 1 | 25 | 162 | 132 | 294 | 174 (`7.0×`) | 61 | 287 (`2.2×`) |
| `5V × 2L × 1T` | 14 | 1 | 29 | 203 | 182 | 385 | 237 (`8.2×`) | 77 | 399 (`2.2×`) |
| `4V × 3L × 1T` | 16 | 1 | 33 | 248 | 240 | 488 | 238 (`7.2×`) | 114 | 544 (`2.3×`) |
| `4V × 2L × 1T` | **12** | **2** | **39** | **288** (`228 rz + 60 sx`) | **264** (`cx`) | **552** | **340** (`8.7×`) | **117** | **571** (`2.2×`) |

**Key Topological Finding:** Because the quadratic supply-capacity penalty couples every village allocation qubit to every binary slack qubit, mapping onto a degree $\le 3$ superconducting heavy-hex coupling map more than **doubles `cx` gate counts (`2.2×–2.3×`)** and inflates circuit depth by **`7.0×–8.7×`**.

---

## 3. Ideal Statevector vs. Noisy Aer Comparison (`12` Qubits, `p = 2`, `COBYLA`, `seed = 42`)

We compare exact `StatevectorSampler` against `AerSamplerV2` (`512` shots) injected with depolarizing gate noise (`0.8%` 1-qubit error on single-qubit basis gates, `2.5%` 2-qubit error on `cx`/`rzz`/`cz`/`cp`/`ecr`):

| Comparison Metric | Ideal (`StatevectorSampler`) | Noisy (`AerSamplerV2` Depolarizing) | Measured Delta |
|---|---:|---:|---:|
| **Mean Sampled QUBO Energy $\langle \hat{H}_C \rangle$** | `226.2973` | `347.0256` | **`+120.7283` (`+53.3%` energy shift)** |
| **Raw Constraint Feasibility (Pre-Repair)** | `23.83%` | `3.12%` | **`-20.71` percentage-point drop** |
| **Top Bitstring Concentration** | `000001010101` (`1.76%`) | `000011101001` (`0.59%`) | Flattened toward uniform distribution |
| **Post-Repair Feasibility Rate** | `100.0%` | `100.0%` | Deterministic repair restores full validity |
| **Best Repaired Objective (vs. MILP `0.384733`)** | `0.384733` (`0.00%` gap) | `0.384733` (`0.00%` gap) | Repair + multi-shot sampling preserves optimum at 12Q |

**Honest Noise Takeaway:** Across $264$ logical 2-qubit gates, depolarizing gate errors degrade variational expectation energy by `+120.73` and cut valid pre-repair bitstring frequency nearly **$8\times$ (`23.8%` $\to$ `3.1%`)**. Post-repair optimality still reaches `0.00%` at $12$ qubits because $512$ repaired draws explore nearby valid allocations, demonstrating both why classical feasibility repair is essential and why noisy raw QAOA output cannot be used unvalidated.

---

## 4. Classical vs. Quantum Multi-Size Scaling Summary (`p = 1`, `seed = 42`)

| Instance | Qubits | Exact MILP (ms) | QAOA Sim (ms) | Speed Ratio (QAOA / MILP) | QAOA Repaired Gap | SA Gap | Greedy Gap | Raw Feas. | Repaired Feas. |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| `3V × 2L × 1T` | 9 | `1.27` | `172.13` | `135.5×` slower | `0.00%` | `74.87%` | `0.00%` | `16.0%` | `100.0%` |
| `4V × 2L × 1T` | 12 | `6.81` | `492.70` | `72.3×` slower | `0.00%` | `44.12%` | `15.81%` | `3.1%` | `100.0%` |
| `5V × 2L × 1T` | 14 | `11.53` | `1526.37` | `132.4×` slower | `0.00%` | `41.41%` | `0.00%` | `3.5%` | `100.0%` |
| `4V × 3L × 1T` | 16 | `13.81` | `6811.98` | `493.3×` slower | `0.00%` | `41.67%` | `36.55%` | `0.0%` | `100.0%` |

*(For `3V × 2L × 1T` and `4V × 2L × 1T`, `AerSamplerV2` noisy sweeps at `p=1` also reached `0.00%` post-repair gap after `decode_and_repair_bitstring()`. `4V × 3L × 1T` at `16` qubits executed in ideal statevector mode because 16-qubit noisy Kraus density simulation exceeds interactive runtime thresholds.)*

---

## 5. Honest Verdict & Production Limitations

1. **Exact Classical Dominance:** On every tested sub-instance ($9\text{–}16$ qubits), `HiGHS` exact MILP solves to global optimum in **`1.27–13.81 ms`** (`72×` to `493×` faster than simulated QAOA) and scales seamlessly to full 48+ village districts with continuous canal/reservoir dynamics.
2. **Pre-Repair Exponential Feasibility Decay:** Because binary slack bits expand the state space as $2^n$ while feasible one-hot states grow slower, raw QAOA feasibility falls to **`0.0%`** by `16` qubits (`4V × 3L`). Future hardware implementations should replace penalty slack encodings with constrained **$XY$-mixers** (`07_level3_hardware_pathway.md`).
3. **Operational Control Boundary:** Neither MILP nor QAOA issues physical commands to dams, barrages, or canal gates; outputs remain advisory until authorized human approval.
