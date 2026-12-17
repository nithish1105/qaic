"""Dual-basin Godavari-Krishna transfer scenario engine built cleanly over Prompt 6 HighsMilpSolver."""

from __future__ import annotations

import secrets
from dataclasses import replace
from datetime import datetime, timezone
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.demand import VillageDemandPeriod
from app.models.network import (
    CanalEdge,
    CanalNode,
    LegalConstraint,
    Reservoir,
    TransferLink,
    VillageSourceLink,
)
from app.models.operations import AllocationRun, WaterRequest
from app.models.regions import Basin, Village
from app.models.timeseries import ReservoirObservation
from app.models.transfer import TransferScenario, TransferScenarioSet
from app.network.units import cusecs_to_m3s, m3_to_mcm, m3_to_tmc, mcm_to_m3, tmc_to_m3
from app.network.validate import SOURCE_NODE_TYPES
from app.optimizer.builder import persist_solved_allocation
from app.optimizer.classical_milp import HighsMilpSolver
from app.optimizer.types import (
    EdgeInput,
    LegalConstraintInput,
    OptimizationProblemInstance,
    OptimizerConfig,
    OptimizerWeights,
    SECONDS_PER_WEEK,
    SolvedAllocationResult,
    SourceInput,
    TransferLinkInput,
    VillageDemandInput,
)
from app.transfer.constraints import evaluate_legal_compliance
from app.transfer.explainer import build_transfer_explanations
from app.transfer.presets import INFLOW_SCENARIO_PRIORS, matrix_prior_weight, resolve_preset_weights
from app.transfer.sensitivity import compute_transfer_sensitivity

FAMILY_LABELS: dict[str, str] = {
    "no_transfer": "No Transfer Baseline (Zero Diversion)",
    "conservative": "Conservative Transfer (<=35% Link Cap + Buffer)",
    "moderate": "Moderate Transfer (<=65% Link Cap)",
    "recommended": "Recommended Optimal Transfer (Policy Weights)",
    "user_defined": "User-Defined Transfer Profile",
}


def _classify_basin(code: str | None, name: str | None, basin_code_map: dict[str, str]) -> str:
    if code and "GDV" in code.upper():
        return "godavari"
    if name and "godavari" in name.lower():
        return "godavari"
    return "krishna"


async def validate_transfer_precheck(
    db: AsyncSession,
    *,
    district_lgd: int | None = 510,
    season: str = "kharif",
    year: int = 2025,
    link_ids: list[str] | None = None,
    legal_constraint_ids: list[str] | None = None,
) -> dict[str, Any]:
    """Pre-run validation verifying dual-basin hydrology, demand, links, and legal constraint definitions."""
    errors: list[str] = []
    warnings: list[str] = []

    basins = {b.id: b.basin_code.lower() for b in (await db.execute(select(Basin))).scalars().all()}
    reservoirs = list((await db.execute(select(Reservoir))).scalars().all())
    links = list((await db.execute(select(TransferLink))).scalars().all())
    if link_ids:
        links = [lk for lk in links if lk.id in link_ids or lk.code in link_ids]

    godavari_res = [
        r
        for r in reservoirs
        if (basins.get(r.basin_id or "", "") == "godavari")
        or ("GDV" in r.code.upper())
        or ("godavari" in r.name_en.lower())
    ]
    krishna_res = [r for r in reservoirs if r not in godavari_res]

    if not godavari_res:
        errors.append("No Godavari donor reservoir found in physical water network.")
    if not krishna_res:
        errors.append("No Krishna recipient reservoir found in physical water network.")
    if not links:
        errors.append("No active inter-basin transfer link configured (transfer_links table empty).")

    dem_stmt = select(VillageDemandPeriod.village_lgd_code).where(
        VillageDemandPeriod.season == season,
        VillageDemandPeriod.year == year,
        VillageDemandPeriod.period_type == "weekly",
    )
    if district_lgd is not None:
        dem_stmt = dem_stmt.where(VillageDemandPeriod.district_lgd_code == district_lgd)
    k_dem_count = len(set((await db.execute(dem_stmt)).scalars().all()))
    if k_dem_count == 0:
        errors.append(f"No recipient Krishna crop-water demand rows computed for season='{season}', year={year}.")

    constraints_orm = list((await db.execute(select(LegalConstraint))).scalars().all())
    if legal_constraint_ids is not None:
        constraints_orm = [c for c in constraints_orm if c.id in legal_constraint_ids or c.code in legal_constraint_ids]

    c_inputs = [
        LegalConstraintInput(
            code=c.code,
            title=c.title,
            constraint_type=c.constraint_type,
            applies_to_type=c.applies_to_type,
            applies_to_id=c.applies_to_id,
            limit_value_si=float(c.limit_value_si),
            original_unit=c.original_unit,
            period=c.period,
            source_document=c.source_document,
        )
        for c in constraints_orm
    ]
    dummy_links = [
        TransferLinkInput(
            link_id=lk.id,
            code=lk.code,
            name_en=lk.name_en,
            from_reservoir_id=lk.from_reservoir_id,
            to_reservoir_id=lk.to_reservoir_id,
            from_node_id=lk.from_node_id,
            to_node_id=lk.to_node_id,
            max_transfer_m3s=float(lk.max_transfer_m3s or 85.0),
            loss_fraction=float(lk.loss_fraction),
        )
        for lk in links
    ]
    dummy_sources = [
        SourceInput(
            reservoir_id=r.id,
            code=r.code,
            name_en=r.name_en,
            source_node_id="",
            dead_storage_m3=float(r.dead_storage_m3 or 100e6),
            live_storage_m3=float(r.live_storage_m3 or 500e6),
            initial_storage_m3=float(r.dead_storage_m3 or 100e6),
            max_release_m3s=float(r.max_release_rate_m3s or 300.0),
            inflows_by_scenario={"normal": [0.0]},
            evap_m3_per_period=[0.0],
            basin_code="godavari" if r in godavari_res else "krishna",
        )
        for r in reservoirs
    ]
    comp = evaluate_legal_compliance(
        legal_constraints=c_inputs,
        transfer_links=dummy_links,
        sources=dummy_sources,
        horizon_weeks=8,
        total_transfer_mcm=0.0,
        reservoir_trajectories=[],
    )
    constraints_defined = len(comp.missing_constraints) == 0
    if not constraints_defined:
        for mc in comp.missing_constraints:
            warnings.append(f"constraint not defined: {mc['message']}")

    if any(r.is_demo for r in reservoirs) or any(lk.is_demo for lk in links):
        warnings.append("Selected reservoirs/links include synthetic Demo data (is_demo=true).")

    return {
        "can_run": len(errors) == 0,
        "constraints_defined": constraints_defined,
        "errors": errors,
        "warnings": warnings,
        "missing_constraints": comp.missing_constraints,
        "godavari_reservoirs": len(godavari_res),
        "krishna_reservoirs": len(krishna_res),
        "krishna_villages_with_demand": k_dem_count,
        "transfer_links_count": len(links),
        "constraints_count": len(constraints_orm),
    }


