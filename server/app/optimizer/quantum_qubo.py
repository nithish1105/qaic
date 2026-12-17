"""Experimental reduced-instance QUBO formulation, feasibility repair, and classical baselines.

Honest scope note: QUBO/QAOA is evaluated purely on discrete small sub-instances within
simulator qubit limits (~<= 24 qubits) and benchmarked against exact global MILP.
"""

from __future__ import annotations

import math
import random
from dataclasses import dataclass
from typing import Any

import highspy
import numpy as np

from app.optimizer.fairness import compute_all_fairness_metrics


@dataclass(frozen=True)
class ReducedQuantumProblem:
    """Discrete small-scale sub-problem fitting simulator qubit limits."""

    village_codes: list[int]
    village_names: list[str]
    reach_positions: list[str]
    n_periods: int
    levels: list[float]  # e.g., [0.5, 1.0] or [0.33, 0.67, 1.0]
    encoding: str  # "onehot" | "binary"
    demands_m3: list[list[float]]  # shape (n_villages, n_periods)
    supply_caps_m3: list[float]  # per period t
    loss_rates: list[float]  # path loss per village [0, 0.5]
    unit_step_m3: float
    supply_units: list[int]  # discretized integer supply caps
    village_level_units: list[list[list[int]]]  # shape (n_v, n_t, n_levels) integer units


@dataclass
class QuboModel:
    """Symmetric quadratic matrix Q and metadata representing min x^T Q x + offset."""

    problem: ReducedQuantumProblem
    q_matrix: np.ndarray  # shape (N, N)
    offset: float
    var_names: list[str]
    n_alloc_qubits: int
    n_slack_qubits: int
    total_qubits: int
    density: float
    lambda_onehot: float
    lambda_supply: float
    slack_ranges: list[tuple[int, list[int]]]  # (period t, bit weights [1, 2, 4...])


@dataclass(frozen=True)
class DecodedQuantumOutcome:
    bitstring: str
    raw_feasible: bool
    repaired_feasible: bool
    raw_violation_reasons: list[str]
    repaired_bitstring: str
    allocated_m3: list[float]
    demand_m3: list[float]
    objective_value: float
    qubo_energy: float
    fairness_metrics: dict[str, Any]


def build_reduced_problem(
    *,
    village_codes: list[int],
    village_names: list[str],
    reach_positions: list[str],
    demands_m3: list[float],
    supply_ratio: float = 0.72,
    n_levels: int = 2,
    n_periods: int = 1,
    encoding: str = "onehot",
    loss_rates: list[float] | None = None,
) -> ReducedQuantumProblem:
    """Construct a reduced discrete instance strictly sized for simulator experiments."""
    n_v = len(village_codes)
    if n_levels == 2:
        levels = [0.5, 1.0]
    elif n_levels == 3:
        levels = [0.35, 0.70, 1.0]
    elif n_levels == 4:
        levels = [0.0, 0.50, 0.75, 1.0]
    else:
        levels = [round(i / max(1, n_levels - 1), 3) for i in range(n_levels)]

    l_rates = loss_rates if loss_rates and len(loss_rates) == n_v else [0.06 if r == "head" else (0.14 if r == "middle" else 0.24) for r in reach_positions]

    per_demands: list[list[float]] = []
    for d in demands_m3:
        per_t = round(max(1000.0, float(d)) / float(n_periods), 1)
        per_demands.append([per_t for _ in range(n_periods)])

    # Gross supply at source required for 100% delivery
    gross_full = [
        sum(per_demands[v][t] / max(0.3, 1.0 - l_rates[v]) for v in range(n_v))
        for t in range(n_periods)
    ]
    supply_caps = [round(g * supply_ratio, 1) for g in gross_full]

    # Discretize source consumption per village level cleanly into small integer units
    max_g = max(gross_full) if gross_full else 10000.0
    target_cap_units = max(4, min(14, n_v * 2))
    unit_step = max_g * supply_ratio / float(target_cap_units)

    v_l_units: list[list[list[int]]] = []
    for v in range(n_v):
        t_list: list[list[int]] = []
        for t in range(n_periods):
            src_full_v = per_demands[v][t] / max(0.3, 1.0 - l_rates[v])
            t_list.append([int(round((src_full_v * lvl) / unit_step)) for lvl in levels])
        v_l_units.append(t_list)

    supply_units = [int(math.floor(supply_caps[t] / unit_step)) for t in range(n_periods)]

    return ReducedQuantumProblem(
        village_codes=village_codes,
        village_names=village_names,
        reach_positions=reach_positions,
        n_periods=n_periods,
        levels=levels,
        encoding=encoding,
        demands_m3=per_demands,
        supply_caps_m3=supply_caps,
        loss_rates=l_rates,
        unit_step_m3=unit_step,
        supply_units=supply_units,
        village_level_units=v_l_units,
    )


