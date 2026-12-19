# 07 — Level 3 Hardware Readiness & Physical QPU Execution Pathway

> **Current Execution Level:** **Level 2 Verified (Classical Qiskit Simulators Only)**  
> **Hardware Switch Status:** `ENABLE_QUANTUM_HARDWARE_PROVIDER=false` (`staging` and `production` hard-blocked by `QuantumHardwareProvider.check_available()`). No real quantum hardware jobs have been executed in this prototype.

---

## 1. Honest Assessment of Current Circuit Resource Demands

Although our QUBO problems fit cleanly within the 24-qubit simulator cap (`9–16` qubits for representative 3–5 village sub-instances), inspecting physical gate counts and topology routing highlights the **NISQ feasibility gap** that prevents naive direct execution on current noisy hardware without circuit engineering:

| Resource Dimension | Logical All-to-All (`[rz, sx, x, cx]`) | Heavy-Hex Coupling Topology (`CouplingMap.from_heavy_hex`) | Implication for NISQ QPU |
|---|---|---|---|
| **Qubit Connectivity** | Assumed all-to-all $Z_i Z_j$ couplings | Heavy-hex lattice (node degree $\le 3$: qubits connect to only 2 or 3 neighbors) | The supply penalty $(\sum u_{v,l} q_{v,l} + \sum 2^k s_k - B_t)^2$ creates a near-complete bipartite clique, forcing extensive **SWAP chains** |
| **Circuit Depth Scaling** | $\mathcal{O}(n \cdot p)$ parallelized layers | Measured **`7.0×–8.7×` depth inflation** (`2.2×–2.3×` CX gates) once heavy-hex SWAP routing inserts 3-CNOT SWAP gates per non-adjacent interaction | Deep circuits exceed coherence budgets at larger $n$ or $p \ge 2$ |
| **Two-Qubit Gate Fidelity Sensitivity** | Depolarizing 2Q error $\epsilon_{2Q} \approx 2.5\%$ (conservative NISQ benchmark; IBM Eagle/Heron median ECR/CZ error $\approx 0.3\%\text{–}1.0\%$) | Hundreds of routed `CX` gates cause total circuit success fidelity $(1 - \epsilon_{2Q})^{N_{2Q}}$ to decay rapidly toward uniform bitstring noise | Post-measurement classical **feasibility repair** (`decode_and_repair_bitstring`) rescues constraint satisfaction cleanly, while QAOA bitstring selection degrades smoothly toward random uniform sampling |

---

## 2. Coherence & Error-Budget Bounds for Real Hardware Migration

On superconducting heavy-hex processors (e.g., IBM Quantum `ibm_brisbane` / `ibm_kyoto` / `ibm_fez` family):
- **Single-Qubit Gate Error:** $\sim 2\text{–}5 \times 10^{-4}$ (well within budget for $100\text{–}300$ 1Q gates).
- **Two-Qubit Gate Error ($\epsilon_{2Q}$):** $\sim 3 \times 10^{-3}$ (Heron) to $\sim 9 \times 10^{-3}$ (Eagle). Roughly maintaining circuit survival $e^{-N_{2Q} \cdot \epsilon_{2Q}} \gtrsim 0.2$ requires **$N_{2Q,\text{routed}} \lesssim 150\text{–}350$ two-qubit gates** without error mitigation.
- **Coherence ($T_1, T_2$ vs. Gate Time):** With typical 2Q gate duration $\sim 60\text{–}660\text{ ns}$ and $T_2 \sim 100\text{–}200\;\mu\text{s}$, routed depth below $\sim 150\text{–}250$ fits comfortably within single-shot $T_2$ limits, whereas `p >= 2` densely packed 16-qubit QUBOs push routed depth above `300+` layers.

**Practical Sub-Instance Target for Level 3 Pilot:**  
A **$3$-village $\times 2$-level $\times 1$-period ($9$-qubit) instance at $p = 1$** keeps routed heavy-hex `CX` count around `~150–160` and depth `~150`, making it the realistic candidate for an educational/Level 3 QPU smoke test, **provided** QUBO sparsification and error mitigation are applied.

---

