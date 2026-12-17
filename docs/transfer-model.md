# Q-WATER AP — Godavari–Krishna Inter-Basin Transfer Decision Model

> **Governance & Operational Notice:** **Scenario analysis only. Water transfer decisions and operations remain with authorized authorities.** No module in Q-WATER AP assumes inter-basin transfer is automatically desirable, and no software component controls gates, barrages, or lift pumps. The **"No transfer"** baseline is always generated and compared as a first-class scenario.

---

## 1. Purpose & Design Principles

The **Godavari–Krishna Transfer Scenario Module** extends the Prompt 6 HiGHS Mixed-Integer Linear Programming (MILP/LP) core (`HighsMilpSolver`) to model simultaneous hydro-economic allocation across **both** donor (**Godavari**) and recipient (**Krishna**) basins:

1. **Equal Basin Treatment:** Every run explicitly computes deficits, end-of-horizon reservoir storage, environmental/estuary compliance, and village/reach fairness on **both** Godavari and Krishna basins.
2. **Source-Basin Protection:** Essential Godavari demands (drinking reserve, minimum downstream/estuary environmental flow, delta tail-end commitments, and minimum carry-over storage) take strict priority before any volume can be transferred across an inter-basin link.
3. **Treat Legal & Tribunal Limits as Hard Constraints:** Interstate and inter-basin caps loaded from `legal_constraints` (with cited `source_document` provenance) are enforced directly inside the MILP/LP constraint matrix. If required legal constraints are absent, the validator flags `"constraint_not_defined"` and **blocks** scenarios from being marked `"feasible"`.
4. **Canonical SI Mathematics + Domain Conversions:** All internal solver quantities are scaled cleanly in Million Cubic Meters ($\text{MCM} = 10^6\text{ m}^3$) over weekly time steps ($\Delta t = 7 \times 86{,}400 = 604{,}800\text{ s}$). Results are exposed simultaneously in $\text{TMC}$ ($1\text{ TMC} = 28{,}316{,}846.592\text{ m}^3 = 28.316847\text{ MCM}$), $\text{MCM}$, $\text{m}^3$, and flow rates in $\text{m}^3/\text{s}$ / $\text{cusecs}$ ($1\text{ cusec} = 0.028316847\text{ m}^3/\text{s}$).

---

## 2. Sets, Indices & Hydrological Scenario Matrix

- **Basins:** $b \in \{\text{godavari}, \text{krishna}\}$
- **Reservoirs / Headworks:** $s \in \mathcal{S} = \mathcal{S}_G \cup \mathcal{S}_K$ (each assigned to a canonical basin $b(s)$)
- **Demand Nodes / Command Units:** $v \in \mathcal{V} = \mathcal{V}_G \cup \mathcal{V}_K$ (each with reach $r(v) \in \{\text{head}, \text{middle}, \text{tail}\}$ and basin $b(v)$)
- **Demand Priority Classes:**
  $$k \in \mathcal{K} = \{\text{drinking}, \text{environmental\_flow}, \text{delta}, \text{livestock\_ind}, \text{approved\_request}, \text{irrigation}\}$$
  with policy shortage penalty weights $W_k$:
  - $W_{\text{drinking}} = 1000.0$
  - $W_{\text{environmental\_flow}} = 500.0$
  - $W_{\text{delta}} = 120.0$
  - $W_{\text{livestock\_ind}} = 25.0$
  - $W_{\text{approved\_request}} = 3.0$
  - $W_{\text{irrigation}} = 1.0$
- **Transfer Links:** $\ell \in \mathcal{L}$ connecting donor source $s_{\text{from}}(\ell) \in \mathcal{S}_G$ to recipient $s_{\text{to}}(\ell)$ or head regulator node in Krishna
- **Weekly Periods:** $t \in \{1, \dots, T\}$
- **Two-Basin Inflow Matrix ($3 \times 3$):**
  $$\omega = (\omega_G, \omega_K) \in \{\text{dry}, \text{normal}, \text{wet}\} \times \{\text{dry}, \text{normal}, \text{wet}\}$$
  Default independent hydrology priors (clearly editable/documented as modeled policy assumptions):
  $$P(\text{dry}) = 0.25, \quad P(\text{normal}) = 0.50, \quad P(\text{wet}) = 0.25 \implies P(\omega_G, \omega_K) = P(\omega_G)\,P(\omega_K)$$

---

## 3. Decision Variables (Extended Prompt 6 MILP Model)