def estimate_qubit_count(n_villages: int, n_levels: int, n_periods: int, encoding: str = "onehot") -> int:
    """Fast pre-check estimating allocation + binary slack qubits before full QUBO assembly."""
    bits_per_choice = n_levels if encoding == "onehot" else max(1, math.ceil(math.log2(max(2, n_levels))))
    alloc_q = n_villages * n_periods * bits_per_choice
    cap_units = max(4, min(14, n_villages * 2))
    slack_bits = max(2, math.ceil(math.log2(cap_units + 1)))
    return alloc_q + n_periods * slack_bits


def build_allocation_qubo(
    prob: ReducedQuantumProblem,
    *,
    fairness_weight: float = 0.45,
    loss_weight: float = 0.08,
) -> QuboModel:
    """Build explicit QUBO matrix x^T Q x + offset from discrete irrigation problem."""
    n_v = len(prob.village_codes)
    n_t = prob.n_periods
    n_l = len(prob.levels)

    var_names: list[str] = []
    alloc_idx: dict[tuple[int, int, int], int] = {}
    for v in range(n_v):
        for t in range(n_t):
            for l_i in range(n_l):
                idx = len(var_names)
                var_names.append(f"q_v{v}_t{t}_l{l_i}")
                alloc_idx[(v, t, l_i)] = idx
    n_alloc = len(var_names)

    slack_idx: dict[tuple[int, int], int] = {}
    slack_ranges: list[tuple[int, list[int]]] = []
    for t in range(n_t):
        cap_u = max(1, prob.supply_units[t])
        k_bits = max(1, int(math.floor(math.log2(cap_u))) + 1)
        weights = [1 << k for k in range(k_bits)]
        slack_ranges.append((t, weights))
        for k in range(k_bits):
            idx = len(var_names)
            var_names.append(f"s_t{t}_b{k}")
            slack_idx[(t, k)] = idx

    total_q = len(var_names)
    n_slack = total_q - n_alloc
    Q = np.zeros((total_q, total_q), dtype=float)
    offset = 0.0

    def add_quad(i: int, j: int, coeff: float) -> None:
        if abs(coeff) < 1e-12:
            return
        if i == j:
            Q[i, i] += coeff
        else:
            a, b = (i, j) if i < j else (j, i)
            Q[a, b] += coeff / 2.0
            Q[b, a] += coeff / 2.0

    # 1. Objective: normalized deficit + quadratic pairwise equity variance + conveyance loss
    total_dem = max(1.0, sum(prob.demands_m3[v][t] for v in range(n_v) for t in range(n_t)))

    for v in range(n_v):
        for t in range(n_t):
            w_dem = prob.demands_m3[v][t] / total_dem
            for l_i, frac in enumerate(prob.levels):
                qi = alloc_idx[(v, t, l_i)]
                def_r = 1.0 - frac
                loss_r = frac * (prob.loss_rates[v] / max(0.3, 1.0 - prob.loss_rates[v]))
                # Reach emphasis boosts tail equity softly + deficit term
                reach_boost = 1.25 if prob.reach_positions[v] == "tail" else (1.05 if prob.reach_positions[v] == "middle" else 1.0)
                add_quad(qi, qi, reach_boost * w_dem * def_r + loss_weight * w_dem * loss_r)

    # Quadratic equity fairness across villages: fairness_weight * sum_{i<j} (def_i - def_j)^2 / n_v
    if fairness_weight > 0 and n_v >= 2:
        fw = fairness_weight / float(n_v)
        for t in range(n_t):
            for v1 in range(n_v):
                for v2 in range(v1 + 1, n_v):
                    for l1, f1 in enumerate(prob.levels):
                        d1 = 1.0 - f1
                        q1 = alloc_idx[(v1, t, l1)]
                        for l2, f2 in enumerate(prob.levels):
                            d2 = 1.0 - f2
                            q2 = alloc_idx[(v2, t, l2)]
                            diff2 = (d1 - d2) ** 2
                            add_quad(q1, q2, fw * diff2)

    # Penalty scale strictly exceeding max objective contribution to guarantee exact global feasibility alignment
    obj_scale = max(2.0, float(np.sum(np.abs(Q))))
    lambda_onehot = round(obj_scale * 4.0, 2)
    lambda_supply = round(obj_scale * 2.5, 2)

    # 2. One-hot penalty per (v, t): lambda_onehot * (sum_l q_{v,t,l} - 1)^2
    for v in range(n_v):
        for t in range(n_t):
            offset += lambda_onehot
            q_list = [alloc_idx[(v, t, l_i)] for l_i in range(n_l)]
            for i in q_list:
                add_quad(i, i, -lambda_onehot)
            for idx_a in range(len(q_list)):
                for idx_b in range(idx_a + 1, len(q_list)):
                    add_quad(q_list[idx_a], q_list[idx_b], 2.0 * lambda_onehot)

    # 3. Supply-limit inequality penalty with slack bits per period t:
    # lambda_supply * (sum_{v,l} u_{v,t,l} q_{v,t,l} + sum_k 2^k s_{t,k} - B_t)^2
    for t in range(n_t):
        B_t = float(prob.supply_units[t])
        terms: list[tuple[int, float]] = []
        for v in range(n_v):
            for l_i in range(n_l):
                u_val = float(prob.village_level_units[v][t][l_i])
                if u_val != 0.0:
                    terms.append((alloc_idx[(v, t, l_i)], u_val))
        _, s_weights = slack_ranges[t]
        for k, sw in enumerate(s_weights):
            terms.append((slack_idx[(t, k)], float(sw)))

        offset += lambda_supply * (B_t ** 2)
        for i, wi in terms:
            add_quad(i, i, lambda_supply * (wi ** 2 - 2.0 * B_t * wi))
        for idx_a in range(len(terms)):
            ia, wa = terms[idx_a]
            for idx_b in range(idx_a + 1, len(terms)):
                ib, wb = terms[idx_b]
                if ia == ib:
                    continue
                add_quad(ia, ib, lambda_supply * 2.0 * wa * wb)

    # Compute matrix sparsity/density
    upper_nz = int(np.count_nonzero(np.triu(np.abs(Q) > 1e-9)))
    max_entries = total_q * (total_q + 1) // 2
    density = round(upper_nz / max(1, max_entries), 4)

    return QuboModel(
        problem=prob,
        q_matrix=Q,
        offset=offset,
        var_names=var_names,
        n_alloc_qubits=n_alloc,
        n_slack_qubits=n_slack,
        total_qubits=total_q,
        density=density,
        lambda_onehot=lambda_onehot,
        lambda_supply=lambda_supply,
        slack_ranges=slack_ranges,
    )


