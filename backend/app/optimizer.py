"""Constrained routing, classical LP baseline, QUBO construction, and QAOA simulator."""
from collections import defaultdict
from itertools import combinations
from math import ceil, floor, prod
from types import SimpleNamespace
import time
from scipy.optimize import linprog
from .demo_data import EDGES, SOURCES, VILLAGES
from .network import path_for


def _routes(villages, include_transfer):
    routes = []
    source_ids = [s["id"] for s in SOURCES]
    for v in villages:
        choices = []
        for source_id in source_ids:
            if source_id != v.get("main_source") and not include_transfer:
                continue
            path = path_for(source_id, v["id"], allow_transfer=include_transfer)
            if path:
                choices.append({"village_id": v["id"], "source_id": source_id, **path})
        for route in choices:
            routes.append(route)
    return routes


def _budgets(include_transfer, availability_factor=1.0):
    if not 0 <= availability_factor <= 1:
        raise ValueError("Source availability factor must be between zero and one")
    budgets = {}
    for source in SOURCES:
        usable = max(0.0, source["storage_mcm"] - source["minimum_reserve_mcm"]
                     - source["environmental_release_mcm"] - source["drinking_reserve_mcm"])
        budgets[source["id"]] = min(usable, source["release_limit_mcm"]) * availability_factor
    return budgets


def _edge_coefficient(route, edge_id):
    for index, edge in enumerate(route["edges"]):
        if edge["id"] == edge_id:
            return 1 / prod(1 - item["loss_fraction"] for item in route["edges"][index:])
    return 0.0


def build_linear_model(villages=None, include_transfer=False, availability_factor=1.0):
    villages = villages or VILLAGES
    routes = _routes(villages, include_transfer)
    budgets = _budgets(include_transfer, availability_factor)
    demand = {v["id"]: float(v["demand_mcm"]) for v in villages}
    if not routes:
        return routes, [], SimpleNamespace(success=True, message="No connected routes in scenario"), demand, budgets
    n = len(routes)
    fairness_weight = 2.0  # MCM-equivalent penalty per unit of worst fulfillment-rate spread.
    c = [-float(next(v for v in villages if v["id"] == r["village_id"]).get("priority", 1.0)) for r in routes] + [fairness_weight]
    a_ub, b_ub = [], []
    # Each source is shared by all villages. Allocation variables are delivered MCM;
    # divide by route efficiency to constrain gross source withdrawal.
    for source_id, budget in budgets.items():
        row = [1 / r["efficiency"] if r["source_id"] == source_id else 0 for r in routes] + [0]
        if any(row):
            a_ub.append(row); b_ub.append(budget)
    # Every canal/transfer link has one shared gross carrying-capacity constraint.
    edge_ids = {edge["id"]: edge["capacity_mcm"] for edge in EDGES}
    for edge_id, capacity in edge_ids.items():
        row = [_edge_coefficient(r, edge_id) for r in routes] + [0]
        if any(row):
            a_ub.append(row); b_ub.append(capacity)
    for village in villages:
        row = [1.0 if r["village_id"] == village["id"] else 0.0 for r in routes] + [0]
        if any(row):
            a_ub.append(row); b_ub.append(demand[village["id"]])
    routed = [v for v in villages if any(r["village_id"] == v["id"] for r in routes)]
    for left, right in combinations(routed, 2):
        row = [(1 / demand[left["id"]] if r["village_id"] == left["id"] else
                -1 / demand[right["id"]] if r["village_id"] == right["id"] else 0.0) for r in routes] + [-1]
        a_ub.append(row); b_ub.append(0.0)
        row = [(1 / demand[right["id"]] if r["village_id"] == right["id"] else
                -1 / demand[left["id"]] if r["village_id"] == left["id"] else 0.0) for r in routes] + [-1]
        a_ub.append(row); b_ub.append(0.0)
    bounds = []
    for route in routes:
        bounds.append((0, demand[route["village_id"]]))
    bounds.append((0, 1))
    result = linprog(c, A_ub=a_ub or None, b_ub=b_ub or None, bounds=bounds, method="highs")
    if not result.success:
        raise ValueError(f"Classical allocation solver failed: {result.message}")
    return routes, result.x[:n].tolist(), result, demand, budgets


