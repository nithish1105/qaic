"""MILP/LP Optimization lifecycle, Sankey flows, fairness, LP shadows, approvals, QUBO/QAOA lab & benchmarks."""

from __future__ import annotations

import asyncio
import hashlib
import json
import secrets
from collections import deque
from datetime import datetime, timezone
from typing import Any, Literal

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Query, Response, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import require_permission
from app.core.config import Settings, get_settings
from app.db.base import get_db_session
from app.models.admin import SystemSetting
from app.models.auth import User
from app.models.demand import VillageDemandPeriod
from app.models.network import CanalNode, VillageSourceLink
from app.models.operations import AllocationApproval, AllocationResult, AllocationRun, Notification, WaterRequest
from app.models.optimizer import (
    AllocationConstraintShadow,
    AllocationEdgeFlow,
    AllocationPeriodDelivery,
    AllocationReservoirTrajectory,
    OptimizerBenchmark,
    QuantumExperimentRun,
)
from app.models.regions import Village
from app.optimizer.benchmark import benchmark_rows_to_csv, run_benchmark_suite
from app.optimizer.builder import validate_pre_run_readiness
from app.optimizer.qaoa_runner import (
    QuantumHardwareProvider,
    estimate_qubo_circuit_profile,
    run_qaoa_experiment,
    sync_ibm_qpu_experiment,
)
from app.optimizer.quantum_qubo import build_allocation_qubo, build_reduced_problem, estimate_qubit_count
from app.policy.rbac import (
    Permission,
    Principal,
    RoleId,
    assert_district_in_scope,
    assert_project_in_scope,
    assert_village_access,
)
from app.schemas.optimizer import (
    BenchmarkSuiteRequest,
    BenchmarkSuiteResponse,
    ConstraintShadowRow,
    EdgeFlowRow,
    FarmerApprovedAllocationResponse,
    OptimizerApprovalActionRequest,
    OptimizerComparisonResponse,
    OptimizerConstraintsResponse,
    OptimizerExplanationsResponse,
    OptimizerFairnessResponse,
    OptimizerFlowsResponse,
    OptimizerResultsResponse,
    OptimizerRunCreateRequest,
    OptimizerRunHeaderItem,
    PeriodDeliveryRow,
    QaoaExperimentRequest,
    QuantumExperimentItem,
    QuantumHardwareStatusResponse,
    QuboPreviewRequest,
    QuboPreviewResponse,
    ReducedQuantumConfigSchema,
    ReservoirTrajectoryRow,
    SankeyLink,
    SankeyNode,
    VillageAllocationRow,
    PreRunValidationResponse,
)
from app.services.audit import record_audit_event
from app.services.notifications import dispatch_farmer_notification
from app.services.reports import render_allocation_plan_pdf
from app.worker import run_optimizer_job

router = APIRouter(prefix="/optimizer", tags=["optimizer"])

RECOMMENDATION_NOTICE = "Recommendations only. Dam and canal operations remain under authorized human control."


def _require_non_farmer(principal: Principal) -> None:
    if principal.role == RoleId.FARMER:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Farmers must use /api/v1/optimizer/farmer/my-allocation for simplified village delivery status.",
        )


def _assert_run_access(principal: Principal, run: AllocationRun) -> None:
    if run.scope_district_lgd is not None:
        assert_district_in_scope(principal, run.scope_district_lgd)
    elif run.project_code is not None:
        assert_project_in_scope(principal, run.project_code)
    elif principal.is_scoped:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Scoped users cannot access unscoped statewide optimization runs.",
        )


def _serialize_run(
    run: AllocationRun,
    *,
    approval_count: int = 0,
    total_allocated_mcm: float | None = None,
    two_person_threshold_mcm: float = 150.0,
) -> OptimizerRunHeaderItem:
    requires_two = (
        total_allocated_mcm is not None and total_allocated_mcm > two_person_threshold_mcm
    )
    return OptimizerRunHeaderItem(
        id=run.id,
        run_code=run.run_code,
        title=run.title,
        scope_district_lgd=run.scope_district_lgd,
        season=run.season,
        solver_mode=run.solver_mode,
        uncertainty_mode=run.uncertainty_mode,
        scenario=run.scenario,
        fairness_metric=run.fairness_metric,
        objective_mode=run.objective_mode,
        horizon_weeks=run.horizon_weeks,
        status=run.status,
        progress_pct=run.progress_pct,
        objective_value=run.objective_value,
        fairness_gini=run.fairness_gini,
        input_snapshot_hash=run.input_snapshot_hash,
        solver_version=run.solver_version,
        random_seed=run.random_seed,
        execution_time_ms=run.execution_time_ms,
        safety_checks=run.safety_checks_json or {},
        metrics=run.metrics_json or {},
        weights=run.weights_json or {},
        error_message=run.error_message,
        is_visible_to_farmers=run.is_visible_to_farmers,
        approval_count=approval_count,
        requires_two_person_approval=requires_two,
        total_allocated_mcm=round(total_allocated_mcm, 4) if total_allocated_mcm is not None else None,
        is_demo=run.is_demo,
        recommendation_notice=RECOMMENDATION_NOTICE,
        created_at=run.created_at,
        completed_at=run.completed_at,
    )


async def _get_two_person_threshold(db: AsyncSession) -> float:
    setting = await db.get(SystemSetting, "two_person_approval_threshold_mcm")
    if setting and isinstance(setting.value_json, dict) and "threshold_mcm" in setting.value_json:
        return float(setting.value_json["threshold_mcm"])
    return 150.0


async def _hydrate_run_header(db: AsyncSession, run: AllocationRun) -> OptimizerRunHeaderItem:
    threshold = await _get_two_person_threshold(db)
    ap_count = len(
        (
            await db.execute(
                select(AllocationApproval.id).where(
                    AllocationApproval.run_id == run.id,
                    AllocationApproval.decision == "approved",
                )
            )
        )
        .scalars()
        .all()
    )
    allocs = (
        await db.execute(select(AllocationResult.allocated_mcm).where(AllocationResult.run_id == run.id))
    ).scalars().all()
    tot_mcm = sum(float(x) for x in allocs) if allocs else None
    return _serialize_run(
        run,
        approval_count=ap_count,
        total_allocated_mcm=tot_mcm,
        two_person_threshold_mcm=threshold,
    )


def _serialize_quantum_experiment(exp: QuantumExperimentRun) -> QuantumExperimentItem:
    summary = exp.summary_json or {}
    return QuantumExperimentItem(
        id=exp.id,
        title=exp.title,
        n_villages=exp.n_villages,
        n_levels=exp.n_levels,
        n_periods=exp.n_periods,
        n_qubits=exp.n_qubits,
        qubo_size=exp.qubo_size,
        qubo_density=exp.qubo_density,
        p_depth=exp.p_depth,
        optimizer_name=exp.optimizer_name,
        shots=exp.shots,
        seed=exp.seed,
        noise_enabled=exp.noise_enabled,
        qubo_matrix=exp.qubo_matrix_json or [],
        convergence_history=exp.convergence_history_json or [],
        bitstring_histogram=exp.bitstring_histogram_json or [],
        raw_feasibility_rate=exp.raw_feasibility_rate,
        repaired_feasibility_rate=exp.repaired_feasibility_rate,
        milp_objective=exp.milp_objective,
        qaoa_best_objective=exp.qaoa_best_objective,
        optimality_gap_pct=exp.optimality_gap_pct,
        sa_objective=exp.sa_objective,
        greedy_objective=exp.greedy_objective,
        brute_force_objective=exp.brute_force_objective,
        single_qubit_gates=summary.get("single_qubit_gates"),
        two_qubit_gates=summary.get("two_qubit_gates"),
        total_gates=summary.get("total_gates"),
        gate_counts=summary.get("gate_counts") or {},
        routed_coupling_depth=summary.get("routed_coupling_depth"),
        routed_two_qubit_gates=summary.get("routed_two_qubit_gates"),
        routed_swap_gates=summary.get("routed_swap_gates"),
        execution_backend=str(
            summary.get("execution_backend")
            or ("aer_noisy_simulator" if exp.noise_enabled else "statevector_simulator")
        ),
        hardware_job_id=summary.get("hardware_job_id"),
        hardware_job_status=summary.get("hardware_job_status"),
        ideal_vs_noisy=summary.get("ideal_vs_noisy"),
        summary=summary,
        is_demo=exp.is_demo,
        created_at=exp.created_at,
    )


async def _enqueue_or_run_optimizer(run_id: str, *, settings: Settings) -> None:
    if settings.redis_url and not settings.allow_fake_redis:
        try:
            from arq import create_pool
            from arq.connections import RedisSettings

            pool = await create_pool(RedisSettings.from_dsn(settings.redis_url))
            await pool.enqueue_job("run_optimizer_job", run_id)
            await pool.aclose()
            return
        except Exception:
            pass
    await run_optimizer_job({}, run_id, settings=settings)


