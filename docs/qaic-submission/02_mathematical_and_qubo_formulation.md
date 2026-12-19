# 02 — Mathematical, Classical MILP & Quantum QUBO/Ising Formulation

This specification documents the exact mathematical models implemented in `server/app/optimizer/classical_milp.py` (classical MILP/LP), `server/app/optimizer/quantum_qubo.py` (reduced QUBO + feasibility repair), and `server/app/optimizer/qaoa_runner.py` (Ising mapping + QAOA circuit).

---

## 1. Full Production Classical Model (HiGHS MILP / LP)

### Sets & Decision Variables
- Sources $s \in \mathcal{S}$, directed canal edges $e \in \mathcal{E}$, villages $v \in \mathcal{V}$, periods $t \in \mathcal{T}$, priority classes $k \in \{\text{drinking}, \text{non\_ag}, \text{agriculture}\}$.
- $x_{e,t} \ge 0$: edge flow ($\text{m}^3$); $a_{v,k,t} \ge 0$: delivered volume; $u_{v,k,t} \ge 0$: unmet deficit; $r_{s,t}, S_{s,t}$: reservoir release & end-of-period storage; $z_{e,t} \in \{0,1\}$: optional binary warabandi canal-rotation gate variable.

### Core Physical & Legal Constraints
1. **Node & Conveyance Mass Balance:** $a_{v,t} = \sum_{e \in \delta^-(v)} (1 - \ell_e) x_{e,t}$ where $\ell_e \in [0, 0.5]$ is the edge conveyance loss fraction.
2. **Canal Capacity & Rotation Bounds:** $C^{\min}_e z_{e,t} \le x_{e,t} \le C^{\max}_e z_{e,t}$.
3. **Reservoir Storage Dynamics:** $S_{s,t} = S_{s,t-1} + I_{s,t} - r_{s,t} - E_{s,t}$, subject to $S^{\text{dead}}_s \le S_{s,t} \le S^{\text{full}}_s$ and end-of-horizon carryover floor $S_{s,T} \ge S^{\text{carry}}_s$.
4. **Priority Tier & Statutory Limits:** Hard/high-penalty drinking reserve satisfaction, tribunal awards, minimum environmental flow $x_{e,t} \ge F^{\text{env}}_e$.

### Multi-Objective & Equity Formulations (`server/app/optimizer/fairness.py`)
Let village deficit ratio be $d_v = \frac{\sum_t u_{v,\text{ag},t}}{\sum_t D_{v,\text{ag},t}}$. Q-WATER AP implements and exposes four selectable fairness criteria:
- **Max–Min Fairness:** minimize $\max_v d_v$
- **Head–Tail Disparity:** minimize $\bar{d}_{\text{tail}} - \bar{d}_{\text{head}}$
- **Gini Coefficient:** $G = \frac{\sum_{i,j} |s_i - s_j|}{2 N \sum_i s_i}$ on satisfaction ratios $s_v = 1 - d_v$
- **Proportional Fair / Balanced:** weighted deficit sum plus deviation across reaches.

---

## 2. Reduced-Instance QUBO Formulation (`server/app/optimizer/quantum_qubo.py`)

For classical quantum simulation (`MAX_QAOA_QUBITS = 24`), a district instance is reduced to $N_v \in [2, 10]$ representative head/middle/tail villages, $L \in [2, 4]$ discrete satisfaction tiers $f_l \in (0, 1]$ (e.g. $\{0.5, 1.0\}$ or $\{0.35, 0.70, 1.0\}$), and $T \in \{1, 2\}$ periods. Demands and period supply budgets $B_t$ are quantized onto integer unit grid $\Delta$ (`supply_units[t]`, `village_level_units[v][t][l]`).

### Binary Decision Variables & Qubit Scaling
1. **Allocation One-Hot Qubits ($N_{\text{alloc}} = N_v \cdot T \cdot L$):**
   $$q_{v,t,l} \in \{0, 1\} \quad \text{(equals 1 iff village } v \text{ in period } t \text{ receives tier } f_l\text{)}$$
2. **Supply-Slack Binary Qubits ($N_{\text{slack}} = T \cdot \lceil \log_2(B_t + 1) \rceil$):**
   $$s_{t,k} \in \{0, 1\} \quad \text{with binary power weights } 2^k \text{ to encode } \sum_{v,l} u_{v,t,l} q_{v,t,l} \le B_t$$
Total qubit count is $n = N_v T L + \sum_{t=1}^T \lceil \log_2(B_t + 1) \rceil$. Typical test sizes: `(3V, 2L, 1T)` $= 9$ qubits; `(4V, 2L, 1T)` $= 12$ qubits; `(4V, 3L, 1T)` $= 16$ qubits; `(5V, 2L, 1T)` $= 14\text{–}15$ qubits.