async def build_two_basin_problem_from_db(
    db: AsyncSession,
    *,
    district_lgd: int | None,
    season: str,
    year: int,
    horizon_weeks: int,
    godavari_inflow_scenario: str,
    krishna_inflow_scenario: str,
    config: OptimizerConfig,
    link_ids: list[str] | None = None,
    legal_constraint_ids: list[str] | None = None,
    capacity_scale: float = 1.0,
    donor_protection_fraction: float = 0.20,
    fixed_transfer_mcm_by_period: tuple[float, ...] | None = None,
    operating_hours_per_week: float = 168.0,
    min_run_weeks: int = 1,
) -> tuple[OptimizationProblemInstance, list[dict[str, Any]]]:
    """Assemble dual-basin Godavari-Krishna optimization instance plus full input assumption provenance."""
    T = max(1, horizon_weeks)
    basins = {b.id: b.basin_code.lower() for b in (await db.execute(select(Basin))).scalars().all()}
    nodes = list((await db.execute(select(CanalNode))).scalars().all())
    node_by_id = {n.id: n for n in nodes}
    node_by_res: dict[str, CanalNode] = {n.reservoir_id: n for n in nodes if n.reservoir_id}
    node_by_village: dict[int, CanalNode] = {
        n.village_lgd_code: n for n in nodes if n.node_type == "village_demand_point" and n.village_lgd_code
    }

    if district_lgd is not None:
        scoped_nodes = [
            n
            for n in nodes
            if n.district_lgd_code == district_lgd
            or n.district_lgd_code is None
            or n.node_type in SOURCE_NODE_TYPES
            or n.node_type == "transfer_pump_station"
        ]
    else:
        scoped_nodes = nodes
    scoped_node_ids = {n.id for n in scoped_nodes}

    edges_orm = list((await db.execute(select(CanalEdge))).scalars().all())
    edge_inputs: list[EdgeInput] = []
    for e in edges_orm:
        if e.is_active is False:
            continue
        if e.from_node_id not in scoped_node_ids or e.to_node_id not in scoped_node_ids:
            continue
        u = node_by_id.get(e.from_node_id)
        v = node_by_id.get(e.to_node_id)
        edge_inputs.append(
            EdgeInput(
                edge_id=e.id,
                edge_code=e.edge_code or e.id[:8],
                edge_type=e.edge_type,
                from_node_id=e.from_node_id,
                to_node_id=e.to_node_id,
                from_node_code=u.node_code if u else e.from_node_id[:8],
                to_node_code=v.node_code if v else e.to_node_id[:8],
                capacity_m3s=float(e.capacity_cumecs or 1.0),
                min_flow_m3s=float(e.minimum_flow_m3s or 0.0),
                loss_coefficient=float(e.loss_coefficient or 0.0),
                allow_rotation=e.edge_type in {"branch_canal", "distributary", "minor"},
            )
        )

    # Demand rows on Krishna side first so we understand actual command load before calibrating demo reservoirs
    dem_stmt = select(VillageDemandPeriod).where(
        VillageDemandPeriod.season == season,
        VillageDemandPeriod.year == year,
        VillageDemandPeriod.period_type == "weekly",
    )
    if district_lgd is not None:
        dem_stmt = dem_stmt.where(VillageDemandPeriod.district_lgd_code == district_lgd)
    dem_rows = list((await db.execute(dem_stmt.order_by(VillageDemandPeriod.period_index.asc()))).scalars().all())

    villages_orm = {v.lgd_code: v for v in (await db.execute(select(Village))).scalars().all()}
    vsl_rows = {r.village_lgd_code: r for r in (await db.execute(select(VillageSourceLink))).scalars().all()}
    extra_req_rows = list(
        (await db.execute(select(WaterRequest).where(WaterRequest.status.in_(["approved", "partially_approved"]))))
        .scalars()
        .all()
    )
    extra_req_m3: dict[int, float] = {}
    approved_requests_summary: list[dict[str, Any]] = []
    for req in extra_req_rows:
        vol_mcm = req.approved_volume_mcm if req.approved_volume_mcm is not None else req.requested_volume_mcm
        if vol_mcm and vol_mcm > 0 and req.village_lgd_code in node_by_village:
            extra_req_m3[req.village_lgd_code] = extra_req_m3.get(req.village_lgd_code, 0.0) + mcm_to_m3(vol_mcm)
            approved_requests_summary.append(
                {
                    "id": req.id,
                    "reference_code": req.reference_code,
                    "village_lgd_code": req.village_lgd_code,
                    "approved_volume_mcm": round(float(vol_mcm), 4),
                }
            )

    period_labels = [f"W{t:02d}" for t in range(1, T + 1)]
    demands_acc: dict[int, dict[str, dict[tuple[int, str], float]]] = {}
    max_p_in_db = max((d.period_index for d in dem_rows), default=1)
    for d_row in dem_rows:
        t_idx = ((d_row.period_index - 1) % max(1, max_p_in_db)) + 1
        if d_row.period_index <= T:
            period_labels[d_row.period_index - 1] = d_row.period_label
        v_map = demands_acc.setdefault(d_row.village_lgd_code, {})
        sc_map = v_map.setdefault(d_row.scenario, {})
        sc_map[(d_row.period_index, "drinking")] = float(d_row.non_ag_drinking_m3)
        sc_map[(d_row.period_index, "livestock_ind")] = float(d_row.non_ag_livestock_m3 + d_row.non_ag_industrial_m3)
        sc_map[(d_row.period_index, "irrigation")] = float(d_row.field_demand_m3)
        sc_map[(d_row.period_index, "approved_request")] = float(extra_req_m3.get(d_row.village_lgd_code, 0.0)) / float(T)
        _ = t_idx

    # Tile weekly demand cleanly if horizon T exceeds available Prompt 5 period count (4 -> 8 or 12 weeks)
    if dem_rows and T > max_p_in_db:
        base_weeks = sorted({d.period_index for d in dem_rows if d.period_index >= 1}) or [1]
        for v_lgd, sc_dict in demands_acc.items():
            for sc_key, dmap in sc_dict.items():
                for t in range(1, T + 1):
                    if (t, "irrigation") not in dmap:
                        src_t = base_weeks[(t - 1) % len(base_weeks)]
                        for k in ("drinking", "livestock_ind", "irrigation", "approved_request"):
                            dmap[(t, k)] = dmap.get((src_t, k), 0.0)

    village_inputs: list[VillageDemandInput] = []
    krishna_weekly_normal_m3 = 0.0
    for v_lgd, sc_dict in sorted(demands_acc.items()):
        v_node = node_by_village.get(v_lgd)
        if v_node is None or v_node.id not in scoped_node_ids:
            continue
        v_orm = villages_orm.get(v_lgd)
        vsl = vsl_rows.get(v_lgd)
        reach = v_node.reach_position or (vsl.reach_position if vsl else None) or "middle"
        norm_map = sc_dict.get("normal", {})
        krishna_weekly_normal_m3 += sum(norm_map.get((1, k), 0.0) for k in ("drinking", "livestock_ind", "approved_request", "irrigation"))
        village_inputs.append(
            VillageDemandInput(
                village_lgd_code=v_lgd,
                village_name_en=v_orm.name_en if v_orm else (v_node.name_en or str(v_lgd)),
                node_id=v_node.id,
                reach_position=reach,
                demands_by_scenario=sc_dict,
                basin_code="krishna",
            )
        )

    reservoirs_orm = list((await db.execute(select(Reservoir))).scalars().all())
    res_obs = list((await db.execute(select(ReservoirObservation).order_by(ReservoirObservation.observed_at.desc()))).scalars().all())
    latest_obs_by_res: dict[str, ReservoirObservation] = {}
    for obs in res_obs:
        latest_obs_by_res.setdefault(obs.reservoir_id, obs)

    assumptions: list[dict[str, Any]] = []
    sources_input: list[SourceInput] = []
    all_node_ids = [n.id for n in scoped_nodes]
    res_to_source_node: dict[str, str] = {}
    godavari_source_obj: SourceInput | None = None

    k_ref_wk_mcm = max(18.0, krishna_weekly_normal_m3 / 1e6)

    for res_orm in reservoirs_orm:
        b_code = basins.get(res_orm.basin_id or "", _classify_basin(res_orm.code, res_orm.name_en, basins))
        anchor_node = node_by_res.get(res_orm.id)
        if anchor_node is None or anchor_node.id not in scoped_node_ids:
            continue
        res_to_source_node[res_orm.id] = anchor_node.id
        dead_m3 = res_orm.dead_storage_m3 if res_orm.dead_storage_m3 is not None else mcm_to_m3(res_orm.dead_storage_mcm or 120.0)
        live_m3 = res_orm.live_storage_m3 if res_orm.live_storage_m3 is not None else mcm_to_m3(res_orm.live_capacity_mcm or 1150.0)
        latest_obs = latest_obs_by_res.get(res_orm.id)

        if b_code == "godavari":
            # Calibrate demo donor headworks so dry scenario holds essential delta/env flow at carry-over without transfer surplus,
            # while normal/wet generate harvestable surplus above 20% donor protection floor.
            init_m3 = dead_m3 + (live_m3 * 0.26)
            inflows_map = {
                "dry": [round(mcm_to_m3(46.0), 1) for _ in range(T)],
                "normal": [round(mcm_to_m3(112.0), 1) for _ in range(T)],
                "wet": [round(mcm_to_m3(170.0), 1) for _ in range(T)],
            }
            evap_wk = [round(live_m3 * 0.002, 1) for _ in range(T)]
            src_obj = SourceInput(
                reservoir_id=res_orm.id,
                code=res_orm.code,
                name_en=res_orm.name_en,
                source_node_id=anchor_node.id,
                dead_storage_m3=dead_m3,
                live_storage_m3=live_m3,
                initial_storage_m3=init_m3,
                max_release_m3s=float(res_orm.max_release_rate_m3s or 650.0),
                inflows_by_scenario=inflows_map,
                evap_m3_per_period=evap_wk,
                basin_code="godavari",
                carry_over_fraction=config.carry_over_fraction,
                env_flow_m3s=cusecs_to_m3s(2500.0),
                downstream_req_m3s=0.0,
            )
            godavari_source_obj = src_obj
            assumptions.append(
                {
                    "item": f"Godavari Inflow & Starting Storage ({res_orm.code})",
                    "value": f"Init {init_m3 / 1e6:.1f} MCM | Dry 46 / Normal 112 / Wet 170 MCM/wk",
                    "source": "Calibrated Dual-Basin Demo Inflow Series (Prompt 5/9)",
                    "source_quality": res_orm.source_quality,
                    "is_demo": res_orm.is_demo,
                }
            )
        else:
            init_m3 = dead_m3 + (live_m3 * 0.24)
            inflows_map = {
                "dry": [round(mcm_to_m3(k_ref_wk_mcm * 0.55), 1) for _ in range(T)],
                "normal": [round(mcm_to_m3(k_ref_wk_mcm * 1.10), 1) for _ in range(T)],
                "wet": [round(mcm_to_m3(k_ref_wk_mcm * 1.65), 1) for _ in range(T)],
            }
            if latest_obs is not None and not latest_obs.is_demo and latest_obs.storage_mcm > 0:
                init_m3 = max(dead_m3 + live_m3 * 0.2, min(dead_m3 + live_m3, mcm_to_m3(latest_obs.storage_mcm)))
            evap_wk = [round(live_m3 * 0.002, 1) for _ in range(T)]
            src_obj = SourceInput(
                reservoir_id=res_orm.id,
                code=res_orm.code,
                name_en=res_orm.name_en,
                source_node_id=anchor_node.id,
                dead_storage_m3=dead_m3,
                live_storage_m3=live_m3,
                initial_storage_m3=init_m3,
                max_release_m3s=float(res_orm.max_release_rate_m3s or 450.0),
                inflows_by_scenario=inflows_map,
                evap_m3_per_period=evap_wk,
                basin_code="krishna",
                carry_over_fraction=config.carry_over_fraction,
                env_flow_m3s=cusecs_to_m3s(530.0),
            )
            assumptions.append(
                {
                    "item": f"Krishna Inflow & Starting Storage ({res_orm.code})",
                    "value": f"Init {init_m3 / 1e6:.1f} MCM | Dry {k_ref_wk_mcm * 0.55:.1f} / Normal {k_ref_wk_mcm * 1.1:.1f} / Wet {k_ref_wk_mcm * 1.65:.1f} MCM/wk",
                    "source": "Calibrated Krishna Barrage Series + ReservoirTelemetry",
                    "source_quality": res_orm.source_quality,
                    "is_demo": res_orm.is_demo,
                }
            )
        sources_input.append(src_obj)

    # Connect explicit Godavari-side basin demand units directly off Godavari reservoir node (balanced against Godavari storage/releases)
    if godavari_source_obj is not None:
        g_head_node = f"vnode-gdv-head-{godavari_source_obj.code}"
        g_tail_node = f"vnode-gdv-tail-{godavari_source_obj.code}"
        all_node_ids.extend([g_head_node, g_tail_node])
        edge_inputs.append(
            EdgeInput(
                edge_id="v-edge-gdv-head",
                edge_code="E-GDV-DELTA-HEAD",
                edge_type="main_canal",
                from_node_id=godavari_source_obj.source_node_id,
                to_node_id=g_head_node,
                from_node_code=godavari_source_obj.code,
                to_node_code=g_head_node,
                capacity_m3s=450.0,
                min_flow_m3s=0.0,
                loss_coefficient=0.03,
            )
        )
        edge_inputs.append(
            EdgeInput(
                edge_id="v-edge-gdv-tail",
                edge_code="E-GDV-DELTA-TAIL",
                edge_type="branch_canal",
                from_node_id=g_head_node,
                to_node_id=g_tail_node,
                from_node_code=g_head_node,
                to_node_code=g_tail_node,
                capacity_m3s=280.0,
                min_flow_m3s=0.0,
                loss_coefficient=0.04,
            )
        )

        def _gdv_dmap(head: bool) -> dict[str, dict[tuple[int, str], float]]:
            out: dict[str, dict[tuple[int, str], float]] = {}
            for sc_g, ag_mult in (("dry", 1.15), ("normal", 1.0), ("wet", 0.78)):
                dm: dict[tuple[int, str], float] = {}
                for t in range(1, T + 1):
                    if head:
                        dm[(t, "drinking")] = mcm_to_m3(3.0)
                        dm[(t, "environmental_flow")] = mcm_to_m3(42.82)  # Matches Dowlaishwaram ~2500 cusecs estuary e-flow
                        dm[(t, "delta")] = mcm_to_m3(10.0)
                        dm[(t, "livestock_ind")] = mcm_to_m3(2.5)
                        dm[(t, "irrigation")] = mcm_to_m3(12.0 * ag_mult)
                    else:
                        dm[(t, "drinking")] = mcm_to_m3(1.5)
                        dm[(t, "delta")] = mcm_to_m3(8.0)
                        dm[(t, "irrigation")] = mcm_to_m3(14.0 * ag_mult)
                out[sc_g] = dm
            return out

        village_inputs.append(
            VillageDemandInput(
                village_lgd_code=990001,
                village_name_en="Godavari Head & Polavaram Essential Block (Modeled Demo)",
                node_id=g_head_node,
                reach_position="head",
                demands_by_scenario=_gdv_dmap(True),
                basin_code="godavari",
                is_virtual_basin_unit=True,
                unit_code="GDV-HEAD-ESSENTIAL",
            )
        )
        village_inputs.append(
            VillageDemandInput(
                village_lgd_code=990002,
                village_name_en="Godavari Central & Tail Delta Ayacut (Modeled Demo)",
                node_id=g_tail_node,
                reach_position="tail",
                demands_by_scenario=_gdv_dmap(False),
                basin_code="godavari",
                is_virtual_basin_unit=True,
                unit_code="GDV-DELTA-TAIL",
            )
        )
        assumptions.append(
            {
                "item": "Godavari Delta Essential & Agricultural Demand (Modeled)",
                "value": "4.5 MCM/wk drinking, 42.8 MCM/wk estuary e-flow (2500 cusecs), 18 MCM/wk delta reserve, 26-30 MCM/wk ag",
                "source": "Synthetic Modeled Godavari Basin Profile (Prompt 9)",
                "source_quality": "demo_synthetic",
                "is_demo": True,
            }
        )

    transfers_orm = list((await db.execute(select(TransferLink))).scalars().all())
    if link_ids:
        transfers_orm = [lk for lk in transfers_orm if lk.id in link_ids or lk.code in link_ids]
    transfer_inputs: list[TransferLinkInput] = []
    for lk in transfers_orm:
        max_m3s = lk.max_transfer_m3s if lk.max_transfer_m3s is not None else (mcm_to_m3(lk.max_transfer_mcm_day) / 86400.0)
        from_nid = lk.from_node_id or res_to_source_node.get(lk.from_reservoir_id)
        to_nid = lk.to_node_id or (res_to_source_node.get(lk.to_reservoir_id) if lk.to_reservoir_id else None)
        transfer_inputs.append(
            TransferLinkInput(
                link_id=lk.id,
                code=lk.code,
                name_en=lk.name_en,
                from_reservoir_id=lk.from_reservoir_id,
                to_reservoir_id=lk.to_reservoir_id,
                from_node_id=from_nid,
                to_node_id=to_nid,
                max_transfer_m3s=float(max_m3s),
                loss_fraction=float(lk.loss_fraction),
                donor_protection_fraction=donor_protection_fraction,
                energy_cost_kwh_mcm=float(lk.energy_cost_kwh_mcm or 0.0),
                operating_hours_per_week=operating_hours_per_week,
                min_run_weeks=min_run_weeks,
                fixed_transfer_mcm_by_period=fixed_transfer_mcm_by_period,
                capacity_scale=capacity_scale,
            )
        )
        assumptions.append(
            {
                "item": f"Inter-Basin Transfer Link ({lk.code})",
                "value": f"Cap {max_m3s:.1f} m3/s · Loss {lk.loss_fraction * 100:.1f}% · Energy {lk.energy_cost_kwh_mcm:.0f} kWh/MCM · Donor reserve {donor_protection_fraction * 100:.0f}%",
                "source": lk.name_en,
                "source_quality": lk.source_quality,
                "is_demo": lk.is_demo,
            }
        )

    constraints_orm = list((await db.execute(select(LegalConstraint))).scalars().all())
    if legal_constraint_ids is not None:
        constraints_orm = [c for c in constraints_orm if c.id in legal_constraint_ids or c.code in legal_constraint_ids]
    constraints_input = [
        LegalConstraintInput(
            code=c.code,
            title=c.title,
            constraint_type=c.constraint_type,
            applies_to_type=c.applies_to_type,
            applies_to_id=c.applies_to_id,
            limit_value_si=float(c.limit_value_si),
            original_unit=c.original_unit,
            period=c.period,
            source_document=c.source_document,
        )
        for c in constraints_orm
    ]
    for lc in constraints_orm:
        assumptions.append(
            {
                "item": f"Legal Constraint ({lc.code})",
                "value": f"{lc.original_limit_value} {lc.original_unit} ({lc.period})",
                "source": lc.source_document,
                "source_quality": lc.source_quality,
                "is_demo": lc.is_demo,
            }
        )

    is_demo_any = any(r.is_demo for r in reservoirs_orm) or any(lk.is_demo for lk in transfers_orm) or any(d.is_demo for d in dem_rows)
    inst = OptimizationProblemInstance(
        sources=sources_input,
        all_node_ids=all_node_ids,
        edges=edge_inputs,
        transfer_links=transfer_inputs,
        villages=village_inputs,
        legal_constraints=constraints_input,
        config=replace(config, scenario_pairs=((godavari_inflow_scenario, krishna_inflow_scenario),)),
        period_labels=period_labels,
        escape_node_ids=[n.id for n in scoped_nodes if n.node_type in {"barrage", "escape"}],
        approved_requests_summary=approved_requests_summary,
        is_demo=is_demo_any,
    )
    return inst, assumptions