def evaluate_qubo_energy(qubo: QuboModel, bits: np.ndarray) -> float:
    return float(bits @ qubo.q_matrix @ bits + qubo.offset)


def evaluate_true_discrete_objective(
    prob: ReducedQuantumProblem,
    chosen_levels: list[list[int]],  # shape (n_v, n_t) level index
    *,
    fairness_weight: float = 0.45,
    loss_weight: float = 0.08,
) -> float:
    """Evaluate exact discrete problem objective matching QUBO objective coefficients (zero penalty)."""
    n_v = len(prob.village_codes)
    n_t = prob.n_periods
    total_dem = max(1.0, sum(prob.demands_m3[v][t] for v in range(n_v) for t in range(n_t)))
    val = 0.0
    for v in range(n_v):
        for t in range(n_t):
            frac = prob.levels[chosen_levels[v][t]]
            w_dem = prob.demands_m3[v][t] / total_dem
            def_r = 1.0 - frac
            loss_r = frac * (prob.loss_rates[v] / max(0.3, 1.0 - prob.loss_rates[v]))
            reach_boost = 1.25 if prob.reach_positions[v] == "tail" else (1.05 if prob.reach_positions[v] == "middle" else 1.0)
            val += reach_boost * w_dem * def_r + loss_weight * w_dem * loss_r
    if fairness_weight > 0 and n_v >= 2:
        fw = fairness_weight / float(n_v)
        for t in range(n_t):
            for v1 in range(n_v):
                d1 = 1.0 - prob.levels[chosen_levels[v1][t]]
                for v2 in range(v1 + 1, n_v):
                    d2 = 1.0 - prob.levels[chosen_levels[v2][t]]
                    val += fw * ((d1 - d2) ** 2)
    return round(val, 6)