async def _fetch_scoped_reduced_villages(
    db: AsyncSession,
    *,
    district_lgd: int | None,
    n_villages: int,
) -> tuple[list[int], list[str], list[str], list[float], bool]:
    """Select real DB villages & demands ordered cleanly for reduced QUBO/QAOA experiments."""
    stmt = (
        select(
            VillageDemandPeriod.village_lgd_code,
            Village.name_en,
            VillageDemandPeriod.total_demand_m3,
            VillageDemandPeriod.is_demo,
        )
        .join(Village, Village.lgd_code == VillageDemandPeriod.village_lgd_code)
        .where(
            VillageDemandPeriod.period_type == "weekly",
            VillageDemandPeriod.scenario == "normal",
        )
    )
    if district_lgd is not None:
        stmt = stmt.where(VillageDemandPeriod.district_lgd_code == district_lgd)
    rows = list((await db.execute(stmt.order_by(VillageDemandPeriod.village_lgd_code.asc()))).all())

    vsl_rows = {
        r.village_lgd_code: r.reach_position
        for r in (await db.execute(select(VillageSourceLink))).scalars().all()
    }
    by_v: dict[int, tuple[str, float, str, bool]] = {}
    for v_lgd, name_en, gross_m3, is_demo in rows:
        reach = vsl_rows.get(v_lgd) or "middle"
        if v_lgd not in by_v:
            by_v[v_lgd] = (name_en, float(gross_m3), reach, bool(is_demo))

    if len(by_v) < n_villages:
        v_stmt = select(Village).order_by(Village.lgd_code.asc()).limit(n_villages * 2)
        if district_lgd is not None:
            v_stmt = select(Village).where(Village.district_lgd_code == district_lgd).order_by(Village.lgd_code.asc())
        for v in (await db.execute(v_stmt)).scalars().all():
            if v.lgd_code not in by_v:
                by_v[v.lgd_code] = (v.name_en, 150000.0, vsl_rows.get(v.lgd_code) or "middle", True)
            if len(by_v) >= n_villages:
                break

    if not by_v:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="No villages available in database for QUBO construction. Load boundaries or seed demo data first.",
        )

    # Prefer mix of head/middle/tail when available
    reach_order = {"head": 0, "middle": 1, "tail": 2}
    items = sorted(by_v.items(), key=lambda kv: (reach_order.get(kv[1][2], 1), kv[0]))[:n_villages]
    codes = [k for k, _ in items]
    names = [v[0] for _, v in items]
    reaches = [v[2] for _, v in items]
    demands = [v[1] for _, v in items]
    is_demo = any(v[3] for _, v in items)
    return codes, names, reaches, demands, is_demo


@router.get("/precheck", response_model=PreRunValidationResponse)
async def precheck_optimizer_readiness(
    district_lgd: int | None = 510,
    season: Literal["kharif", "rabi", "zaid"] = "kharif",
    year: int = 2025,
    principal: Principal = Depends(require_permission(Permission.ALLOCATIONS_READ)),
    db: AsyncSession = Depends(get_db_session),
) -> PreRunValidationResponse:
    _require_non_farmer(principal)
    if district_lgd is not None:
        assert_district_in_scope(principal, district_lgd)
    elif principal.is_scoped:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Scoped users must provide district_lgd.")
    rep = await validate_pre_run_readiness(db, district_lgd=district_lgd, season=season, year=year)
    return PreRunValidationResponse(
        can_run=rep.can_run,
        errors=rep.errors,
        warnings=rep.warnings,
        villages_with_demand=rep.villages_with_demand,
        active_edges=rep.active_edges,
        constraints_loaded=rep.constraints_loaded,
    )


@router.post("/runs", response_model=OptimizerRunHeaderItem, status_code=status.HTTP_202_ACCEPTED)
async def create_optimizer_run(
    payload: OptimizerRunCreateRequest,
    background_tasks: BackgroundTasks,
    principal: Principal = Depends(require_permission(Permission.ALLOCATIONS_RUN)),
    db: AsyncSession = Depends(get_db_session),
    settings: Settings = Depends(get_settings),
) -> OptimizerRunHeaderItem:
    if payload.scope_district_lgd is not None:
        assert_district_in_scope(principal, payload.scope_district_lgd)
    elif payload.project_code is not None:
        assert_project_in_scope(principal, payload.project_code)
    elif principal.is_scoped:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Scoped users must specify an assigned scope_district_lgd or project_code.",
        )

    if payload.solver_mode == "qaoa_sim":
        q_cfg = payload.reduced_instance or ReducedQuantumConfigSchema()
        est_q = estimate_qubit_count(q_cfg.n_villages, q_cfg.n_levels, q_cfg.n_periods)
        if est_q > settings.max_qaoa_qubits:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=(
                    f"Estimated {est_q} qubits exceeds simulator limit max_qaoa_qubits={settings.max_qaoa_qubits}. "
                    "Reduce villages, discrete levels, or periods."
                ),
            )

    pre = await validate_pre_run_readiness(
        db,
        district_lgd=payload.scope_district_lgd,
        season=payload.season,
        year=payload.year,
    )
    if not pre.can_run:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Pre-run validation failed: " + " | ".join(pre.errors),
        )

    now = datetime.now(timezone.utc)
    run_code = f"OPT-{now.strftime('%Y%m%d')}-{secrets.token_hex(3).upper()}"
    cfg_payload = {
        "year": payload.year,
        "carry_over_fraction": payload.carry_over_fraction,
        "enable_warabandi_rotation": payload.enable_warabandi_rotation,
        "enable_transfer_binary": payload.enable_transfer_binary,
        "enforce_hard_drinking": payload.enforce_hard_drinking,
        "reduced_instance": payload.reduced_instance.model_dump() if payload.reduced_instance else None,
    }
    run = AllocationRun(
        run_code=run_code,
        title=payload.title,
        scope_district_lgd=payload.scope_district_lgd,
        project_code=payload.project_code,
        season=payload.season,
        solver_mode=payload.solver_mode,
        uncertainty_mode=payload.uncertainty_mode,
        scenario=payload.scenario,
        fairness_metric=payload.fairness_metric,
        objective_mode=payload.objective_mode,
        horizon_weeks=payload.horizon_weeks,
        status="queued",
        progress_pct=5,
        weights_json=payload.weights.model_dump(),
        config_json=cfg_payload,
        random_seed=payload.random_seed,
        metrics_json={"recommendation_only": True, "notice": RECOMMENDATION_NOTICE},
        created_by=principal.user_id,
        created_at=now,
    )
    db.add(run)
    await db.flush()

    await record_audit_event(
        db,
        action="optimizer.run_created",
        resource_type="allocation_run",
        resource_id=run.id,
        actor_user_id=principal.user_id,
        actor_role=principal.role.value,
        district_lgd_code=run.scope_district_lgd,
        ip_address=principal.ip_address,
        outcome="allowed",
        details={"solver_mode": run.solver_mode, "fairness_metric": run.fairness_metric, "seed": run.random_seed},
    )
    await db.commit()

    background_tasks.add_task(_enqueue_or_run_optimizer, run.id, settings=settings)
    return _serialize_run(run)


@router.get("/runs", response_model=list[OptimizerRunHeaderItem])
async def list_optimizer_runs(
    district_lgd: int | None = None,
    status_filter: str | None = Query(default=None, alias="status"),
    solver_mode: str | None = None,
    run_type: str = Query(default="basin_allocation"),
    limit: int = Query(default=30, ge=1, le=100),
    principal: Principal = Depends(require_permission(Permission.ALLOCATIONS_READ)),
    db: AsyncSession = Depends(get_db_session),
) -> list[OptimizerRunHeaderItem]:
    _require_non_farmer(principal)
    stmt = (
        select(AllocationRun)
        .where(AllocationRun.run_type == run_type)
        .order_by(AllocationRun.created_at.desc())
        .limit(limit)
    )
    if district_lgd is not None:
        assert_district_in_scope(principal, district_lgd)
        stmt = stmt.where(AllocationRun.scope_district_lgd == district_lgd)
    elif principal.is_scoped and principal.district_scopes:
        stmt = stmt.where(AllocationRun.scope_district_lgd.in_(list(principal.district_scopes)))
    if status_filter:
        stmt = stmt.where(AllocationRun.status == status_filter)
    if solver_mode:
        stmt = stmt.where(AllocationRun.solver_mode == solver_mode)
    runs = list((await db.execute(stmt)).scalars().all())
    return [await _hydrate_run_header(db, r) for r in runs]


