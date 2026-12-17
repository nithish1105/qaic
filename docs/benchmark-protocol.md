# Q-WATER AP — Empirical Solver Benchmark Protocol

## Objective
Quantify runtime, global optimality gap, feasibility before/after constraint repair, and scaling across exact classical optimization, heuristics, and simulated variational quantum optimization on discrete reduced irrigation allocation instances.

## Solvers Compared (`server/app/optimizer/benchmark.py`)
Every solver evaluates **the exact same reduced instance** (`ReducedQuantumProblem`) and **the exact same objective function** (`evaluate_true_discrete_objective` without artificial constraint penalty inflation):

| Solver Key | Algorithm & Role | Global Guarantee |
| :--- | :--- | :--- |
| `MILP_HiGHS` | `highspy` Branch-and-Cut MILP with linearized pairwise equity (`solve_discrete_milp_exact`) | Proven Global Optimum (`0.00%` gap) |
| `BruteForce_QUBO` | Exhaustive $2^N$ bitstring scan (`<= 16` qubits) verifying QUBO penalty exactness | Exact Verification Baseline |
| `QAOA_Sim_p{p}` | Qiskit `QAOA` on `StatevectorSampler` (`COBYLA`, deterministic `seed`, post-repair) | Heuristic Simulator (Non-exact) |
| `Simulated_Annealing` | Classical QUBO Metropolis-Hastings annealing (`sweeps=600`, post-repair) | Heuristic Baseline |
| `Greedy_Baseline` | Head-first proportional allocation heuristic (`solve_discrete_greedy`) | Baseline Unfair Heuristic |

## Metrics Recorded (`optimizer_benchmarks` table & CSV Export)
- `n_villages`, `n_levels`, `n_periods`, `n_qubits`, `circuit_depth`
- `seed`, `objective_value`, `optimality_gap_pct` (relative to `MILP_HiGHS`), `feasibility_rate` (raw feasible fraction), `runtime_ms`, `n_evals`
- Reproducible multi-size, multi-seed sweeps can be triggered via `POST /api/v1/optimizer/benchmarks` and exported via `GET /api/v1/optimizer/benchmarks?format=csv`.

## Empirical Takeaway
Across tested simulator dimensions, `MILP_HiGHS` achieves exact global optimality (`0.00%` gap) orders of magnitude faster than simulated QAOA while scaling to full multi-period district canal graphs (`48+` villages with reservoir dynamics, legal rules, and dual shadow prices). Simulated QAOA incurs finite optimality gaps and raw constraint violations requiring repair, reinforcing why `MILP_HiGHS` is the production engine.
