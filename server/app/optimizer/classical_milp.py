"""Primary classical MILP/LP optimization solver backed by HiGHS (highspy) behind a clean solver interface."""

from __future__ import annotations

import importlib.metadata
import math
import time
from abc import ABC, abstractmethod
from typing import Any

import highspy

from app.optimizer.fairness import compute_all_fairness_metrics, evaluate_naive_proportional_baseline
from app.optimizer.types import (
    ALL_DEMAND_CLASSES,
    DEMAND_CLASSES,
    PRIORITY_CLASS_WEIGHTS,
    SECONDS_PER_WEEK,
    OptimizationProblemInstance,
    OptimizerConfig,
    SolvedAllocationResult,
    SolvedVillageSummary,
)


def _active_demand_classes(instance: OptimizationProblemInstance) -> tuple[str, ...]:
    has_ext = any(
        k in {"environmental_flow", "delta"}
        for v in instance.villages
        for dmap in v.demands_by_scenario.values()
        for (_, k) in dmap.keys()
    )
    return ALL_DEMAND_CLASSES if has_ext else DEMAND_CLASSES


def _basin_sc(basin_code: str, sc: str) -> str:
    if "__" in sc:
        g_sc, k_sc = sc.split("__", 1)
        return g_sc if basin_code == "godavari" else k_sc
    return sc


SECONDS_PER_WEEK_VAL = SECONDS_PER_WEEK
VOL_UNIT = 1_000_000.0  # Solve internally in MCM so Simplex matrix coefficients stay well-conditioned [1e-4, 1e3]


class ClassicalSolverInterface(ABC):
    """Abstract solver interface allowing commercial backends (Gurobi/CPLEX/OR-Tools) alongside HiGHS."""

    @abstractmethod
    def solve(self, instance: OptimizationProblemInstance) -> SolvedAllocationResult:
        """Solve the hydraulic multi-period, multi-priority allocation instance."""


