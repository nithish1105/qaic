# Q-WATER AP — QUBO Formulation, QAOA Simulator & Feasibility Repair

> **Honest Research Boundary**: The Quantum Track in `Q-WATER AP` is an **experimental research module** executed on classical Qiskit simulators (`StatevectorSampler` and `AerSamplerV2`) on small reduced instances (`<= max_qaoa_qubits`, default `24` qubits). It is benchmarked side-by-side against exact global `HiGHS` MILP and demonstrates **no quantum advantage**. Production allocation recommendations rely exclusively on the classical HiGHS MILP/LP engine.

## 1. Instance Reduction (`build_reduced_problem`)
To fit inside classical quantum simulator limits, a full district network (`~48` villages × `4` weeks) is reduced to:
- `n_villages` representative head/middle/tail villages (`2..10`)
- `n_levels` discrete demand satisfaction levels per village/period (e.g., `2` levels `[0.5, 1.0]`, `3` levels `[0.35, 0.70, 1.0]`, or `4` levels `[0.0, 0.50, 0.75, 1.0]`)
- `n_periods` discrete periods (`1..2`)
- Path-loss rates `loss_rates[v]` and a discretized supply budget `supply_units[t]` parameterized by `supply_ratio` (`0.72` by default).

## 2. QUBO Matrix Assembly (`build_allocation_qubo`)
Implemented in `server/app/optimizer/quantum_qubo.py` (no black-box auto-converter for problem constraints):

1. **One-hot allocation variables** $q_{v,t,l} \in \{0, 1\}$ selecting discrete fraction $f_l$:
   $$H_{\text{onehot}} = \lambda_{\text{onehot}} \sum_{v, t} \left(\sum_{l} q_{v,t,l} - 1\right)^2$$
2. **Binary slack variables** $s_{t,k} \in \{0, 1\}$ with weights $w_k = 2^k$ converting the period supply inequality $\sum_{v,l} u_{v,t,l} q_{v,t,l} \le B_t$ into a quadratic equality penalty:
   $$H_{\text{supply}} = \lambda_{\text{supply}} \sum_t \left(\sum_{v,l} u_{v,t,l} q_{v,t,l} + \sum_k 2^k s_{t,k} - B_t\right)^2$$
3. **Normalized objective + pairwise equity variance**:
   $$H_{\text{obj}} = \sum_{v,t,l} \left(r_v w_{v,t}(1 - f_l) + \gamma_{\text{loss}} w_{v,t} \ell_v f_l\right) q_{v,t,l} + \frac{\gamma_{\text{fair}}}{N} \sum_{t, v_1 < v_2, l_1, l_2} ((1 - f_{l_1}) - (1 - f_{l_2}))^2 q_{v_1,t,l_1} q_{v_2,t,l_2}$$

Penalty weights $\lambda_{\text{onehot}}$ and $\lambda_{\text{supply}}$ are scaled cleanly above the maximum objective magnitude so every feasible discrete solution has zero penalty and the QUBO ground state coincides with the global discrete MILP optimum (verified exhaustively in `tests/test_quantum_qubo_qaoa_and_benchmarks.py`).

## 3. Ising Transformation & QAOA Simulation (`qaoa_runner.py`)
`qubo_to_ising_op` maps $x_i = (1 - Z_i)/2$ into a Qiskit `SparsePauliOp` using Qiskit's little-endian Pauli string convention (`chars[n - 1 - i] = "Z"`). `QAOA` runs with:
- Circuit depth `reps = p_depth` (`1..5`)
- Classical outer loop (`COBYLA` or `SPSA`)
- Explicit primitive gate transpilation (`basis_gates=["rx", "ry", "rz", "h", "x", "cx", "rzz", "cp"]` for `StatevectorSampler`, and `backend=AerSimulator()` for `AerSamplerV2`)
- Optional Aer depolarizing gate noise (`NoiseModel` with `0.008` 1Q and `0.025` 2Q error across all simulator basis gates)
- Native gate-count profiling (`analyze_circuit_gates_and_routing`: logical `rz`/`sx`/`x`/`cx` counts plus IBM heavy-hex `CouplingMap.from_heavy_hex` routed depth and inserted `SWAP` overhead)
- Side-by-side Ideal vs. Noisy simulation delta tracking (`compare_noisy=True`).

## 4. Constraint Repair & Feasibility Accounting (`decode_and_repair_bitstring`)
Raw variational samples can violate one-hot or supply constraints. We measure and report **both**:
1. **Raw feasibility rate**: fraction of sampled probability mass satisfying one-hot and supply constraints prior to repair.
2. **Repaired feasibility rate**: post-repair valid bitstring mass after deterministic repair (picking valid active bit per `(v, t)` and stepping down head-first / highest-level allocations until $\le B_t$).

## 5. Hardware Provider Guard (`QuantumHardwareProvider`)
External quantum hardware execution is disabled by default (`ENABLE_QUANTUM_HARDWARE_PROVIDER=false`) and always disabled in `staging`/`production`. No credentials are required or shipped.