| Variable | Domain | Unit | Meaning |
| --- | --- | --- | --- |
| $\tau_{\ell,t,\omega}$ | $[0, \bar{T}_{\ell,t}]$ | $\text{MCM}$ | Transfer volume withdrawn from donor on link $\ell$ in week $t$, joint scenario $\omega$ |
| $y_{\ell,t}$ | $\{0, 1\}$ (MILP optional) | binary | On/off pumping/diversion activation state for link $\ell$ in week $t$ |
| $r_{s,t,\omega}$ | $[0, \bar{R}_s \Delta t]$ | $\text{MCM}$ | Controlled release from reservoir $s$ in week $t$ |
| $S_{s,t,\omega}$ | $[S^{\text{dead}}_s, S^{\text{dead}}_s + S^{\text{live}}_s]$ | $\text{MCM}$ | End-of-week storage in reservoir $s$ |
| $x_{e,t,\omega}$ | $[0, \bar{F}_{e,t}]$ | $\text{MCM}$ | Canal/river edge flow within network graph |
| $a_{v,k,t,\omega}$ | $[0, D_{v,k,t,\omega}]$ | $\text{MCM}$ | Water delivered to demand unit $v$, class $k$, week $t$ |
| $u_{v,k,t,\omega}$ | $[0, D_{v,k,t,\omega}]$ | $\text{MCM}$ | Unmet demand (deficit) at unit $v$, class $k$, week $t$ |
| $S^{\min}_{G,\omega}$ | $\ge 0$ | ratio | Minimum normalized live storage fraction retained on Godavari side across $t=1\dots T$ |
| $g^{\min}_{G,\omega}$ | $[0, 1]$ | ratio | Minimum delivered-to-demand ratio on Godavari-side demand units |
| $M_\omega, \Delta^{\text{HT}}_\omega$ | $[0, 1]$ | ratio | Equity epigraph / head-tail disparity terms per Prompt 6 |

---

## 4. Hard Constraints

### 4.1 Demand Balance
$$\forall v \in \mathcal{V},\; k \in \mathcal{K},\; t \in \{1..T\}:\qquad a_{v,k,t,\omega} + u_{v,k,t,\omega} = D_{v,k,t,\omega}$$

### 4.2 Dual-Basin Reservoir & Conveyance Mass Balance
For every reservoir $s \in \mathcal{S}$ and week $t \in \{1..T\}$:
$$S_{s,t,\omega} = S_{s,t-1,\omega} + I_{s,t,\omega_b(s)} - r_{s,t,\omega} - E_{s,t} + \sum_{\ell \in \text{in}(s)} (1 - \lambda_\ell)\,\tau_{\ell,t,\omega} - \sum_{\ell \in \text{out}(s)} \tau_{\ell,t,\omega}$$
subject to:
- Physical dead-to-full envelope: $S^{\text{dead}}_s \le S_{s,t,\omega} \le S^{\text{dead}}_s + S^{\text{live}}_s$
- End-of-horizon carry-over minimum (per basin or global $\alpha_{\text{carry}}$):
  $$S_{s,T,\omega} \ge S^{\text{dead}}_s + \alpha_{\text{carry}, s}\, S^{\text{live}}_s$$
- Exact network node balance across Prompt 4 graph nodes $\mathcal{N}$, with transfer inflows delivered after conveyance loss fraction $\lambda_\ell$: $(1 - \lambda_\ell)\,\tau_{\ell,t,\omega}$.

### 4.3 Transfer Link Physical, Operating-Hour, Seasonal & Minimum Run-Length Constraints
Let effective capacity in week $t$ be:
$$\bar{T}_{\ell,t} = \begin{cases} 0, & t \notin \text{seasonal\_window}_\ell \\ \bar{Q}_\ell \cdot 3600 \cdot H^{\text{op}}_{\ell,t} \cdot \kappa_{\text{cap}} \cdot 10^{-6}, & t \in \text{seasonal\_window}_\ell \end{cases}$$
where $H^{\text{op}}_{\ell,t} \le 168$ are operating hours per week (default $168\text{ h/week}$), and $\kappa_{\text{cap}}$ is scenario family cap scale (e.g. `1.0`, `0.65`, `0.35`, or sensitivity factor).

- **Bounds & Optional Binary Activation:**
  $$\underline{T}_{\ell,t}\, y_{\ell,t} \le \tau_{\ell,t,\omega} \le \bar{T}_{\ell,t}\, y_{\ell,t}$$