def decode_and_repair_bitstring(
    qubo: QuboModel,
    bitstring_msb: str,
    *,
    fairness_weight: float = 0.45,
    loss_weight: float = 0.08,
) -> DecodedQuantumOutcome:
    """Decode Qiskit MSB-ordered bitstring, measure raw feasibility, and apply supply/one-hot repair."""
    prob = qubo.problem
    n_v = len(prob.village_codes)
    n_t = prob.n_periods
    n_l = len(prob.levels)

    # Convert Qiskit bitstring ('qn...q0') to variable index vector x[0..N-1]
    padded = bitstring_msb.zfill(qubo.total_qubits)[-qubo.total_qubits :]
    bits = np.array([int(ch) for ch in reversed(padded)], dtype=int)
    energy = evaluate_qubo_energy(qubo, bits)

    raw_reasons: list[str] = []
    chosen: list[list[int]] = [[0 for _ in range(n_t)] for _ in range(n_v)]

    # 1. Check & repair one-hot per (v, t)
    cursor = 0
    for v in range(n_v):
        for t in range(n_t):
            slice_b = bits[cursor : cursor + n_l]
            cursor += n_l
            ones = [idx for idx, val in enumerate(slice_b) if val == 1]
            if len(ones) == 1:
                chosen[v][t] = ones[0]
            else:
                raw_reasons.append(f"onehot_violation(v{v}_t{t}:sum={len(ones)})")
                # Repair: pick highest active bit if multiple, or lowest non-zero level if zero
                chosen[v][t] = ones[0] if ones else 0

    # 2. Check & repair supply capacity per period t
    for t in range(n_t):
        used_units = sum(prob.village_level_units[v][t][chosen[v][t]] for v in range(n_v))
        cap_units = prob.supply_units[t]
        if used_units > cap_units:
            raw_reasons.append(f"supply_exceeded(t{t}:{used_units}>{cap_units})")
            # Greedy equitable repair: iteratively step down head-first / highest level villages until feasible
            priority_order = {"head": 0, "middle": 1, "tail": 2}
            while used_units > cap_units:
                reducible = [v for v in range(n_v) if chosen[v][t] > 0]
                if not reducible:
                    break
                reducible.sort(key=lambda v: (-chosen[v][t], priority_order.get(prob.reach_positions[v], 1)))
                target_v = reducible[0]
                chosen[target_v][t] -= 1
                used_units = sum(prob.village_level_units[v][t][chosen[v][t]] for v in range(n_v))

    repaired_bits = np.zeros(qubo.total_qubits, dtype=int)
    c2 = 0
    for v in range(n_v):
        for t in range(n_t):
            repaired_bits[c2 + chosen[v][t]] = 1
            c2 += n_l
    # Encode valid repaired slack bits
    for t in range(n_t):
        rem_u = max(0, prob.supply_units[t] - sum(prob.village_level_units[v][t][chosen[v][t]] for v in range(n_v)))
        for k, sw in enumerate(qubo.slack_ranges[t][1]):
            if rem_u & sw:
                repaired_bits[c2 + k] = 1
        c2 += len(qubo.slack_ranges[t][1])

    repaired_msb = "".join(str(int(b)) for b in reversed(repaired_bits))

    allocated_v = [
        round(sum(prob.demands_m3[v][t] * prob.levels[chosen[v][t]] for t in range(n_t)), 2)
        for v in range(n_v)
    ]
    demand_v = [round(sum(prob.demands_m3[v][t] for t in range(n_t)), 2) for v in range(n_v)]

    repaired_ok = all(
        sum(prob.village_level_units[v][t][chosen[v][t]] for v in range(n_v)) <= prob.supply_units[t]
        for t in range(n_t)
    )
    obj_val = evaluate_true_discrete_objective(
        prob, chosen, fairness_weight=fairness_weight, loss_weight=loss_weight
    )
    fairness = compute_all_fairness_metrics(allocated_v, demand_v, prob.reach_positions)

    return DecodedQuantumOutcome(
        bitstring=bitstring_msb,
        raw_feasible=len(raw_reasons) == 0,
        repaired_feasible=repaired_ok,
        raw_violation_reasons=raw_reasons,
        repaired_bitstring=repaired_msb,
        allocated_m3=allocated_v,
        demand_m3=demand_v,
        objective_value=obj_val,
        qubo_energy=round(energy, 4),
        fairness_metrics=fairness,
    )


