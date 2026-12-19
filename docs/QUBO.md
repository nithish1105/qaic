> **Superseded Historical Note:** This document describes an earlier 20-qubit / `QuadraticProgram.to_ising()` prototype formulation. The authoritative current implementation in `server/app/optimizer/quantum_qubo.py` and `server/app/optimizer/qaoa_runner.py` uses a self-written symmetric QUBO matrix (`24`-qubit default cap `MAX_QAOA_QUBITS=24`), explicit Ising transformation via `qubo_to_ising_op()`, native `1Q`/`2Q` + heavy-hex SWAP profiling, and deterministic feasibility repair. See [qubo-qaoa.md](./qubo-qaoa.md) and [qaic-submission/02_mathematical_and_qubo_formulation.md](./qaic-submission/02_mathematical_and_qubo_formulation.md).

# QUBO formulation and simulator limits (Historical Prototype Note)

## Variables

For each connected village `i`, each physically connected source route `r`, and tier `k ∈ {0, 0.5, 1}`, define binary `x[i,r,k]`. Each village must select exactly one route and tier:

`Σ(r,k) x[i,r,k] = 1`.

The delivered allocation is `a[i] = d[i] Σ(r,k) f[k] x[i,r,k]`, where `d[i]` is period demand and `f[k]` is the selected tier. An unconnected village has no route variables and receives zero.

## Objective

Minimize weighted shortage plus pairwise satisfaction disparity. Since total demand is fixed, minimizing shortage is equivalent to maximizing `Σ(i) w[i] a[i]`:

`E = -Σ(i) w[i] a[i] + λ Σ(i<j) (a[i]/d[i] - a[j]/d[j])²`.

The implementation uses `λ = 0.3` for the pairwise satisfaction term. The classical LP uses a continuous maximum-spread variable and a separately configured MCM-equivalent fairness weight. These weights are research parameters and need sensitivity analysis before operational use.

## Physical constraints

The source budget is storage minus the minimum, drinking-water, and environmental reserves, capped by the release limit:

`Σ(i,r from s,k) a[i] / η[r] ≤ B[s]`.

Optimization runs may apply a configured availability factor `α ∈ [0,1]`, so `B_scenario[s] = α B[s]`. It scales only the releasable budget after reserves and release limits; it is a user-selected sensitivity scenario, not a rainfall or inflow forecast.

For canal edge `e`, flow at the entrance to that edge accounts for losses on the remainder of its route:

`Σ(i,r containing e,k) a[i] / η[r,e→i] ≤ C[e]`.

`η` is the product of `1 - loss_fraction` on the named route section. Routes are directed. Inter-basin routes are included only when a transfer scenario is enabled and remain limited by the Godavari source budget and every shared transfer/canal edge.

Qiskit Optimization's inequality converter requires integer constraint coefficients. The implementation conservatively converts flow coefficients and right-hand sides to integer milli-MCM units (`1 MCM = 1,000 units`), rounding flow coefficients upward and capacity downward. This avoids accidentally relaxing a physical constraint. A source or edge inequality is omitted only when the maximum possible use from the selected binary choices is already below its capacity.

## QUBO penalties and Ising form

The API accepts a configurable positive penalty weight `P` (default 100). Qiskit Optimization converts the one-hot equalities and active linear capacity inequalities to a penalized QUBO, introducing binary slack variables for inequalities. The QUBO energy is `E_QUBO(x) = E(x) + P Σ_j g_j(x,s_j)²`, where `g_j = 0` is the equality after adding slack bits. Too-small `P` can make infeasible states attractive; excessively large `P` can degrade the variational search. The run stores the selected penalty and converted QUBO/Ising representation.

Binary variables map to Pauli-Z variables as `x_i = (1 - Z_i)/2`. Substitution gives the Ising Hamiltonian `H = c + Σ_i h_i Z_i + Σ_(i<j) J_ij Z_i Z_j`; `QuadraticProgram.to_ising()` is called after constraint conversion.

## Interpretation limits

- QAOA is run with Qiskit's `StatevectorSampler`: it is a quantum circuit simulation, not a QPU result.
- The encoding allows only 0%, 50%, or 100% demand tiers and one source route per village. It cannot split one village across multiple sources.
- Statevector execution is capped at 20 qubits after slack variables. A real district or statewide problem requires decomposition, a hybrid solver, and capacity-aware hardware evaluation.
- Solver feasibility is checked independently against source and edge capacities before results are displayed. An infeasible QAOA candidate is not a recommendation.
- No quantum advantage is claimed. Compare against the classical LP using the same inputs, objective priorities, and constraints.
- Dam releases, canal gate changes, and operational messages are outside the API.