@router.get("/runs/{run_id}", response_model=OptimizerRunHeaderItem)
async def get_optimizer_run(
    run_id: str,
    principal: Principal = Depends(require_permission(Permission.ALLOCATIONS_READ)),
    db: AsyncSession = Depends(get_db_session),
) -> OptimizerRunHeaderItem:
    _require_non_farmer(principal)
    run = await db.get(AllocationRun, run_id)
    if run is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Optimization run not found.")
    _assert_run_access(principal, run)
    return await _hydrate_run_header(db, run)


@router.post("/runs/{run_id}/cancel", response_model=OptimizerRunHeaderItem)
async def cancel_optimizer_run(
    run_id: str,
    principal: Principal = Depends(require_permission(Permission.ALLOCATIONS_RUN)),
    db: AsyncSession = Depends(get_db_session),
) -> OptimizerRunHeaderItem:
    run = await db.get(AllocationRun, run_id)
    if run is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Optimization run not found.")
    _assert_run_access(principal, run)
    if run.status not in {"draft", "queued", "running"}:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Cannot cancel run in terminal status '{run.status}'.",
        )
    run.status = "cancelled"
    run.completed_at = datetime.now(timezone.utc)
    await record_audit_event(
        db,
        action="optimizer.run_cancelled",
        resource_type="allocation_run",
        resource_id=run.id,
        actor_user_id=principal.user_id,
        actor_role=principal.role.value,
        district_lgd_code=run.scope_district_lgd,
        ip_address=principal.ip_address,
        outcome="allowed",
    )
    await db.commit()
    return _serialize_run(run)


@router.get("/runs/{run_id}/results", response_model=OptimizerResultsResponse)
async def get_optimizer_results(
    run_id: str,
    principal: Principal = Depends(require_permission(Permission.ALLOCATIONS_READ)),
    db: AsyncSession = Depends(get_db_session),
) -> OptimizerResultsResponse:
    _require_non_farmer(principal)
    run = await db.get(AllocationRun, run_id)
    if run is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Optimization run not found.")
    _assert_run_access(principal, run)

    res_rows = list(
        (await db.execute(select(AllocationResult).where(AllocationResult.run_id == run.id))).scalars().all()
    )
    v_codes = [r.village_lgd_code for r in res_rows]
    v_names: dict[int, str] = {}
    if v_codes:
        v_names = {
            v.lgd_code: v.name_en
            for v in (await db.execute(select(Village).where(Village.lgd_code.in_(v_codes)))).scalars().all()
        }

    villages = [
        VillageAllocationRow(
            village_lgd_code=r.village_lgd_code,
            village_name_en=v_names.get(r.village_lgd_code, str(r.village_lgd_code)),
            reach_position=r.head_tail_position,
            demand_mcm=r.demand_mcm,
            allocated_mcm=r.allocated_mcm,
            deficit_mcm=r.deficit_mcm,
            satisfaction_pct=r.satisfaction_pct,
            explanation=r.rationale,
        )
        for r in sorted(res_rows, key=lambda x: (x.head_tail_position or "middle", x.village_lgd_code))
    ]

    pd_rows = list(
        (
            await db.execute(
                select(AllocationPeriodDelivery)
                .where(AllocationPeriodDelivery.run_id == run.id)
                .order_by(AllocationPeriodDelivery.period_index.asc(), AllocationPeriodDelivery.village_lgd_code.asc())
            )
        )
        .scalars()
        .all()
    )
    period_deliveries = [
        PeriodDeliveryRow(
            village_lgd_code=p.village_lgd_code,
            period_index=p.period_index,
            scenario=p.scenario,
            demand_class=p.demand_class,
            demand_m3=p.demand_m3,
            allocated_m3=p.allocated_m3,
            deficit_m3=p.deficit_m3,
            reach_position=p.reach_position,
        )
        for p in pd_rows
    ]

    return OptimizerResultsResponse(
        run_id=run.id,
        run_code=run.run_code,
        status=run.status,
        is_demo=run.is_demo,
        villages=villages,
        period_deliveries=period_deliveries,
        scenario_outcomes=(run.metrics_json or {}).get("scenario_outcomes", {}),
    )


def _would_create_cycle(adj: dict[str, set[str]], src: str, dst: str) -> bool:
    """Return True if adding src -> dst would introduce a cycle in the Sankey DAG."""
    if src == dst:
        return True
    visited: set[str] = set()
    q: deque[str] = deque([dst])
    while q:
        cur = q.popleft()
        if cur == src:
            return True
        for nxt in adj.get(cur, set()):
            if nxt not in visited:
                visited.add(nxt)
                q.append(nxt)
    return False


@router.get("/runs/{run_id}/flows", response_model=OptimizerFlowsResponse)
async def get_optimizer_flows(
    run_id: str,
    period_index: int = Query(default=1, ge=1, le=20),
    principal: Principal = Depends(require_permission(Permission.ALLOCATIONS_READ)),
    db: AsyncSession = Depends(get_db_session),
) -> OptimizerFlowsResponse:
    _require_non_farmer(principal)
    run = await db.get(AllocationRun, run_id)
    if run is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Optimization run not found.")
    _assert_run_access(principal, run)

    all_edges = list(
        (
            await db.execute(
                select(AllocationEdgeFlow)
                .where(AllocationEdgeFlow.run_id == run.id, AllocationEdgeFlow.period_index == period_index)
                .order_by(AllocationEdgeFlow.flow_m3.desc())
            )
        )
        .scalars()
        .all()
    )
    edge_rows = [
        EdgeFlowRow(
            edge_id=e.edge_id,
            edge_code=e.edge_code,
            edge_type=e.edge_type,
            from_node_code=e.from_node_code,
            to_node_code=e.to_node_code,
            period_index=e.period_index,
            flow_m3=e.flow_m3,
            capacity_m3=e.capacity_m3,
            utilization_pct=e.utilization_pct,
            loss_m3=e.loss_m3,
            is_open=e.is_open,
        )
        for e in all_edges
    ]

    # Map node codes -> names & reach groups for Sankey presentation
    node_meta: dict[str, tuple[str, str]] = {}
    for cn in (await db.execute(select(CanalNode))).scalars().all():
        group = cn.reach_position or cn.node_type
        node_meta[cn.node_code] = (cn.name_en or cn.node_code, group)

    # Deduplicate parallel links & build cycle-free Sankey DAG (keep up to top 42 positive-flow links)
    pair_flows: dict[tuple[str, str], dict[str, float]] = {}
    for e in edge_rows:
        if e.flow_m3 <= 1.0:
            continue
        key = (e.from_node_code, e.to_node_code)
        slot = pair_flows.setdefault(key, {"flow": 0.0, "loss": 0.0, "cap": 0.0})
        slot["flow"] += e.flow_m3
        slot["loss"] += e.loss_m3
        slot["cap"] += e.capacity_m3

    adj: dict[str, set[str]] = {}
    sankey_links: list[SankeyLink] = []
    used_nodes: set[str] = set()
    for (src, dst), vals in sorted(pair_flows.items(), key=lambda kv: kv[1]["flow"], reverse=True)[:42]:
        if _would_create_cycle(adj, src, dst):
            continue
        adj.setdefault(src, set()).add(dst)
        used_nodes.add(src)
        used_nodes.add(dst)
        util = round((vals["flow"] / max(1.0, vals["cap"])) * 100.0, 1)
        sankey_links.append(
            SankeyLink(
                source=src,
                target=dst,
                value=round(vals["flow"], 2),
                loss_m3=round(vals["loss"], 2),
                utilization_pct=util,
            )
        )

    sankey_nodes = [
        SankeyNode(
            id=nid,
            name=node_meta.get(nid, (nid, "canal"))[0],
            group=node_meta.get(nid, (nid, "canal"))[1],
        )
        for nid in sorted(used_nodes)
    ]

    return OptimizerFlowsResponse(
        run_id=run.id,
        edges=edge_rows,
        sankey_nodes=sankey_nodes,
        sankey_links=sankey_links,
    )