def _compute_value_of_transfer(
    *,
    scenario_res: SolvedAllocationResult | None,
    baseline_res: SolvedAllocationResult,
) -> dict[str, Any]:
    """Compute paired gains & costs on both basins versus 'No transfer' baseline (never a single scalar score)."""
    b_g = (baseline_res.basin_metrics or {}).get("godavari", {})
    b_k = (baseline_res.basin_metrics or {}).get("krishna", {})

    if scenario_res is None or scenario_res.status == "failed":
        return {
            "comparable": False,
            "krishna_deficit_delta_mcm": 0.0,
            "krishna_satisfaction_delta_pp": 0.0,
            "krishna_tail_satisfaction_delta_pp": 0.0,
            "krishna_gini_delta": 0.0,
            "krishna_end_storage_delta_mcm": 0.0,
            "godavari_deficit_delta_mcm": 0.0,
            "godavari_gini_delta": 0.0,
            "godavari_end_storage_delta_mcm": 0.0,
            "godavari_end_storage_delta_tmc": 0.0,
            "godavari_min_live_pct_delta_pp": 0.0,
            "paired_items": [],
        }

    s_g = (scenario_res.basin_metrics or {}).get("godavari", {})
    s_k = (scenario_res.basin_metrics or {}).get("krishna", {})

    k_def_d = round(float(s_k.get("deficit_mcm", 0.0)) - float(b_k.get("deficit_mcm", 0.0)), 3)
    k_sat_d = round(float(s_k.get("satisfaction_pct", 0.0)) - float(b_k.get("satisfaction_pct", 0.0)), 2)
    k_tail_d = round(float(s_k.get("tail_satisfaction_pct", 0.0)) - float(b_k.get("tail_satisfaction_pct", 0.0)), 2)
    k_gini_d = round(float((s_k.get("fairness") or {}).get("gini", 0.0)) - float((b_k.get("fairness") or {}).get("gini", 0.0)), 5)
    k_end_d = round(float(s_k.get("end_storage_mcm", 0.0)) - float(b_k.get("end_storage_mcm", 0.0)), 3)

    g_def_d = round(float(s_g.get("deficit_mcm", 0.0)) - float(b_g.get("deficit_mcm", 0.0)), 3)
    g_gini_d = round(float((s_g.get("fairness") or {}).get("gini", 0.0)) - float((b_g.get("fairness") or {}).get("gini", 0.0)), 5)
    g_end_d = round(float(s_g.get("end_storage_mcm", 0.0)) - float(b_g.get("end_storage_mcm", 0.0)), 3)
    g_end_tmc_d = round(m3_to_tmc(g_end_d * 1_000_000.0), 4)
    g_min_pct_d = round(float(s_g.get("min_live_storage_pct", 0.0)) - float(b_g.get("min_live_storage_pct", 0.0)), 2)

    paired = [
        {
            "metric": "Krishna Unmet Demand Change",
            "basin": "krishna",
            "delta": k_def_d,
            "unit": "MCM",
            "polarity": "gain" if k_def_d < -0.05 else ("cost" if k_def_d > 0.05 else "neutral"),
            "label": "Gain" if k_def_d < -0.05 else ("Cost" if k_def_d > 0.05 else "Unchanged"),
        },
        {
            "metric": "Krishna Tail-Reach Satisfaction Change",
            "basin": "krishna",
            "delta": k_tail_d,
            "unit": "pp",
            "polarity": "gain" if k_tail_d > 0.05 else ("cost" if k_tail_d < -0.05 else "neutral"),
            "label": "Gain" if k_tail_d > 0.05 else ("Cost" if k_tail_d < -0.05 else "Unchanged"),
        },
        {
            "metric": "Krishna Fairness Gini Change",
            "basin": "krishna",
            "delta": k_gini_d,
            "unit": "Gini",
            "polarity": "gain" if k_gini_d < -1e-4 else ("cost" if k_gini_d > 1e-4 else "neutral"),
            "label": "Gain" if k_gini_d < -1e-4 else ("Cost" if k_gini_d > 1e-4 else "Unchanged"),
        },
        {
            "metric": "Godavari End-of-Horizon Storage Change",
            "basin": "godavari",
            "delta": g_end_d,
            "unit": "MCM",
            "polarity": "gain" if g_end_d > 0.05 else ("cost" if g_end_d < -0.05 else "neutral"),
            "label": "Gain" if g_end_d > 0.05 else ("Cost" if g_end_d < -0.05 else "Unchanged"),
        },
        {
            "metric": "Godavari Unmet Demand Change",
            "basin": "godavari",
            "delta": g_def_d,
            "unit": "MCM",
            "polarity": "cost" if g_def_d > 0.05 else ("gain" if g_def_d < -0.05 else "neutral"),
            "label": "Cost" if g_def_d > 0.05 else ("Gain" if g_def_d < -0.05 else "Unchanged"),
        },
    ]

    return {
        "comparable": True,
        "krishna_deficit_delta_mcm": k_def_d,
        "krishna_satisfaction_delta_pp": k_sat_d,
        "krishna_tail_satisfaction_delta_pp": k_tail_d,
        "krishna_gini_delta": k_gini_d,
        "krishna_end_storage_delta_mcm": k_end_d,
        "godavari_deficit_delta_mcm": g_def_d,
        "godavari_gini_delta": g_gini_d,
        "godavari_end_storage_delta_mcm": g_end_d,
        "godavari_end_storage_delta_tmc": g_end_tmc_d,
        "godavari_min_live_pct_delta_pp": g_min_pct_d,
        "paired_items": paired,
    }