def solve_classical(include_transfer=False, villages=None, availability_factor=1.0):
    start = time.perf_counter()
    villages = villages or VILLAGES
    routes, values, result, demand, budgets = build_linear_model(villages, include_transfer, availability_factor)
    allocations = {v["id"]: 0.0 for v in villages}
    transfer_gross = 0.0
    for route, value in zip(routes, values):
        allocations[route["village_id"]] += value
        if any(e["kind"] == "inter-basin transfer" for e in route["edges"]):
            transfer_gross += value / route["efficiency"]
    total_demand = sum(demand.values())
    total_allocated = sum(allocations.values())
    shortage = total_demand - total_allocated
    satisfaction = [(allocations[v["id"]] / v["demand_mcm"]) for v in villages if v["demand_mcm"] > 0]
    fairness = min(satisfaction) * (1 - (max(satisfaction) - min(satisfaction))) if satisfaction else 0.0
    output = {
        "method": "classical LP", "solver": "SciPy HiGHS linear programming", "status": "optimal" if result.success else "failed",
        "allocations": [{"village_id": v["id"], "village_name": v["name"], "demand_mcm": v["demand_mcm"],
                         "allocated_mcm": round(allocations[v["id"]], 4), "shortage_mcm": round(max(0, v["demand_mcm"] - allocations[v["id"]]), 4),
                         "satisfaction_pct": round(100 * allocations[v["id"]] / v["demand_mcm"], 1) if v["demand_mcm"] else 0,
                         "connected": bool(any(r["village_id"] == v["id"] for r in routes))} for v in villages],
        "total_demand_mcm": round(total_demand, 4), "total_allocated_mcm": round(total_allocated, 4),
        "total_shortage_mcm": round(shortage, 4), "allocation_fairness_index": round(max(0, fairness), 4),
        "transfer_gross_mcm": round(transfer_gross, 4), "source_budgets_mcm": budgets, "availability_factor": availability_factor,
        "feasible": bool(result.success), "constraint_violations": [], "execution_ms": round((time.perf_counter() - start) * 1000, 2),
        "limitations": ["Continuous LP baseline maximizes priority-weighted delivered volume; operational routing, timing, and uncertain inflows require calibrated data."],
    }
    return output


def build_qubo_problem(include_transfer=False, villages=None, levels=(0.0, 0.5, 1.0), availability_factor=1.0):
    """One-hot binary choice per village/route with shortage/fairness costs and linear constraints."""
    try:
        from qiskit_optimization import QuadraticProgram
    except ImportError as exc:
        raise RuntimeError("Install the pinned Qiskit dependencies to build the QUBO/QAOA model") from exc
    villages = villages or [v for v in VILLAGES if v.get("connected")]
    routes = _routes(villages, include_transfer)
    budgets = _budgets(include_transfer, availability_factor)
    if not routes:
        raise ValueError("No connected water routes are available for this scenario")
    qp = QuadraticProgram("qwater_ap_allocation")
    # A village may pick one source-route and one discretized allocation tier.
    choices = []
    for village in villages:
        village_routes = [r for r in routes if r["village_id"] == village["id"]]
        if not village_routes:
            continue
        names = []
        for route_index, route in enumerate(village_routes):
            for level_index, fraction in enumerate(levels):
                name = f"x_{village['id']}_{route['source_id']}_{level_index}"
                qp.binary_var(name)
                amount = village["demand_mcm"] * fraction
                choices.append({"name": name, "village_id": village["id"], "source_id": route["source_id"],
                                "route": route, "amount": amount, "fraction": fraction})
                names.append(name)
        qp.linear_constraint({name: 1 for name in names}, "==", 1, f"one_choice_{village['id']}")
    linear = {choice["name"]: -choice["amount"] for choice in choices}
    quadratic = {}
    # Pairwise squared difference in satisfaction rates is the fairness term.
    by_village = defaultdict(list)
    for choice in choices:
        by_village[choice["village_id"]].append(choice)
    for left_id, right_id in combinations(by_village, 2):
        left = next(v for v in villages if v["id"] == left_id)
        right = next(v for v in villages if v["id"] == right_id)
        for a in by_village[left_id]:
            fa = a["amount"] / max(left["demand_mcm"], 1e-9)
            quadratic[(a["name"], a["name"])] = quadratic.get((a["name"], a["name"]), 0) + 0.3 * fa * fa
        for b in by_village[right_id]:
            fb = b["amount"] / max(right["demand_mcm"], 1e-9)
            quadratic[(b["name"], b["name"])] = quadratic.get((b["name"], b["name"]), 0) + 0.3 * fb * fb
        for a in by_village[left_id]:
            fa = a["amount"] / max(left["demand_mcm"], 1e-9)
            for b in by_village[right_id]:
                fb = b["amount"] / max(right["demand_mcm"], 1e-9)
                quadratic[(a["name"], b["name"])] = quadratic.get((a["name"], b["name"]), 0) - 0.6 * fa * fb
    qp.minimize(linear=linear, quadratic=quadratic)
    # Qiskit Optimization requires integer coefficients for converting linear inequalities
    # to binary slack bits. Constraints are conservatively rounded in milli-MCM units.
    # Constraints whose maximum possible use is below capacity are safely redundant and omitted.
    scale = 1000
    capacity_constraint_count = 0
    for source_id, budget in budgets.items():
        relevant = [c for c in choices if c["source_id"] == source_id]
        maximum = sum(max((c["amount"] / c["route"]["efficiency"] for c in relevant if c["village_id"] == village_id), default=0)
                      for village_id in by_village)
        if maximum > budget + 1e-9:
            coeff = {c["name"]: ceil((1 / c["route"]["efficiency"]) * scale - 1e-9) for c in relevant}
            qp.linear_constraint(coeff, "<=", floor(budget * scale + 1e-9), f"source_{source_id}")
            capacity_constraint_count += 1
    for edge in EDGES:
        relevant = [c for c in choices if any(x["id"] == edge["id"] for x in c["route"]["edges"])]
        maximum = sum(max((c["amount"] * _edge_coefficient(c["route"], edge["id"])
                           for c in relevant if c["village_id"] == village_id), default=0)
                      for village_id in by_village)
        if maximum > edge["capacity_mcm"] + 1e-9:
            coeff = {c["name"]: ceil(_edge_coefficient(c["route"], edge["id"]) * scale - 1e-9) for c in relevant}
            qp.linear_constraint(coeff, "<=", floor(edge["capacity_mcm"] * scale + 1e-9), f"edge_{edge['id']}")
            capacity_constraint_count += 1
    return qp, choices, routes, villages, capacity_constraint_count


