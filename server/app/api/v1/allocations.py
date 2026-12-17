"""Allocation runs & mandatory human-in-the-loop immutable approvals."""

from __future__ import annotations

import hashlib
import json
import secrets
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import require_permission
from app.db.base import get_db_session
from app.models.operations import AllocationApproval, AllocationResult, AllocationRun, Notification
from app.models.auth import User
from app.policy.rbac import (
    Permission,
    Principal,
    RoleId,
    assert_district_in_scope,
    assert_project_in_scope,
    principal_has_district_scope,
)
from app.schemas.domain import (
    AllocationApprovalItem,
    AllocationApprovalRequest,
    AllocationResultItem,
    AllocationRunCreateRequest,
    AllocationRunItem,
    AllocationRunListResponse,
)
from app.services.audit import record_audit_event

router = APIRouter(prefix="/allocations", tags=["allocations"])


async def _hydrate_run(
    db: AsyncSession,
    run: AllocationRun,
    principal: Principal,
) -> AllocationRunItem:
    approvals = (
        await db.execute(
            select(AllocationApproval)
            .where(AllocationApproval.run_id == run.id)
            .order_by(AllocationApproval.decided_at.desc())
        )
    ).scalars().all()
    results_stmt = select(AllocationResult).where(AllocationResult.run_id == run.id)
    if principal.role == RoleId.FARMER and principal.village_lgd_code is not None:
        results_stmt = results_stmt.where(AllocationResult.village_lgd_code == principal.village_lgd_code)
    results = (await db.execute(results_stmt)).scalars().all()

    return AllocationRunItem(
        id=run.id,
        run_code=run.run_code,
        title=run.title,
        scope_district_lgd=run.scope_district_lgd,
        project_code=run.project_code,
        season=run.season,
        solver_mode=run.solver_mode,
        status=run.status,
        objective_value=run.objective_value,
        fairness_gini=run.fairness_gini,
        metrics_json=run.metrics_json,
        is_demo=run.is_demo,
        created_by=run.created_by,
        created_at=run.created_at,
        completed_at=run.completed_at,
        approvals=[
            AllocationApprovalItem(
                id=a.id,
                run_id=a.run_id,
                approved_by=a.approved_by,
                approver_role=a.approver_role,
                decision=a.decision,
                justification=a.justification,
                signature_hash=a.signature_hash,
                decided_at=a.decided_at,
            )
            for a in approvals
        ],
        results=[
            AllocationResultItem(
                id=r.id,
                village_lgd_code=r.village_lgd_code,
                demand_mcm=r.demand_mcm,
                allocated_mcm=r.allocated_mcm,
                deficit_mcm=r.deficit_mcm,
                satisfaction_pct=r.satisfaction_pct,
                head_tail_position=r.head_tail_position,
                rationale=r.rationale,
            )
            for r in results
        ],
    )


def _run_in_scope(principal: Principal, run: AllocationRun) -> bool:
    if principal.role == RoleId.FARMER:
        if principal.village_district_lgd_code is None:
            return False
        return run.scope_district_lgd in {None, principal.village_district_lgd_code}
    if not principal.is_scoped:
        return True
    if run.scope_district_lgd is not None and principal_has_district_scope(principal, run.scope_district_lgd):
        return True
    if run.project_code is not None and run.project_code in principal.project_scopes:
        return True
    return False


@router.get("/runs", response_model=AllocationRunListResponse)
async def list_allocation_runs(
    run_type: str = "basin_allocation",
    principal: Principal = Depends(require_permission(Permission.ALLOCATIONS_READ)),
    db: AsyncSession = Depends(get_db_session),
) -> AllocationRunListResponse:
    rows = (
        await db.execute(
            select(AllocationRun)
            .where(AllocationRun.run_type == run_type)
            .order_by(AllocationRun.created_at.desc())
        )
    ).scalars().all()
    items = [await _hydrate_run(db, r, principal) for r in rows if _run_in_scope(principal, r)]
    return AllocationRunListResponse(items=items, total=len(items))


@router.get("/runs/{run_id}", response_model=AllocationRunItem)
async def get_allocation_run(
    run_id: str,
    principal: Principal = Depends(require_permission(Permission.ALLOCATIONS_READ)),
    db: AsyncSession = Depends(get_db_session),
) -> AllocationRunItem:
    run = await db.get(AllocationRun, run_id)
    if run is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Allocation run not found.")
    if not _run_in_scope(principal, run):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Allocation run is outside your regional scope.")
    return await _hydrate_run(db, run, principal)