class HighsMilpSolver(ClassicalSolverInterface):
    """Production open-source MILP/LP solver powered by HiGHS (`highspy`) with dual shadow prices."""

    def solve(self, instance: OptimizationProblemInstance) -> SolvedAllocationResult:
        t0 = time.perf_counter()
        cfg = instance.config
        if cfg.scenario_pairs:
            scenarios = [f"{g}__{k}" for g, k in cfg.scenario_pairs]
        elif cfg.uncertainty_mode == "robust":
            scenarios = ["dry", "normal", "wet"]
        else:
            scenarios = [cfg.scenario if cfg.scenario in {"dry", "normal", "wet"} else "normal"]
        T = max(1, cfg.horizon_weeks)

        try:
            res = self._solve_scenarios_model(instance, scenarios, T)
            res.solve_time_ms = round((time.perf_counter() - t0) * 1000.0, 2)
            return res
        except Exception as exc:
            diag = self._diagnose_infeasibility(instance, scenarios, T, str(exc))
            expl_list = [d["explanation"] for d in diag] if diag else [f"Optimization failed: {exc}"]
            return SolvedAllocationResult(
                status="failed",
                solver_name="HiGHS MILP/LP",
                solver_version=f"highspy-{importlib.metadata.version('highspy')}",
                objective_value=0.0,
                solve_time_ms=round((time.perf_counter() - t0) * 1000.0, 2),
                fairness_metrics={},
                proportional_baseline={},
                village_summaries=[],
                period_deliveries=[],
                edge_flows=[],
                reservoir_trajectories=[],
                constraint_shadows=[],
                safety_checks={
                    "hard_constraints_ok": False,
                    "infeasible": True,
                    "error": str(exc),
                },
                explanations=expl_list,
                infeasibility_diagnostics=diag,
            )

    def _build_and_run_lp_or_milp(
        self,
        instance: OptimizationProblemInstance,
        scenarios: list[str],
        T: int,
        *,
        cfg: OptimizerConfig,
        fixed_binaries: dict[str, float] | None = None,
        drinking_upper_bounds: dict[tuple[str, int, int], float] | None = None,
        deficit_stage2_cap: dict[str, float] | None = None,
        lex_stage: int = 0,  # 0=normal weighted, 1=drinking_only, 2=ag+fairness, 3=loss+storage
    ) -> tuple[highspy.Highs, dict[str, Any]]:
        h = highspy.Highs()  # type: ignore[no-untyped-call]
        h.silent()
        h.setOptionValue("random_seed", cfg.random_seed)
        h.setOptionValue("time_limit", 25.0)
        if fixed_binaries is None:
            h.setOptionValue("mip_rel_gap", 0.005)

        dt_sec = SECONDS_PER_WEEK
        dt_mcm = dt_sec / VOL_UNIT
        sources_by_id = {s.reservoir_id: s for s in instance.sources}
        source_by_node = {s.source_node_id: s for s in instance.sources}
        village_by_node = {v.node_id: v for v in instance.villages}
        in_edges_by_node: dict[str, list[int]] = {nid: [] for nid in instance.all_node_ids}
        out_edges_by_node: dict[str, list[int]] = {nid: [] for nid in instance.all_node_ids}
        for idx_e, e in enumerate(instance.edges):
            if e.from_node_id in out_edges_by_node:
                out_edges_by_node[e.from_node_id].append(idx_e)
            if e.to_node_id in in_edges_by_node:
                in_edges_by_node[e.to_node_id].append(idx_e)

        transfer_in_by_res: dict[str, list[int]] = {s.reservoir_id: [] for s in instance.sources}
        transfer_out_by_res: dict[str, list[int]] = {s.reservoir_id: [] for s in instance.sources}
        for idx_l, lk in enumerate(instance.transfer_links):
            if lk.from_reservoir_id in transfer_out_by_res:
                transfer_out_by_res[lk.from_reservoir_id].append(idx_l)
            if lk.to_reservoir_id and lk.to_reservoir_id in transfer_in_by_res:
                transfer_in_by_res[lk.to_reservoir_id].append(idx_l)

        escape_set = set(instance.escape_node_ids)
        active_classes = _active_demand_classes(instance)
        var_refs: dict[str, Any] = {
            "x": {},
            "z": {},
            "a": {},
            "u": {},
            "r": {},
            "S": {},
            "tau": {},
            "y": {},
            "spill": {},
            "M": {},
            "HT": {},
            "Smin_G": {},
            "gmin_G": {},
            "z_robust": None,
            "named_constrs": [],
            "active_classes": active_classes,
        }

        has_fixed_transfer = any(lk.fixed_transfer_mcm_by_period is not None for lk in instance.transfer_links)
        is_milp = fixed_binaries is None and (
            cfg.enable_warabandi_rotation or (cfg.enable_transfer_binary and not has_fixed_transfer)
        )

        # Shared binary gate / transfer variables across scenarios
        for t in range(1, T + 1):
            for idx_e, e in enumerate(instance.edges):
                if cfg.enable_warabandi_rotation and e.allow_rotation:
                    name_z = f"z_{idx_e}_{t}"
                    if fixed_binaries is not None:
                        val_f = round(fixed_binaries.get(name_z, 1.0))
                        var_refs["z"][(idx_e, t)] = h.addVariable(lb=val_f, ub=val_f, name=name_z)
                    else:
                        var_refs["z"][(idx_e, t)] = h.addBinary(name=name_z)
            for idx_l, lk in enumerate(instance.transfer_links):
                if cfg.enable_transfer_binary and lk.fixed_transfer_mcm_by_period is None:
                    name_y = f"y_{idx_l}_{t}"
                    if fixed_binaries is not None:
                        val_y = round(fixed_binaries.get(name_y, 1.0))
                        var_refs["y"][(idx_l, t)] = h.addVariable(lb=val_y, ub=val_y, name=name_y)
                    else:
                        var_refs["y"][(idx_l, t)] = h.addBinary(name=name_y)

        # Optional MILP minimum run-length (L_min consecutive active weeks)
        if cfg.enable_transfer_binary and cfg.enforce_min_run_length:
            for idx_l, lk in enumerate(instance.transfer_links):
                if lk.fixed_transfer_mcm_by_period is not None or lk.min_run_weeks <= 1:
                    continue
                L_min = min(T, lk.min_run_weeks)
                for t in range(1, T + 1):
                    y_cur = var_refs["y"].get((idx_l, t))
                    if y_cur is None:
                        continue
                    y_prev = var_refs["y"].get((idx_l, t - 1)) if t > 1 else 0.0
                    for tau_t in range(t, min(T, t + L_min - 1) + 1):
                        y_fut = var_refs["y"].get((idx_l, tau_t))
                        if y_fut is not None:
                            h.addConstr(y_cur - y_prev <= y_fut)

        scenario_objectives: dict[str, Any] = {}

        for sc in scenarios:
            total_sc_demand = (
                sum(
                    v.demands_by_scenario.get(
                        _basin_sc(v.basin_code, sc), v.demands_by_scenario.get("normal", {})
                    ).get((t, k), 0.0)
                    for v in instance.villages
                    for t in range(1, T + 1)
                    for k in active_classes
                )
                / VOL_UNIT
            )
            norm_d = max(1e-4, total_sc_demand)

            # Variables per scenario sc (in MCM)
            for t in range(1, T + 1):
                for idx_e, e in enumerate(instance.edges):
                    cap_mcm = max(0.0, e.capacity_m3s) * dt_mcm
                    min_mcm = max(0.0, min(cap_mcm, e.min_flow_m3s * dt_mcm))
                    lb_x = 0.0 if ((idx_e, t) in var_refs["z"]) else min_mcm
                    var_refs["x"][(sc, idx_e, t)] = h.addVariable(
                        lb=lb_x, name=f"x_{sc}_{idx_e}_{t}"
                    )

                for s in instance.sources:
                    dead_mcm = s.dead_storage_m3 / VOL_UNIT
                    live_mcm = s.live_storage_m3 / VOL_UNIT
                    max_rel_mcm = max(0.0, s.max_release_m3s) * dt_mcm
                    max_stor_mcm = dead_mcm + live_mcm
                    var_refs["r"][(sc, s.reservoir_id, t)] = h.addVariable(
                        lb=0.0, ub=max_rel_mcm, name=f"r_{sc}_{s.code}_{t}"
                    )
                    var_refs["S"][(sc, s.reservoir_id, t)] = h.addVariable(
                        lb=min(dead_mcm, max_stor_mcm),
                        ub=max_stor_mcm,
                        name=f"S_{sc}_{s.code}_{t}",
                    )
                    if t == T:
                        co_frac = s.carry_over_fraction if s.carry_over_fraction is not None else cfg.carry_over_fraction
                        carry_floor = min(max_stor_mcm, dead_mcm + co_frac * live_mcm)
                        c_co = h.addConstr(var_refs["S"][(sc, s.reservoir_id, t)] >= carry_floor)
                        var_refs["named_constrs"].append(
                            (c_co, "carry_over_reserve", s.code, t, sc, carry_floor * VOL_UNIT)
                        )
                    min_env_rel_mcm = min(
                        max_rel_mcm,
                        max(0.0, s.env_flow_m3s + s.downstream_req_m3s) * dt_mcm,
                    )
                    if min_env_rel_mcm > 1e-6:
                        c_env_r = h.addConstr(var_refs["r"][(sc, s.reservoir_id, t)] >= min_env_rel_mcm)
                        var_refs["named_constrs"].append(
                            (c_env_r, "source_env_flow", s.code, t, sc, min_env_rel_mcm * VOL_UNIT)
                        )

                for idx_l, lk in enumerate(instance.transfer_links):
                    if lk.fixed_transfer_mcm_by_period is not None and t - 1 < len(lk.fixed_transfer_mcm_by_period):
                        fixed_val = max(0.0, float(lk.fixed_transfer_mcm_by_period[t - 1]))
                        var_refs["tau"][(sc, idx_l, t)] = h.addVariable(
                            lb=fixed_val, ub=fixed_val, name=f"tau_{sc}_{idx_l}_{t}"
                        )
                    else:
                        var_refs["tau"][(sc, idx_l, t)] = h.addVariable(
                            lb=0.0, name=f"tau_{sc}_{idx_l}_{t}"
                        )

                for v in instance.villages:
                    v_sc = _basin_sc(v.basin_code, sc)
                    d_map = v.demands_by_scenario.get(v_sc, v.demands_by_scenario.get("normal", {}))
                    for k in active_classes:
                        dem_mcm = max(0.0, d_map.get((t, k), 0.0)) / VOL_UNIT
                        ub_u = dem_mcm
                        if k == "drinking" and cfg.enforce_hard_drinking:
                            ub_u = 0.0
                        if drinking_upper_bounds is not None and k == "drinking":
                            ub_u = min(ub_u, drinking_upper_bounds.get((sc, v.village_lgd_code, t), dem_mcm))
                        var_refs["a"][(sc, v.village_lgd_code, t, k)] = h.addVariable(
                            lb=0.0, ub=dem_mcm, name=f"a_{sc}_{v.village_lgd_code}_{t}_{k}"
                        )
                        var_refs["u"][(sc, v.village_lgd_code, t, k)] = h.addVariable(
                            lb=0.0, ub=ub_u, name=f"u_{sc}_{v.village_lgd_code}_{t}_{k}"
                        )

            # Constraints: demand balance, node mass balance, edge rotation, reservoir balance, legal limits
            for t in range(1, T + 1):
                for v in instance.villages:
                    v_sc = _basin_sc(v.basin_code, sc)
                    d_map = v.demands_by_scenario.get(v_sc, v.demands_by_scenario.get("normal", {}))
                    for k in active_classes:
                        dem_mcm = max(0.0, d_map.get((t, k), 0.0)) / VOL_UNIT
                        c_dem = h.addConstr(
                            var_refs["a"][(sc, v.village_lgd_code, t, k)]
                            + var_refs["u"][(sc, v.village_lgd_code, t, k)]
                            == dem_mcm
                        )
                        var_refs["named_constrs"].append(
                            (c_dem, "demand_balance", f"V{v.village_lgd_code}_{k}", t, sc, dem_mcm * VOL_UNIT)
                        )

                # Edge capacity & rotation coupling
                for idx_e, e in enumerate(instance.edges):
                    cap_mcm = max(0.0, e.capacity_m3s) * dt_mcm
                    min_mcm = max(0.0, min(cap_mcm, e.min_flow_m3s * dt_mcm))
                    x_var = var_refs["x"][(sc, idx_e, t)]
                    if (idx_e, t) in var_refs["z"]:
                        z_var = var_refs["z"][(idx_e, t)]
                        h.addConstr(x_var <= cap_mcm * z_var)
                        if min_mcm > 0:
                            h.addConstr(x_var >= min_mcm * z_var)
                    else:
                        c_cap = h.addConstr(x_var <= cap_mcm)
                        var_refs["named_constrs"].append(
                            (c_cap, "edge_capacity", e.edge_code, t, sc, cap_mcm * VOL_UNIT)
                        )

                # Transfer link binary + donor reservoir reserve protection
                for idx_l, lk in enumerate(instance.transfer_links):
                    link_hrs = max(0.0, min(168.0, float(lk.operating_hours_per_week)))
                    is_in_season = lk.seasonal_active_weeks is None or t in lk.seasonal_active_weeks
                    max_tr = (
                        max(0.0, lk.max_transfer_m3s) * link_hrs * 3600.0 * max(0.0, lk.capacity_scale) / VOL_UNIT
                        if is_in_season
                        else 0.0
                    )
                    min_tr = (
                        max(0.0, min(max_tr, lk.min_flow_m3s * link_hrs * 3600.0 / VOL_UNIT))
                        if is_in_season
                        else 0.0
                    )
                    tau_v = var_refs["tau"][(sc, idx_l, t)]
                    fixed_t = (
                        float(lk.fixed_transfer_mcm_by_period[t - 1])
                        if (lk.fixed_transfer_mcm_by_period is not None and t - 1 < len(lk.fixed_transfer_mcm_by_period))
                        else None
                    )
                    y_link = var_refs["y"].get((idx_l, t))
                    if y_link is not None and fixed_t is None:
                        h.addConstr(tau_v <= max_tr * y_link)
                        if min_tr > 0:
                            h.addConstr(tau_v >= min_tr * y_link)
                        c_tr = h.addConstr(tau_v <= max_tr)
                        var_refs["named_constrs"].append((c_tr, "transfer_capacity", lk.code, t, sc, max_tr * VOL_UNIT))
                    else:
                        c_tr = h.addConstr(tau_v <= max_tr)
                        var_refs["named_constrs"].append((c_tr, "transfer_capacity", lk.code, t, sc, max_tr * VOL_UNIT))

                    donor = sources_by_id.get(lk.from_reservoir_id)
                    if donor is not None:
                        dead_d_mcm = donor.dead_storage_m3 / VOL_UNIT
                        prot_extra_mcm = (lk.donor_protection_fraction * donor.live_storage_m3) / VOL_UNIT
                        if fixed_t is not None:
                            if fixed_t > 1e-6:
                                c_dp = h.addConstr(var_refs["S"][(sc, donor.reservoir_id, t)] >= dead_d_mcm + prot_extra_mcm)
                                var_refs["named_constrs"].append(
                                    (c_dp, "source_protection", lk.code, t, sc, (dead_d_mcm + prot_extra_mcm) * VOL_UNIT)
                                )
                        elif y_link is not None:
                            c_dp = h.addConstr(var_refs["S"][(sc, donor.reservoir_id, t)] >= dead_d_mcm + prot_extra_mcm * y_link)
                            var_refs["named_constrs"].append(
                                (c_dp, "source_protection", lk.code, t, sc, (dead_d_mcm + prot_extra_mcm) * VOL_UNIT)
                            )
                        elif not (cfg.run_type == "transfer_scenario" and max_tr <= 1e-9):
                            c_dp = h.addConstr(var_refs["S"][(sc, donor.reservoir_id, t)] >= dead_d_mcm + prot_extra_mcm)
                            var_refs["named_constrs"].append(
                                (c_dp, "source_protection", lk.code, t, sc, (dead_d_mcm + prot_extra_mcm) * VOL_UNIT)
                            )

                    # Essential donor-basin demand satisfaction before any inter-basin transfer
                    if cfg.enable_source_protection_gate and donor is not None:
                        ess_classes = tuple(
                            c for c in ("drinking", "environmental_flow", "delta") if c in active_classes
                        )
                        godavari_villages = [
                            v for v in instance.villages if v.basin_code == donor.basin_code
                        ]
                        if ess_classes and godavari_villages:
                            ess_dem_mcm = (
                                sum(
                                    v.demands_by_scenario.get(
                                        _basin_sc(v.basin_code, sc), v.demands_by_scenario.get("normal", {})
                                    ).get((t, k), 0.0)
                                    for v in godavari_villages
                                    for k in ess_classes
                                )
                                / VOL_UNIT
                            )
                            ess_unmet_expr = sum(
                                var_refs["u"][(sc, v.village_lgd_code, t, k)]
                                for v in godavari_villages
                                for k in ess_classes
                            )
                            if fixed_t is not None and fixed_t > 1e-6:
                                c_spg = h.addConstr(ess_unmet_expr <= 0.0)
                                var_refs["named_constrs"].append((c_spg, "source_essential_gate", lk.code, t, sc, 0.0))
                            elif y_link is not None and ess_dem_mcm > 1e-9:
                                c_spg = h.addConstr(ess_unmet_expr <= ess_dem_mcm * (1.0 - y_link))
                                var_refs["named_constrs"].append((c_spg, "source_essential_gate", lk.code, t, sc, 0.0))

                # Node mass balance across all network vertices
                for nid in instance.all_node_ids:
                    inflow_expr = sum(
                        (1.0 - max(0.0, min(0.99, instance.edges[ie].loss_coefficient)))
                        * var_refs["x"][(sc, ie, t)]
                        for ie in in_edges_by_node[nid]
                    )
                    for idx_l, lk in enumerate(instance.transfer_links):
                        if lk.to_node_id == nid and (
                            not lk.to_reservoir_id or lk.to_reservoir_id not in sources_by_id
                        ):
                            inflow_expr = inflow_expr + (1.0 - lk.loss_fraction) * var_refs["tau"][(sc, idx_l, t)]

                    outflow_expr = sum(var_refs["x"][(sc, oe, t)] for oe in out_edges_by_node[nid])
                    for idx_l, lk in enumerate(instance.transfer_links):
                        if lk.from_node_id == nid and lk.from_reservoir_id not in sources_by_id:
                            outflow_expr = outflow_expr + var_refs["tau"][(sc, idx_l, t)]

                    if nid in source_by_node:
                        s_obj = source_by_node[nid]
                        c_sb = h.addConstr(outflow_expr <= var_refs["r"][(sc, s_obj.reservoir_id, t)])
                        var_refs["named_constrs"].append(
                            (c_sb, "source_release_cap", s_obj.code, t, sc, s_obj.max_release_m3s * dt_sec)
                        )
                    elif nid in village_by_node:
                        v_obj = village_by_node[nid]
                        deliv_sum = sum(
                            var_refs["a"][(sc, v_obj.village_lgd_code, t, k)] for k in active_classes
                        )
                        h.addConstr(inflow_expr - outflow_expr == deliv_sum)
                    elif nid in escape_set:
                        # Barrage / escape structures can release surplus river env-flow to downstream estuary
                        sp_var = h.addVariable(lb=0.0, name=f"spill_{sc}_{nid}_{t}")
                        var_refs["spill"][(sc, nid, t)] = sp_var
                        h.addConstr(inflow_expr - outflow_expr - sp_var == 0.0)
                    else:
                        h.addConstr(inflow_expr == outflow_expr)

                # Reservoir mass balance S[t] = S[t-1] + inflow[t] - release[t] - evap[t] + transfers
                for s in instance.sources:
                    s_sc = _basin_sc(s.basin_code, sc)
                    inflow_mcm = s.inflows_by_scenario.get(s_sc, s.inflows_by_scenario.get("normal", [0.0] * T))[t - 1] / VOL_UNIT
                    evap_mcm = (s.evap_m3_per_period[t - 1] if t - 1 < len(s.evap_m3_per_period) else 0.0) / VOL_UNIT
                    prev_S: Any = (
                        (s.initial_storage_m3 / VOL_UNIT)
                        if t == 1
                        else var_refs["S"][(sc, s.reservoir_id, t - 1)]
                    )
                    net_trans = sum(
                        (1.0 - instance.transfer_links[il].loss_fraction) * var_refs["tau"][(sc, il, t)]
                        for il in transfer_in_by_res[s.reservoir_id]
                    ) - sum(var_refs["tau"][(sc, il, t)] for il in transfer_out_by_res[s.reservoir_id])
                    h.addConstr(
                        var_refs["S"][(sc, s.reservoir_id, t)]
                        == prev_S + inflow_mcm - var_refs["r"][(sc, s.reservoir_id, t)] - evap_mcm + net_trans
                    )

            # Prompt 4 Legal & Environmental Constraints
            edge_idx_by_code = {e.edge_code: i for i, e in enumerate(instance.edges)}
            edge_idx_by_id = {e.edge_id: i for i, e in enumerate(instance.edges)}
            link_idx_by_id = {lk.link_id: i for i, lk in enumerate(instance.transfer_links)}
            link_idx_by_code = {lk.code: i for i, lk in enumerate(instance.transfer_links)}

            for lc in instance.legal_constraints:
                if lc.constraint_type == "environmental_flow":
                    rate_m3s = (
                        lc.limit_value_si
                        if lc.original_unit.lower() in {"m3/s", "cumecs", "cusecs"}
                        else lc.limit_value_si / (365.0 * 86400.0)
                    )
                    min_period_mcm = max(0.0, rate_m3s) * dt_mcm
                    ie = edge_idx_by_id.get(lc.applies_to_id)
                    if ie is None:
                        ie = edge_idx_by_code.get(lc.applies_to_id)
                    if ie is not None:
                        e_cap_mcm = instance.edges[ie].capacity_m3s * dt_mcm
                        applied_min_mcm = min(min_period_mcm, e_cap_mcm)
                        for t in range(1, T + 1):
                            c_ef = h.addConstr(var_refs["x"][(sc, ie, t)] >= applied_min_mcm)
                            var_refs["named_constrs"].append(
                                (c_ef, "legal_env_flow", lc.code, t, sc, applied_min_mcm * VOL_UNIT)
                            )
                    else:
                        target_res = next(
                            (s for s in instance.sources if s.reservoir_id == lc.applies_to_id or s.code == lc.applies_to_id),
                            None,
                        )
                        if target_res is not None:
                            applied_min_mcm = min(min_period_mcm, target_res.max_release_m3s * dt_mcm)
                            for t in range(1, T + 1):
                                c_ef_r = h.addConstr(var_refs["r"][(sc, target_res.reservoir_id, t)] >= applied_min_mcm)
                                var_refs["named_constrs"].append(
                                    (c_ef_r, "legal_env_flow", lc.code, t, sc, applied_min_mcm * VOL_UNIT)
                                )
                elif lc.constraint_type == "drinking_water_reserve":
                    target_res = next(
                        (s for s in instance.sources if s.reservoir_id == lc.applies_to_id or s.code == lc.applies_to_id),
                        instance.sources[0] if instance.sources else None,
                    )
                    if target_res is not None:
                        req_mcm = min(lc.limit_value_si / VOL_UNIT, (target_res.live_storage_m3 / VOL_UNIT) * 0.65)
                        floor_mcm = (target_res.dead_storage_m3 / VOL_UNIT) + req_mcm
                        for t in range(1, T + 1):
                            c_dr = h.addConstr(var_refs["S"][(sc, target_res.reservoir_id, t)] >= floor_mcm)
                            var_refs["named_constrs"].append(
                                (c_dr, "legal_drinking_reserve", lc.code, t, sc, floor_mcm * VOL_UNIT)
                            )
                elif lc.constraint_type in {"tribunal_award", "agreement"}:
                    il = link_idx_by_id.get(lc.applies_to_id)
                    if il is None:
                        il = link_idx_by_code.get(lc.applies_to_id)
                    if il is not None:
                        horizon_cap_mcm = (
                            (lc.limit_value_si / VOL_UNIT) * (T / 52.0)
                            if lc.period == "annual"
                            else (lc.limit_value_si / VOL_UNIT)
                        )
                        c_trb = h.addConstr(
                            sum(var_refs["tau"][(sc, il, t)] for t in range(1, T + 1)) <= max(0.0, horizon_cap_mcm)
                        )
                        var_refs["named_constrs"].append(
                            (c_trb, "legal_tribunal_cap", lc.code, T, sc, max(0.0, horizon_cap_mcm * VOL_UNIT))
                        )
                    else:
                        target_res = next(
                            (s for s in instance.sources if s.reservoir_id == lc.applies_to_id or s.code == lc.applies_to_id),
                            None,
                        )
                        if target_res is not None:
                            if lc.original_unit.lower() in {"m3/s", "cumecs", "cusecs"}:
                                per_cap_mcm = max(0.0, lc.limit_value_si) * dt_mcm
                                for t in range(1, T + 1):
                                    c_tr_r = h.addConstr(var_refs["r"][(sc, target_res.reservoir_id, t)] <= per_cap_mcm)
                                    var_refs["named_constrs"].append(
                                        (c_tr_r, "legal_tribunal_cap", lc.code, t, sc, per_cap_mcm * VOL_UNIT)
                                    )
                            else:
                                horizon_cap_mcm = (
                                    (lc.limit_value_si / VOL_UNIT) * (T / 52.0)
                                    if lc.period == "annual"
                                    else (lc.limit_value_si / VOL_UNIT)
                                )
                                c_tr_rh = h.addConstr(
                                    sum(var_refs["r"][(sc, target_res.reservoir_id, t)] for t in range(1, T + 1))
                                    <= max(0.0, horizon_cap_mcm)
                                )
                                var_refs["named_constrs"].append(
                                    (c_tr_rh, "legal_tribunal_cap", lc.code, T, sc, max(0.0, horizon_cap_mcm * VOL_UNIT))
                                )

            # Village seasonal deficit ratios for fairness metric
            village_def_ratios: list[Any] = []
            village_reaches: list[str] = []
            for v in instance.villages:
                v_sc = _basin_sc(v.basin_code, sc)
                d_map = v.demands_by_scenario.get(v_sc, v.demands_by_scenario.get("normal", {}))
                v_tot_dem_mcm = (
                    sum(max(0.0, d_map.get((t, k), 0.0)) for t in range(1, T + 1) for k in active_classes)
                    / VOL_UNIT
                )
                v_tot_u_mcm = sum(
                    var_refs["u"][(sc, v.village_lgd_code, t, k)]
                    for t in range(1, T + 1)
                    for k in active_classes
                )
                ratio_expr = v_tot_u_mcm / max(1e-6, v_tot_dem_mcm)
                village_def_ratios.append((v.village_lgd_code, ratio_expr))
                village_reaches.append(v.reach_position)

            fairness_term: Any = 0.0
            if cfg.fairness_metric == "max_min":
                M_var = h.addVariable(lb=0.0, ub=1.0, name=f"M_{sc}")
                var_refs["M"][sc] = M_var
                for _, r_expr in village_def_ratios:
                    h.addConstr(r_expr <= M_var)
                fairness_term = M_var
            elif cfg.fairness_metric == "head_tail_gap":
                HT_var = h.addVariable(lb=0.0, ub=1.0, name=f"HT_{sc}")
                var_refs["HT"][sc] = HT_var
                h_ratios = [r for (_, r), rp in zip(village_def_ratios, village_reaches) if rp == "head"]
                t_ratios = [r for (_, r), rp in zip(village_def_ratios, village_reaches) if rp == "tail"]
                if h_ratios and t_ratios:
                    h_avg = sum(h_ratios) / len(h_ratios)
                    t_avg = sum(t_ratios) / len(t_ratios)
                    h.addConstr(HT_var >= t_avg - h_avg)
                    h.addConstr(HT_var >= h_avg - t_avg)
                fairness_term = HT_var
            elif cfg.fairness_metric == "gini":
                n_v = len(village_def_ratios)
                if n_v >= 2 and n_v <= 60:
                    pair_sum: Any = 0.0
                    for i in range(n_v):
                        gi = 1.0 - village_def_ratios[i][1]
                        for j in range(i + 1, n_v):
                            gj = 1.0 - village_def_ratios[j][1]
                            dij = h.addVariable(lb=0.0, ub=1.0, name=f"d_{sc}_{i}_{j}")
                            h.addConstr(dij >= gi - gj)
                            h.addConstr(dij >= gj - gi)
                            pair_sum = pair_sum + dij
                    fairness_term = pair_sum / float(n_v * n_v)
                elif n_v >= 2:
                    avg_d = sum(r for _, r in village_def_ratios) / float(n_v)
                    mad_sum: Any = 0.0
                    for i, (_, r_expr) in enumerate(village_def_ratios):
                        di = h.addVariable(lb=0.0, ub=1.0, name=f"dmad_{sc}_{i}")
                        h.addConstr(di >= r_expr - avg_d)
                        h.addConstr(di >= avg_d - r_expr)
                        mad_sum = mad_sum + di
                    fairness_term = mad_sum / float(n_v)
            elif cfg.fairness_metric == "proportional_fair":
                # 4-tier piecewise convex deficit penalty emphasizing severe deficit reductions
                pf_terms: list[Any] = []
                for idx_v, (_, r_expr) in enumerate(village_def_ratios):
                    s_hi = h.addVariable(lb=0.0, ub=1.0, name=f"pf_hi_{sc}_{idx_v}")
                    s_mid = h.addVariable(lb=0.0, ub=1.0, name=f"pf_mid_{sc}_{idx_v}")
                    h.addConstr(s_hi >= r_expr - 0.50)  # deficit > 50%
                    h.addConstr(s_mid >= r_expr - 0.25)  # deficit > 25%
                    pf_terms.append(r_expr + 1.5 * s_mid + 3.0 * s_hi)
                fairness_term = sum(pf_terms) / max(1, len(pf_terms))

            # Objective components for scenario sc
            drinking_def_term = (
                sum(
                    var_refs["u"][(sc, v.village_lgd_code, t, k)]
                    for v in instance.villages
                    for t in range(1, T + 1)
                    for k in active_classes
                    if k in {"drinking", "environmental_flow"}
                )
                / norm_d
            )
            weighted_def_term = (
                sum(
                    PRIORITY_CLASS_WEIGHTS[k] * var_refs["u"][(sc, v.village_lgd_code, t, k)]
                    for v in instance.villages
                    for t in range(1, T + 1)
                    for k in active_classes
                )
                / norm_d
            )
            ag_def_term = (
                sum(
                    PRIORITY_CLASS_WEIGHTS[k] * var_refs["u"][(sc, v.village_lgd_code, t, k)]
                    for v in instance.villages
                    for t in range(1, T + 1)
                    for k in active_classes
                    if k not in {"drinking", "environmental_flow"}
                )
                / norm_d
            )
            loss_term = (
                sum(
                    max(0.0, instance.edges[ie].loss_coefficient) * var_refs["x"][(sc, ie, t)]
                    for ie in range(len(instance.edges))
                    for t in range(1, T + 1)
                )
                / norm_d
            )
            end_storage_term = (
                sum(
                    var_refs["S"][(sc, s.reservoir_id, T)]
                    for s in instance.sources
                )
                / norm_d
            )
            transfer_term = (
                sum(
                    var_refs["tau"][(sc, il, t)]
                    for il in range(len(instance.transfer_links))
                    for t in range(1, T + 1)
                )
                / norm_d
            )

            # Extended Dual-Basin Security, Energy Cost & Per-Basin Future Storage Terms
            w = cfg.weights
            godavari_sources = [s for s in instance.sources if s.basin_code == "godavari"]
            krishna_sources = [s for s in instance.sources if s.basin_code != "godavari"]
            godavari_villages = [v for v in instance.villages if v.basin_code == "godavari"]

            prot_godavari_term: Any = 0.0
            if w.protect_godavari > 0 and godavari_sources:
                smin_g = h.addVariable(lb=0.0, ub=1.0, name=f"SminG_{sc}")
                gmin_g = h.addVariable(lb=0.0, ub=1.0, name=f"gminG_{sc}")
                var_refs["Smin_G"][sc] = smin_g
                var_refs["gmin_G"][sc] = gmin_g
                for sg in godavari_sources:
                    live_g = max(1e-4, sg.live_storage_m3 / VOL_UNIT)
                    dead_g = sg.dead_storage_m3 / VOL_UNIT
                    for t in range(1, T + 1):
                        h.addConstr(smin_g <= (var_refs["S"][(sc, sg.reservoir_id, t)] - dead_g) / live_g)
                if godavari_villages:
                    for vg in godavari_villages:
                        vg_sc = _basin_sc(vg.basin_code, sc)
                        d_map_g = vg.demands_by_scenario.get(vg_sc, vg.demands_by_scenario.get("normal", {}))
                        dem_g = sum(max(0.0, d_map_g.get((t, k), 0.0)) for t in range(1, T + 1) for k in active_classes) / VOL_UNIT
                        u_g = sum(var_refs["u"][(sc, vg.village_lgd_code, t, k)] for t in range(1, T + 1) for k in active_classes)
                        h.addConstr(gmin_g <= 1.0 - (u_g / max(1e-6, dem_g)))
                else:
                    h.addConstr(gmin_g <= 1.0)
                prot_godavari_term = 0.65 * smin_g + 0.35 * gmin_g

            energy_term: Any = 0.0
            if w.energy > 0 and instance.transfer_links:
                max_energy_ref = max(
                    1.0,
                    sum(
                        (lk.energy_cost_kwh_mcm / 1000.0) * (lk.max_transfer_m3s * dt_mcm) * T
                        for lk in instance.transfer_links
                    ),
                )
                energy_term = (
                    sum(
                        (max(0.0, lk.energy_cost_kwh_mcm) / 1000.0) * var_refs["tau"][(sc, il, t)]
                        for il, lk in enumerate(instance.transfer_links)
                        for t in range(1, T + 1)
                    )
                    / max_energy_ref
                )

            fut_g_term: Any = 0.0
            if w.future_storage_godavari > 0 and godavari_sources:
                tot_live_g = max(1e-4, sum(s.live_storage_m3 / VOL_UNIT for s in godavari_sources))
                fut_g_term = sum(
                    var_refs["S"][(sc, s.reservoir_id, T)] - (s.dead_storage_m3 / VOL_UNIT)
                    for s in godavari_sources
                ) / tot_live_g

            fut_k_term: Any = 0.0
            if w.future_storage_krishna > 0 and krishna_sources:
                tot_live_k = max(1e-4, sum(s.live_storage_m3 / VOL_UNIT for s in krishna_sources))
                fut_k_term = sum(
                    var_refs["S"][(sc, s.reservoir_id, T)] - (s.dead_storage_m3 / VOL_UNIT)
                    for s in krishna_sources
                ) / tot_live_k

            if deficit_stage2_cap is not None and sc in deficit_stage2_cap:
                h.addConstr(ag_def_term + cfg.weights.fairness * fairness_term <= deficit_stage2_cap[sc])

            if lex_stage == 1:
                scenario_objectives[sc] = drinking_def_term
            elif lex_stage == 2:
                scenario_objectives[sc] = w.deficit * ag_def_term + w.fairness * fairness_term
            elif lex_stage == 3:
                scenario_objectives[sc] = (
                    w.loss * loss_term
                    + w.transfer * transfer_term
                    + w.energy * energy_term
                    - w.storage * end_storage_term
                    - w.protect_godavari * prot_godavari_term
                    - w.future_storage_godavari * fut_g_term
                    - w.future_storage_krishna * fut_k_term
                )
            else:
                scenario_objectives[sc] = (
                    w.deficit * weighted_def_term
                    + w.fairness * fairness_term
                    + w.loss * loss_term
                    + w.transfer * transfer_term
                    + w.energy * energy_term
                    - w.storage * end_storage_term
                    - w.protect_godavari * prot_godavari_term
                    - w.future_storage_godavari * fut_g_term
                    - w.future_storage_krishna * fut_k_term
                )

        if cfg.uncertainty_mode == "robust" and len(scenarios) > 1:
            z_rob = h.addVariable(lb=-1e6, ub=1e6, name="Z_robust")
            var_refs["z_robust"] = z_rob
            for sc in scenarios:
                h.addConstr(scenario_objectives[sc] <= z_rob)
            # Combine worst-case minimax with small expected value tie-breaker
            exp_obj = sum(scenario_objectives[sc] for sc in scenarios) / float(len(scenarios))
            h.minimize(0.85 * z_rob + 0.15 * exp_obj)
        else:
            h.minimize(scenario_objectives[scenarios[0]])

        h.run()
        var_refs["scenario_objectives"] = scenario_objectives
        var_refs["is_milp"] = is_milp
        return h, var_refs

    def _solve_scenarios_model(
        self,
        instance: OptimizationProblemInstance,
        scenarios: list[str],
        T: int,
    ) -> SolvedAllocationResult:
        cfg = instance.config
        if cfg.objective_mode == "lexicographic":
            # Stage 1: Protect drinking tier strictly
            h1, r1 = self._build_and_run_lp_or_milp(instance, scenarios, T, cfg=cfg, lex_stage=1)
            sol1 = h1.getSolution()
            drink_caps: dict[tuple[str, int, int], float] = {}
            for (sc, v_lgd, t, k), var_ref in r1["u"].items():
                if k == "drinking":
                    drink_caps[(sc, v_lgd, t)] = float(sol1.col_value[var_ref.index]) + 1e-7

            # Stage 2: Agriculture + fairness given drinking cap
            h2, r2 = self._build_and_run_lp_or_milp(
                instance, scenarios, T, cfg=cfg, drinking_upper_bounds=drink_caps, lex_stage=2
            )
            sol2 = h2.getSolution()
            s2_caps: dict[str, float] = {}
            for sc in scenarios:
                val2 = float(h2.val(r2["scenario_objectives"][sc]))
                s2_caps[sc] = val2 + max(1e-4, abs(val2) * 0.01)

            # Stage 3: Loss minimization & carry-over storage maximization
            h_main, refs = self._build_and_run_lp_or_milp(
                instance,
                scenarios,
                T,
                cfg=cfg,
                drinking_upper_bounds=drink_caps,
                deficit_stage2_cap=s2_caps,
                lex_stage=3,
            )
        else:
            h_main, refs = self._build_and_run_lp_or_milp(instance, scenarios, T, cfg=cfg, lex_stage=0)

        status_str = h_main.modelStatusToString(h_main.getModelStatus())
        sol = h_main.getSolution()
        if not sol.value_valid:
            raise RuntimeError(f"HiGHS returned invalid solution status: {status_str}")

        # Extract LP dual shadow prices (fix binaries if MILP so LP dual Simplex provides exact duals)
        dual_h = h_main
        dual_refs = refs
        if refs["is_milp"]:
            fixed_bins: dict[str, float] = {}
            for var_map in (refs["z"], refs["y"]):
                for vref in var_map.values():
                    fixed_bins[vref.name] = float(round(sol.col_value[vref.index]))
            dual_h, dual_refs = self._build_and_run_lp_or_milp(
                instance,
                scenarios,
                T,
                cfg=cfg,
                fixed_binaries=fixed_bins,
                lex_stage=0 if cfg.objective_mode == "weighted" else 2,
            )

        dual_sol = dual_h.getSolution()
        row_duals = list(dual_sol.row_dual) if dual_sol.dual_valid else []

        # Primary reporting scenario ('normal' if robust, else chosen scenario)
        rep_sc = "normal" if ("normal" in scenarios and len(scenarios) > 1) else scenarios[0]

        # Extract per-village totals, period breakdown, edge flows, reservoir trajectories & safety checks
        v_summaries: list[SolvedVillageSummary] = []
        period_deliveries: list[dict[str, Any]] = []
        delivered_vec: list[float] = []
        demand_vec: list[float] = []
        reaches_vec: list[str] = []

        drinking_dem_tot = 0.0
        drinking_alloc_tot = 0.0

        # Identify binding edge bottlenecks per period for rule-based plain-language explanations
        saturated_edges_by_period: dict[int, list[str]] = {t: [] for t in range(1, T + 1)}
        edge_flows: list[dict[str, Any]] = []
        for idx_e, e in enumerate(instance.edges):
            for t in range(1, T + 1):
                x_val = float(sol.col_value[refs["x"][(rep_sc, idx_e, t)].index]) * VOL_UNIT
                cap_m3 = max(0.0, e.capacity_m3s) * SECONDS_PER_WEEK
                util = (x_val / cap_m3 * 100.0) if cap_m3 > 1e-6 else 0.0
                z_open = True
                if (idx_e, t) in refs["z"]:
                    z_open = bool(round(sol.col_value[refs["z"][(idx_e, t)].index]))
                if cap_m3 > 1e-3 and util >= 99.0:
                    saturated_edges_by_period[t].append(e.edge_code)
                edge_flows.append(
                    {
                        "edge_id": e.edge_id,
                        "edge_code": e.edge_code,
                        "edge_type": e.edge_type,
                        "from_node_code": e.from_node_code,
                        "to_node_code": e.to_node_code,
                        "period_index": t,
                        "scenario": rep_sc,
                        "flow_m3": round(x_val, 2),
                        "capacity_m3": round(cap_m3, 2),
                        "utilization_pct": round(util, 2),
                        "loss_m3": round(x_val * max(0.0, e.loss_coefficient), 2),
                        "is_open": z_open,
                    }
                )

        active_classes = refs["active_classes"]
        for v in instance.villages:
            v_sc = _basin_sc(v.basin_code, rep_sc)
            d_map = v.demands_by_scenario.get(v_sc, v.demands_by_scenario.get("normal", {}))
            v_dem = 0.0
            v_alloc = 0.0
            v_def = 0.0
            worst_week = None
            worst_sat = 101.0

            for t in range(1, T + 1):
                wk_dem = 0.0
                wk_alloc = 0.0
                for k in active_classes:
                    dk = max(0.0, d_map.get((t, k), 0.0))
                    ak = float(sol.col_value[refs["a"][(rep_sc, v.village_lgd_code, t, k)].index]) * VOL_UNIT
                    uk = float(sol.col_value[refs["u"][(rep_sc, v.village_lgd_code, t, k)].index]) * VOL_UNIT
                    v_dem += dk
                    v_alloc += ak
                    v_def += uk
                    wk_dem += dk
                    wk_alloc += ak
                    if k == "drinking":
                        drinking_dem_tot += dk
                        drinking_alloc_tot += ak
                    if (dk > 0 or ak > 0) and not v.is_virtual_basin_unit:
                        period_deliveries.append(
                            {
                                "village_lgd_code": v.village_lgd_code,
                                "period_index": t,
                                "scenario": rep_sc,
                                "demand_class": k,
                                "demand_m3": round(dk, 2),
                                "allocated_m3": round(ak, 2),
                                "deficit_m3": round(uk, 2),
                                "reach_position": v.reach_position,
                            }
                        )
                if wk_dem > 1e-3:
                    sat_t = (wk_alloc / wk_dem) * 100.0
                    if sat_t < worst_sat:
                        worst_sat = sat_t
                        worst_week = t

            sat_pct = (v_alloc / v_dem * 100.0) if v_dem > 1e-6 else 100.0
            delivered_vec.append(v_alloc)
            demand_vec.append(v_dem)
            reaches_vec.append(v.reach_position)

            if sat_pct >= 99.5:
                expl = f"{v.village_name_en} received {sat_pct:.1f}% of demand across all {T} periods."
            elif worst_week and saturated_edges_by_period.get(worst_week):
                b_edges = ", ".join(saturated_edges_by_period[worst_week][:2])
                expl = (
                    f"{v.village_name_en} ({v.reach_position} reach) received {sat_pct:.1f}% of demand; "
                    f"feeder edge(s) {b_edges} reached capacity in week {worst_week}."
                )
            else:
                expl = (
                    f"{v.village_name_en} ({v.reach_position} reach) received {sat_pct:.1f}% of demand "
                    f"due to reservoir storage/release and carry-over constraints."
                )

            v_summaries.append(
                SolvedVillageSummary(
                    village_lgd_code=v.village_lgd_code,
                    village_name_en=v.village_name_en,
                    reach_position=v.reach_position,
                    demand_m3=round(v_dem, 2),
                    allocated_m3=round(v_alloc, 2),
                    deficit_m3=round(v_def, 2),
                    satisfaction_pct=round(sat_pct, 2),
                    explanation=expl,
                )
            )

        # Reservoir trajectories & safety checks
        res_trajs: list[dict[str, Any]] = []
        no_neg_storage = True
        for s in instance.sources:
            cur_s = s.initial_storage_m3
            s_sc = _basin_sc(s.basin_code, rep_sc)
            for t in range(1, T + 1):
                inflow_t = s.inflows_by_scenario.get(s_sc, s.inflows_by_scenario.get("normal", [0.0] * T))[t - 1]
                evap_t = s.evap_m3_per_period[t - 1] if t - 1 < len(s.evap_m3_per_period) else 0.0
                rel_t = float(sol.col_value[refs["r"][(rep_sc, s.reservoir_id, t)].index]) * VOL_UNIT
                end_s = float(sol.col_value[refs["S"][(rep_sc, s.reservoir_id, t)].index]) * VOL_UNIT
                if end_s < s.dead_storage_m3 - 1.0:
                    no_neg_storage = False
                net_tr = 0.0
                for il, lk in enumerate(instance.transfer_links):
                    tv = float(sol.col_value[refs["tau"][(rep_sc, il, t)].index]) * VOL_UNIT
                    if lk.to_reservoir_id == s.reservoir_id:
                        net_tr += (1.0 - lk.loss_fraction) * tv
                    if lk.from_reservoir_id == s.reservoir_id:
                        net_tr -= tv
                res_trajs.append(
                    {
                        "reservoir_id": s.reservoir_id,
                        "reservoir_code": s.code,
                        "period_index": t,
                        "scenario": rep_sc,
                        "start_storage_m3": round(cur_s, 1),
                        "inflow_m3": round(inflow_t, 1),
                        "release_m3": round(rel_t, 1),
                        "evap_m3": round(evap_t, 1),
                        "net_transfer_m3": round(net_tr, 1),
                        "end_storage_m3": round(end_s, 1),
                        "dead_storage_m3": round(s.dead_storage_m3, 1),
                        "max_storage_m3": round(s.dead_storage_m3 + s.live_storage_m3, 1),
                    }
                )
                cur_s = end_s

        # Weekly & total inter-basin transfer summary + separate per-basin metrics
        tmc_conv = 28_316_846.592
        weekly_transfer_rows: list[dict[str, Any]] = []
        tot_tr_m3 = 0.0
        tot_tr_loss_m3 = 0.0
        tot_tr_energy_mwh = 0.0
        for t in range(1, T + 1):
            wk_m3 = 0.0
            wk_loss_m3 = 0.0
            wk_energy_mwh = 0.0
            wk_active = False
            for il, lk in enumerate(instance.transfer_links):
                tv_mcm = float(sol.col_value[refs["tau"][(rep_sc, il, t)].index])
                tv_m3 = tv_mcm * VOL_UNIT
                wk_m3 += tv_m3
                wk_loss_m3 += tv_m3 * lk.loss_fraction
                wk_energy_mwh += (lk.energy_cost_kwh_mcm / 1000.0) * tv_mcm
                if (il, t) in refs["y"]:
                    if round(sol.col_value[refs["y"][(il, t)].index]) >= 1:
                        wk_active = True
                elif tv_mcm > 1e-6:
                    wk_active = True
            tot_tr_m3 += wk_m3
            tot_tr_loss_m3 += wk_loss_m3
            tot_tr_energy_mwh += wk_energy_mwh
            wk_m3s = wk_m3 / SECONDS_PER_WEEK
            weekly_transfer_rows.append(
                {
                    "period_index": t,
                    "label": instance.period_labels[t - 1] if t - 1 < len(instance.period_labels) else f"W{t:02d}",
                    "transfer_m3": round(wk_m3, 1),
                    "transfer_mcm": round(wk_m3 / VOL_UNIT, 4),
                    "transfer_tmc": round(wk_m3 / tmc_conv, 4),
                    "delivered_mcm": round((wk_m3 - wk_loss_m3) / VOL_UNIT, 4),
                    "loss_mcm": round(wk_loss_m3 / VOL_UNIT, 4),
                    "flow_m3s": round(wk_m3s, 3),
                    "flow_cusecs": round(wk_m3s / (0.3048**3), 1),
                    "energy_mwh": round(wk_energy_mwh, 2),
                    "is_active": wk_active,
                }
            )

        transfer_summary = {
            "total_transfer_m3": round(tot_tr_m3, 1),
            "total_transfer_mcm": round(tot_tr_m3 / VOL_UNIT, 4),
            "total_transfer_tmc": round(tot_tr_m3 / tmc_conv, 4),
            "total_delivered_mcm": round((tot_tr_m3 - tot_tr_loss_m3) / VOL_UNIT, 4),
            "total_loss_mcm": round(tot_tr_loss_m3 / VOL_UNIT, 4),
            "total_energy_mwh": round(tot_tr_energy_mwh, 2),
            "weekly": weekly_transfer_rows,
        }

        basin_metrics: dict[str, Any] = {}
        for b_code in ("godavari", "krishna"):
            b_villages = [vs for vs, v_in in zip(v_summaries, instance.villages) if v_in.basin_code == b_code]
            b_sources = [s for s in instance.sources if s.basin_code == b_code]
            b_del = [vs.allocated_m3 for vs in b_villages]
            b_dem = [vs.demand_m3 for vs in b_villages]
            b_rch = [vs.reach_position for vs in b_villages]
            b_fair = compute_all_fairness_metrics(b_del, b_dem, b_rch) if b_villages else {}

            # Compute essential demand satisfaction within basin
            ess_dem = 0.0
            ess_alloc = 0.0
            for v_in in instance.villages:
                if v_in.basin_code != b_code:
                    continue
                v_sc = _basin_sc(v_in.basin_code, rep_sc)
                d_map_b = v_in.demands_by_scenario.get(v_sc, v_in.demands_by_scenario.get("normal", {}))
                for t in range(1, T + 1):
                    for k in ("drinking", "environmental_flow", "delta"):
                        if k in active_classes:
                            ess_dem += max(0.0, d_map_b.get((t, k), 0.0))
                            ess_alloc += float(sol.col_value[refs["a"][(rep_sc, v_in.village_lgd_code, t, k)].index]) * VOL_UNIT

            b_trajs = [rt for rt in res_trajs if rt["reservoir_id"] in {s.reservoir_id for s in b_sources}]
            init_s = sum(s.initial_storage_m3 for s in b_sources)
            end_s = sum(rt["end_storage_m3"] for rt in b_trajs if rt["period_index"] == T)
            min_s = min((rt["end_storage_m3"] for rt in b_trajs), default=init_s)
            min_s_pct = 0.0
            if b_sources:
                tot_dead = sum(s.dead_storage_m3 for s in b_sources)
                tot_live = max(1.0, sum(s.live_storage_m3 for s in b_sources))
                min_s_pct = round(max(0.0, (min_s - tot_dead) / tot_live * 100.0), 2)
                co_floor = sum(
                    s.dead_storage_m3 + (s.carry_over_fraction if s.carry_over_fraction is not None else cfg.carry_over_fraction) * s.live_storage_m3
                    for s in b_sources
                )
            else:
                co_floor = 0.0

            tot_b_dem = sum(b_dem)
            tot_b_alloc = sum(b_del)
            tot_b_def = max(0.0, tot_b_dem - tot_b_alloc)
            tail_sats = [vs.satisfaction_pct for vs in b_villages if vs.reach_position == "tail"]
            basin_metrics[b_code] = {
                "demand_mcm": round(tot_b_dem / VOL_UNIT, 4),
                "demand_tmc": round(tot_b_dem / tmc_conv, 4),
                "allocated_mcm": round(tot_b_alloc / VOL_UNIT, 4),
                "deficit_mcm": round(tot_b_def / VOL_UNIT, 4),
                "deficit_tmc": round(tot_b_def / tmc_conv, 4),
                "satisfaction_pct": round((tot_b_alloc / max(1.0, tot_b_dem)) * 100.0, 2) if b_villages else 100.0,
                "essential_satisfaction_pct": round((ess_alloc / max(1.0, ess_dem)) * 100.0, 2) if ess_dem > 0 else 100.0,
                "tail_satisfaction_pct": round(sum(tail_sats) / max(1, len(tail_sats)), 2) if tail_sats else round((tot_b_alloc / max(1.0, tot_b_dem)) * 100.0, 2),
                "initial_storage_mcm": round(init_s / VOL_UNIT, 4),
                "end_storage_mcm": round(end_s / VOL_UNIT, 4),
                "end_storage_tmc": round(end_s / tmc_conv, 4),
                "min_storage_mcm": round(min_s / VOL_UNIT, 4),
                "min_live_storage_pct": min_s_pct,
                "carry_over_floor_mcm": round(co_floor / VOL_UNIT, 4),
                "carry_over_margin_mcm": round((end_s - co_floor) / VOL_UNIT, 4),
                "fairness": b_fair,
            }

        # Binding constraints & dual shadow prices
        shadows: list[dict[str, Any]] = []
        seen_shadow_keys: set[tuple[str, str, int]] = set()
        for c_ref, ctype, entity_code, per_idx, sc_c, lim_val in dual_refs["named_constrs"]:
            if sc_c != rep_sc or ctype == "demand_balance":
                continue
            row_idx = getattr(c_ref, "index", None)
            if row_idx is None or row_idx >= len(row_duals):
                continue
            sp_raw = float(row_duals[row_idx])
            # Convert HiGHS minimization dual (already per MCM) to positive marginal value per +1 MCM relaxation
            sp_mcm = -sp_raw if ctype in {"edge_capacity", "transfer_capacity", "legal_tribunal_cap", "source_release_cap"} else sp_raw
            row_val_mcm = float(dual_h.getSolution().row_value[row_idx]) if dual_h.getSolution().value_valid else (lim_val / VOL_UNIT)
            row_val = row_val_mcm * VOL_UNIT
            slack = abs(lim_val - row_val)
            is_bind = slack <= max(1.0, lim_val * 1e-3) or abs(sp_raw) > 1e-6
            if not is_bind and ctype == "edge_capacity":
                continue
            key_s = (ctype, entity_code, per_idx)
            if key_s in seen_shadow_keys:
                continue
            seen_shadow_keys.add(key_s)
            shadows.append(
                {
                    "constraint_key": f"{ctype}:{entity_code}:W{per_idx}",
                    "constraint_type": ctype,
                    "entity_code": entity_code,
                    "period_index": per_idx,
                    "scenario": sc_c,
                    "limit_value_m3": round(lim_val, 2),
                    "observed_value_m3": round(row_val, 2),
                    "slack_m3": round(slack, 2),
                    "shadow_price": round(sp_mcm, 6),
                    "is_binding": bool(is_bind),
                    "explanation_text": (
                        f"{ctype} on {entity_code} (Week {per_idx}): limit {lim_val:,.0f} m3, "
                        f"used {row_val:,.0f} m3 (marginal shadow value {sp_mcm:+.4f} / MCM)."
                    ),
                }
            )
        shadows.sort(key=lambda s: (not s["is_binding"], -abs(s["shadow_price"])))

        # Multi-scenario breakdown if robust mode solved all scenarios
        scenario_outcomes: dict[str, Any] = {}
        for sc in scenarios:
            sc_del = []
            sc_dem = []
            for v in instance.villages:
                v_sc = _basin_sc(v.basin_code, sc)
                d_map = v.demands_by_scenario.get(v_sc, v.demands_by_scenario.get("normal", {}))
                sc_dem.append(sum(max(0.0, d_map.get((t, k), 0.0)) for t in range(1, T + 1) for k in active_classes))
                sc_del.append(
                    sum(
                        float(sol.col_value[refs["a"][(sc, v.village_lgd_code, t, k)].index]) * VOL_UNIT
                        for t in range(1, T + 1)
                        for k in active_classes
                    )
                )
            tot_d = sum(sc_dem)
            tot_a = sum(sc_del)
            scenario_outcomes[sc] = {
                "demand_m3": round(tot_d, 1),
                "allocated_m3": round(tot_a, 1),
                "deficit_m3": round(max(0.0, tot_d - tot_a), 1),
                "satisfaction_pct": round((tot_a / max(1.0, tot_d)) * 100.0, 2),
            }

        fairness = compute_all_fairness_metrics(delivered_vec, demand_vec, reaches_vec)
        baseline = evaluate_naive_proportional_baseline(
            demand=demand_vec,
            reaches=reaches_vec,
            total_available_at_field_m3=sum(delivered_vec),
        )

        no_cap_violation = all(ef["flow_m3"] <= ef["capacity_m3"] + 1.0 for ef in edge_flows)
        drinking_met = drinking_alloc_tot + 1e-2 >= drinking_dem_tot * 0.999
        safety_checks = {
            "drinking_tier_met": drinking_met,
            "drinking_satisfaction_pct": round(
                (drinking_alloc_tot / max(1.0, drinking_dem_tot)) * 100.0, 2
            ),
            "no_negative_storage": no_neg_storage,
            "no_capacity_violation": no_cap_violation,
            "hard_constraints_ok": no_neg_storage and no_cap_violation,
            "approval_ready": no_neg_storage and no_cap_violation and drinking_met,
            "warnings": []
            if drinking_met
            else [
                f"Drinking reserve satisfied at {(drinking_alloc_tot / max(1.0, drinking_dem_tot)) * 100.0:.1f}% (< 99.9%). Documented override required before approval."
            ],
        }

        return SolvedAllocationResult(
            status="completed_pending_approval",
            solver_name="HiGHS MILP/LP" if refs["is_milp"] else "HiGHS LP",
            solver_version=f"highspy-{importlib.metadata.version('highspy')}",
            objective_value=round(float(h_main.getObjectiveValue()), 6),
            solve_time_ms=0.0,
            fairness_metrics=fairness,
            proportional_baseline=baseline,
            village_summaries=v_summaries,
            period_deliveries=period_deliveries,
            edge_flows=edge_flows,
            reservoir_trajectories=res_trajs,
            constraint_shadows=shadows[:60],
            safety_checks=safety_checks,
            explanations=[vs.explanation for vs in v_summaries],
            scenario_outcomes=scenario_outcomes,
            basin_metrics=basin_metrics,
            transfer_summary=transfer_summary,
        )

    def _diagnose_infeasibility(
        self,
        instance: OptimizationProblemInstance,
        scenarios: list[str],
        T: int,
        err_msg: str,
    ) -> list[dict[str, Any]]:
        """Run an elastic-slack LP pass to quantify exactly which hard constraints caused infeasibility."""
        sc = scenarios[0] if scenarios else "normal"
        dt_mcm = SECONDS_PER_WEEK / VOL_UNIT
        tmc_conv_mcm = 28.316846592
        h = highspy.Highs()  # type: ignore[no-untyped-call]
        h.silent()
        active_classes = _active_demand_classes(instance)
        sources_by_id = {s.reservoir_id: s for s in instance.sources}
        source_by_node = {s.source_node_id: s for s in instance.sources}
        village_by_node = {v.node_id: v for v in instance.villages}
        in_edges: dict[str, list[int]] = {nid: [] for nid in instance.all_node_ids}
        out_edges: dict[str, list[int]] = {nid: [] for nid in instance.all_node_ids}
        for ie, e in enumerate(instance.edges):
            if e.from_node_id in out_edges:
                out_edges[e.from_node_id].append(ie)
            if e.to_node_id in in_edges:
                in_edges[e.to_node_id].append(ie)

        x_v = {(ie, t): h.addVariable(lb=0.0, name=f"dx_{ie}_{t}") for ie in range(len(instance.edges)) for t in range(1, T + 1)}
        r_v = {(s.reservoir_id, t): h.addVariable(lb=0.0, ub=max(0.0, s.max_release_m3s) * dt_mcm, name=f"dr_{s.code}_{t}") for s in instance.sources for t in range(1, T + 1)}
        S_v = {(s.reservoir_id, t): h.addVariable(lb=0.0, name=f"dS_{s.code}_{t}") for s in instance.sources for t in range(1, T + 1)}
        tau_v: dict[tuple[int, int], Any] = {}
        for il, lk in enumerate(instance.transfer_links):
            for t in range(1, T + 1):
                if lk.fixed_transfer_mcm_by_period is not None and t - 1 < len(lk.fixed_transfer_mcm_by_period):
                    fv = max(0.0, float(lk.fixed_transfer_mcm_by_period[t - 1]))
                    tau_v[(il, t)] = h.addVariable(lb=fv, ub=fv, name=f"dtau_{il}_{t}")
                else:
                    tau_v[(il, t)] = h.addVariable(lb=0.0, name=f"dtau_{il}_{t}")

        a_v: dict[tuple[int, int, str], Any] = {}
        u_v: dict[tuple[int, int, str], Any] = {}
        for v in instance.villages:
            d_map = v.demands_by_scenario.get(_basin_sc(v.basin_code, sc), v.demands_by_scenario.get("normal", {}))
            for t in range(1, T + 1):
                for k in active_classes:
                    dm = max(0.0, d_map.get((t, k), 0.0)) / VOL_UNIT
                    a_v[(v.village_lgd_code, t, k)] = h.addVariable(lb=0.0, ub=dm, name=f"da_{v.village_lgd_code}_{t}_{k}")
                    u_v[(v.village_lgd_code, t, k)] = h.addVariable(lb=0.0, ub=dm, name=f"du_{v.village_lgd_code}_{t}_{k}")
                    h.addConstr(a_v[(v.village_lgd_code, t, k)] + u_v[(v.village_lgd_code, t, k)] == dm)

        slacks: list[tuple[Any, str, str, str]] = []
        penalty_expr: Any = sum(
            PRIORITY_CLASS_WEIGHTS[k] * u_v[(v.village_lgd_code, t, k)] * 0.01
            for v in instance.villages
            for t in range(1, T + 1)
            for k in active_classes
        )

        def _add_slack(code: str, category: str, msg: str, mult: float = 1000.0) -> Any:
            sv = h.addVariable(lb=0.0, name=f"sl_{code}_{len(slacks)}")
            slacks.append((sv, code, category, msg))
            nonlocal penalty_expr
            penalty_expr = penalty_expr + mult * sv
            return sv

        for t in range(1, T + 1):
            for ie, e in enumerate(instance.edges):
                h.addConstr(x_v[(ie, t)] <= max(0.0, e.capacity_m3s) * dt_mcm)

            for nid in instance.all_node_ids:
                inf_e = sum((1.0 - max(0.0, min(0.99, instance.edges[ie].loss_coefficient))) * x_v[(ie, t)] for ie in in_edges[nid])
                out_e = sum(x_v[(oe, t)] for oe in out_edges[nid])
                for il, lk in enumerate(instance.transfer_links):
                    if lk.to_node_id == nid and (not lk.to_reservoir_id or lk.to_reservoir_id not in sources_by_id):
                        inf_e = inf_e + (1.0 - lk.loss_fraction) * tau_v[(il, t)]
                    if lk.from_node_id == nid and lk.from_reservoir_id not in sources_by_id:
                        out_e = out_e + tau_v[(il, t)]
                if nid in source_by_node:
                    h.addConstr(out_e <= r_v[(source_by_node[nid].reservoir_id, t)])
                elif nid in village_by_node:
                    vv = village_by_node[nid]
                    h.addConstr(inf_e - out_e == sum(a_v[(vv.village_lgd_code, t, k)] for k in active_classes))
                elif nid in instance.escape_node_ids:
                    h.addConstr(inf_e - out_e >= 0.0)
                else:
                    h.addConstr(inf_e == out_e)

            for s in instance.sources:
                inflow_m = s.inflows_by_scenario.get(_basin_sc(s.basin_code, sc), s.inflows_by_scenario.get("normal", [0.0] * T))[t - 1] / VOL_UNIT
                evap_m = (s.evap_m3_per_period[t - 1] if t - 1 < len(s.evap_m3_per_period) else 0.0) / VOL_UNIT
                prev_s = (s.initial_storage_m3 / VOL_UNIT) if t == 1 else S_v[(s.reservoir_id, t - 1)]
                net_tr = sum((1.0 - lk.loss_fraction) * tau_v[(il, t)] for il, lk in enumerate(instance.transfer_links) if lk.to_reservoir_id == s.reservoir_id) - sum(
                    tau_v[(il, t)] for il, lk in enumerate(instance.transfer_links) if lk.from_reservoir_id == s.reservoir_id
                )
                h.addConstr(S_v[(s.reservoir_id, t)] == prev_s + inflow_m - r_v[(s.reservoir_id, t)] - evap_m + net_tr)
                dead_m = s.dead_storage_m3 / VOL_UNIT
                live_m = s.live_storage_m3 / VOL_UNIT
                sl_d = _add_slack(f"{s.code}:dead:W{t}", "dead_storage", f"{s.name_en} dead storage floor (Week {t})")
                h.addConstr(S_v[(s.reservoir_id, t)] + sl_d >= dead_m)
                h.addConstr(S_v[(s.reservoir_id, t)] <= dead_m + live_m)
                if t == T:
                    co_frac = s.carry_over_fraction if s.carry_over_fraction is not None else instance.config.carry_over_fraction
                    sl_co = _add_slack(f"{s.code}:carry_over", "carry_over_reserve", f"{s.name_en} minimum end-of-horizon carry-over reserve")
                    h.addConstr(S_v[(s.reservoir_id, T)] + sl_co >= min(dead_m + live_m, dead_m + co_frac * live_m))
                env_m = min(s.max_release_m3s, max(0.0, s.env_flow_m3s + s.downstream_req_m3s)) * dt_mcm
                if env_m > 1e-6:
                    sl_e = _add_slack(f"{s.code}:env_flow:W{t}", "environmental_flow", f"{s.name_en} minimum environmental/downstream flow (Week {t})")
                    h.addConstr(r_v[(s.reservoir_id, t)] + sl_e >= env_m)

            for il, lk in enumerate(instance.transfer_links):
                link_hrs = max(0.0, min(168.0, float(lk.operating_hours_per_week)))
                in_season = lk.seasonal_active_weeks is None or t in lk.seasonal_active_weeks
                cap_m = (max(0.0, lk.max_transfer_m3s) * link_hrs * 3600.0 * max(0.0, lk.capacity_scale) / VOL_UNIT) if in_season else 0.0
                sl_tc = _add_slack(f"{lk.code}:cap:W{t}", "transfer_capacity", f"Transfer link {lk.code} weekly capacity/window (Week {t})")
                h.addConstr(tau_v[(il, t)] <= cap_m + sl_tc)
                fixed_t = float(lk.fixed_transfer_mcm_by_period[t - 1]) if (lk.fixed_transfer_mcm_by_period and t - 1 < len(lk.fixed_transfer_mcm_by_period)) else 0.0
                donor = sources_by_id.get(lk.from_reservoir_id)
                if donor is not None and fixed_t > 1e-6:
                    sl_pr = _add_slack(f"{lk.code}:donor_prot:W{t}", "source_protection", f"Donor reserve protection floor ({donor.name_en}, Week {t})")
                    h.addConstr(S_v[(donor.reservoir_id, t)] + sl_pr >= (donor.dead_storage_m3 + lk.donor_protection_fraction * donor.live_storage_m3) / VOL_UNIT)
                    if instance.config.enable_source_protection_gate:
                        ess_cls = tuple(c for c in ("drinking", "environmental_flow", "delta") if c in active_classes)
                        g_vills = [v for v in instance.villages if v.basin_code == donor.basin_code]
                        if ess_cls and g_vills:
                            sl_es = _add_slack(f"{lk.code}:donor_ess:W{t}", "source_essential_demand", f"Godavari essential demand before transfer (Week {t})")
                            h.addConstr(sum(u_v[(v.village_lgd_code, t, k)] for v in g_vills for k in ess_cls) <= sl_es)

        for lc in instance.legal_constraints:
            if lc.constraint_type in {"tribunal_award", "agreement"}:
                for il, lk in enumerate(instance.transfer_links):
                    if lc.applies_to_id in {lk.link_id, lk.code}:
                        cap_h = (lc.limit_value_si / VOL_UNIT) * (T / 52.0) if lc.period == "annual" else (lc.limit_value_si / VOL_UNIT)
                        sl_lb = _add_slack(lc.code, "legal_tribunal_cap", f"Legal limit {lc.title} ({lc.source_document})")
                        h.addConstr(sum(tau_v[(il, t)] for t in range(1, T + 1)) <= max(0.0, cap_h) + sl_lb)
            elif lc.constraint_type == "drinking_water_reserve":
                for s in instance.sources:
                    if lc.applies_to_id in {s.reservoir_id, s.code}:
                        floor_d = (s.dead_storage_m3 / VOL_UNIT) + min(lc.limit_value_si / VOL_UNIT, (s.live_storage_m3 / VOL_UNIT) * 0.65)
                        for t in range(1, T + 1):
                            sl_dr = _add_slack(f"{lc.code}:W{t}", "drinking_reserve", f"Drinking reserve {lc.title} (Week {t})")
                            h.addConstr(S_v[(s.reservoir_id, t)] + sl_dr >= floor_d)

        h.minimize(penalty_expr)
        h.run()
        dsol = h.getSolution()
        findings: list[dict[str, Any]] = []
        if dsol.value_valid:
            seen_cat: dict[str, dict[str, Any]] = {}
            for sv, code, cat, msg in slacks:
                val = float(dsol.col_value[sv.index])
                if val > 1e-4:
                    prev = seen_cat.get(cat)
                    if prev is None or val > prev["shortfall_mcm"]:
                        tmc_val = round(val / tmc_conv_mcm, 4)
                        seen_cat[cat] = {
                            "constraint_code": code,
                            "category": cat,
                            "shortfall_mcm": round(val, 4),
                            "shortfall_tmc": tmc_val,
                            "explanation": f"{msg} violated by {val:.2f} MCM ({tmc_val:.3f} TMC).",
                            "what_would_need_to_change": (
                                f"Reduce forced transfer by at least {val:.2f} MCM ({tmc_val:.3f} TMC) "
                                f"or increase donor inflow/headroom by {val:.2f} MCM to restore feasibility."
                            ),
                        }
            findings = sorted(seen_cat.values(), key=lambda x: -x["shortfall_mcm"])
        if not findings:
            findings.append(
                {
                    "constraint_code": "SOLVER_INFEASIBLE",
                    "category": "model_infeasibility",
                    "shortfall_mcm": 0.0,
                    "shortfall_tmc": 0.0,
                    "explanation": f"No feasible solution exists under combined storage, legal, and transfer bounds ({err_msg}).",
                    "what_would_need_to_change": "Reduce requested diversion volume or check minimum carry-over / legal caps.",
                }
            )
        return findings