@router.get("/runs/{run_id}/fairness", response_model=OptimizerFairnessResponse)
async def get_optimizer_fairness(
    run_id: str,
    principal: Principal = Depends(require_permission(Permission.ALLOCATIONS_READ)),
    db: AsyncSession = Depends(get_db_session),
) -> OptimizerFairnessResponse:
    _require_non_farmer(principal)
    run = await db.get(AllocationRun, run_id)
    if run is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Optimization run not found.")
    _assert_run_access(principal, run)

    res_rows = list((await db.execute(select(AllocationResult).where(AllocationResult.run_id == run.id))).scalars().all())
    by_reach_map: dict[str, dict[str, float]] = {}
    for r in res_rows:
        reach = r.head_tail_position or "middle"
        slot = by_reach_map.setdefault(reach, {"demand_mcm": 0.0, "allocated_mcm": 0.0, "count": 0.0})
        slot["demand_mcm"] += r.demand_mcm
        slot["allocated_mcm"] += r.allocated_mcm
        slot["count"] += 1.0

    by_reach: list[dict[str, Any]] = []
    for reach in ["head", "middle", "tail"]:
        if reach in by_reach_map:
            slot = by_reach_map[reach]
            sat = round((slot["allocated_mcm"] / max(1e-9, slot["demand_mcm"])) * 100.0, 2)
            by_reach.append(
                {
                    "reach": reach,
                    "villages": int(slot["count"]),
                    "demand_mcm": round(slot["demand_mcm"], 4),
                    "allocated_mcm": round(slot["allocated_mcm"], 4),
                    "satisfaction_pct": sat,
                }
            )

    metrics = run.metrics_json or {}
    return OptimizerFairnessResponse(
        run_id=run.id,
        fairness_metric_selected=run.fairness_metric,
        optimized_fairness=metrics.get("fairness", {}),
        proportional_baseline=metrics.get("proportional_baseline", {}),
        by_reach=by_reach,
    )


@router.get("/runs/{run_id}/explanations", response_model=OptimizerExplanationsResponse)
async def get_optimizer_explanations(
    run_id: str,
    principal: Principal = Depends(require_permission(Permission.ALLOCATIONS_READ)),
    db: AsyncSession = Depends(get_db_session),
) -> OptimizerExplanationsResponse:
    _require_non_farmer(principal)
    run = await db.get(AllocationRun, run_id)
    if run is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Optimization run not found.")
    _assert_run_access(principal, run)

    shadows = list(
        (
            await db.execute(
                select(AllocationConstraintShadow)
                .where(AllocationConstraintShadow.run_id == run.id, AllocationConstraintShadow.is_binding.is_(True))
                .order_by(AllocationConstraintShadow.shadow_price.desc())
                .limit(20)
            )
        )
        .scalars()
        .all()
    )
    res_rows = list(
        (
            await db.execute(
                select(AllocationResult)
                .where(AllocationResult.run_id == run.id)
                .order_by(AllocationResult.satisfaction_pct.asc())
                .limit(25)
            )
        )
        .scalars()
        .all()
    )
    return OptimizerExplanationsResponse(
        run_id=run.id,
        run_code=run.run_code,
        summary_explanations=list((run.metrics_json or {}).get("explanations", [])),
        binding_explanations=[s.explanation_text for s in shadows],
        village_explanations=[
            {
                "village_lgd_code": r.village_lgd_code,
                "reach": r.head_tail_position,
                "satisfaction_pct": r.satisfaction_pct,
                "rationale": r.rationale,
            }
            for r in res_rows
        ],
    )


@router.get("/runs/{run_id}/constraints-binding", response_model=OptimizerConstraintsResponse)
async def get_optimizer_constraints_and_shadows(
    run_id: str,
    principal: Principal = Depends(require_permission(Permission.ALLOCATIONS_READ)),
    db: AsyncSession = Depends(get_db_session),
) -> OptimizerConstraintsResponse:
    _require_non_farmer(principal)
    run = await db.get(AllocationRun, run_id)
    if run is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Optimization run not found.")
    _assert_run_access(principal, run)

    shadows = list(
        (
            await db.execute(
                select(AllocationConstraintShadow)
                .where(AllocationConstraintShadow.run_id == run.id)
                .order_by(AllocationConstraintShadow.is_binding.desc(), AllocationConstraintShadow.shadow_price.desc())
            )
        )
        .scalars()
        .all()
    )
    res_traj = list(
        (
            await db.execute(
                select(AllocationReservoirTrajectory)
                .where(AllocationReservoirTrajectory.run_id == run.id)
                .order_by(
                    AllocationReservoirTrajectory.period_index.asc(),
                    AllocationReservoirTrajectory.reservoir_code.asc(),
                )
            )
        )
        .scalars()
        .all()
    )
    return OptimizerConstraintsResponse(
        run_id=run.id,
        binding_and_shadow=[
            ConstraintShadowRow(
                constraint_key=s.constraint_key,
                constraint_type=s.constraint_type,
                entity_code=s.entity_code,
                period_index=s.period_index,
                limit_value_m3=s.limit_value_m3,
                observed_value_m3=s.observed_value_m3,
                slack_m3=s.slack_m3,
                shadow_price=s.shadow_price,
                is_binding=s.is_binding,
                explanation_text=s.explanation_text,
            )
            for s in shadows
        ],
        reservoir_trajectories=[
            ReservoirTrajectoryRow(
                reservoir_id=rt.reservoir_id,
                reservoir_code=rt.reservoir_code,
                period_index=rt.period_index,
                start_storage_m3=rt.start_storage_m3,
                inflow_m3=rt.inflow_m3,
                release_m3=rt.release_m3,
                evap_m3=rt.evap_m3,
                net_transfer_m3=rt.net_transfer_m3,
                end_storage_m3=rt.end_storage_m3,
                dead_storage_m3=rt.dead_storage_m3,
                max_storage_m3=rt.max_storage_m3,
            )
            for rt in res_traj
        ],
    )


