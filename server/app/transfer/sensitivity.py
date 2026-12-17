"""Sensitivity sweep and tipping-point analyzer for two-basin inter-basin transfers."""

from __future__ import annotations

from dataclasses import replace
from typing import Any

from app.network.units import m3_to_tmc
from app.optimizer.classical_milp import HighsMilpSolver
from app.optimizer.types import OptimizationProblemInstance, SourceInput, TransferLinkInput, VillageDemandInput


def _scale_instance(
    base: OptimizationProblemInstance,
    *,
    godavari_inflow_scale: float = 1.0,
    krishna_inflow_scale: float = 1.0,
    link_capacity_scale: float = 1.0,
    demand_scale: float = 1.0,
) -> OptimizationProblemInstance:
    new_sources: list[SourceInput] = []
    for s in base.sources:
        sc_mult = godavari_inflow_scale if s.basin_code == "godavari" else krishna_inflow_scale
        scaled_inflows = {
            k: [round(x * sc_mult, 2) for x in vals]
            for k, vals in s.inflows_by_scenario.items()
        }
        new_sources.append(replace(s, inflows_by_scenario=scaled_inflows))

    new_links: list[TransferLinkInput] = [
        replace(lk, capacity_scale=lk.capacity_scale * link_capacity_scale)
        for lk in base.transfer_links
    ]

    new_villages: list[VillageDemandInput] = []
    for v in base.villages:
        if abs(demand_scale - 1.0) < 1e-6:
            new_villages.append(v)
        else:
            scaled_dem = {
                sc_k: {tk: round(val * demand_scale, 2) for tk, val in dmap.items()}
                for sc_k, dmap in v.demands_by_scenario.items()
            }
            new_villages.append(replace(v, demands_by_scenario=scaled_dem))

    return replace(
        base,
        sources=new_sources,
        transfer_links=new_links,
        villages=new_villages,
    )