def solve_discrete_milp_exact(
    qubo: QuboModel,
    *,
    fairness_weight: float = 0.45,
    loss_weight: float = 0.08,
) -> tuple[float, list[list[int]]]:
    """Solve exact global discrete MILP over the reduced instance using HiGHS (proven optimum)."""
    prob = qubo.problem
    n_v = len(prob.village_codes)
    n_t = prob.n_periods
    n_l = len(prob.levels)
    total_dem = max(1.0, sum(prob.demands_m3[v][t] for v in range(n_v) for t in range(n_t)))

    h = highspy.Highs()  # type: ignore[no-untyped-call]
    h.silent()
    q_vars: dict[tuple[int, int, int], Any] = {}
    for v in range(n_v):
        for t in range(n_t):
            for l_i in range(n_l):
                q_vars[(v, t, l_i)] = h.addBinary(name=f"q_{v}_{t}_{l_i}")
            h.addConstr(sum(q_vars[(v, t, l_i)] for l_i in range(n_l)) == 1.0)

    for t in range(n_t):
        h.addConstr(
            sum(prob.village_level_units[v][t][l_i] * q_vars[(v, t, l_i)] for v in range(n_v) for l_i in range(n_l))
            <= float(prob.supply_units[t])
        )

    # Linearize quadratic equity pair terms exactly for global MILP benchmark equivalence
    obj_expr: Any = 0.0
    for v in range(n_v):
        for t in range(n_t):
            w_dem = prob.demands_m3[v][t] / total_dem
            for l_i, frac in enumerate(prob.levels):
                def_r = 1.0 - frac
                loss_r = frac * (prob.loss_rates[v] / max(0.3, 1.0 - prob.loss_rates[v]))
                reach_boost = 1.25 if prob.reach_positions[v] == "tail" else (1.05 if prob.reach_positions[v] == "middle" else 1.0)
                obj_expr = obj_expr + (reach_boost * w_dem * def_r + loss_weight * w_dem * loss_r) * q_vars[(v, t, l_i)]

    if fairness_weight > 0 and n_v >= 2:
        fw = fairness_weight / float(n_v)
        for t in range(n_t):
            for v1 in range(n_v):
                for v2 in range(v1 + 1, n_v):
                    for l1, f1 in enumerate(prob.levels):
                        d1 = 1.0 - f1
                        for l2, f2 in enumerate(prob.levels):
                            d2 = 1.0 - f2
                            diff2 = (d1 - d2) ** 2
                            if diff2 > 0:
                                y_pair = h.addVariable(lb=0.0, ub=1.0)
                                h.addConstr(y_pair >= q_vars[(v1, t, l1)] + q_vars[(v2, t, l2)] - 1.0)
                                obj_expr = obj_expr + fw * diff2 * y_pair

    h.minimize(obj_expr)
    h.run()
    sol = h.getSolution()

    chosen: list[list[int]] = [[0 for _ in range(n_t)] for _ in range(n_v)]
    for v in range(n_v):
        for t in range(n_t):
            for l_i in range(n_l):
                if sol.col_value[q_vars[(v, t, l_i)].index] > 0.5:
                    chosen[v][t] = l_i
                    break

    exact_obj = evaluate_true_discrete_objective(
        prob, chosen, fairness_weight=fairness_weight, loss_weight=loss_weight
    )
    return exact_obj, chosen