@router.post("/runs", response_model=AllocationRunItem, status_code=status.HTTP_201_CREATED)
async def create_allocation_run(
    payload: AllocationRunCreateRequest,
    principal: Principal = Depends(require_permission(Permission.ALLOCATIONS_RUN)),
    db: AsyncSession = Depends(get_db_session),
) -> AllocationRunItem:
    """Queue or create an allocation scenario run. Never auto-approved."""
    if payload.scope_district_lgd is not None:
        assert_district_in_scope(principal, payload.scope_district_lgd)
    elif payload.project_code is not None:
        assert_project_in_scope(principal, payload.project_code)
    elif principal.is_scoped:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Scoped users must specify an assigned scope_district_lgd or project_code.",
        )

    now = datetime.now(timezone.utc)
    run_code = f"ALLOC-{now.strftime('%Y%m%d')}-{secrets.token_hex(3).upper()}"
    run = AllocationRun(
        run_code=run_code,
        title=payload.title,
        scope_district_lgd=payload.scope_district_lgd,
        project_code=payload.project_code,
        season=payload.season,
        solver_mode=payload.solver_mode,
        status="completed_pending_approval",
        metrics_json={"human_approval_required": True, "queue_backend": "arq"},
        created_by=principal.user_id,
        created_at=now,
        completed_at=now,
    )
    db.add(run)
    await db.flush()

    await record_audit_event(
        db,
        action="allocations.run_created",
        resource_type="allocation_run",
        resource_id=run.id,
        actor_user_id=principal.user_id,
        actor_role=principal.role.value,
        district_lgd_code=run.scope_district_lgd,
        ip_address=principal.ip_address,
        outcome="allowed",
        details={"solver_mode": run.solver_mode, "status": run.status},
    )
    await db.commit()
    return await _hydrate_run(db, run, principal)


@router.post("/runs/{run_id}/approval", response_model=AllocationRunItem)
async def approve_or_reject_allocation(
    run_id: str,
    payload: AllocationApprovalRequest,
    principal: Principal = Depends(require_permission(Permission.ALLOCATIONS_APPROVE)),
    db: AsyncSession = Depends(get_db_session),
) -> AllocationRunItem:
    """Mandatory human-in-the-loop sign-off recording an immutable AllocationApproval row."""
    run = await db.get(AllocationRun, run_id)
    if run is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Allocation run not found.")

    if run.scope_district_lgd is not None:
        assert_district_in_scope(principal, run.scope_district_lgd)
    elif run.project_code is not None:
        assert_project_in_scope(principal, run.project_code)
    elif principal.is_scoped:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Scoped administrators cannot approve unscoped statewide runs.",
        )

    now = datetime.now(timezone.utc)
    sig_payload = json.dumps(
        {
            "run_id": run.id,
            "approved_by": principal.user_id,
            "decision": payload.decision,
            "justification": payload.justification,
            "decided_at": now.isoformat(),
        },
        sort_keys=True,
    )
    sig_hash = hashlib.sha256(sig_payload.encode("utf-8")).hexdigest()

    approval = AllocationApproval(
        run_id=run.id,
        approved_by=principal.user_id,
        approver_role=principal.role.value,
        decision=payload.decision,
        justification=payload.justification,
        signature_hash=sig_hash,
        decided_at=now,
    )
    db.add(approval)
    run.status = payload.decision

    # Notify farmers linked to villages inside this run (if results exist)
    res_rows = (
        await db.execute(select(AllocationResult.village_lgd_code).where(AllocationResult.run_id == run.id))
    ).scalars().all()
    if res_rows:
        farmers = (
            await db.execute(
                select(User).where(
                    User.role_id == RoleId.FARMER.value,
                    User.village_lgd_code.in_(list(res_rows)),
                )
            )
        ).scalars().all()
        for farmer in farmers:
            db.add(
                Notification(
                    recipient_user_id=farmer.id,
                    channel="in_app",
                    title=f"Allocation {run.run_code} {payload.decision}",
                    body=f"Official decision by water administrator: {payload.justification}",
                    category="allocation",
                    reference_type="allocation_run",
                    reference_id=run.id,
                )
            )

    await record_audit_event(
        db,
        action=f"allocations.{payload.decision}",
        resource_type="allocation_run",
        resource_id=run.id,
        actor_user_id=principal.user_id,
        actor_role=principal.role.value,
        district_lgd_code=run.scope_district_lgd,
        ip_address=principal.ip_address,
        outcome="allowed",
        details={"approval_id": approval.id, "signature_hash": sig_hash},
    )
    await db.commit()
    return await _hydrate_run(db, run, principal)