def describe_qubo(include_transfer=False, villages=None, penalty=100.0, availability_factor=1.0):
    qp, choices, routes, villages, capacity_constraint_count = build_qubo_problem(
        include_transfer, villages, availability_factor=availability_factor
    )
    try:
        from qiskit_optimization.converters import QuadraticProgramToQubo
        qubo = QuadraticProgramToQubo(penalty=penalty).convert(qp)
        operator, offset = qubo.to_ising()
        return {
            "decision_variables": "x[village, source-route, tier] ∈ {0,1}; each connected village selects one source route and one allocation tier",
            "tiers": [0.0, 0.5, 1.0], "objective": "minimize weighted shortage, with pairwise squared satisfaction-rate differences as fairness penalty",
            "constraints": ["exactly one route/tier per village", "gross source withdrawal ≤ available storage after protected reserves and release limit",
                            "gross flow on each shared canal/transfer edge ≤ capacity"],
            "penalty_handling": "Qiskit Optimization QuadraticProgramToQubo converter encodes equality and inequality constraints with penalty terms and binary slack variables",
            "penalty_weight": penalty,
            "source_availability_factor": availability_factor,
            "capacity_constraint_scale": "integer milli-MCM coefficients; non-binding capacities are safely omitted",
            "active_source_and_edge_constraints": capacity_constraint_count,
            "base_binary_variables": len(choices), "qubo_binary_variables_including_slacks": qubo.get_num_binary_vars(),
            "qubo_linear": {str(k): float(v) for k, v in qubo.objective.linear.to_dict().items()},
            "qubo_quadratic": {str(k): float(v) for k, v in qubo.objective.quadratic.to_dict().items()},
            "ising_offset": float(offset), "ising_pauli_terms": str(operator), "connected_routes": [{"village_id": r["village_id"], "source_id": r["source_id"], "edges": [e["id"] for e in r["edges"]]} for r in routes],
            "limitations": ["Allocation is quantized to 0%, 50%, or 100% of each village demand.",
                            "A village selects one route; this encoding does not split its allocation across sources.",
                            "This is an educational small-instance QUBO, not a statewide operational model."],
        }
    except Exception as exc:
        raise RuntimeError(f"Could not convert allocation problem to QUBO: {exc}") from exc