## 3. Concrete Architecture & Circuit Techniques Required for Level 3 Execution

### A. Provider Integration Architecture (`qiskit-ibm-runtime` Adapter Behind `QuantumHardwareProvider`)
`QuantumHardwareProvider.check_available()` already isolates external provider checks behind env flags (`ENABLE_QUANTUM_HARDWARE_PROVIDER`, `QUANTUM_HARDWARE_TOKEN`, `QUANTUM_HARDWARE_BACKEND`). Upgrading from stub to explicit opt-in Level 3 sandbox execution requires:
1. Replacing `StatevectorSampler` with `qiskit_ibm_runtime.SamplerV2(mode=backend)` inside a dedicated `QiskitRuntimeService` session only when `app_env == "local"` or an explicitly whitelisted research environment is active.
2. Enforcing strict hard cost & qubit guards (`qubits <= MAX_HARDWARE_QUBITS`, max `shots <= 2048`, max `job_timeout_s`) plus audit-logged administrator sign-off before queuing any external hardware job.
3. Asynchronous job polling via the existing Redis/worker queue so QPU queue wait times never block API requests.

### B. QUBO & Ansatz Engineering to Cut Routed 2Q Gate Depth by >50%
Before running on physical hardware, three established circuit optimizations should replace the unconstrained slack encoding:
1. **XY-Mixer / Dicke-State Constrained Mixers:** Instead of encoding one-hot village constraints via quadratic penalties $\lambda_{\text{onehot}}(\sum_l q_{v,t,l} - 1)^2$ (which add heavy all-to-all couplings and flatten the energy landscape), prepare one-hot states directly and evolve within the feasible subspace using particle-preserving $XY$ SWAP mixers ($X_i X_j + Y_i Y_j$) per village.
2. **Threshold / Unbalanced Penalization for Supply Inequality:** Instead of introducing $O(\log_2 B_t)$ binary slack qubits (whose $2^k$-weighted cross-terms dominate the QUBO density matrix and add $3\text{–}5$ fully-connected slack qubits), replace exact slack equality with smooth asymmetric quadratic penalty approximations or augmented Lagrangian terms — cutting a $4\text{V} \times 2\text{L}$ instance from **$12$ qubits down to $8$ qubits** and eliminating slack cliques.
3. **Coefficient Truncation / Commuting-Term Ordering:** Drop small $|J_{ij}| < \tau$ tail Ising couplings prior to transpilation (`QUBO` sparsification) and apply SWAP-aware Pauli scheduling (`optimization_level=3`, Pauli network synthesis).

### C. Hardware Error Suppression & Mitigation Pipeline
With `qiskit-ibm-runtime` `SamplerV2` / `EstimatorV2`, enable:
- **Dynamical Decoupling (XY4 / XX sequences):** suppress idle-qubit $T_2$ dephasing on sparse heavy-hex waiting intervals.
- **Pauli Twirling + Twirled Readout Extinction (TREX):** convert coherent $CX$/$ECR$ over-rotations into unbiased stochastic noise and correct readout bit-flip asymmetry.
- **Zero-Noise Extrapolation (ZNE):** scale 2Q noise factors `[1, 3]` on variational energy evaluations $\langle \hat{H}_C \rangle$ during low-$p$ parameter optimization.

### D. Basin Decomposition Strategy for District Scale
Because full Andhra Pradesh districts contain $48\text{–}400+$ villages, Q-WATER AP would decompose canal networks at **distributary sub-branch granularity** ($3\text{–}5$ tail/middle clusters per branch) solved iteratively inside a **classical Benders / ADMM outer coordination loop**:
- **Outer Classical Coordinator (`HiGHS` LP):** allocates trunk canal budgets across sub-branches cleanly using continuous flows and hard legal/tribunal/reservoir constraints.
- **Optional Inner Combinatorial Sub-Problem:** dispatches discrete warabandi/ration sub-blocks ($\le 12$ qubits each), followed by deterministic `decode_and_repair_bitstring` verification.
- Even under full decomposition, classical `HiGHS` MILP retains strict production authority unless empirical QPU utility is rigorously demonstrated.