def _evaluate_3x3_matrix(
    base_instance: OptimizationProblemInstance,
    solver: HighsMilpSolver,
) -> dict[str, Any]:
    """Solve all 9 Godavari x Krishna hydrology pairs to quantify risk, expected values, and min/max range."""
    cells: list[dict[str, Any]] = []
    tr_tmcs: list[float] = []
    g_ends: list[float] = []
    k_defs: list[float] = []
    exp_tr = 0.0
    exp_g_end = 0.0
    exp_k_def = 0.0
    feasible_prob = 0.0

    for g_sc in ("dry", "normal", "wet"):
        for k_sc in ("dry", "normal", "wet"):
            prob = matrix_prior_weight(g_sc, k_sc)
            inst_cell = replace(
                base_instance,
                config=replace(
                    base_instance.config,
                    uncertainty_mode="single",
                    scenario_pairs=((g_sc, k_sc),),
                ),
            )
            r_cell = solver.solve(inst_cell)
            feasible = r_cell.status != "failed"
            if feasible:
                tr_tmc = float((r_cell.transfer_summary or {}).get("total_transfer_tmc", 0.0))
                tr_mcm = float((r_cell.transfer_summary or {}).get("total_transfer_mcm", 0.0))
                g_end_tmc = float(((r_cell.basin_metrics or {}).get("godavari") or {}).get("end_storage_tmc", 0.0))
                k_def_mcm = float(((r_cell.basin_metrics or {}).get("krishna") or {}).get("deficit_mcm", 0.0))
                g_sat = float(((r_cell.basin_metrics or {}).get("godavari") or {}).get("satisfaction_pct", 0.0))
                k_sat = float(((r_cell.basin_metrics or {}).get("krishna") or {}).get("satisfaction_pct", 0.0))
                feasible_prob += prob
                exp_tr += prob * tr_tmc
                exp_g_end += prob * g_end_tmc
                exp_k_def += prob * k_def_mcm
                tr_tmcs.append(tr_tmc)
                g_ends.append(g_end_tmc)
                k_defs.append(k_def_mcm)
            else:
                tr_mcm = sum(sum(lk.fixed_transfer_mcm_by_period or ()) for lk in base_instance.transfer_links)
                tr_tmc = m3_to_tmc(tr_mcm * 1_000_000.0)
                g_end_tmc = 0.0
                k_def_mcm = 0.0
                g_sat = 0.0
                k_sat = 0.0
            cells.append(
                {
                    "godavari_inflow": g_sc,
                    "krishna_inflow": k_sc,
                    "prior_weight": prob,
                    "feasible": feasible,
                    "transfer_tmc": round(tr_tmc, 3),
                    "transfer_mcm": round(tr_mcm, 2),
                    "godavari_end_tmc": round(g_end_tmc, 3),
                    "krishna_deficit_mcm": round(k_def_mcm, 2),
                    "godavari_sat_pct": round(g_sat, 1),
                    "krishna_sat_pct": round(k_sat, 1),
                }
            )

    return {
        "priors": INFLOW_SCENARIO_PRIORS,
        "matrix_cells": cells,
        "feasible_probability": round(feasible_prob, 4),
        "expected_transfer_tmc": round(exp_tr, 3),
        "expected_godavari_end_tmc": round(exp_g_end, 3),
        "expected_krishna_deficit_mcm": round(exp_k_def, 2),
        "transfer_range_tmc": [round(min(tr_tmcs, default=0.0), 3), round(max(tr_tmcs, default=0.0), 3)],
        "worst_case_godavari_end_tmc": round(min(g_ends, default=0.0), 3),
        "worst_case_krishna_deficit_mcm": round(max(k_defs, default=0.0), 2),
    }