### Exact QUBO Hamiltonian Components
The quadratic matrix $Q \in \mathbb{R}^{n \times n}$ and scalar offset $C_0$ assemble three terms matching the source code line-for-line:

1. **Weighted Deficit + Conveyance Loss + Reach Priority (Linear Diagonal):**
   $$H_{\text{lin}} = \sum_{v,t,l} \left[ \rho_v w_{v,t} (1 - f_l) + \gamma_{\text{loss}} w_{v,t} \frac{\ell_v}{1 - \ell_v} f_l \right] q_{v,t,l}$$
   where $w_{v,t} = D_{v,t} / \sum_{v',t'} D_{v',t'}$, $\rho_v \in \{1.0 \text{ (head)},\; 1.05 \text{ (middle)},\; 1.25 \text{ (tail)}\}$, and default $\gamma_{\text{loss}} = 0.08$.
2. **Quadratic Pairwise Equity Variance (Off-Diagonal Couplings):**
   $$H_{\text{fair}} = \frac{\gamma_{\text{fair}}}{N_v} \sum_{t=1}^T \sum_{v_1 < v_2} \sum_{l_1, l_2} \left((1 - f_{l_1}) - (1 - f_{l_2})\right)^2 q_{v_1,t,l_1} q_{v_2,t,l_2}$$
   with default $\gamma_{\text{fair}} = 0.45$ (user-editable in the UI & API).
3. **Hard Constraint Penalty Terms:**
   Setting $S_{\text{obj}} = \max(2.0, \sum |Q_{\text{obj}}|)$, penalty scales $\lambda_{\text{onehot}} = 4.0 S_{\text{obj}}$ and $\lambda_{\text{supply}} = 2.5 S_{\text{obj}}$ enforce:
   $$H_{\text{onehot}} = \lambda_{\text{onehot}} \sum_{v,t} \left(\sum_{l=1}^L q_{v,t,l} - 1\right)^2$$
   $$H_{\text{supply}} = \lambda_{\text{supply}} \sum_{t=1}^T \left(\sum_{v,l} u_{v,t,l} q_{v,t,l} + \sum_{k} 2^k s_{t,k} - B_t\right)^2$$

> **Exact Ground-State Equivalence:** Automated tests (`test_qubo_ground_state_matches_exact_discrete_milp`) verify via exhaustive $2^n$ brute-force enumeration that the QUBO minimum achieves zero constraint-penalty residue and matches the exact `HiGHS` discrete MILP objective within $10^{-5}$.

---

## 3. Ising Cost Hamiltonian & QAOA Ansatz (`server/app/optimizer/qaoa_runner.py`)

Substituting $x_i = \frac{1 - Z_i}{2}$ into $x^T Q x + C_0$ produces the diagonal Ising cost operator:
$$\hat{H}_C = c_{\text{shift}} I + \sum_{i=0}^{n-1} h_i Z_i + \sum_{0 \le i < j < n} J_{ij} Z_i Z_j$$
encoded in Qiskit's little-endian `SparsePauliOp` convention (`chars[n - 1 - i] = "Z"`):
- Each diagonal entry adds $0.5 Q_{ii}$ to $c_{\text{shift}}$ and $-0.5 Q_{ii}$ to $h_i$.
- Each symmetric off-diagonal pair $c_{ij} = Q_{ij} + Q_{ji}$ adds $0.25 c_{ij}$ to $c_{\text{shift}}$, $-0.25 c_{ij}$ to $h_i$ and $h_j$, and $+0.25 c_{ij}$ to $J_{ij}$.

### Parameterized QAOA Circuit
Starting from uniform superposition $|+\rangle^{\otimes n} = H^{\otimes n}|0\rangle^{\otimes n}$, $p$ alternating unitaries evolve under $\hat{H}_C$ and the transverse-field mixer $\hat{H}_M = \sum_{i=0}^{n-1} X_i$:
$$|\psi(\vec{\gamma}, \vec{\beta})\rangle = \prod_{r=1}^{p} e^{-i \beta_r \hat{H}_M} e^{-i \gamma_r \hat{H}_C} |+\rangle^{\otimes n}$$
Classical outer optimizers (`COBYLA` or `SPSA`, fixed random seeds) minimize $\langle \psi(\vec{\gamma}, \vec{\beta}) | \hat{H}_C | \psi(\vec{\gamma}, \vec{\beta})\rangle$. Measured bitstrings are evaluated both **raw** (checking exact one-hot + supply compliance) and **post-repair** via `decode_and_repair_bitstring()`, which greedily steps down infeasible head-first allocations to restore 100% physical supply feasibility without hidden constraint relaxation.