- **Minimum Run-Length $L^{\min}_\ell$ weeks (when binary activation and $L^{\min}_\ell > 1$ enabled):**
  $$y_{\ell,t} - y_{\ell,t-1} \le y_{\ell,\tau} \qquad \forall \tau \in \{t, \dots, \min(T, t + L^{\min}_\ell - 1)\}, \quad t=1\dots T$$
  (with $y_{\ell,0} = 0$).
- **Policy Family Overrides:**
  - `no_transfer`: $\tau_{\ell,t,\omega} = 0\;\forall \ell, t$
  - `conservative`: $\tau_{\ell,t,\omega} \le 0.35\,\bar{T}_{\ell,t}$
  - `moderate`: $\tau_{\ell,t,\omega} \le 0.65\,\bar{T}_{\ell,t}$
  - `recommended`: full capacity $[0, \bar{T}_{\ell,t}]$ governed by chosen weights & hard constraints
  - `user_defined`: $\tau_{\ell,t,\omega} = \hat{\tau}_{\ell,t}$ (evaluated as equality constraint against hard physical, source-protection, and legal bounds so unsafe user profiles cleanly trigger infeasibility diagnostics).

### 4.4 Source-Basin (Godavari) Essential Protection
1. **Donor Storage Reserve Floor (for every $t$ with $\tau_{\ell,t,\omega} > 0$, or throughout horizon):**
   $$S_{s_{\text{donor}}, t, \omega} \ge S^{\text{dead}}_{s_{\text{donor}}} + \alpha_{\text{prot}}\, S^{\text{live}}_{s_{\text{donor}}}$$
2. **Essential Godavari Demand Before Transfer:**
   When binary link activation $y_{\ell,t}$ is active under source-basin protection mode, unmet demand on Godavari essential tiers $k \in \{\text{drinking}, \text{environmental\_flow}, \text{delta}\}$ is gated against any positive transfer in week $t$:
   $$\sum_{v \in \mathcal{V}_G} \sum_{k \in \{\text{drinking},\,\text{environmental\_flow},\,\text{delta}\}} u_{v,k,t,\omega} \le M_G\,(1 - y_{\ell,t})$$
   (with continuous LP proxy enforcing $\sum u^{\text{ess}}_{G} = 0$ if $\sum \tau > 0$ via post-solve or binary MILP pass when transfer is non-zero).

### 4.5 Prompt 4 Tribunal, Agreement & Environmental Flow Hard Constraints
All constraints from `legal_constraints` are compiled deterministically:
- `tribunal_award` / `agreement` cumulative diversion cap on transfer link $\ell$:
  $$\sum_{t=1}^{T} \tau_{\ell,t,\omega} \le \begin{cases} L_{\ell,\text{MCM}} \cdot \frac{T}{52}, & \text{period} = \text{annual} \\ L_{\ell,\text{MCM}}, & \text{period} \neq \text{annual} \end{cases}$$
- `environmental_flow`: $r_{s,t,\omega} \ge Q^{\min}_s \Delta t$ (or edge flow floor $x_{e,t,\omega} \ge Q^{\min}_e \Delta t$) in all weeks $t$.
- `drinking_water_reserve`: $S_{s,t,\omega} \ge S^{\text{dead}}_s + L^{\text{drink}}_s$ in all weeks $t$.

**Missing-Constraint Gate:** Before labeling any transfer scenario `"feasible"`, the constraint checker verifies presence of:
1. An inter-basin transfer ceiling (`tribunal_award` or `agreement` on the link),
2. Source-basin (`godavari`) environmental/downstream flow protection, and
3. Basin `drinking_water_reserve` protection.
If any required category is absent from the active constraint set, compliance records status **`"constraint_not_defined"`** and blocks `"feasible"` status regardless of solver LP output.

---

## 5. Multi-Term Objective Function & Policy Presets

For each joint scenario $\omega$, normalized objective $\mathcal{J}_\omega$:

$$\mathcal{J}_\omega = w_{\text{def}} \cdot \Phi_{\text{deficit}}(\omega) + w_{\text{fair}} \cdot \Phi_{\text{fair}}(\omega) + w_{\text{tr}} \cdot \Phi_{\text{transfer\_loss}}(\omega) + w_{\text{eng}} \cdot \Phi_{\text{energy}}(\omega) - w_{\text{prot}} \cdot \Phi_{\text{prot\_godavari}}(\omega) - w_{\text{fut}} \cdot \Phi_{\text{future\_storage}}(\omega)$$