def evaluate_transfer_family_in_memory(
    base_instance: OptimizationProblemInstance,
    *,
    godavari_inflow: str = "normal",
    krishna_inflow: str = "dry",
    user_defined_profile_mcm: list[float] | None = None,
    compute_matrix: bool = False,
    compute_sensitivity: bool = False,
) -> list[dict[str, Any]]:
    """Pure solver function evaluating all 5 scenario families on an OptimizationProblemInstance."""
    solver = HighsMilpSolver()
    T = max(1, base_instance.config.horizon_weeks)

    if user_defined_profile_mcm is None:
        # Default manual profile proportional to 45% link capacity for illustrative analysis
        ref_lk = base_instance.transfer_links[0] if base_instance.transfer_links else None
        ref_wk_mcm = (
            (ref_lk.max_transfer_m3s * SECONDS_PER_WEEK / 1_000_000.0) * 0.45
            if ref_lk is not None
            else 15.0
        )
        user_profile = tuple(round(ref_wk_mcm, 3) for _ in range(T))
    else:
        vals = [float(x) for x in user_defined_profile_mcm[:T]]
        while len(vals) < T:
            vals.append(vals[-1] if vals else 0.0)
        user_profile = tuple(vals)

    family_specs: list[tuple[str, float, tuple[float, ...] | None, bool, float]] = [
        ("no_transfer", 0.0, tuple(0.0 for _ in range(T)), False, 0.20),
        ("conservative", 0.35, None, True, max(0.25, base_instance.transfer_links[0].donor_protection_fraction if base_instance.transfer_links else 0.25)),
        ("moderate", 0.65, None, True, base_instance.transfer_links[0].donor_protection_fraction if base_instance.transfer_links else 0.20),
        ("recommended", 1.0, None, True, base_instance.transfer_links[0].donor_protection_fraction if base_instance.transfer_links else 0.20),
        ("user_defined", 1.0, user_profile, False, base_instance.transfer_links[0].donor_protection_fraction if base_instance.transfer_links else 0.20),
    ]

    results: list[dict[str, Any]] = []
    baseline_solved: SolvedAllocationResult | None = None

    for f_type, cap_scale, fixed_prof, use_bin, d_prot in family_specs:
        links_mod = [
            replace(
                lk,
                capacity_scale=cap_scale,
                fixed_transfer_mcm_by_period=fixed_prof,
                donor_protection_fraction=d_prot,
            )
            for lk in base_instance.transfer_links
        ]
        cfg_mod = replace(
            base_instance.config,
            run_type="transfer_scenario",
            enable_transfer_binary=use_bin,
            enable_source_protection_gate=True,
            scenario_pairs=((godavari_inflow, krishna_inflow),),
            uncertainty_mode="single",
        )
        inst_f = replace(base_instance, transfer_links=links_mod, config=cfg_mod)
        solved = solver.solve(inst_f)

        if f_type == "no_transfer":
            baseline_solved = solved

        tr_sum = solved.transfer_summary or {}
        tot_mcm = float(tr_sum.get("total_transfer_mcm", 0.0))
        if solved.status == "failed" and fixed_prof is not None:
            tot_mcm = float(sum(fixed_prof))
        tot_tmc = round(m3_to_tmc(tot_mcm * 1_000_000.0), 4)

        legal_rep = evaluate_legal_compliance(
            legal_constraints=inst_f.legal_constraints,
            transfer_links=inst_f.transfer_links,
            sources=inst_f.sources,
            horizon_weeks=T,
            total_transfer_mcm=tot_mcm,
            reservoir_trajectories=solved.reservoir_trajectories,
            solver_failed=(solved.status == "failed"),
            infeasibility_diagnostics=solved.infeasibility_diagnostics,
        )
        legal_dict = legal_rep.to_dict()

        if solved.status == "failed" or not legal_rep.feasible_allowed:
            feas_status = "constraint_not_defined" if legal_rep.overall_status == "constraint_not_defined" and solved.status != "failed" else "infeasible"
        else:
            feas_status = "feasible"

        assert baseline_solved is not None
        vot = _compute_value_of_transfer(scenario_res=solved, baseline_res=baseline_solved)

        risk_sum = (
            _evaluate_3x3_matrix(inst_f, solver)
            if (compute_matrix and f_type in {"no_transfer", "conservative", "moderate", "recommended", "user_defined"})
            else {}
        )

        # Build uncertainty range around solved weekly transfer / end storage when matrix is present
        tr_rng = risk_sum.get("transfer_range_tmc", [tot_tmc, tot_tmc])
        g_bm = dict((solved.basin_metrics or {}).get("godavari", {}))
        k_bm = dict((solved.basin_metrics or {}).get("krishna", {}))
        if risk_sum:
            g_bm["end_storage_range_tmc"] = [risk_sum.get("worst_case_godavari_end_tmc", 0.0), g_bm.get("end_storage_tmc", 0.0)]
            k_bm["deficit_range_mcm"] = [0.0, risk_sum.get("worst_case_krishna_deficit_mcm", 0.0)]
            g_bm["transfer_range_tmc"] = tr_rng

        expl = build_transfer_explanations(
            family_type=f_type,
            godavari_inflow=godavari_inflow,
            krishna_inflow=krishna_inflow,
            solved=solved,
            legal_compliance=legal_dict,
        )

        sens = (
            compute_transfer_sensitivity(
                inst_f,
                baseline_transfer_mcm=tot_mcm,
                baseline_krishna_deficit_mcm=float((baseline_solved.basin_metrics or {}).get("krishna", {}).get("deficit_mcm", 0.0)),
            )
            if compute_sensitivity
            else None
        )

        results.append(
            {
                "family_type": f_type,
                "title": FAMILY_LABELS[f_type],
                "instance": inst_f,
                "solved": solved,
                "feasibility_status": feas_status,
                "total_transfer_mcm": round(tot_mcm, 4),
                "total_transfer_tmc": tot_tmc,
                "total_loss_mcm": float(tr_sum.get("total_loss_mcm", 0.0)),
                "total_energy_mwh": float(tr_sum.get("total_energy_mwh", 0.0)),
                "weekly_profile": tr_sum.get("weekly", []),
                "godavari_impact": g_bm,
                "krishna_impact": k_bm,
                "value_of_transfer": vot,
                "legal_compliance": legal_dict,
                "risk_summary": risk_sum,
                "explanations": expl,
                "sensitivity": sens,
                "snapshot_hash": inst_f.snapshot_hash(),
                "user_profile_mcm": list(fixed_prof) if f_type == "user_defined" and fixed_prof is not None else None,
            }
        )

    return results


