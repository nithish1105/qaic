# Q-WATER AP — Mathematical Optimization Model (MILP / LP & Quantum Benchmark Formulation)

> **Operational Principle:** The classical Mixed-Integer / Linear Programming (MILP/LP) model defined below is the **primary allocation engine**. The QUBO/QAOA track operates solely on reduced discrete sub-instances on a simulator benchmarked against this MILP global optimum. **Outputs are recommendations only** and require immutable sign-off by a `water_admin`; no software component controls gates or dams.

---

## 1. Sets & Indices

- **Sources (Reservoirs / Barrages / Headworks):** $s \in \mathcal{S}$
- **Directed Network Nodes:** $i \in \mathcal{N}$ ($\mathcal{S} \subset \mathcal{N}$, villages $\mathcal{V} \subset \mathcal{N}$, intermediate regulators/junctions/outlets $\mathcal{N} \setminus (\mathcal{S} \cup \mathcal{V})$)
- **Reach Partition of Villages:** $\mathcal{V}_H$ (`head`), $\mathcal{V}_M$ (`middle`), $\mathcal{V}_T$ (`tail`), derived from Prompt 4 network path lengths
- **Active Directed Edges:** $e = (i, j) \in \mathcal{E}$ with edge conveyance loss $l_e \in [0, 1)$, lower bound $\underline{F}_{e,t}$ ($\text{m}^3/\text{period}$), and capacity $\bar{F}_{e,t}$ ($\text{m}^3/\text{period}$)
- **Inter-Basin Transfer Links:** $\ell = (s_1, s_2) \in \mathcal{L}$ with capacity $\bar{T}_{\ell,t}$ and transfer loss $\lambda_\ell \in [0, 1)$
- **Demand Priority Classes:** $k \in \{\text{drinking}, \text{livestock\_ind}, \text{approved\_request}, \text{irrigation}\}$
- **Time Periods:** $t \in \{1, \dots, T\}$ (weekly default, $\Delta t = 7\text{ days} = 604{,}800\text{ s}$; all internal quantities in SI $\text{m}^3$)
- **Hydrological Scenarios:** $\omega \in \{\text{dry}, \text{normal}, \text{wet}\}$ with weights $p_\omega$ ($[0.25, 0.50, 0.25]$)

---

## 2. Decision Variables

| Variable | Domain | Unit | Meaning |
| --- | --- | --- | --- |
| $x_{e,t,\omega}$ | $[0, \bar{F}_{e,t}]$ | $\text{m}^3$ | Water volume entering directed edge $e$ in period $t$, scenario $\omega$ |
| $z_{e,t}$ | $\{0, 1\}$ (optional) | binary | Warabandi canal rotation open/closed gate state on edge $e$ in period $t$ |
| $a_{v,k,t,\omega}$ | $\ge 0$ | $\text{m}^3$ | Volume delivered at village $v$ to priority class $k$ in period $t$ |
| $u_{v,k,t,\omega}$ | $\ge 0$ | $\text{m}^3$ | Unmet demand (deficit) for village $v$, class $k$, period $t$ |
| $r_{s,t,\omega}$ | $[0, r^{\max}_s \Delta t]$ | $\text{m}^3$ | Controlled release from reservoir/source $s$ in period $t$ |
| $S_{s,t,\omega}$ | $[S^{\text{dead}}_s, S^{\text{dead}}_s + S^{\text{live}}_s]$ | $\text{m}^3$ | Reservoir storage volume at end of period $t$ |
| $\tau_{\ell,t,\omega}$ | $[0, \bar{T}_{\ell,t}]$ | $\text{m}^3$ | Inter-basin transfer volume on link $\ell$ in period $t$ |
| $y_{\ell,t}$ | $\{0, 1\}$ (optional) | binary | Binary activation variable for inter-basin lift/link transfer |
| $M_\omega$ | $[0, 1]$ | ratio | Epigraph bound for max-min seasonal/weekly deficit ratio across villages |
| $\Delta^{\text{HT}}_\omega$ | $[0, 1]$ | ratio | Head-to-tail average deficit disparity |
| $\delta_{i,j}$ | $\ge 0$ | ratio | Pairwise absolute difference $|g_i - g_j|$ for exact linearized Gini calculation |