async def _execute_approval_decision(
    db: AsyncSession,
    *,
    run: AllocationRun,
    decision: Literal["approved", "rejected"],
    payload: OptimizerApprovalActionRequest,
    principal: Principal,
    settings: Settings | None = None,
) -> OptimizerRunHeaderItem:
    _assert_run_access(principal, run)
    if run.status not in {"completed", "completed_pending_approval", "awaiting_second_approval"}:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Only completed pending runs can be decided (current status: '{run.status}').",
        )

    safety = run.safety_checks_json or {}
    if decision == "approved" and not safety.get("approval_ready", True) and not payload.allow_drinking_override:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=(
                "Safety check gate blocked approval (storage, capacity, or drinking-water tier check failed). "
                "Resolve constraints or explicitly set allow_drinking_override=true with documented justification."
            ),
        )

    threshold = await _get_two_person_threshold(db)
    allocs = (
        await db.execute(select(AllocationResult.allocated_mcm).where(AllocationResult.run_id == run.id))
    ).scalars().all()
    tot_mcm = sum(float(x) for x in allocs)
    needs_two_person = decision == "approved" and tot_mcm > threshold

    existing_approvals = list(
        (
            await db.execute(
                select(AllocationApproval).where(
                    AllocationApproval.run_id == run.id,
                    AllocationApproval.decision == "approved",
                )
            )
        )
        .scalars()
        .all()
    )
    if decision == "approved" and any(a.approved_by == principal.user_id for a in existing_approvals):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Two-person approval requires two different water_admin signatories; you have already approved this run.",
        )

    now = datetime.now(timezone.utc)
    is_final_approval = decision == "approved" and (not needs_two_person or len(existing_approvals) >= 1)

    if is_final_approval:
        prior_stmt = select(AllocationRun).where(
            AllocationRun.id != run.id,
            AllocationRun.status == "approved",
            AllocationRun.season == run.season,
        )
        if run.scope_district_lgd is not None:
            prior_stmt = prior_stmt.where(AllocationRun.scope_district_lgd == run.scope_district_lgd)
        for prior in (await db.execute(prior_stmt)).scalars().all():
            prior.status = "superseded"
            prior.is_visible_to_farmers = False

    sig_payload = json.dumps(
        {
            "run_id": run.id,
            "approved_by": principal.user_id,
            "decision": decision,
            "justification": payload.comment,
            "decided_at": now.isoformat(),
        },
        sort_keys=True,
    )
    sig_hash = hashlib.sha256(sig_payload.encode("utf-8")).hexdigest()

    approval = AllocationApproval(
        run_id=run.id,
        approved_by=principal.user_id,
        approver_role=principal.role.value,
        decision=decision,
        justification=payload.comment,
        signature_hash=sig_hash,
        decided_at=now,
    )
    db.add(approval)

    if decision == "rejected":
        run.status = "rejected"
        run.is_visible_to_farmers = False
    elif is_final_approval:
        run.status = "approved"
        run.is_visible_to_farmers = True
    else:
        run.status = "awaiting_second_approval"
        run.is_visible_to_farmers = False

    if decision == "rejected" or is_final_approval:
        v_codes = list(
            (await db.execute(select(AllocationResult.village_lgd_code).where(AllocationResult.run_id == run.id)))
            .scalars()
            .all()
        )
        if v_codes:
            farmers = (
                await db.execute(
                    select(User).where(User.role_id == RoleId.FARMER.value, User.village_lgd_code.in_(v_codes))
                )
            ).scalars().all()
            for f in farmers:
                await dispatch_farmer_notification(
                    db,
                    recipient=f,
                    template_key="allocation_published",
                    category="allocation",
                    reference_type="allocation_run",
                    reference_id=run.id,
                    settings=settings,
                    is_urgent=True,
                    run=run.run_code,
                    note=f"({decision}) {payload.comment}",
                )

    # Prompt 8 reallocation integration: settle included approved water requests & notify farmers on outcome
    if is_final_approval:
        metrics = run.metrics_json or {}
        inc_ids: list[str] = list(metrics.get("included_request_ids") or [])
        if inc_ids:
            inc_reqs = list(
                (await db.execute(select(WaterRequest).where(WaterRequest.id.in_(inc_ids)))).scalars().all()
            )
        else:
            v_codes_set = set(
                (await db.execute(select(AllocationResult.village_lgd_code).where(AllocationResult.run_id == run.id)))
                .scalars()
                .all()
            )
            inc_reqs = (
                list(
                    (
                        await db.execute(
                            select(WaterRequest).where(
                                WaterRequest.status.in_(["approved", "partially_approved"]),
                                WaterRequest.village_lgd_code.in_(list(v_codes_set)),
                            )
                        )
                    )
                    .scalars()
                    .all()
                )
                if v_codes_set
                else []
            )

        if inc_reqs:
            extra_deliveries = list(
                (
                    await db.execute(
                        select(AllocationPeriodDelivery).where(
                            AllocationPeriodDelivery.run_id == run.id,
                            AllocationPeriodDelivery.demand_class == "approved_request",
                            AllocationPeriodDelivery.scenario == "normal",
                        )
                    )
                )
                .scalars()
                .all()
            )
            delivered_m3_by_v: dict[int, float] = {}
            demanded_m3_by_v: dict[int, float] = {}
            for pd in extra_deliveries:
                delivered_m3_by_v[pd.village_lgd_code] = delivered_m3_by_v.get(pd.village_lgd_code, 0.0) + float(
                    pd.allocated_m3
                )
                demanded_m3_by_v[pd.village_lgd_code] = demanded_m3_by_v.get(pd.village_lgd_code, 0.0) + float(
                    pd.demand_m3
                )

            req_total_by_v: dict[int, float] = {}
            for r in inc_reqs:
                vol = r.approved_volume_mcm if r.approved_volume_mcm is not None else (r.requested_volume_mcm or 0.0)
                req_total_by_v[r.village_lgd_code] = req_total_by_v.get(r.village_lgd_code, 0.0) + float(vol)

            for r in inc_reqs:
                vol = float(r.approved_volume_mcm if r.approved_volume_mcm is not None else (r.requested_volume_mcm or 0.0))
                if vol <= 0:
                    continue
                v_tot = max(1e-9, req_total_by_v.get(r.village_lgd_code, vol))
                del_v_mcm = delivered_m3_by_v.get(r.village_lgd_code, 0.0) / 1e6
                share_mcm = round(del_v_mcm * (vol / v_tot), 6)
                ratio = share_mcm / max(1e-9, vol)

                r.allocation_run_id = run.id
                r.allocated_extra_mcm = share_mcm
                if ratio >= 0.90:
                    r.status = "fulfilled"
                    r.outcome_reason = (
                        f"Fulfilled in approved plan {run.run_code} ({share_mcm * 1e6:,.0f} m³ accommodated under Approved additional requests)."
                    )
                    tpl_key = "request_fulfilled"
                elif share_mcm > 0.0:
                    r.status = "included_in_run"
                    r.outcome_reason = (
                        f"Partially accommodated in approved plan {run.run_code} ({share_mcm * 1e6:,.0f} of {vol * 1e6:,.0f} m³) due to canal capacity or reservoir reserve limits."
                    )
                    tpl_key = "request_fulfilled"
                else:
                    r.status = "included_in_run"
                    r.outcome_reason = (
                        f"Reviewed in approved plan {run.run_code}, but additional volume could not be released due to reservoir storage, canal capacity, or protected drinking-water reserves."
                    )
                    tpl_key = "request_constrained"

                hist = list(r.history_json or [])
                hist.append(
                    {
                        "at": now.isoformat(),
                        "actor_id": principal.user_id,
                        "action": r.status,
                        "version": r.version,
                        "allocation_run_id": run.id,
                        "allocated_extra_mcm": share_mcm,
                        "note": r.outcome_reason,
                    }
                )
                r.history_json = hist

                farmer_owner = await db.get(User, r.farmer_user_id)
                if farmer_owner is not None:
                    await dispatch_farmer_notification(
                        db,
                        recipient=farmer_owner,
                        template_key=tpl_key,
                        category="request_outcome",
                        reference_type="water_request",
                        reference_id=r.id,
                        settings=settings,
                        is_urgent=True,
                        ref=r.reference_code,
                        run=run.run_code,
                        m3=f"{share_mcm * 1e6:,.0f}",
                        note=r.outcome_reason,
                    )

    await record_audit_event(
        db,
        action=f"optimizer.{run.status}",
        resource_type="allocation_run",
        resource_id=run.id,
        actor_user_id=principal.user_id,
        actor_role=principal.role.value,
        district_lgd_code=run.scope_district_lgd,
        ip_address=principal.ip_address,
        outcome="allowed",
        details={
            "approval_id": approval.id,
            "decision": decision,
            "signature_hash": sig_hash,
            "two_person_required": needs_two_person,
            "allow_drinking_override": payload.allow_drinking_override,
        },
    )
    await db.commit()
    return await _hydrate_run_header(db, run)


@router.post("/runs/{run_id}/approve", response_model=OptimizerRunHeaderItem)
async def approve_optimizer_run(
    run_id: str,
    payload: OptimizerApprovalActionRequest,
    principal: Principal = Depends(require_permission(Permission.ALLOCATIONS_APPROVE)),
    db: AsyncSession = Depends(get_db_session),
    settings: Settings = Depends(get_settings),
) -> OptimizerRunHeaderItem:
    run = await db.get(AllocationRun, run_id)
    if run is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Optimization run not found.")
    return await _execute_approval_decision(db, run=run, decision="approved", payload=payload, principal=principal, settings=settings)


@router.post("/runs/{run_id}/reject", response_model=OptimizerRunHeaderItem)
async def reject_optimizer_run(
    run_id: str,
    payload: OptimizerApprovalActionRequest,
    principal: Principal = Depends(require_permission(Permission.ALLOCATIONS_APPROVE)),
    db: AsyncSession = Depends(get_db_session),
    settings: Settings = Depends(get_settings),
) -> OptimizerRunHeaderItem:
    run = await db.get(AllocationRun, run_id)
    if run is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Optimization run not found.")
    return await _execute_approval_decision(db, run=run, decision="rejected", payload=payload, principal=principal, settings=settings)


@router.post("/runs/{run_id}/withdraw", response_model=OptimizerRunHeaderItem)
async def withdraw_optimizer_run(
    run_id: str,
    payload: OptimizerApprovalActionRequest,
    principal: Principal = Depends(require_permission(Permission.ALLOCATIONS_APPROVE)),
    db: AsyncSession = Depends(get_db_session),
) -> OptimizerRunHeaderItem:
    """Withdraw a previously published/approved or awaiting-2nd-approval plan with mandatory reason."""
    run = await db.get(AllocationRun, run_id)
    if run is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Optimization run not found.")
    _assert_run_access(principal, run)
    if run.status not in {"approved", "awaiting_second_approval"}:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Only approved or awaiting_second_approval runs can be withdrawn (status: '{run.status}').",
        )
    now = datetime.now(timezone.utc)
    sig_hash = hashlib.sha256(
        json.dumps({"run_id": run.id, "by": principal.user_id, "decision": "withdrawn", "comment": payload.comment, "at": now.isoformat()}, sort_keys=True).encode("utf-8")
    ).hexdigest()
    approval = AllocationApproval(
        run_id=run.id,
        approved_by=principal.user_id,
        approver_role=principal.role.value,
        decision="withdrawn",
        justification=payload.comment,
        signature_hash=sig_hash,
        decided_at=now,
    )
    db.add(approval)
    run.status = "withdrawn"
    run.is_visible_to_farmers = False
    await record_audit_event(
        db,
        action="optimizer.withdrawn",
        resource_type="allocation_run",
        resource_id=run.id,
        actor_user_id=principal.user_id,
        actor_role=principal.role.value,
        district_lgd_code=run.scope_district_lgd,
        ip_address=principal.ip_address,
        outcome="allowed",
        details={"approval_id": approval.id, "reason": payload.comment, "signature_hash": sig_hash},
    )
    await db.commit()
    return await _hydrate_run_header(db, run)