async def create_and_optionally_run_scenario_set(
    db: AsyncSession,
    *,
    created_by: str,
    title: str,
    description: str | None = None,
    scope_district_lgd: int | None = 510,
    project_code: str | None = None,
    season: str = "kharif",
    year: int = 2025,
    horizon_weeks: int = 8,
    inflow_mode: str = "single_pair",
    godavari_inflow_scenario: str = "normal",
    krishna_inflow_scenario: str = "dry",
    link_ids: list[str] | None = None,
    legal_constraint_ids: list[str] | None = None,
    constraint_set_version: str = "active-v1",
    objective_preset: str = "balanced",
    objective_mode: str = "weighted",
    custom_weights: dict[str, Any] | None = None,
    carry_over_fraction: float = 0.15,
    donor_protection_fraction: float = 0.20,
    operating_hours_per_week: float = 168.0,
    min_run_weeks: int = 1,
    enforce_min_run_length: bool = False,
    user_defined_profile_mcm: list[float] | None = None,
    random_seed: int = 42,
    run_immediately: bool = False,
) -> TransferScenarioSet:
    """Create a TransferScenarioSet + precheck, optionally executing all 5 family runs immediately."""
    _, weights_meta = resolve_preset_weights(objective_preset, custom_weights)
    precheck = await validate_transfer_precheck(
        db,
        district_lgd=scope_district_lgd,
        season=season,
        year=year,
        link_ids=link_ids,
        legal_constraint_ids=legal_constraint_ids,
    )
    links_all = list((await db.execute(select(TransferLink))).scalars().all())
    eff_link_ids = link_ids if link_ids else [lk.id for lk in links_all]

    now = datetime.now(timezone.utc)
    set_code = f"TRSET-{now.strftime('%Y%m%d')}-{secrets.token_hex(2).upper()}"
    sset = TransferScenarioSet(
        set_code=set_code,
        title=title,
        description=description,
        scope_district_lgd=scope_district_lgd,
        project_code=project_code,
        season=season,
        year=year,
        horizon_weeks=horizon_weeks,
        inflow_mode=inflow_mode,
        godavari_inflow_scenario=godavari_inflow_scenario,
        krishna_inflow_scenario=krishna_inflow_scenario,
        link_ids_json=eff_link_ids,
        legal_constraint_ids_json=legal_constraint_ids if legal_constraint_ids is not None else ["__ALL__"],
        constraint_set_version=constraint_set_version,
        objective_preset=objective_preset,
        objective_mode=objective_mode,
        weights_json=weights_meta,
        config_json={
            "carry_over_fraction": carry_over_fraction,
            "donor_protection_fraction": donor_protection_fraction,
            "operating_hours_per_week": operating_hours_per_week,
            "min_run_weeks": min_run_weeks,
            "enforce_min_run_length": enforce_min_run_length,
            "user_defined_profile_mcm": user_defined_profile_mcm,
            "random_seed": random_seed,
        },
        precheck_json=precheck,
        status="draft" if not precheck["can_run"] else "queued",
        progress_pct=0,
        is_demo=True,
        created_by=created_by,
        created_at=now,
    )
    db.add(sset)
    await db.flush()

    if run_immediately and precheck["can_run"]:
        await run_transfer_scenario_set(db, scenario_set_id=sset.id)
    return sset