---

## 3. Physical, Priority, Legal & Uncertainty Constraints

### 3.1 Village Demand Balance & Priority Tiers
For every village $v \in \mathcal{V}$, class $k$, period $t$, scenario $\omega$:
$$a_{v,k,t,\omega} + u_{v,k,t,\omega} = D_{v,k,t,\omega}$$
where $D_{v,\text{drinking},t}$ comes from village population $\times$ LPCD norms, $D_{v,\text{livestock\_ind},t}$ from non-ag norms, $D_{v,\text{approved\_request},t}$ from administrator-approved `WaterRequest` petitions, and $D_{v,\text{irrigation},t,\omega}$ from the Prompt 5 FAO-56 physics demand engine (`field_demand_m3`).

Priority multipliers in shortage penalty satisfy:
$$W_{\text{drinking}} = 1000 \gg W_{\text{livestock\_ind}} = 25 > W_{\text{approved\_request}} = 3.0 > W_{\text{irrigation}} = 1.0$$

### 3.2 Directed Graph Flow Conservation with Conveyance Losses
Deliveries can only traverse physically connected edges of the validated Prompt 4 graph:
- **Source node balance ($i = s \in \mathcal{S}$):**
  $$\sum_{e \in \text{out}(s)} x_{e,t,\omega} = r_{s,t,\omega}$$
- **Junction / regulator / outlet node ($i \notin \mathcal{S} \cup \mathcal{V}$):**
  $$\sum_{e \in \text{in}(i)} (1 - l_e)\, x_{e,t,\omega} = \sum_{e \in \text{out}(i)} x_{e,t,\omega}$$
- **Village delivery node ($i = v \in \mathcal{V}$):**
  $$\sum_{e \in \text{in}(v)} (1 - l_e)\, x_{e,t,\omega} - \sum_{e \in \text{out}(v)} x_{e,t,\omega} = \sum_{k} a_{v,k,t,\omega}$$

### 3.3 Edge Bounds & Optional Warabandi Rotation
$$\underline{F}_{e,t} \cdot z_{e,t} \le x_{e,t,\omega} \le \bar{F}_{e,t} \cdot z_{e,t}$$
where $z_{e,t} = 1$ in continuous/non-rotational mode or $z_{e,t} \in \{0, 1\}$ when canal rotation is enabled.

### 3.4 Reservoir Dynamics & Carry-Over Security
$$S_{s,t,\omega} = S_{s,t-1,\omega} + I_{s,t,\omega} - r_{s,t,\omega} - E^{\text{evap}}_{s,t} + \sum_{\ell \in \text{in}(s)} (1 - \lambda_\ell)\, \tau_{\ell,t,\omega} - \sum_{\ell \in \text{out}(s)} \tau_{\ell,t,\omega}$$
with limits $S^{\text{dead}}_s \le S_{s,t,\omega} \le S^{\text{dead}}_s + S^{\text{live}}_s$ and end-of-horizon carry-over storage requirement:
$$S_{s,T,\omega} \ge S^{\text{dead}}_s + \alpha_{\text{carry}}\, S^{\text{live}}_s \qquad (\text{default } \alpha_{\text{carry}} = 0.15)$$

### 3.5 Prompt 4 Legal, Tribunal & Environmental Flow Constraints
Every active row in `legal_constraints` compiles into a hard constraint:
- `environmental_flow` on edge/node/basin: $x_{e,t,\omega} \ge L^{\text{env}}_{e,\text{period}}$
- `drinking_water_reserve` on reservoir/basin: $S_{s,t,\omega} \ge S^{\text{dead}}_s + L^{\text{drink}}_s$
- `tribunal_award` or `agreement` cumulative cap on transfer/basin/reservoir: $\sum_{t=1}^T \tau_{\ell,t,\omega} \le L^{\text{tribunal}}_\ell$ (or annual/period release cap).