@router.get("/runs/{run_id}/approvals")
async def list_optimizer_run_approvals(
    run_id: str,
    principal: Principal = Depends(require_permission(Permission.ALLOCATIONS_READ)),
    db: AsyncSession = Depends(get_db_session),
) -> dict[str, Any]:
    _require_non_farmer(principal)
    run = await db.get(AllocationRun, run_id)
    if run is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Optimization run not found.")
    _assert_run_access(principal, run)
    rows = list(
        (
            await db.execute(
                select(AllocationApproval)
                .where(AllocationApproval.run_id == run_id)
                .order_by(AllocationApproval.decided_at.asc())
            )
        )
        .scalars()
        .all()
    )
    user_ids = list({r.approved_by for r in rows})
    users_map: dict[str, str] = {}
    if user_ids:
        users_map = {
            u.id: u.full_name
            for u in (await db.execute(select(User).where(User.id.in_(user_ids)))).scalars().all()
        }
    return {
        "run_id": run_id,
        "items": [
            {
                "id": r.id,
                "approved_by": r.approved_by,
                "approver_name": users_map.get(r.approved_by, r.approved_by),
                "approver_role": r.approver_role,
                "decision": r.decision,
                "justification": r.justification,
                "signature_hash": r.signature_hash,
                "decided_at": r.decided_at.isoformat(),
            }
            for r in rows
        ],
    }


@router.get("/runs/{run_id}/pdf")
async def download_optimizer_plan_pdf(
    run_id: str,
    principal: Principal = Depends(require_permission(Permission.ALLOCATIONS_READ)),
    db: AsyncSession = Depends(get_db_session),
) -> Response:
    """Download official human-auditable allocation recommendation PDF."""
    _require_non_farmer(principal)
    run = await db.get(AllocationRun, run_id)
    if run is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Optimization run not found.")
    _assert_run_access(principal, run)

    approvals_data = (await list_optimizer_run_approvals(run_id, principal=principal, db=db))["items"]
    res_rows = list((await db.execute(select(AllocationResult).where(AllocationResult.run_id == run_id))).scalars().all())
    v_codes = [r.village_lgd_code for r in res_rows]
    v_names = (
        {v.lgd_code: v.name_en for v in (await db.execute(select(Village).where(Village.lgd_code.in_(v_codes)))).scalars().all()}
        if v_codes
        else {}
    )
    villages_payload = [
        {
            "village_lgd_code": r.village_lgd_code,
            "village_name_en": v_names.get(r.village_lgd_code, str(r.village_lgd_code)),
            "reach_position": r.head_tail_position,
            "demand_mcm": r.demand_mcm,
            "allocated_mcm": r.allocated_mcm,
            "deficit_mcm": r.deficit_mcm,
            "satisfaction_pct": r.satisfaction_pct,
        }
        for r in sorted(res_rows, key=lambda x: (x.head_tail_position or "middle", x.village_lgd_code))
    ]
    shadows = list(
        (
            await db.execute(
                select(AllocationConstraintShadow)
                .where(AllocationConstraintShadow.run_id == run_id, AllocationConstraintShadow.is_binding.is_(True))
                .order_by(AllocationConstraintShadow.shadow_price.desc())
                .limit(10)
            )
        )
        .scalars()
        .all()
    )
    pdf_bytes = render_allocation_plan_pdf(
        run_code=run.run_code,
        title=run.title,
        status=run.status,
        season=run.season,
        district_lgd=run.scope_district_lgd,
        solver_mode=run.solver_mode,
        fairness_metric=run.fairness_metric,
        objective_value=run.objective_value,
        fairness_gini=run.fairness_gini,
        snapshot_hash=run.input_snapshot_hash,
        is_demo=run.is_demo,
        approvals=approvals_data,
        villages=villages_payload,
        binding_shadows=[{"constraint_key": s.constraint_key, "explanation_text": s.explanation_text} for s in shadows],
    )
    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={"Content-Disposition": f'attachment; filename="{run.run_code}_allocation_plan.pdf"'},
    )


@router.get("/compare", response_model=OptimizerComparisonResponse)
async def compare_optimizer_runs(
    run_ids: list[str] = Query(...),
    principal: Principal = Depends(require_permission(Permission.ALLOCATIONS_READ)),
    db: AsyncSession = Depends(get_db_session),
) -> OptimizerComparisonResponse:
    _require_non_farmer(principal)
    flat_ids: list[str] = []
    for raw in run_ids:
        flat_ids.extend([part.strip() for part in raw.split(",") if part.strip()])
    unique_ids = list(dict.fromkeys(flat_ids))
    if len(unique_ids) < 2 or len(unique_ids) > 4:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Provide between 2 and 4 run_ids to compare.")

    runs: list[AllocationRun] = []
    for rid in unique_ids:
        r = await db.get(AllocationRun, rid)
        if r is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"Run '{rid}' not found.")
        _assert_run_access(principal, r)
        runs.append(r)

    base = runs[0]
    base_fair = (base.metrics_json or {}).get("fairness", {})
    deltas: list[dict[str, Any]] = []
    for r in runs:
        fair = (r.metrics_json or {}).get("fairness", {})
        deltas.append(
            {
                "run_id": r.id,
                "run_code": r.run_code,
                "title": r.title,
                "fairness_metric": r.fairness_metric,
                "objective_delta": round((r.objective_value or 0.0) - (base.objective_value or 0.0), 4),
                "gini_delta": round(float(fair.get("gini", 0.0)) - float(base_fair.get("gini", 0.0)), 4),
                "min_satisfaction_delta_pct": round(
                    (float(fair.get("max_min_ratio", 0.0)) - float(base_fair.get("max_min_ratio", 0.0))) * 100.0, 2
                ),
                "head_tail_gap_delta_pct": round(
                    (float(fair.get("head_tail_gap", 0.0)) - float(base_fair.get("head_tail_gap", 0.0))) * 100.0, 2
                ),
                "runtime_ms": r.execution_time_ms,
            }
        )

    return OptimizerComparisonResponse(
        runs=[_serialize_run(r) for r in runs],
        deltas=deltas,
    )


@router.post("/qubo/preview", response_model=QuboPreviewResponse)
async def preview_qubo_matrix(
    payload: QuboPreviewRequest,
    principal: Principal = Depends(require_permission(Permission.ALLOCATIONS_RUN)),
    db: AsyncSession = Depends(get_db_session),
    settings: Settings = Depends(get_settings),
) -> QuboPreviewResponse:
    if payload.district_lgd is not None:
        assert_district_in_scope(principal, payload.district_lgd)
    codes, names, reaches, demands, _ = await _fetch_scoped_reduced_villages(
        db, district_lgd=payload.district_lgd, n_villages=payload.n_villages
    )
    prob = build_reduced_problem(
        village_codes=codes,
        village_names=names,
        reach_positions=reaches,
        demands_m3=demands,
        supply_ratio=payload.supply_ratio,
        n_levels=payload.n_levels,
        n_periods=payload.n_periods,
    )
    qubo = build_allocation_qubo(prob, fairness_weight=payload.fairness_weight, loss_weight=payload.loss_weight)
    _, hw_notice = QuantumHardwareProvider.check_available(settings)
    within_limit = qubo.total_qubits <= settings.max_qaoa_qubits
    c_prof: dict[str, Any] = (
        estimate_qubo_circuit_profile(qubo, p_depth=payload.p_depth)
        if within_limit
        else {
            "logical_depth": 0,
            "single_qubit_gates": 0,
            "two_qubit_gates": 0,
            "total_gates": 0,
            "routed_coupling_depth": 0,
            "routed_swap_gates": 0,
            "gate_counts": {},
        }
    )
    return QuboPreviewResponse(
        n_villages=len(codes),
        n_levels=payload.n_levels,
        n_periods=payload.n_periods,
        n_alloc_qubits=qubo.n_alloc_qubits,
        n_slack_qubits=qubo.n_slack_qubits,
        total_qubits=qubo.total_qubits,
        max_qaoa_qubits=settings.max_qaoa_qubits,
        within_simulator_limit=within_limit,
        qubo_density=qubo.density,
        lambda_onehot=qubo.lambda_onehot,
        lambda_supply=qubo.lambda_supply,
        estimated_sim_seconds=round(0.015 * (2 ** min(qubo.total_qubits, 18)), 3),
        hardware_provider_enabled=settings.enable_quantum_hardware_provider,
        hardware_notice=hw_notice,
        qubo_matrix=qubo.q_matrix.round(4).tolist(),
        var_names=qubo.var_names,
        estimated_circuit_depth=int(c_prof["logical_depth"]),
        estimated_single_qubit_gates=int(c_prof["single_qubit_gates"]),
        estimated_two_qubit_gates=int(c_prof["two_qubit_gates"]),
        estimated_total_gates=int(c_prof["total_gates"]),
        estimated_routed_coupling_depth=int(c_prof["routed_coupling_depth"]),
        estimated_routed_swap_gates=int(c_prof["routed_swap_gates"]),
        gate_counts=dict(c_prof["gate_counts"]),
    )


