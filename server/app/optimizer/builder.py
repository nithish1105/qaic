"""Pre-run validator, DB snapshot builder, and persistence layer for optimization runs."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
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
from app.models.operations import AllocationResult, AllocationRun, WaterRequest
from app.models.optimizer import (
    AllocationConstraintShadow,
    AllocationEdgeFlow,
    AllocationPeriodDelivery,
    AllocationReservoirTrajectory,
)
from app.models.regions import Village
from app.models.timeseries import ReservoirObservation
from app.network.units import cusecs_to_m3s, mcm_to_m3
from app.network.validate import SOURCE_NODE_TYPES, run_validation
from app.optimizer.types import (
    EdgeInput,
    LegalConstraintInput,
    OptimizationProblemInstance,
    OptimizerConfig,
    SECONDS_PER_WEEK,
    SolvedAllocationResult,
    SourceInput,
    TransferLinkInput,
    VillageDemandInput,
)


@dataclass(frozen=True)
class PreRunValidationReport:
    can_run: bool
    errors: list[str]
    warnings: list[str]
    villages_with_demand: int
    active_edges: int
    constraints_loaded: int


async def validate_pre_run_readiness(
    db: AsyncSession,
    *,
    district_lgd: int | None,
    season: str,
    year: int = 2025,
) -> PreRunValidationReport:
    """Verify network topology passes validation, fresh demand exists, and legal constraints are loaded."""
    errors: list[str] = []
    warnings: list[str] = []

    net_val = await run_validation(db, district_lgd=district_lgd)
    if not net_val.is_valid:
        errors.append(
            f"Physical network validation failed with {net_val.summary.get('errors', 0)} error(s). "
            "Repair broken/disconnected edges before running optimizer."
        )
    if net_val.summary.get("warnings", 0) > 0:
        warnings.append(f"Network carries {net_val.summary['warnings']} warning(s).")

    dem_stmt = select(VillageDemandPeriod).where(
        VillageDemandPeriod.season == season,
        VillageDemandPeriod.year == year,
        VillageDemandPeriod.period_type == "weekly",
    )
    if district_lgd is not None:
        dem_stmt = dem_stmt.where(VillageDemandPeriod.district_lgd_code == district_lgd)
    dem_rows = list((await db.execute(dem_stmt)).scalars().all())
    unique_v = {d.village_lgd_code for d in dem_rows}
    if not unique_v:
        errors.append(f"No computed FAO-56 demand rows found for season='{season}', year={year}. Run demand engine first.")
    else:
        latest_ts = max(d.computed_at for d in dem_rows)
        ts_utc = latest_ts if latest_ts.tzinfo else latest_ts.replace(tzinfo=timezone.utc)
        if (datetime.now(timezone.utc) - ts_utc) > timedelta(days=30):
            warnings.append("Demand inputs are older than 30 days; consider re-running Prompt 5 demand engine.")

    c_count = len((await db.execute(select(LegalConstraint.id))).scalars().all())
    if c_count == 0:
        warnings.append("No legal_constraints loaded; running with physical capacity & storage limits only.")

    edges_count = net_val.summary.get("edges", 0)
    return PreRunValidationReport(
        can_run=len(errors) == 0,
        errors=errors,
        warnings=warnings,
        villages_with_demand=len(unique_v),
        active_edges=edges_count,
        constraints_loaded=c_count,
    )


async def build_problem_instance_from_db(
    db: AsyncSession,
    *,
    district_lgd: int | None,
    season: str,
    year: int,
    config: OptimizerConfig,
) -> OptimizationProblemInstance:
    """Assemble an immutable solver input snapshot from Prompt 4 network & Prompt 5 demand tables."""
    T = max(1, config.horizon_weeks)

    nodes = list((await db.execute(select(CanalNode))).scalars().all())
    node_by_id = {n.id: n for n in nodes}
    node_by_res: dict[str, CanalNode] = {n.reservoir_id: n for n in nodes if n.reservoir_id}
    node_by_village: dict[int, CanalNode] = {
        n.village_lgd_code: n for n in nodes if n.node_type == "village_demand_point" and n.village_lgd_code
    }

    # If scoped by district, keep nodes in that district plus source anchor nodes
    if district_lgd is not None:
        scoped_nodes = [
            n
            for n in nodes
            if n.district_lgd_code == district_lgd or n.district_lgd_code is None or n.node_type in SOURCE_NODE_TYPES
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

    reservoirs_orm = list((await db.execute(select(Reservoir))).scalars().all())
    res_obs = list((await db.execute(select(ReservoirObservation).order_by(ReservoirObservation.observed_at.desc()))).scalars().all())
    latest_obs_by_res: dict[str, ReservoirObservation] = {}
    for obs in res_obs:
        latest_obs_by_res.setdefault(obs.reservoir_id, obs)

    sources_input: list[SourceInput] = []
    res_to_source_node: dict[str, str] = {}
    fallback_source_nodes = [n for n in scoped_nodes if n.node_type in SOURCE_NODE_TYPES]

    for idx_r, res_orm in enumerate(reservoirs_orm):
        anchor_node = node_by_res.get(res_orm.id)
        if anchor_node is None and idx_r < len(fallback_source_nodes):
            anchor_node = fallback_source_nodes[idx_r]
        if anchor_node is None or anchor_node.id not in scoped_node_ids:
            continue
        res_to_source_node[res_orm.id] = anchor_node.id
        dead_m3 = res_orm.dead_storage_m3 if res_orm.dead_storage_m3 is not None else mcm_to_m3(res_orm.dead_storage_mcm or 50.0)
        live_m3 = res_orm.live_storage_m3 if res_orm.live_storage_m3 is not None else mcm_to_m3(res_orm.live_capacity_mcm or 220.0)
        latest_obs = latest_obs_by_res.get(res_orm.id)
        init_m3 = dead_m3 + (live_m3 * 0.55)
        if latest_obs is not None and latest_obs.storage_mcm > 0:
            init_m3 = max(dead_m3 + live_m3 * 0.25, min(dead_m3 + live_m3, mcm_to_m3(latest_obs.storage_mcm)))
        base_inflow_m3s = cusecs_to_m3s(latest_obs.inflow_cusecs) if (latest_obs and latest_obs.inflow_cusecs) else (live_m3 * 0.04 / SECONDS_PER_WEEK)
        inflows_map = {
            "dry": [round(base_inflow_m3s * SECONDS_PER_WEEK * 0.65, 1) for _ in range(T)],
            "normal": [round(base_inflow_m3s * SECONDS_PER_WEEK * 1.00, 1) for _ in range(T)],
            "wet": [round(base_inflow_m3s * SECONDS_PER_WEEK * 1.35, 1) for _ in range(T)],
        }
        evap_wk = [round(live_m3 * 0.002, 1) for _ in range(T)]
        sources_input.append(
            SourceInput(
                reservoir_id=res_orm.id,
                code=res_orm.code,
                name_en=res_orm.name_en,
                source_node_id=anchor_node.id,
                dead_storage_m3=dead_m3,
                live_storage_m3=live_m3,
                initial_storage_m3=init_m3,
                max_release_m3s=float(res_orm.max_release_rate_m3s or 250.0),
                inflows_by_scenario=inflows_map,
                evap_m3_per_period=evap_wk,
            )
        )

    transfers_orm = list((await db.execute(select(TransferLink))).scalars().all())
    transfer_inputs: list[TransferLinkInput] = []
    for lk in transfers_orm:
        max_m3s = lk.max_transfer_m3s if lk.max_transfer_m3s is not None else (mcm_to_m3(lk.max_transfer_mcm_day) / 86400.0)
        from_nid = lk.from_node_id or res_to_source_node.get(lk.from_reservoir_id)
        to_nid = lk.to_node_id or (res_to_source_node.get(lk.to_reservoir_id) if lk.to_reservoir_id else None)
        if from_nid not in scoped_node_ids or (to_nid is not None and to_nid not in scoped_node_ids):
            continue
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
            )
        )

    # Demand rows across scenarios & horizon weeks
    dem_stmt = select(VillageDemandPeriod).where(
        VillageDemandPeriod.season == season,
        VillageDemandPeriod.year == year,
        VillageDemandPeriod.period_type == "weekly",
        VillageDemandPeriod.period_index <= T,
    )
    if district_lgd is not None:
        dem_stmt = dem_stmt.where(VillageDemandPeriod.district_lgd_code == district_lgd)
    dem_rows = list((await db.execute(dem_stmt.order_by(VillageDemandPeriod.period_index.asc()))).scalars().all())

    villages_orm = {v.lgd_code: v for v in (await db.execute(select(Village))).scalars().all()}
    vsl_rows = {
        r.village_lgd_code: r
        for r in (await db.execute(select(VillageSourceLink))).scalars().all()
    }

    # Approved & partially approved farmer additional water requests (Prompt 8 integration hook)
    req_rows = list(
        (
            await db.execute(
                select(WaterRequest).where(WaterRequest.status.in_(["approved", "partially_approved"]))
            )
        )
        .scalars()
        .all()
    )
    extra_req_m3_by_village: dict[int, float] = {}
    approved_requests_summary: list[dict[str, Any]] = []
    for req in req_rows:
        vol_mcm = req.approved_volume_mcm if req.approved_volume_mcm is not None else req.requested_volume_mcm
        if vol_mcm and vol_mcm > 0:
            v_node_chk = node_by_village.get(req.village_lgd_code)
            if v_node_chk is None or v_node_chk.id not in scoped_node_ids:
                continue
            extra_req_m3_by_village[req.village_lgd_code] = (
                extra_req_m3_by_village.get(req.village_lgd_code, 0.0) + mcm_to_m3(vol_mcm)
            )
            approved_requests_summary.append(
                {
                    "id": req.id,
                    "reference_code": req.reference_code,
                    "village_lgd_code": req.village_lgd_code,
                    "farmer_user_id": req.farmer_user_id,
                    "approved_volume_mcm": round(float(vol_mcm), 6),
                    "demand_component": "Approved additional requests",
                }
            )

    period_labels: list[str] = [f"W{t:02d}" for t in range(1, T + 1)]
    demands_acc: dict[int, dict[str, dict[tuple[int, str], float]]] = {}
    is_demo_any = any(r.is_demo for r in dem_rows) or any(e.is_demo for e in edges_orm)

    for dem_item in dem_rows:
        if dem_item.period_index <= T:
            period_labels[dem_item.period_index - 1] = dem_item.period_label
        v_map = demands_acc.setdefault(dem_item.village_lgd_code, {})
        sc_map = v_map.setdefault(dem_item.scenario, {})
        sc_map[(dem_item.period_index, "drinking")] = round(dem_item.non_ag_drinking_m3, 2)
        sc_map[(dem_item.period_index, "livestock_ind")] = round(
            dem_item.non_ag_livestock_m3 + dem_item.non_ag_industrial_m3, 2
        )
        sc_map[(dem_item.period_index, "irrigation")] = round(dem_item.field_demand_m3, 2)
        extra_v = extra_req_m3_by_village.get(dem_item.village_lgd_code, 0.0) / float(T)
        sc_map[(dem_item.period_index, "approved_request")] = round(extra_v, 2)

    village_inputs: list[VillageDemandInput] = []
    for v_lgd, sc_dict in sorted(demands_acc.items()):
        v_node = node_by_village.get(v_lgd)
        if v_node is None or v_node.id not in scoped_node_ids:
            continue
        v_orm = villages_orm.get(v_lgd)
        vsl = vsl_rows.get(v_lgd)
        reach = v_node.reach_position or (vsl.reach_position if vsl else None) or "middle"
        village_inputs.append(
            VillageDemandInput(
                village_lgd_code=v_lgd,
                village_name_en=v_orm.name_en if v_orm else (v_node.name_en or str(v_lgd)),
                node_id=v_node.id,
                reach_position=reach,
                demands_by_scenario=sc_dict,
            )
        )

    constraints_orm = list((await db.execute(select(LegalConstraint))).scalars().all())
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

    return OptimizationProblemInstance(
        sources=sources_input,
        all_node_ids=[n.id for n in scoped_nodes],
        edges=edge_inputs,
        transfer_links=transfer_inputs,
        villages=village_inputs,
        legal_constraints=constraints_input,
        config=config,
        period_labels=period_labels,
        escape_node_ids=[n.id for n in scoped_nodes if n.node_type in {"barrage", "escape"}],
        approved_requests_summary=approved_requests_summary,
        is_demo=is_demo_any,
    )


async def persist_solved_allocation(
    db: AsyncSession,
    *,
    run: AllocationRun,
    solved: SolvedAllocationResult,
    instance: OptimizationProblemInstance,
) -> None:
    """Persist AllocationResult, period deliveries, canal edge flows, reservoir curves, and LP shadow prices."""
    run.status = solved.status
    run.objective_value = solved.objective_value
    run.fairness_gini = float(solved.fairness_metrics.get("gini", 0.0))
    run.solver_version = solved.solver_version
    run.execution_time_ms = solved.solve_time_ms
    run.progress_pct = 100
    run.completed_at = datetime.now(timezone.utc)
    run.safety_checks_json = solved.safety_checks
    virtual_lgds = {v.village_lgd_code for v in instance.villages if v.is_virtual_basin_unit}
    run.metrics_json = {
        "recommendation_only": True,
        "notice": (
            "Scenario analysis only. Water transfer decisions and operations remain with authorized authorities."
            if instance.config.run_type == "transfer_scenario"
            else "Recommendations only. Dam and canal operations remain under authorized human control."
        ),
        "fairness": solved.fairness_metrics,
        "proportional_baseline": solved.proportional_baseline,
        "scenario_outcomes": solved.scenario_outcomes,
        "basin_metrics": solved.basin_metrics,
        "transfer_summary": solved.transfer_summary,
        "infeasibility_diagnostics": solved.infeasibility_diagnostics,
        "period_labels": instance.period_labels,
        "explanations": solved.explanations[:25],
        "demand_component_label": "Approved additional requests",
        "included_requests": instance.approved_requests_summary,
        "included_request_ids": [item["id"] for item in instance.approved_requests_summary],
    }

    for vs in solved.village_summaries:
        if vs.village_lgd_code in virtual_lgds:
            continue
        db.add(
            AllocationResult(
                run_id=run.id,
                village_lgd_code=vs.village_lgd_code,
                demand_mcm=round(vs.demand_m3 / 1e6, 6),
                allocated_mcm=round(vs.allocated_m3 / 1e6, 6),
                deficit_mcm=round(vs.deficit_m3 / 1e6, 6),
                satisfaction_pct=vs.satisfaction_pct,
                head_tail_position=vs.reach_position,
                rationale=vs.explanation,
            )
        )

    for pd_row in solved.period_deliveries:
        if pd_row["village_lgd_code"] in virtual_lgds:
            continue
        db.add(AllocationPeriodDelivery(run_id=run.id, **pd_row))

    for ef_row in solved.edge_flows:
        db.add(AllocationEdgeFlow(run_id=run.id, **ef_row))

    for rt_row in solved.reservoir_trajectories:
        db.add(AllocationReservoirTrajectory(run_id=run.id, **rt_row))

    for sh_row in solved.constraint_shadows:
        db.add(AllocationConstraintShadow(run_id=run.id, **sh_row))

    await db.flush()