### 3.6 Inter-Basin Transfer Protection
$$0 \le \tau_{\ell,t,\omega} \le \bar{T}_{\ell,t}\, y_{\ell,t}, \qquad S_{s_{\text{donor}},t,\omega} \ge S^{\text{dead}}_{s_{\text{donor}}} + 0.20\, S^{\text{live}}_{s_{\text{donor}}}$$

---

## 4. Selectable Fairness Formulations ($\Phi_{\text{fair}}$)

Let seasonal total demand be $D_v = \sum_{k,t} D_{v,k,t,\omega} > 0$, seasonal unmet deficit $U_v = \sum_{k,t} u_{v,k,t,\omega}$, deficit ratio $d_v = U_v / D_v$, and satisfaction ratio $g_v = 1 - d_v$:

1. **`max_min` (Rawlsian Minimax Equity):**
   $$\Phi_{\text{fair}} = M_\omega \quad \text{subject to} \quad d_{v,\omega} \le M_\omega \;\forall v \in \mathcal{V}$$
2. **`head_tail_gap` (Reach Disparity Equalization):**
   $$\Phi_{\text{fair}} = \Delta^{\text{HT}}_\omega \ge \bar{d}_T - \bar{d}_H, \quad \Delta^{\text{HT}}_\omega \ge \bar{d}_H - \bar{d}_T$$
3. **`gini` (Linearized Pairwise Satisfaction Gini):**
   $$\delta_{i,j} \ge g_i - g_j, \quad \delta_{i,j} \ge g_j - g_i, \quad \Phi_{\text{fair}} = \frac{1}{|\mathcal{V}|^2} \sum_{i < j} \delta_{i,j}$$
   (Exact Gini $G = \frac{\sum_{i<j}|g_i - g_j|}{|\mathcal{V}| \sum_i g_i}$ is computed and stored after optimization.)
4. **`proportional_fair` (Piecewise-Linear Concave Utility Surrogate):**
   Approximates $-\sum_v \ln(\epsilon + g_v)$ via a 4-segment concave piecewise-linear outer envelope (heavy penalty on satisfaction below 25%, 50%, 75%) solvable natively within MILP/LP.

---

## 5. Multi-Objective, Lexicographic Mode & Shadow Prices

Normalized objective for scenario $\omega$ (letting $\bar{D} = \max(1, \sum_{v,k,t} D_{v,k,t,\omega})$):
$$J_\omega = w_{\text{def}} \frac{\sum_{v,k,t} W_k u_{v,k,t,\omega}}{\bar{D}} + w_{\text{fair}}\, \Phi_{\text{fair},\omega} + w_{\text{loss}} \frac{\sum_{e,t} l_e x_{e,t,\omega}}{\bar{D}} - w_{\text{stor}} \frac{\sum_s (S_{s,T,\omega} - S^{\text{dead}}_s)}{\bar{D}} + w_{\text{trans}} \frac{\sum_{\ell,t} \tau_{\ell,t,\omega}}{\bar{D}}$$

- **Weighted mode**: Minimizes $J_\omega$ directly (or worst-case minimax $\min Z_{\text{robust}} \text{ s.t. } J_\omega \le Z_{\text{robust}}\;\forall\omega \in \{\text{dry}, \text{normal}, \text{wet}\}$ in `robust` uncertainty mode).
- **Lexicographic mode**: Step 1 minimizes Tier-1 drinking/non-ag deficit; Step 2 locks Tier-1 deficit $\le u_1^*(1 + 0.001)$ and minimizes agricultural deficit + fairness $\Phi_{\text{fair}}$; Step 3 locks Step 2 within 1% slack and minimizes conveyance loss and transfer while maximizing end storage.
- **Shadow Prices (LP Dual Values)**: Fixed-binary LP relaxation solved with HiGHS dual Simplex extracts $\pi$ on edge capacities (`x[e,t] <= cap`), reservoir inflows/dead/max storage, and hard legal limits to identify true bottlenecks and power plain-language explanations.