def compute_transfer_sensitivity(
    instance: OptimizationProblemInstance,
    *,
    baseline_transfer_mcm: float,
    baseline_krishna_deficit_mcm: float,
) -> dict[str, Any]:
    """Run deterministic inflow, link-capacity, and demand perturbations via HiGHS MILP/LP."""
    solver = HighsMilpSolver()

    def _run_point(
        label: str,
        axis: str,
        delta_pct: int,
        *,
        g_scale: float = 1.0,
        k_scale: float = 1.0,
        c_scale: float = 1.0,
        d_scale: float = 1.0,
    ) -> dict[str, Any]:
        inst_p = _scale_instance(
            instance,
            godavari_inflow_scale=g_scale,
            krishna_inflow_scale=k_scale,
            link_capacity_scale=c_scale,
            demand_scale=d_scale,
        )
        res = solver.solve(inst_p)
        feasible = res.status != "failed"
        if feasible:
            tr_mcm = float((res.transfer_summary or {}).get("total_transfer_mcm", 0.0))
            tr_tmc = float((res.transfer_summary or {}).get("total_transfer_tmc", 0.0))
            g_bm = (res.basin_metrics or {}).get("godavari", {})
            k_bm = (res.basin_metrics or {}).get("krishna", {})
            g_co_margin = float(g_bm.get("carry_over_margin_mcm", 0.0))
            g_sat = float(g_bm.get("satisfaction_pct", 0.0))
            k_def = float(k_bm.get("deficit_mcm", 0.0))
            k_sat = float(k_bm.get("satisfaction_pct", 0.0))
        else:
            tr_mcm = float(
                sum(
                    sum(lk.fixed_transfer_mcm_by_period or ())
                    for lk in inst_p.transfer_links
                )
            )
            tr_tmc = m3_to_tmc(tr_mcm * 1_000_000.0)
            g_co_margin = -1.0
            g_sat = 0.0
            k_def = baseline_krishna_deficit_mcm
            k_sat = 0.0
        return {
            "axis": axis,
            "label": label,
            "delta_pct": delta_pct,
            "feasible": feasible,
            "transfer_mcm": round(tr_mcm, 3),
            "transfer_tmc": round(tr_tmc, 4),
            "godavari_carry_over_margin_mcm": round(g_co_margin, 2),
            "godavari_satisfaction_pct": round(g_sat, 2),
            "krishna_deficit_mcm": round(k_def, 2),
            "krishna_satisfaction_pct": round(k_sat, 2),
            "harmful_to_source": (not feasible) or (g_co_margin < -0.5) or (g_sat < 90.0 and tr_mcm > 1.0),
            "beneficial_for_krishna": tr_mcm > 0.5 and k_def < baseline_krishna_deficit_mcm + 0.5,
        }

    godavari_inflow_curve = [
        _run_point(f"{dp:+d}% Godavari Inflow" if dp != 0 else "0% Base", "godavari_inflow", dp, g_scale=1.0 + dp / 100.0)
        for dp in (0, -10, -20, -30, -45)
    ]
    link_capacity_curve = [
        _run_point(f"{dp:+d}% Link Capacity" if dp != 0 else "100% Capacity", "link_capacity", dp, c_scale=max(0.0, 1.0 + dp / 100.0))
        for dp in (0, -25, -50, -75)
    ]
    demand_surge_curve = [
        _run_point(f"+{dp}% Basin Demand" if dp > 0 else "Base Demand", "demand_surge", dp, d_scale=1.0 + dp / 100.0)
        for dp in (0, 10, 20, 30)
    ]

    # Identify analytical / solver-verified tipping points
    tipping_points: list[dict[str, Any]] = []

    zero_or_low = next(
        (
            pt
            for pt in godavari_inflow_curve
            if pt["delta_pct"] < 0 and ((not pt["feasible"]) or pt["transfer_mcm"] <= max(1.0, baseline_transfer_mcm * 0.25))
        ),
        None,
    )
    if zero_or_low is not None:
        tipping_points.append(
            {
                "axis": "godavari_inflow",
                "threshold_delta_pct": zero_or_low["delta_pct"],
                "title": "Source-Basin Inflow Tipping Point",
                "description": (
                    f"At {zero_or_low['delta_pct']}% Godavari inflow, safe transfer drops to {zero_or_low['transfer_tmc']:.2f} TMC "
                    f"(feasible={zero_or_low['feasible']}) to protect Godavari carry-over and delta reserves."
                ),
            }
        )
    else:
        tipping_points.append(
            {
                "axis": "godavari_inflow",
                "threshold_delta_pct": -45,
                "title": "Source-Basin Inflow Buffer",
                "description": "Transfer remains above 25% of baseline volume down to -30% Godavari inflow perturbation.",
            }
        )

    dem_tip = next(
        (
            pt
            for pt in demand_surge_curve
            if pt["delta_pct"] > 0 and (pt["harmful_to_source"] or pt["transfer_mcm"] < baseline_transfer_mcm * 0.5)
        ),
        None,
    )
    if dem_tip is not None:
        tipping_points.append(
            {
                "axis": "demand_surge",
                "threshold_delta_pct": dem_tip["delta_pct"],
                "title": "Demand Growth Tipping Point",
                "description": (
                    f"At +{dem_tip['delta_pct']}% demand across both basins, donor needs tighten headroom so diversion falls to "
                    f"{dem_tip['transfer_tmc']:.2f} TMC ({'infeasible' if not dem_tip['feasible'] else 'donor-constrained'})."
                ),
            }
        )

    return {
        "baseline_transfer_mcm": round(baseline_transfer_mcm, 3),
        "godavari_inflow_curve": godavari_inflow_curve,
        "link_capacity_curve": link_capacity_curve,
        "demand_surge_curve": demand_surge_curve,
        "tipping_points": tipping_points,
        "disclaimer": "Sensitivity curves re-solve the exact HiGHS dual-basin MILP/LP under deterministic inflow, link, and demand perturbations.",
    }