@router.post("/qubo/run", response_model=QuantumExperimentItem)
async def run_qubo_qaoa_experiment(
    payload: QaoaExperimentRequest,
    principal: Principal = Depends(require_permission(Permission.ALLOCATIONS_RUN)),
    db: AsyncSession = Depends(get_db_session),
    settings: Settings = Depends(get_settings),
) -> QuantumExperimentItem:
    if payload.district_lgd is not None:
        assert_district_in_scope(principal, payload.district_lgd)
    est_q = estimate_qubit_count(payload.n_villages, payload.n_levels, payload.n_periods)
    if est_q > settings.max_qaoa_qubits:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"QUBO configuration requires ~{est_q} qubits > simulator limit {settings.max_qaoa_qubits}.",
        )

    codes, names, reaches, demands, is_demo = await _fetch_scoped_reduced_villages(
        db, district_lgd=payload.district_lgd, n_villages=payload.n_villages
    )
    prob = build_reduced_problem(
        village_codes=codes,
        village_names=names,
        reach_positions=reaches,
        demands_m3=demands,
        n_levels=payload.n_levels,
        n_periods=payload.n_periods,
        supply_ratio=payload.supply_ratio,
    )
    qubo = build_allocation_qubo(prob, fairness_weight=payload.fairness_weight, loss_weight=payload.loss_weight)
    if qubo.total_qubits > settings.max_qaoa_qubits:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Actual assembled QUBO has {qubo.total_qubits} qubits > limit {settings.max_qaoa_qubits}.",
        )

    try:
        q_out = await asyncio.to_thread(
            lambda: run_qaoa_experiment(
                qubo,
                p_depth=payload.p_depth,
                optimizer_name=payload.optimizer_name,
                max_iter=payload.max_iter,
                n_restarts=payload.n_restarts,
                mode=payload.mode,
                shots=payload.shots,
                noise_enabled=payload.noise_enabled,
                seed=payload.seed,
                fairness_weight=payload.fairness_weight,
                loss_weight=payload.loss_weight,
                compare_noisy=payload.compare_noisy,
                settings=settings,
            )
        )
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(exc),
        ) from exc
    summary_payload = q_out.to_summary_dict(
        supply_ratio=payload.supply_ratio,
        fairness_weight=payload.fairness_weight,
        loss_weight=payload.loss_weight,
    )
    if payload.mode == "ibm_qpu":
        summary_payload["qpu_problem_spec"] = {
            "village_codes": [int(c) for c in codes],
            "village_names": [str(n) for n in names],
            "reach_positions": [str(r) for r in reaches],
            "demands_m3": [float(d) for d in demands],
            "n_levels": int(payload.n_levels),
            "n_periods": int(payload.n_periods),
            "supply_ratio": float(payload.supply_ratio),
            "fairness_weight": float(payload.fairness_weight),
            "loss_weight": float(payload.loss_weight),
        }

    exp = QuantumExperimentRun(
        title=payload.title,
        n_villages=len(codes),
        n_levels=payload.n_levels,
        n_periods=payload.n_periods,
        n_qubits=q_out.n_qubits,
        qubo_size=q_out.qubo_size,
        qubo_density=q_out.qubo_density,
        p_depth=q_out.p_depth,
        optimizer_name=q_out.optimizer_name,
        shots=q_out.shots,
        seed=payload.seed,
        noise_enabled=q_out.noise_enabled,
        qubo_matrix_json=qubo.q_matrix.round(4).tolist(),
        convergence_history_json=q_out.convergence_history,
        bitstring_histogram_json=q_out.bitstring_histogram,
        raw_feasibility_rate=q_out.raw_feasibility_rate,
        repaired_feasibility_rate=q_out.repaired_feasibility_rate,
        milp_objective=q_out.milp_objective,
        qaoa_best_objective=q_out.qaoa_best_objective,
        optimality_gap_pct=q_out.optimality_gap_pct,
        sa_objective=q_out.sa_objective,
        greedy_objective=q_out.greedy_objective,
        brute_force_objective=q_out.brute_force_objective,
        summary_json=summary_payload,
        is_demo=is_demo,
    )
    db.add(exp)
    await db.flush()
    await record_audit_event(
        db,
        action="optimizer.qubo_run",
        resource_type="quantum_experiment",
        resource_id=exp.id,
        actor_user_id=principal.user_id,
        actor_role=principal.role.value,
        district_lgd_code=payload.district_lgd,
        ip_address=principal.ip_address,
        outcome="allowed",
        details={
            "n_qubits": exp.n_qubits,
            "gap_pct": exp.optimality_gap_pct,
            "execution_backend": q_out.execution_backend,
            "hardware_job_id": q_out.hardware_job_id,
            "hardware_job_status": q_out.hardware_job_status,
        },
    )
    await db.commit()
    return _serialize_quantum_experiment(exp)


@router.post("/qubo/experiments/{experiment_id}/refresh-qpu", response_model=QuantumExperimentItem)
async def refresh_quantum_experiment_qpu(
    experiment_id: str,
    principal: Principal = Depends(require_permission(Permission.ALLOCATIONS_RUN)),
    db: AsyncSession = Depends(get_db_session),
    settings: Settings = Depends(get_settings),
) -> QuantumExperimentItem:
    _require_non_farmer(principal)
    exp = (
        await db.execute(select(QuantumExperimentRun).where(QuantumExperimentRun.id == experiment_id))
    ).scalar_one_or_none()
    if exp is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Quantum experiment not found.")

    summary = dict(exp.summary_json or {})
    job_id = str(summary.get("hardware_job_id") or "").strip()
    if not job_id:
        return _serialize_quantum_experiment(exp)
    if summary.get("hardware_job_status") == "DONE" and exp.bitstring_histogram_json:
        return _serialize_quantum_experiment(exp)

    spec = summary.get("qpu_problem_spec")
    if not isinstance(spec, dict):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Saved experiment lacks QPU reconstruction metadata.",
        )

    prob = build_reduced_problem(
        village_codes=[int(x) for x in spec["village_codes"]],
        village_names=[str(x) for x in spec["village_names"]],
        reach_positions=[str(x) for x in spec["reach_positions"]],
        demands_m3=[float(x) for x in spec["demands_m3"]],
        n_levels=int(spec["n_levels"]),
        n_periods=int(spec["n_periods"]),
        supply_ratio=float(spec["supply_ratio"]),
    )
    fairness_w = float(spec.get("fairness_weight", 0.45))
    loss_w = float(spec.get("loss_weight", 0.08))
    qubo = build_allocation_qubo(prob, fairness_weight=fairness_w, loss_weight=loss_w)

    exec_backend = str(summary.get("execution_backend") or f"ibm_qpu:{settings.quantum_hardware_backend}")
    try:
        synced = await asyncio.to_thread(
            lambda: sync_ibm_qpu_experiment(
                job_id=job_id,
                qubo=qubo,
                execution_backend=exec_backend,
                milp_obj=float(exp.milp_objective),
                milp_ms=float(summary.get("milp_runtime_ms") or 0.0),
                fallback_obj=float(exp.sa_objective or exp.milp_objective),
                shots=int(exp.shots or 512),
                isa_depth=int(summary.get("routed_coupling_depth") or 0),
                fairness_weight=fairness_w,
                loss_weight=loss_w,
                warmstart_ideal=summary.get("warmstart_ideal_summary"),
                settings=settings,
            )
        )
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc

    new_status = str(synced["status"])
    summary["hardware_job_status"] = new_status
    if synced.get("done"):
        m = dict(synced["metrics"])
        exp.raw_feasibility_rate = float(m["raw_feasibility_rate"])
        exp.repaired_feasibility_rate = float(m["repaired_feasibility_rate"])
        exp.qaoa_best_objective = float(m["qaoa_best_objective"])
        exp.optimality_gap_pct = float(m["optimality_gap_pct"])
        exp.bitstring_histogram_json = list(m["bitstring_histogram"])
        summary["mean_qubo_energy"] = float(m["mean_qubo_energy"])
        summary["honest_conclusion"] = str(synced["conclusion"])
        if synced.get("ideal_vs_noisy") is not None:
            summary["ideal_vs_noisy"] = synced["ideal_vs_noisy"]
    elif synced.get("conclusion"):
        summary["honest_conclusion"] = str(synced["conclusion"])

    exp.summary_json = summary
    await db.flush()
    await record_audit_event(
        db,
        action="optimizer.qubo_qpu_sync",
        resource_type="quantum_experiment",
        resource_id=exp.id,
        actor_user_id=principal.user_id,
        actor_role=principal.role.value,
        ip_address=principal.ip_address,
        outcome="allowed",
        details={"hardware_job_id": job_id, "hardware_job_status": new_status},
    )
    await db.commit()
    return _serialize_quantum_experiment(exp)


