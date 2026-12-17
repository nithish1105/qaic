"""Godavari-Krishna Transfer Scenario API routes (analysts build/run, water_admin mark/brief, auditors read-only)."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Literal

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Query, Response, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import require_permission
from app.core.config import Settings, get_settings
from app.db.base import get_db_session
from app.models.optimizer import AllocationReservoirTrajectory
from app.models.transfer import TransferScenario, TransferScenarioSet
from app.optimizer.types import OptimizerConfig
from app.policy.rbac import (
    Permission,
    Principal,
    RoleId,
    assert_district_in_scope,
    assert_project_in_scope,
)
from app.schemas.transfer import (
    TransferImpactResponse,
    TransferMarkRecommendedRequest,
    TransferPrecheckResponse,
    TransferPresentToAuthorityRequest,
    TransferPresetItem,
    TransferScenarioItem,
    TransferScenarioSetCreateRequest,
    TransferScenarioSetItem,
    TransferScenarioSetStatusResponse,
)
from app.services.audit import record_audit_event
from app.transfer.engine import (
    build_two_basin_problem_from_db,
    create_and_optionally_run_scenario_set,
    run_transfer_scenario_set,
    validate_transfer_precheck,
)
from app.transfer.pdf_brief import render_transfer_decision_brief_pdf
from app.transfer.presets import POLICY_DISCLOSURE, TRANSFER_OBJECTIVE_PRESETS, resolve_preset_weights
from app.transfer.sensitivity import compute_transfer_sensitivity
from app.worker import run_transfer_job

router = APIRouter(prefix="/transfer", tags=["transfer"])

TRANSFER_NOTICE = "Scenario analysis only. Water transfer decisions and operations remain with authorized authorities."


def _require_non_farmer(principal: Principal) -> None:
    if principal.role == RoleId.FARMER:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Farmers cannot access inter-basin transfer scenario analysis endpoints.",
        )


def _assert_set_scope(principal: Principal, sset: TransferScenarioSet) -> None:
    if sset.scope_district_lgd is not None:
        assert_district_in_scope(principal, sset.scope_district_lgd)
    elif sset.project_code is not None:
        assert_project_in_scope(principal, sset.project_code)
    elif principal.is_scoped:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Scoped users cannot access unscoped statewide transfer scenario sets.",
        )


async def _serialize_scenario(
    db: AsyncSession,
    sc: TransferScenario,
    *,
    include_trajectories: bool = False,
) -> TransferScenarioItem:
    trajs: list[dict[str, Any]] = []
    if include_trajectories and sc.allocation_run_id:
        t_rows = list(
            (
                await db.execute(
                    select(AllocationReservoirTrajectory)
                    .where(AllocationReservoirTrajectory.run_id == sc.allocation_run_id)
                    .order_by(
                        AllocationReservoirTrajectory.reservoir_code.asc(),
                        AllocationReservoirTrajectory.period_index.asc(),
                    )
                )
            )
            .scalars()
            .all()
        )
        trajs = [
            {
                "reservoir_id": rt.reservoir_id,
                "reservoir_code": rt.reservoir_code,
                "period_index": rt.period_index,
                "scenario": rt.scenario,
                "start_storage_mcm": round(rt.start_storage_m3 / 1e6, 3),
                "inflow_mcm": round(rt.inflow_m3 / 1e6, 3),
                "release_mcm": round(rt.release_m3 / 1e6, 3),
                "evap_mcm": round(rt.evap_m3 / 1e6, 3),
                "net_transfer_mcm": round(rt.net_transfer_m3 / 1e6, 3),
                "end_storage_mcm": round(rt.end_storage_m3 / 1e6, 3),
                "dead_storage_mcm": round(rt.dead_storage_m3 / 1e6, 3),
                "max_storage_mcm": round(rt.max_storage_m3 / 1e6, 3),
            }
            for rt in t_rows
        ]
    return TransferScenarioItem(
        id=sc.id,
        scenario_set_id=sc.scenario_set_id,
        allocation_run_id=sc.allocation_run_id,
        scenario_code=sc.scenario_code,
        family_type=sc.family_type,
        title=sc.title,
        godavari_inflow_scenario=sc.godavari_inflow_scenario,
        krishna_inflow_scenario=sc.krishna_inflow_scenario,
        feasibility_status=sc.feasibility_status,
        governance_status=sc.governance_status,
        recommended_by=sc.recommended_by,
        recommended_rationale=sc.recommended_rationale,
        recommended_at=sc.recommended_at,
        presented_by=sc.presented_by,
        presented_authority_name=sc.presented_authority_name,
        presented_notes=sc.presented_notes,
        presented_at=sc.presented_at,
        total_transfer_mcm=sc.total_transfer_mcm,
        total_transfer_tmc=sc.total_transfer_tmc,
        total_loss_mcm=sc.total_loss_mcm,
        total_energy_mwh=sc.total_energy_mwh,
        user_profile_mcm=sc.user_profile_mcm_json,
        weekly_profile=sc.weekly_profile_json or [],
        godavari_impact=sc.godavari_impact_json or {},
        krishna_impact=sc.krishna_impact_json or {},
        value_of_transfer=sc.value_of_transfer_json or {},
        legal_compliance=sc.legal_compliance_json or {},
        risk_summary=sc.risk_summary_json or {},
        explanations=sc.explanations_json or {},
        assumptions=sc.assumptions_json or [],
        sensitivity=sc.sensitivity_json,
        reservoir_trajectories=trajs,
        input_snapshot_hash=sc.input_snapshot_hash,
        solver_version=sc.solver_version,
        random_seed=sc.random_seed,
        is_demo=sc.is_demo,
        created_at=sc.created_at,
        completed_at=sc.completed_at,
    )


async def _serialize_set(
    db: AsyncSession,
    sset: TransferScenarioSet,
    *,
    include_scenarios: bool = True,
    include_trajectories: bool = False,
) -> TransferScenarioSetItem:
    order_map = {
        "no_transfer": 0,
        "conservative": 1,
        "moderate": 2,
        "recommended": 3,
        "user_defined": 4,
    }
    scenarios: list[TransferScenarioItem] = []
    if include_scenarios:
        rows = list(
            (await db.execute(select(TransferScenario).where(TransferScenario.scenario_set_id == sset.id)))
            .scalars()
            .all()
        )
        rows.sort(key=lambda r: order_map.get(r.family_type, 99))
        scenarios = [
            await _serialize_scenario(db, sc, include_trajectories=include_trajectories)
            for sc in rows
        ]
    return TransferScenarioSetItem(
        id=sset.id,
        set_code=sset.set_code,
        title=sset.title,
        description=sset.description,
        scope_district_lgd=sset.scope_district_lgd,
        project_code=sset.project_code,
        season=sset.season,
        year=sset.year,
        horizon_weeks=sset.horizon_weeks,
        inflow_mode=sset.inflow_mode,
        godavari_inflow_scenario=sset.godavari_inflow_scenario,
        krishna_inflow_scenario=sset.krishna_inflow_scenario,
        link_ids=sset.link_ids_json or [],
        legal_constraint_ids=sset.legal_constraint_ids_json or [],
        constraint_set_version=sset.constraint_set_version,
        objective_preset=sset.objective_preset,
        objective_mode=sset.objective_mode,
        weights=sset.weights_json or {},
        config=sset.config_json or {},
        precheck=sset.precheck_json or {},
        status=sset.status,
        progress_pct=sset.progress_pct,
        is_demo=sset.is_demo,
        created_by=sset.created_by,
        created_at=sset.created_at,
        completed_at=sset.completed_at,
        scenarios=scenarios,
    )


async def _enqueue_or_run_transfer(set_id: str, *, settings: Settings) -> None:
    await run_transfer_job({}, set_id, settings=settings)


@router.get("/presets", response_model=list[TransferPresetItem])
async def list_transfer_presets(
    principal: Principal = Depends(require_permission(Permission.ALLOCATIONS_READ)),
) -> list[TransferPresetItem]:
    _require_non_farmer(principal)
    return [
        TransferPresetItem(
            key=p.key,
            label=p.label,
            description=p.description,
            weights=p.weights.__dict__,
            policy_disclosure=POLICY_DISCLOSURE,
        )
        for p in TRANSFER_OBJECTIVE_PRESETS.values()
    ]


@router.get("/precheck", response_model=TransferPrecheckResponse)
async def get_transfer_precheck(
    district_lgd: int | None = 510,
    season: str = "kharif",
    year: int = 2025,
    principal: Principal = Depends(require_permission(Permission.ALLOCATIONS_READ)),
    db: AsyncSession = Depends(get_db_session),
) -> TransferPrecheckResponse:
    _require_non_farmer(principal)
    if district_lgd is not None:
        assert_district_in_scope(principal, district_lgd)
    report = await validate_transfer_precheck(db, district_lgd=district_lgd, season=season, year=year)
    return TransferPrecheckResponse(**report)


@router.post("/scenario-sets", response_model=TransferScenarioSetItem, status_code=status.HTTP_201_CREATED)
async def create_transfer_scenario_set(
    payload: TransferScenarioSetCreateRequest,
    principal: Principal = Depends(require_permission(Permission.ALLOCATIONS_RUN)),
    db: AsyncSession = Depends(get_db_session),
) -> TransferScenarioSetItem:
    _require_non_farmer(principal)
    if payload.scope_district_lgd is not None:
        assert_district_in_scope(principal, payload.scope_district_lgd)
    if payload.project_code is not None:
        assert_project_in_scope(principal, payload.project_code)

    sset = await create_and_optionally_run_scenario_set(
        db,
        created_by=principal.user_id,
        title=payload.title,
        description=payload.description,
        scope_district_lgd=payload.scope_district_lgd,
        project_code=payload.project_code,
        season=payload.season,
        year=payload.year,
        horizon_weeks=payload.horizon_weeks,
        inflow_mode=payload.inflow_mode,
        godavari_inflow_scenario=payload.godavari_inflow_scenario,
        krishna_inflow_scenario=payload.krishna_inflow_scenario,
        link_ids=payload.link_ids,
        legal_constraint_ids=payload.legal_constraint_ids,
        constraint_set_version=payload.constraint_set_version,
        objective_preset=payload.objective_preset,
        objective_mode=payload.objective_mode,
        custom_weights=payload.custom_weights.model_dump() if payload.custom_weights else None,
        carry_over_fraction=payload.carry_over_fraction,
        donor_protection_fraction=payload.donor_protection_fraction,
        operating_hours_per_week=payload.operating_hours_per_week,
        min_run_weeks=payload.min_run_weeks,
        enforce_min_run_length=payload.enforce_min_run_length,
        user_defined_profile_mcm=payload.user_defined_profile_mcm,
        random_seed=payload.random_seed,
        run_immediately=False,
    )

    await record_audit_event(
        db,
        action="transfer.scenario_set_created",
        resource_type="transfer_scenario_set",
        resource_id=sset.id,
        actor_user_id=principal.user_id,
        actor_role=principal.role.value,
        district_lgd_code=sset.scope_district_lgd,
        ip_address=principal.ip_address,
        outcome="allowed",
        details={
            "set_code": sset.set_code,
            "preset": sset.objective_preset,
            "inflow_mode": sset.inflow_mode,
            "godavari_inflow": sset.godavari_inflow_scenario,
            "krishna_inflow": sset.krishna_inflow_scenario,
        },
    )
    await db.commit()
    return await _serialize_set(db, sset, include_scenarios=True)


@router.get("/scenario-sets", response_model=list[TransferScenarioSetItem])
async def list_transfer_scenario_sets(
    district_lgd: int | None = None,
    limit: int = Query(default=25, ge=1, le=100),
    principal: Principal = Depends(require_permission(Permission.ALLOCATIONS_READ)),
    db: AsyncSession = Depends(get_db_session),
) -> list[TransferScenarioSetItem]:
    _require_non_farmer(principal)
    stmt = select(TransferScenarioSet).order_by(TransferScenarioSet.created_at.desc()).limit(limit)
    if district_lgd is not None:
        assert_district_in_scope(principal, district_lgd)
        stmt = stmt.where(TransferScenarioSet.scope_district_lgd == district_lgd)
    elif principal.is_scoped and principal.district_scopes:
        stmt = stmt.where(TransferScenarioSet.scope_district_lgd.in_(list(principal.district_scopes)))
    rows = list((await db.execute(stmt)).scalars().all())
    return [await _serialize_set(db, r, include_scenarios=True) for r in rows]


@router.get("/scenario-sets/{set_id}", response_model=TransferScenarioSetItem)
async def get_transfer_scenario_set(
    set_id: str,
    principal: Principal = Depends(require_permission(Permission.ALLOCATIONS_READ)),
    db: AsyncSession = Depends(get_db_session),
) -> TransferScenarioSetItem:
    _require_non_farmer(principal)
    sset = await db.get(TransferScenarioSet, set_id)
    if sset is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Transfer scenario set not found.")
    _assert_set_scope(principal, sset)
    return await _serialize_set(db, sset, include_scenarios=True, include_trajectories=True)


@router.post("/scenario-sets/{set_id}/run", response_model=TransferScenarioSetStatusResponse, status_code=status.HTTP_202_ACCEPTED)
async def run_transfer_scenario_set_endpoint(
    set_id: str,
    background_tasks: BackgroundTasks,
    sync: bool = Query(default=True, description="Execute in-request when true, or enqueue background worker when false"),
    principal: Principal = Depends(require_permission(Permission.ALLOCATIONS_RUN)),
    db: AsyncSession = Depends(get_db_session),
    settings: Settings = Depends(get_settings),
) -> TransferScenarioSetStatusResponse:
    _require_non_farmer(principal)
    sset = await db.get(TransferScenarioSet, set_id)
    if sset is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Transfer scenario set not found.")
    _assert_set_scope(principal, sset)

    precheck = sset.precheck_json or await validate_transfer_precheck(
        db,
        district_lgd=sset.scope_district_lgd,
        season=sset.season,
        year=sset.year,
        link_ids=sset.link_ids_json,
    )
    if not precheck.get("can_run"):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Pre-run validation failed: " + " | ".join(precheck.get("errors", [])),
        )

    await record_audit_event(
        db,
        action="transfer.scenario_set_run",
        resource_type="transfer_scenario_set",
        resource_id=sset.id,
        actor_user_id=principal.user_id,
        actor_role=principal.role.value,
        district_lgd_code=sset.scope_district_lgd,
        ip_address=principal.ip_address,
        outcome="allowed",
        details={"set_code": sset.set_code, "sync": sync},
    )

    if sync:
        sset = await run_transfer_scenario_set(db, scenario_set_id=sset.id)
        await db.commit()
    else:
        sset.status = "queued"
        sset.progress_pct = 5
        await db.commit()
        background_tasks.add_task(_enqueue_or_run_transfer, sset.id, settings=settings)

    item = await _serialize_set(db, sset, include_scenarios=True, include_trajectories=True)
    return TransferScenarioSetStatusResponse(
        id=item.id,
        set_code=item.set_code,
        status=item.status,
        progress_pct=item.progress_pct,
        scenarios_total=len(item.scenarios),
        feasible_count=sum(1 for s in item.scenarios if s.feasibility_status == "feasible"),
        infeasible_count=sum(1 for s in item.scenarios if s.feasibility_status == "infeasible"),
        blocked_count=sum(1 for s in item.scenarios if s.feasibility_status == "constraint_not_defined"),
        scenarios=item.scenarios,
    )


@router.get("/scenario-sets/{set_id}/status", response_model=TransferScenarioSetStatusResponse)
async def get_transfer_scenario_set_status(
    set_id: str,
    principal: Principal = Depends(require_permission(Permission.ALLOCATIONS_READ)),
    db: AsyncSession = Depends(get_db_session),
) -> TransferScenarioSetStatusResponse:
    _require_non_farmer(principal)
    sset = await db.get(TransferScenarioSet, set_id)
    if sset is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Transfer scenario set not found.")
    _assert_set_scope(principal, sset)
    item = await _serialize_set(db, sset, include_scenarios=True, include_trajectories=True)
    return TransferScenarioSetStatusResponse(
        id=item.id,
        set_code=item.set_code,
        status=item.status,
        progress_pct=item.progress_pct,
        scenarios_total=len(item.scenarios),
        feasible_count=sum(1 for s in item.scenarios if s.feasibility_status == "feasible"),
        infeasible_count=sum(1 for s in item.scenarios if s.feasibility_status == "infeasible"),
        blocked_count=sum(1 for s in item.scenarios if s.feasibility_status == "constraint_not_defined"),
        scenarios=item.scenarios,
    )


@router.get("/scenarios/{scenario_id}", response_model=TransferScenarioItem)
async def get_transfer_scenario(
    scenario_id: str,
    principal: Principal = Depends(require_permission(Permission.ALLOCATIONS_READ)),
    db: AsyncSession = Depends(get_db_session),
) -> TransferScenarioItem:
    _require_non_farmer(principal)
    sc = await db.get(TransferScenario, scenario_id)
    if sc is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Transfer scenario not found.")
    sset = await db.get(TransferScenarioSet, sc.scenario_set_id)
    if sset is not None:
        _assert_set_scope(principal, sset)
    return await _serialize_scenario(db, sc, include_trajectories=True)


@router.get("/scenarios/{scenario_id}/impact", response_model=TransferImpactResponse)
async def get_transfer_scenario_impact(
    scenario_id: str,
    basin: Literal["godavari", "krishna"] = Query(default="godavari"),
    principal: Principal = Depends(require_permission(Permission.ALLOCATIONS_READ)),
    db: AsyncSession = Depends(get_db_session),
) -> TransferImpactResponse:
    _require_non_farmer(principal)
    sc = await db.get(TransferScenario, scenario_id)
    if sc is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Transfer scenario not found.")
    sset = await db.get(TransferScenarioSet, sc.scenario_set_id)
    if sset is not None:
        _assert_set_scope(principal, sset)

    ser = await _serialize_scenario(db, sc, include_trajectories=True)
    basin_code_prefix = "GDV" if basin == "godavari" else "KRS"
    filtered_trajs = [
        t
        for t in ser.reservoir_trajectories
        if basin_code_prefix in str(t.get("reservoir_code", "")).upper()
    ]
    if not filtered_trajs:
        filtered_trajs = ser.reservoir_trajectories

    return TransferImpactResponse(
        scenario_id=sc.id,
        scenario_code=sc.scenario_code,
        basin=basin,
        feasibility_status=sc.feasibility_status,
        impact=ser.godavari_impact if basin == "godavari" else ser.krishna_impact,
        value_of_transfer=ser.value_of_transfer,
        weekly_profile=ser.weekly_profile,
        trajectories=filtered_trajs,
        explanations=ser.explanations,
        is_demo=sc.is_demo,
    )


@router.get("/scenarios/{scenario_id}/sensitivity")
async def get_transfer_scenario_sensitivity(
    scenario_id: str,
    recompute: bool = False,
    principal: Principal = Depends(require_permission(Permission.ALLOCATIONS_READ)),
    db: AsyncSession = Depends(get_db_session),
) -> dict[str, Any]:
    _require_non_farmer(principal)
    sc = await db.get(TransferScenario, scenario_id)
    if sc is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Transfer scenario not found.")
    sset = await db.get(TransferScenarioSet, sc.scenario_set_id)
    if sset is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Scenario set missing.")
    _assert_set_scope(principal, sset)

    if sc.sensitivity_json and not recompute:
        return sc.sensitivity_json

    cfg_d = sset.config_json or {}
    c_ids_raw = sset.legal_constraint_ids_json
    explicit_c_ids: list[str] | None = (
        None if (c_ids_raw is None or c_ids_raw == ["__ALL__"]) else [str(x) for x in c_ids_raw]
    )
    weights, _ = resolve_preset_weights(sset.objective_preset, sset.weights_json)
    cap_scale = 0.0 if sc.family_type == "no_transfer" else (0.35 if sc.family_type == "conservative" else (0.65 if sc.family_type == "moderate" else 1.0))
    opt_cfg = OptimizerConfig(
        horizon_weeks=sset.horizon_weeks,
        scenario=sset.krishna_inflow_scenario,
        uncertainty_mode="single",
        fairness_metric="max_min",
        objective_mode="lexicographic" if sset.objective_mode == "lexicographic" else "weighted",
        weights=weights,
        carry_over_fraction=float(cfg_d.get("carry_over_fraction", 0.15)),
        enable_transfer_binary=(sc.family_type in {"conservative", "moderate", "recommended"}),
        enable_source_protection_gate=True,
        run_type="transfer_scenario",
        random_seed=sc.random_seed,
    )
    inst, _ = await build_two_basin_problem_from_db(
        db,
        district_lgd=sset.scope_district_lgd,
        season=sset.season,
        year=sset.year,
        horizon_weeks=sset.horizon_weeks,
        godavari_inflow_scenario=sc.godavari_inflow_scenario,
        krishna_inflow_scenario=sc.krishna_inflow_scenario,
        config=opt_cfg,
        link_ids=sset.link_ids_json,
        legal_constraint_ids=explicit_c_ids,
        capacity_scale=cap_scale,
        donor_protection_fraction=float(cfg_d.get("donor_protection_fraction", 0.20)),
        operating_hours_per_week=float(cfg_d.get("operating_hours_per_week", 168.0)),
        fixed_transfer_mcm_by_period=tuple(sc.user_profile_mcm_json) if sc.user_profile_mcm_json else None,
    )
    k_def_base = float((sc.krishna_impact_json or {}).get("deficit_mcm", 0.0))
    sens = compute_transfer_sensitivity(
        inst,
        baseline_transfer_mcm=sc.total_transfer_mcm,
        baseline_krishna_deficit_mcm=k_def_base,
    )
    sc.sensitivity_json = sens
    await db.commit()
    return sens


@router.get("/scenarios/{scenario_id}/legal-compliance")
async def get_transfer_scenario_legal_compliance(
    scenario_id: str,
    principal: Principal = Depends(require_permission(Permission.ALLOCATIONS_READ)),
    db: AsyncSession = Depends(get_db_session),
) -> dict[str, Any]:
    _require_non_farmer(principal)
    sc = await db.get(TransferScenario, scenario_id)
    if sc is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Transfer scenario not found.")
    sset = await db.get(TransferScenarioSet, sc.scenario_set_id)
    if sset is not None:
        _assert_set_scope(principal, sset)
    return {
        "scenario_id": sc.id,
        "scenario_code": sc.scenario_code,
        "feasibility_status": sc.feasibility_status,
        "legal_compliance": sc.legal_compliance_json or {},
        "explanations": sc.explanations_json or {},
        "assumptions": sc.assumptions_json or [],
        "notice": TRANSFER_NOTICE,
    }


@router.post("/scenario-sets/{set_id}/brief")
async def generate_transfer_decision_brief(
    set_id: str,
    principal: Principal = Depends(require_permission(Permission.ALLOCATIONS_APPROVE)),
    db: AsyncSession = Depends(get_db_session),
) -> Response:
    _require_non_farmer(principal)
    sset = await db.get(TransferScenarioSet, set_id)
    if sset is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Transfer scenario set not found.")
    _assert_set_scope(principal, sset)
    item = await _serialize_set(db, sset, include_scenarios=True)
    pdf_bytes = render_transfer_decision_brief_pdf(
        scenario_set=item.model_dump(),
        scenarios=[s.model_dump() for s in item.scenarios],
    )
    await record_audit_event(
        db,
        action="transfer.brief_generated",
        resource_type="transfer_scenario_set",
        resource_id=sset.id,
        actor_user_id=principal.user_id,
        actor_role=principal.role.value,
        district_lgd_code=sset.scope_district_lgd,
        ip_address=principal.ip_address,
        outcome="allowed",
        details={"set_code": sset.set_code, "bytes": len(pdf_bytes)},
    )
    await db.commit()
    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={"Content-Disposition": f'attachment; filename="{sset.set_code}_decision_brief.pdf"'},
    )


@router.post("/scenarios/{scenario_id}/mark-recommended", response_model=TransferScenarioItem)
async def mark_transfer_scenario_recommended(
    scenario_id: str,
    payload: TransferMarkRecommendedRequest,
    principal: Principal = Depends(require_permission(Permission.ALLOCATIONS_APPROVE)),
    db: AsyncSession = Depends(get_db_session),
) -> TransferScenarioItem:
    _require_non_farmer(principal)
    sc = await db.get(TransferScenario, scenario_id)
    if sc is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Transfer scenario not found.")
    sset = await db.get(TransferScenarioSet, sc.scenario_set_id)
    if sset is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Transfer scenario set not found.")
    _assert_set_scope(principal, sset)

    if sc.feasibility_status != "feasible":
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Only feasible scenarios may be marked recommended for discussion (status='{sc.feasibility_status}').",
        )

    now = datetime.now(timezone.utc)
    siblings = list(
        (await db.execute(select(TransferScenario).where(TransferScenario.scenario_set_id == sset.id)))
        .scalars()
        .all()
    )
    for sib in siblings:
        if sib.id != sc.id and sib.governance_status == "recommended_for_discussion":
            sib.governance_status = "analysis_only"

    before = {"governance_status": sc.governance_status}
    sc.governance_status = "recommended_for_discussion"
    sc.recommended_by = principal.user_id
    sc.recommended_rationale = payload.rationale.strip()
    sc.recommended_at = now

    await record_audit_event(
        db,
        action="transfer.scenario_marked_recommended",
        resource_type="transfer_scenario",
        resource_id=sc.id,
        actor_user_id=principal.user_id,
        actor_role=principal.role.value,
        district_lgd_code=sset.scope_district_lgd,
        ip_address=principal.ip_address,
        outcome="allowed",
        details={
            "before": before,
            "after": {
                "governance_status": sc.governance_status,
                "rationale": sc.recommended_rationale,
            },
            "scenario_code": sc.scenario_code,
        },
    )
    await db.commit()
    return await _serialize_scenario(db, sc, include_trajectories=True)


@router.post("/scenarios/{scenario_id}/present-to-authority", response_model=TransferScenarioItem)
async def present_transfer_scenario_to_authority(
    scenario_id: str,
    payload: TransferPresentToAuthorityRequest,
    principal: Principal = Depends(require_permission(Permission.ALLOCATIONS_APPROVE)),
    db: AsyncSession = Depends(get_db_session),
) -> TransferScenarioItem:
    _require_non_farmer(principal)
    sc = await db.get(TransferScenario, scenario_id)
    if sc is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Transfer scenario not found.")
    sset = await db.get(TransferScenarioSet, sc.scenario_set_id)
    if sset is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Transfer scenario set not found.")
    _assert_set_scope(principal, sset)

    if sc.feasibility_status != "feasible":
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Cannot record authority presentation for non-feasible scenario ('{sc.feasibility_status}').",
        )

    now = datetime.now(timezone.utc)
    sc.governance_status = "presented_to_authority"
    sc.presented_by = principal.user_id
    sc.presented_authority_name = payload.authority_name.strip()
    sc.presented_notes = payload.notes.strip()
    sc.presented_at = now

    await record_audit_event(
        db,
        action="transfer.scenario_presented",
        resource_type="transfer_scenario",
        resource_id=sc.id,
        actor_user_id=principal.user_id,
        actor_role=principal.role.value,
        district_lgd_code=sset.scope_district_lgd,
        ip_address=principal.ip_address,
        outcome="allowed",
        details={
            "authority_name": sc.presented_authority_name,
            "notes": sc.presented_notes,
            "scenario_code": sc.scenario_code,
        },
    )
    await db.commit()
    return await _serialize_scenario(db, sc, include_trajectories=True)