def solve_qubo_brute_force(qubo: QuboModel) -> tuple[str, float] | None:
    """Exhaustive 2^N QUBO evaluation (only on <= 18 qubits to verify penalty exactness)."""
    n = qubo.total_qubits
    if n > 18:
        return None
    best_e = float("inf")
    best_b = "0" * n
    for mask in range(1 << n):
        bits = np.array([(mask >> i) & 1 for i in range(n)], dtype=int)
        e = evaluate_qubo_energy(qubo, bits)
        if e < best_e:
            best_e = e
            best_b = "".join(str((mask >> i) & 1) for i in range(n - 1, -1, -1))
    return best_b, round(best_e, 4)


def solve_qubo_simulated_annealing(
    qubo: QuboModel,
    *,
    seed: int = 42,
    sweeps: int = 800,
    fairness_weight: float = 0.45,
    loss_weight: float = 0.08,
) -> DecodedQuantumOutcome:
    """Classical QUBO Simulated Annealing baseline."""
    rng = random.Random(seed)
    n = qubo.total_qubits
    x = np.array([rng.randint(0, 1) for _ in range(n)], dtype=int)
    cur_e = evaluate_qubo_energy(qubo, x)
    best_x = x.copy()
    best_e = cur_e

    for step in range(sweeps):
        temp = max(0.02, 12.0 * (0.992 ** step))
        idx = rng.randrange(n)
        x[idx] ^= 1
        new_e = evaluate_qubo_energy(qubo, x)
        delta = new_e - cur_e
        if delta <= 0 or rng.random() < math.exp(-delta / temp):
            cur_e = new_e
            if new_e < best_e:
                best_e = new_e
                best_x = x.copy()
        else:
            x[idx] ^= 1

    msb = "".join(str(int(b)) for b in reversed(best_x))
    return decode_and_repair_bitstring(qubo, msb, fairness_weight=fairness_weight, loss_weight=loss_weight)


def solve_discrete_greedy(
    prob: ReducedQuantumProblem,
    *,
    fairness_weight: float = 0.45,
    loss_weight: float = 0.08,
) -> float:
    """Head-first discrete greedy proportional heuristic baseline."""
    n_v = len(prob.village_codes)
    n_t = prob.n_periods
    order_map = {"head": 0, "middle": 1, "tail": 2}
    v_order = sorted(range(n_v), key=lambda v: (order_map.get(prob.reach_positions[v], 1), v))
    chosen = [[0 for _ in range(n_t)] for _ in range(n_v)]

    for t in range(n_t):
        rem = prob.supply_units[t]
        # Allocate level 0 baseline if fits, then fill greedy by reach
        for v in v_order:
            rem -= prob.village_level_units[v][t][0]
        for v in v_order:
            for lvl_i in range(len(prob.levels) - 1, 0, -1):
                cost_inc = prob.village_level_units[v][t][lvl_i] - prob.village_level_units[v][t][0]
                if cost_inc <= rem:
                    chosen[v][t] = lvl_i
                    rem -= cost_inc
                    break

    return evaluate_true_discrete_objective(
        prob, chosen, fairness_weight=fairness_weight, loss_weight=loss_weight
    )