where:
- **Unmet Demand ($\Phi_{\text{deficit}}$):** Sum of $W_k\, u_{v,k,t,\omega}$ over both Godavari and Krishna divided by normalized total horizon demand $D^{\text{tot}}_\omega$.
- **Dual-Basin & Reach Equity ($\Phi_{\text{fair}}$):** Prompt 6 fairness metric evaluated across all villages/units (and audited separately per basin $G$, $K$, and combined).
- **Transfer Volume & Water Loss ($\Phi_{\text{transfer\_loss}}$):** $(\sum_{\ell,t} \tau_{\ell,t,\omega} + \sum_{e,t} l_e x_{e,t,\omega}) / D^{\text{tot}}_\omega$.
- **Optional Pumping Energy Cost ($\Phi_{\text{energy}}$):** $\sum_{\ell,t} (e_\ell / 1000)\,\tau_{\ell,t,\omega}$ (MWh) normalized against reference energy scale, weight `0.0` if no energy metadata exists.
- **Godavari Security Protection ($\Phi_{\text{prot\_godavari}}$):** $S^{\min}_{G,\omega} + g^{\min}_{G,\omega}$ maximizing worst-week Godavari storage margin and worst-case satisfaction ratio.
- **Future Carry-Over Storage Preservation ($\Phi_{\text{future\_storage}}$):** $\sum_{s \in \mathcal{S}_G \cup \mathcal{S}_K} (S_{s,T,\omega} - S^{\text{dead}}_s) / \sum_s S^{\text{live}}_s$.

| Preset | $w_{\text{def}}$ | $w_{\text{fair}}$ | $w_{\text{prot}}$ | $w_{\text{tr}}$ | $w_{\text{eng}}$ | $w_{\text{fut}}$ | Policy Focus |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `balanced` | 1.00 | 0.40 | 0.45 | 0.12 | 0.05 | 0.30 | Equal care for Godavari security & Krishna relief |
| `protect_source_basin` | 0.80 | 0.35 | 1.25 | 0.25 | 0.10 | 0.70 | Maximum donor reserve, minimal diversion |
| `maximize_shortage_relief` | 1.60 | 0.55 | 0.25 | 0.04 | 0.02 | 0.15 | Aggressive Krishna drought & tail deficit relief |
| `low_transfer_cost` | 0.95 | 0.35 | 0.45 | 0.45 | 0.25 | 0.35 | Minimizes pumping volume, losses, and energy cost |

Custom weights (`"custom"`) and 3-stage **lexicographic optimization** (Stage 1: essential drinking/env/delta on both basins -> Stage 2: ag deficits & equity -> Stage 3: transfer minimization & future carry-over) are also exposed directly; selecting weights is explicitly surfaced in the UI as a **policy decision**.

---

## 6. Value of Transfer, Sensitivity & Tipping Points

### 6.1 Paired Value-of-Transfer Deltas (No Single Net Score Alone)
Every transfer scenario $\pi$ is compared directly against its paired `no_transfer` baseline $\pi_0$ under identical inflows and constraints:
- **Krishna Gains/Costs:** $\Delta \text{Deficit}_K$, $\Delta \text{TailSatisfaction}_K$ (percentage points), $\Delta \text{Gini}_K$, $\Delta \text{EndStorage}_K$ ($\text{MCM}$ & $\text{TMC}$)
- **Godavari Gains/Costs:** $\Delta \text{Deficit}_G$, $\Delta \text{Gini}_G$, $\Delta \text{EndStorage}_G$ ($\text{MCM}$ & $\text{TMC}$), $\Delta \text{EnvMargin}_G$, Pumping Energy ($\text{MWh}$)

### 6.2 Deterministic Sensitivity & Tipping Points
For a completed scenario, HiGHS evaluates perturbations:
1. Godavari inflow scaling $\in \{100\%, 90\%, 80\%, 70\%\}$ ($-10\%, -20\%, -30\%$)
2. Transfer link capacity scaling $\in \{100\%, 75\%, 50\%, 25\%\}$
3. Both-basin demand surge $\in \{100\%, 110\%, 120\%, 130\%\}$
4. **Tipping Points Identified:**
   - **Source Harm Tipping Point:** Inflow reduction / demand growth threshold where Godavari end-storage falls to carry-over floor or optimal transfer drops below $10\%$ of link capacity.
   - **Zero-Transfer / Infeasibility Tipping Point:** Threshold where no feasible positive transfer exists without violating essential Godavari demand, environmental flow, or legal limits.