def solve_qaoa(include_transfer=False, villages=None, reps=1, maxiter=30, seed=19, penalty=100.0, availability_factor=1.0):
    """Run QAOA with Qiskit's statevector simulator; never claim hardware or quantum advantage."""
    start = time.perf_counter()
    try:
        from qiskit.primitives import StatevectorSampler
        from qiskit_optimization.algorithms import MinimumEigenOptimizer
        from qiskit_optimization.minimum_eigensolvers import QAOA
        from qiskit_algorithms.optimizers import COBYLA
    except ImportError as exc:
        raise RuntimeError("QAOA simulation unavailable: install the pinned Qiskit dependencies") from exc
    from qiskit_optimization.converters import QuadraticProgramToQubo
    qp, choices, _, villages, _ = build_qubo_problem(
        include_transfer, villages, availability_factor=availability_factor
    )
    qubo = QuadraticProgramToQubo(penalty=penalty).convert(qp)
    num_qubits = qubo.get_num_binary_vars()
    if num_qubits > 20:
        raise ValueError(f"Statevector simulation capped at 20 qubits; this instance needs {num_qubits}. Select fewer villages.")
    algo = QAOA(sampler=StatevectorSampler(seed=seed, default_shots=1024), optimizer=COBYLA(maxiter=maxiter), reps=reps)
    result = MinimumEigenOptimizer(algo).solve(qp)
    selected = {name: round(float(value)) for name, value in zip([v.name for v in result.variables], result.x)}
    chosen = [c for c in choices if selected.get(c["name"], 0) == 1]
    allocations = {v["id"]: 0.0 for v in villages}
    source_use = defaultdict(float)
    edge_use = defaultdict(float)
    transfer_gross = 0.0
    for choice in chosen:
        amount = choice["amount"]
        gross = amount / choice["route"]["efficiency"]
        allocations[choice["village_id"]] = amount
        source_use[choice["source_id"]] += gross
        for edge in choice["route"]["edges"]:
            edge_use[edge["id"]] += amount * _edge_coefficient(choice["route"], edge["id"])
        if any(e["kind"] == "inter-basin transfer" for e in choice["route"]["edges"]):
            transfer_gross += gross
    violations = []
    for sid, amount in source_use.items():
        if amount > _budgets(include_transfer, availability_factor)[sid] + 1e-6:
            violations.append(f"source {sid} exceeds protected-release budget")
    for edge in EDGES:
        if edge_use[edge["id"]] > edge["capacity_mcm"] + 1e-6:
            violations.append(f"edge {edge['id']} exceeds capacity")
    total_demand = sum(v["demand_mcm"] for v in villages)
    total_allocated = sum(allocations.values())
    satisfactions = [allocations[v["id"]] / v["demand_mcm"] for v in villages if v["demand_mcm"]]
    output = {
        "method": "QAOA quantum simulation", "solver": "Qiskit QAOA + StatevectorSampler", "status": str(result.status),
        "allocations": [{"village_id": v["id"], "village_name": v["name"], "demand_mcm": v["demand_mcm"],
                         "allocated_mcm": round(allocations[v["id"]], 4), "shortage_mcm": round(v["demand_mcm"] - allocations[v["id"]], 4),
                         "satisfaction_pct": round(100 * allocations[v["id"]] / v["demand_mcm"], 1),
                         "connected": bool(any(c["village_id"] == v["id"] for c in choices))} for v in villages],
        "total_demand_mcm": round(total_demand, 4), "total_allocated_mcm": round(total_allocated, 4),
        "total_shortage_mcm": round(total_demand - total_allocated, 4),
        "allocation_fairness_index": round(min(satisfactions) * (1 - (max(satisfactions) - min(satisfactions))), 4) if satisfactions else 0.0,
        "transfer_gross_mcm": round(transfer_gross, 4), "feasible": not violations, "constraint_violations": violations,
        "execution_ms": round((time.perf_counter() - start) * 1000, 2), "simulator": True, "quantum_advantage_claimed": False,
        "qubo_binary_variables_including_slacks": num_qubits, "reps": reps, "maxiter": maxiter,
        "source_availability_factor": availability_factor,
        "limitations": ["QAOA samples a penalized discrete QUBO and may return an infeasible candidate; independent feasibility checks are applied.",
                        "Statevector results are simulator results. No quantum advantage is claimed."],
    }
    return output
