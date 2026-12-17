# Q-WATER AP — Fairness & Equity Metrics Specification

Let $D_v > 0$ be village $v$'s seasonal gross/effective demand and $A_v = \sum_{t, k} a_{v,t,k}$ be total delivered volume, yielding satisfaction ratio $g_v = \min(1, A_v / D_v)$ and deficit ratio $d_v = 1 - g_v = \max(0, u_v / D_v)$.

Implemented in `server/app/optimizer/fairness.py` and embedded directly as linear constraints/objectives inside `server/app/optimizer/classical_milp.py`:

## 1. Max–Min Fairness (`fairness_metric = "max_min"`, Default)
Minimizes the worst-off village deficit ratio $M$:
$$d_v \le M \quad \forall v \in V$$
Equivalently maximizes the minimum satisfaction percentage $\min_v g_v \times 100\%$ across head, middle, and tail villages so severe tail-end shortages are prevented.

## 2. Head–Tail Disparity (`fairness_metric = "head_tail_gap"`)
Minimizes the absolute difference between average tail-reach deficit ratio and average head-reach deficit ratio:
$$\text{HT} \ge \left| \frac{1}{|V_{\text{tail}}|} \sum_{v \in V_{\text{tail}}} d_v - \frac{1}{|V_{\text{head}}|} \sum_{v \in V_{\text{head}}} d_v \right|$$
Directly addresses conveyance-loss bias along long distribution canals.

## 3. Exact Discrete Gini Coefficient (`fairness_metric = "gini"`)
$$G = \frac{\sum_{i < j} |g_i - g_j|}{n \sum_i g_i}$$
Inside HiGHS (`n_v <= 60`), we minimize the exact $L_1$ linearized pairwise absolute disparity $\frac{1}{n^2} \sum_{i<j} d_{ij}$ (with $d_{ij} \ge \pm(g_i - g_j)$), falling back to mean-absolute-deviation for larger village sets (`> 60` villages), and report exact discrete Gini $G$ across all completed runs.

## 4. Proportional Fair Log Utility (`fairness_metric = "proportional_fair"`)
Approximates concave Nash social welfare $\sum_v \ln(\epsilon + g_v)$ via a piecewise-linear convex deficit-tier penalty penalizing severe shortages ($d_v > 25\%$ and $d_v > 50\%$) steeply, and reports exact $\sum_v \ln(0.05 + g_v)$ in the fairness audit.

## Unoptimized Baseline Comparison
Every completed run additionally computes `evaluate_naive_proportional_baseline`, simulating an unoptimized head-first draw under the same total delivered volume, enabling direct comparison of Gini reduction, head–tail gap narrowing, and minimum satisfaction gains.