async def run_transfer_scenario_set(
    db: AsyncSession,
    *,
    scenario_set_id: str,
) -> TransferScenarioSet:
    """Execute the 5-family inter-basin scenario sweep via HighsMilpSolver and persist all allocation_runs."""
    sset = await db.get(TransferScenarioSet, scenario_set_id)
    if sset is None:
        raise ValueError("Transfer scenario set not found.")

    sset.status = "running"
    sset.progress_pct = 15
    await db.flush()

    cfg_d = sset.config_json or {}
    c_ids_raw = sset.legal_constraint_ids_json
    explicit_c_ids: list[str] | None = (
        None if (c_ids_raw is None or c_ids_raw == ["__ALL__"]) else [str(x) for x in c_ids_raw]
    )
    precheck = await validate_transfer_precheck(
        db,
        district_lgd=sset.scope_district_lgd,
        season=sset.season,
        year=sset.year,
        link_ids=sset.link_ids_json,
        legal_constraint_ids=explicit_c_ids,
    )
    sset.precheck_json = precheck
    if not precheck["can_run"]:
        sset.status = "failed"
        sset.progress_pct = 100
        sset.completed_at = datetime.now(timezone.utc)
        await db.flush()
        return sset

    weights, _ = resolve_preset_weights(sset.objective_preset, sset.weights_json)
    opt_cfg = OptimizerConfig(
        horizon_weeks=sset.horizon_weeks,
        scenario=sset.krishna_inflow_scenario,
        uncertainty_mode="single",
        fairness_metric="max_min",
        objective_mode="lexicographic" if sset.objective_mode == "lexicographic" else "weighted",
        weights=weights,
        carry_over_fraction=float(cfg_d.get("carry_over_fraction", 0.15)),
        enable_transfer_binary=True,
        enable_source_protection_gate=True,
        enforce_min_run_length=bool(cfg_d.get("enforce_min_run_length", False)),
        run_type="transfer_scenario",
        random_seed=int(cfg_d.get("random_seed", 42)),
    )

    base_instance, assumptions = await build_two_basin_problem_from_db(
        db,
        district_lgd=sset.scope_district_lgd,
        season=sset.season,
        year=sset.year,
        horizon_weeks=sset.horizon_weeks,
        godavari_inflow_scenario=sset.godavari_inflow_scenario,
        krishna_inflow_scenario=sset.krishna_inflow_scenario,
        config=opt_cfg,
        link_ids=sset.link_ids_json,
        legal_constraint_ids=explicit_c_ids,
        donor_protection_fraction=float(cfg_d.get("donor_protection_fraction", 0.20)),
        operating_hours_per_week=float(cfg_d.get("operating_hours_per_week", 168.0)),
        min_run_weeks=int(cfg_d.get("min_run_weeks", 1)),
    )
    sset.is_demo = base_instance.is_demo
    sset.progress_pct = 35
    await db.flush()

    # Clear existing unreviewed scenario rows on re-run
    existing_sc = list(
        (await db.execute(select(TransferScenario).where(TransferScenario.scenario_set_id == sset.id))).scalars().all()
    )
    for old_s in existing_sc:
        await db.delete(old_s)
    await db.flush()

    evals = evaluate_transfer_family_in_memory(
        base_instance,
        godavari_inflow=sset.godavari_inflow_scenario,
        krishna_inflow=sset.krishna_inflow_scenario,
        user_defined_profile_mcm=cfg_d.get("user_defined_profile_mcm"),
        compute_matrix=(sset.inflow_mode in {"matrix_3x3", "robust"}),
        compute_sensitivity=False,
    )

    sset.progress_pct = 75
    now = datetime.now(timezone.utc)
    any_missing_legal = False

    for ev in evals:
        solved: SolvedAllocationResult = ev["solved"]
        inst_f: OptimizationProblemInstance = ev["instance"]
        run_code = f"TR-RUN-{now.strftime('%m%d')}-{ev['family_type'][:4].upper()}-{secrets.token_hex(2).upper()}"
        alloc_run = AllocationRun(
            run_code=run_code,
            run_type="transfer_scenario",
            title=f"{sset.title} — {ev['title']}",
            scope_district_lgd=sset.scope_district_lgd,
            project_code=sset.project_code,
            season=sset.season,
            solver_mode="milp_highs",
            uncertainty_mode="single",
            scenario=f"{sset.godavari_inflow_scenario}_{sset.krishna_inflow_scenario}",
            fairness_metric="max_min",
            objective_mode=opt_cfg.objective_mode,
            horizon_weeks=sset.horizon_weeks,
            status=solved.status,
            weights_json=sset.weights_json,
            config_json={
                "scenario_set_id": sset.id,
                "family_type": ev["family_type"],
                "year": sset.year,
            },
            input_snapshot_hash=ev["snapshot_hash"],
            random_seed=opt_cfg.random_seed,
            is_visible_to_farmers=False,
            is_demo=inst_f.is_demo,
            created_by=sset.created_by,
            created_at=now,
        )
        db.add(alloc_run)
        await db.flush()
        await persist_solved_allocation(db, run=alloc_run, solved=solved, instance=inst_f)

        if ev["feasibility_status"] == "constraint_not_defined":
            any_missing_legal = True

        sc_code = f"TRSC-{ev['family_type'][:4].upper()}-{secrets.token_hex(2).upper()}"
        sc_row = TransferScenario(
            scenario_set_id=sset.id,
            allocation_run_id=alloc_run.id,
            scenario_code=sc_code,
            family_type=ev["family_type"],
            title=ev["title"],
            godavari_inflow_scenario=sset.godavari_inflow_scenario,
            krishna_inflow_scenario=sset.krishna_inflow_scenario,
            feasibility_status=ev["feasibility_status"],
            governance_status="analysis_only",
            total_transfer_mcm=ev["total_transfer_mcm"],
            total_transfer_tmc=ev["total_transfer_tmc"],
            total_loss_mcm=ev["total_loss_mcm"],
            total_energy_mwh=ev["total_energy_mwh"],
            user_profile_mcm_json=ev["user_profile_mcm"],
            weekly_profile_json=ev["weekly_profile"],
            godavari_impact_json=ev["godavari_impact"],
            krishna_impact_json=ev["krishna_impact"],
            value_of_transfer_json=ev["value_of_transfer"],
            legal_compliance_json=ev["legal_compliance"],
            risk_summary_json=ev["risk_summary"],
            explanations_json=ev["explanations"],
            assumptions_json=assumptions,
            sensitivity_json=None,
            input_snapshot_hash=ev["snapshot_hash"],
            solver_version=solved.solver_version,
            random_seed=opt_cfg.random_seed,
            is_demo=inst_f.is_demo,
            created_at=now,
            completed_at=datetime.now(timezone.utc),
        )
        db.add(sc_row)

    sset.status = "completed_with_warnings" if (any_missing_legal or not precheck["constraints_defined"]) else "completed"
    sset.progress_pct = 100
    sset.completed_at = datetime.now(timezone.utc)
    await db.flush()
    return sset