@router.get("/qubo/hardware-status", response_model=QuantumHardwareStatusResponse)
async def get_quantum_hardware_status(
    principal: Principal = Depends(require_permission(Permission.ALLOCATIONS_READ)),
    settings: Settings = Depends(get_settings),
) -> QuantumHardwareStatusResponse:
    _require_non_farmer(principal)
    avail, msg = QuantumHardwareProvider.check_available(settings)
    return QuantumHardwareStatusResponse(
        enabled=avail,
        backend_name=settings.quantum_hardware_backend if avail else None,
        message=msg,
        max_hardware_qubits=min(settings.max_qaoa_qubits, 16),
    )


@router.get("/qubo/experiments", response_model=list[QuantumExperimentItem])
async def list_quantum_experiments(
    limit: int = Query(default=20, ge=1, le=50),
    principal: Principal = Depends(require_permission(Permission.ALLOCATIONS_READ)),
    db: AsyncSession = Depends(get_db_session),
) -> list[QuantumExperimentItem]:
    _require_non_farmer(principal)
    rows = list(
        (await db.execute(select(QuantumExperimentRun).order_by(QuantumExperimentRun.created_at.desc()).limit(limit)))
        .scalars()
        .all()
    )
    return [_serialize_quantum_experiment(r) for r in rows]


@router.post("/benchmarks", response_model=BenchmarkSuiteResponse)
async def create_benchmark_suite(
    payload: BenchmarkSuiteRequest,
    principal: Principal = Depends(require_permission(Permission.ALLOCATIONS_RUN)),
    db: AsyncSession = Depends(get_db_session),
    settings: Settings = Depends(get_settings),
) -> BenchmarkSuiteResponse:
    valid_sizes: list[tuple[int, int, int]] = []
    for triple in payload.sizes:
        if len(triple) != 3:
            continue
        nv, nl, nt = int(triple[0]), int(triple[1]), int(triple[2])
        if estimate_qubit_count(nv, nl, nt) <= settings.max_qaoa_qubits:
            valid_sizes.append((nv, nl, nt))
    if not valid_sizes:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"All requested benchmark sizes exceed max_qaoa_qubits={settings.max_qaoa_qubits}.",
        )

    res = await run_benchmark_suite(
        db,
        sizes=valid_sizes,
        seeds=payload.seeds,
        p_depth=payload.p_depth,
        settings=settings,
    )
    await record_audit_event(
        db,
        action="optimizer.benchmark_run",
        resource_type="optimizer_benchmark",
        resource_id=res.suite_id,
        actor_user_id=principal.user_id,
        actor_role=principal.role.value,
        ip_address=principal.ip_address,
        outcome="allowed",
        details={"sizes": valid_sizes, "seeds": payload.seeds},
    )
    await db.commit()
    return BenchmarkSuiteResponse(
        suite_id=res.suite_id,
        rows=res.rows,
        summary=res.summary,
        findings_text=res.findings_text,
    )


@router.get("/benchmarks")
async def get_benchmark_results(
    format: Literal["json", "csv"] = "json",
    suite_id: str | None = None,
    limit: int = Query(default=100, ge=1, le=500),
    principal: Principal = Depends(require_permission(Permission.ALLOCATIONS_READ)),
    db: AsyncSession = Depends(get_db_session),
) -> Any:
    _require_non_farmer(principal)
    stmt = select(OptimizerBenchmark).order_by(OptimizerBenchmark.created_at.desc()).limit(limit)
    if suite_id:
        stmt = select(OptimizerBenchmark).where(OptimizerBenchmark.suite_id == suite_id).order_by(
            OptimizerBenchmark.n_qubits.asc(), OptimizerBenchmark.solver_name.asc()
        )
    rows_orm = list((await db.execute(stmt)).scalars().all())
    rows = [
        {
            "suite_id": r.suite_id,
            "n_villages": r.n_villages,
            "n_levels": r.n_levels,
            "n_periods": r.n_periods,
            "n_qubits": r.n_qubits,
            "circuit_depth": r.circuit_depth,
            "solver_name": r.solver_name,
            "seed": r.seed,
            "objective_value": r.objective_value,
            "optimality_gap_pct": r.optimality_gap_pct,
            "feasibility_rate": r.feasibility_rate,
            "runtime_ms": r.runtime_ms,
            "n_evals": r.n_evals,
            "is_demo": r.is_demo,
        }
        for r in rows_orm
    ]
    if format == "csv":
        return Response(
            content=benchmark_rows_to_csv(rows),
            media_type="text/csv",
            headers={"Content-Disposition": "attachment; filename=qwater_optimizer_benchmarks.csv"},
        )
    return {"rows": rows}


@router.get("/farmer/my-allocation", response_model=FarmerApprovedAllocationResponse)
async def get_farmer_my_allocation(
    village_lgd_code: int | None = None,
    principal: Principal = Depends(require_permission(Permission.ALLOCATIONS_READ)),
    db: AsyncSession = Depends(get_db_session),
) -> FarmerApprovedAllocationResponse:
    """Simplified village allocation view for farmers (approved plan preferred; clear pending status otherwise)."""
    target_v = village_lgd_code or principal.village_lgd_code
    if target_v is None:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="village_lgd_code is required.")
    if principal.role == RoleId.FARMER:
        assert_village_access(
            principal,
            village_lgd_code=target_v,
            district_lgd_code=principal.village_district_lgd_code,
        )

    village = (await db.execute(select(Village).where(Village.lgd_code == target_v))).scalar_one_or_none()
    if village is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"Village LGD {target_v} not found.")
    assert_village_access(principal, village_lgd_code=target_v, district_lgd_code=village.district_lgd_code)

    # Prefer latest APPROVED run with results for this village
    approved_row = (
        await db.execute(
            select(AllocationRun, AllocationResult)
            .join(AllocationResult, AllocationResult.run_id == AllocationRun.id)
            .where(
                AllocationResult.village_lgd_code == target_v,
                AllocationRun.status == "approved",
                AllocationRun.is_visible_to_farmers.is_(True),
            )
            .order_by(AllocationRun.created_at.desc())
            .limit(1)
        )
    ).first()

    if approved_row is not None:
        run, res = approved_row
        p1_rows = list(
            (
                await db.execute(
                    select(AllocationPeriodDelivery).where(
                        AllocationPeriodDelivery.run_id == run.id,
                        AllocationPeriodDelivery.village_lgd_code == target_v,
                        AllocationPeriodDelivery.period_index == 1,
                    )
                )
            )
            .scalars()
            .all()
        )
        weekly_m3 = round(sum(p.allocated_m3 for p in p1_rows), 1) if p1_rows else round(
            (res.allocated_mcm * 1e6) / max(1, run.horizon_weeks), 1
        )
        return FarmerApprovedAllocationResponse(
            village_lgd_code=target_v,
            village_name_en=village.name_en,
            has_approved_plan=True,
            has_pending_plan=False,
            weekly_planned_m3=weekly_m3,
            satisfaction_pct=round(res.satisfaction_pct, 1),
            approval_status_label=f"Approved plan ({run.run_code})",
            plain_message=(
                f"Your village's planned water this week is {weekly_m3:,.0f} m³ "
                f"({res.satisfaction_pct:.0f}% of estimated seasonal irrigation need)."
            ),
            recommendation_notice=RECOMMENDATION_NOTICE,
            is_demo=run.is_demo,
        )

    pending_row = (
        await db.execute(
            select(AllocationRun, AllocationResult)
            .join(AllocationResult, AllocationResult.run_id == AllocationRun.id)
            .where(
                AllocationResult.village_lgd_code == target_v,
                AllocationRun.status.in_(["completed", "completed_pending_approval", "awaiting_second_approval"]),
            )
            .order_by(AllocationRun.created_at.desc())
            .limit(1)
        )
    ).first()

    if pending_row is not None:
        run, res = pending_row
        weekly_m3 = round((res.allocated_mcm * 1e6) / max(1, run.horizon_weeks), 1)
        return FarmerApprovedAllocationResponse(
            village_lgd_code=target_v,
            village_name_en=village.name_en,
            has_approved_plan=False,
            has_pending_plan=True,
            weekly_planned_m3=weekly_m3,
            satisfaction_pct=round(res.satisfaction_pct, 1),
            approval_status_label="Pending administrator review",
            plain_message=(
                f"A draft weekly allocation (~{weekly_m3:,.0f} m³) is awaiting official water administrator approval."
            ),
            recommendation_notice=RECOMMENDATION_NOTICE,
            is_demo=run.is_demo,
        )

    return FarmerApprovedAllocationResponse(
        village_lgd_code=target_v,
        village_name_en=village.name_en,
        has_approved_plan=False,
        has_pending_plan=False,
        weekly_planned_m3=0.0,
        satisfaction_pct=0.0,
        approval_status_label="No published schedule yet",
        plain_message="No approved weekly canal release schedule is published for your village yet.",
        recommendation_notice=RECOMMENDATION_NOTICE,
        is_demo=True,
    )
