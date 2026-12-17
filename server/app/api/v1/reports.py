"""Official multi-format report builder (PDF/XLSX/CSV) & console-mocked scheduled email dispatches."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import require_permission
from app.core.config import Settings, get_settings
from app.db.base import get_db_session
from app.models.admin import ScheduledReport
from app.models.demand import VillageDemandPeriod
from app.models.network import Reservoir
from app.models.operations import AllocationResult, AllocationRun, WaterRequest
from app.models.optimizer import OptimizerBenchmark
from app.models.regions import Village
from app.models.timeseries import IngestionRun, ReservoirObservation
from app.policy.rbac import (
    Permission,
    Principal,
    assert_district_in_scope,
    principal_has_district_scope,
)
from app.schemas.admin import (
    ReportTemplateItem,
    ScheduledReportCreateRequest,
    ScheduledReportItem,
)
from app.services.audit import record_audit_event
from app.services.email import get_email_provider
from app.services.reports import render_tabular_report

router = APIRouter(prefix="/reports", tags=["reports"])

REPORT_TEMPLATES = [
    ReportTemplateItem(
        id="season_summary",
        name="Seasonal Irrigation & Demand Summary",
        description="Total FAO-56 physics demand, approved allocation, and deficit across villages by season.",
        formats=["pdf", "xlsx", "csv"],
    ),
    ReportTemplateItem(
        id="village_allocation",
        name="Village-Wise Official Allocation Roster",
        description="Detailed LGD code, head/middle/tail reach, demand, allocated MCM, and satisfaction %.",
        formats=["pdf", "xlsx", "csv"],
    ),
    ReportTemplateItem(
        id="head_tail_fairness",
        name="Head-vs-Tail Reach Equity & Gini Report",
        description="Comparative equity breakdown across canal head, middle, and tail commands.",
        formats=["pdf", "xlsx", "csv"],
    ),
    ReportTemplateItem(
        id="request_statistics",
        name="Farmer Water Request SLA & Outcome Report",
        description="Pending, approved, and rejected requests broken down by type and district scope.",
        formats=["pdf", "xlsx", "csv"],
    ),
    ReportTemplateItem(
        id="reservoir_status",
        name="Reservoir Live-vs-Dead Storage Telemetry Report",
        description="Latest storage MCM, inflow/outflow cusecs, and source quality flags.",
        formats=["pdf", "xlsx", "csv"],
    ),
    ReportTemplateItem(
        id="optimizer_benchmark",
        name="MILP vs QAOA Simulator Benchmark Summary",
        description="Multi-seed empirical runtime, optimality gap, and feasibility benchmark ledger.",
        formats=["pdf", "xlsx", "csv"],
    ),
    ReportTemplateItem(
        id="data_quality",
        name="Data Provenance & Feed Freshness Audit",
        description="Last ingestion timestamps, quality badges, and missing-field counts per connector.",
        formats=["pdf", "xlsx", "csv"],
    ),
]


async def _build_report_dataset(
    db: AsyncSession,
    *,
    template_id: str,
    principal: Principal,
    district_lgd: int | None,
    season: str,
    scenario: str,
) -> tuple[str, list[str], list[list[Any]], bool]:
    is_demo_any = True
    if district_lgd is not None:
        assert_district_in_scope(principal, district_lgd)

    if template_id in {"season_summary", "village_allocation", "head_tail_fairness"}:
        run_stmt = (
            select(AllocationRun)
            .where(AllocationRun.run_type == "basin_allocation")
            .order_by(AllocationRun.created_at.desc())
            .limit(1)
        )
        if district_lgd is not None:
            run_stmt = (
                select(AllocationRun)
                .where(AllocationRun.scope_district_lgd == district_lgd, AllocationRun.run_type == "basin_allocation")
                .order_by(AllocationRun.created_at.desc())
                .limit(1)
            )
        run = (await db.execute(run_stmt)).scalar_one_or_none()
        if run is not None and run.scope_district_lgd is not None:
            assert_district_in_scope(principal, run.scope_district_lgd)
        is_demo_any = bool(run.is_demo) if run else True

        if template_id == "head_tail_fairness":
            res_rows = list((await db.execute(select(AllocationResult).where(AllocationResult.run_id == run.id))).scalars().all()) if run else []
            by_reach: dict[str, dict[str, float]] = {}
            for r in res_rows:
                k = r.head_tail_position or "middle"
                slot = by_reach.setdefault(k, {"cnt": 0.0, "dem": 0.0, "alloc": 0.0})
                slot["cnt"] += 1.0
                slot["dem"] += r.demand_mcm
                slot["alloc"] += r.allocated_mcm
            rows = [
                [
                    reach.upper(),
                    int(vals["cnt"]),
                    round(vals["dem"], 4),
                    round(vals["alloc"], 4),
                    round((vals["alloc"] / max(1e-9, vals["dem"])) * 100.0, 2),
                ]
                for reach, vals in by_reach.items()
            ]
            return "Head-Tail Equity & Gini Report", ["Reach", "Villages", "Demand MCM", "Allocated MCM", "Satisfaction %"], rows, is_demo_any

        if template_id == "village_allocation":
            res_rows = list((await db.execute(select(AllocationResult).where(AllocationResult.run_id == run.id))).scalars().all()) if run else []
            villages = {v.lgd_code: v.name_en for v in (await db.execute(select(Village))).scalars().all()}
            rows = [
                [
                    r.village_lgd_code,
                    villages.get(r.village_lgd_code, str(r.village_lgd_code)),
                    r.head_tail_position or "-",
                    round(r.demand_mcm, 4),
                    round(r.allocated_mcm, 4),
                    round(r.deficit_mcm, 4),
                    round(r.satisfaction_pct, 1),
                ]
                for r in res_rows
            ]
            return (
                f"Village Allocation Schedule ({run.run_code if run else 'Pending'})",
                ["LGD", "Village", "Reach", "Demand MCM", "Alloc MCM", "Deficit MCM", "Satisfaction %"],
                rows,
                is_demo_any,
            )

        # season_summary: FAO-56 aggregate + plan status
        dem_stmt = select(VillageDemandPeriod).where(
            VillageDemandPeriod.season == season,
            VillageDemandPeriod.scenario == scenario,
            VillageDemandPeriod.period_type == "weekly",
        )
        if district_lgd is not None:
            dem_stmt = dem_stmt.where(VillageDemandPeriod.district_lgd_code == district_lgd)
        dems = list((await db.execute(dem_stmt)).scalars().all())
        by_dist: dict[int, float] = {}
        for d in dems:
            if not principal_has_district_scope(principal, d.district_lgd_code):
                continue
            by_dist[d.district_lgd_code] = by_dist.get(d.district_lgd_code, 0.0) + d.total_demand_m3 / 1e6
        rows = [
            [dlgd, season.upper(), scenario.upper(), round(tot_mcm, 3), run.run_code if run else "None", run.status if run else "None"]
            for dlgd, tot_mcm in by_dist.items()
        ]
        return "Seasonal Irrigation & Demand Summary", ["District LGD", "Season", "Scenario", "FAO-56 Demand MCM", "Latest Plan", "Plan Status"], rows, is_demo_any

    if template_id == "request_statistics":
        reqs = list((await db.execute(select(WaterRequest))).scalars().all())
        villages_obj = {v.lgd_code: v for v in (await db.execute(select(Village))).scalars().all()}
        counts: dict[tuple[str, str], int] = {}
        for req_row in reqs:
            v = villages_obj.get(req_row.village_lgd_code)
            d_lgd = v.district_lgd_code if v else None
            if district_lgd is not None and d_lgd != district_lgd:
                continue
            if not principal_has_district_scope(principal, d_lgd):
                continue
            counts[(req_row.request_type, req_row.status)] = counts.get((req_row.request_type, req_row.status), 0) + 1
        rows = [[rt, st, cnt] for (rt, st), cnt in sorted(counts.items())]
        return "Farmer Water Request Statistics", ["Request Type", "Status", "Count"], rows, any(req_row.is_demo for req_row in reqs)

    if template_id == "reservoir_status":
        res_list = list((await db.execute(select(Reservoir))).scalars().all())
        obs_list = list((await db.execute(select(ReservoirObservation).order_by(ReservoirObservation.observed_at.desc()))).scalars().all())
        latest: dict[str, ReservoirObservation] = {}
        for o in obs_list:
            latest.setdefault(o.reservoir_id, o)
        rows = []
        for res_row in res_list:
            if district_lgd is not None and res_row.district_lgd_code not in {None, district_lgd}:
                continue
            if res_row.district_lgd_code is not None and not principal_has_district_scope(principal, res_row.district_lgd_code):
                continue
            obs_row = latest.get(res_row.id)
            rows.append([
                res_row.code,
                res_row.name_en,
                res_row.dead_storage_mcm or 0.0,
                res_row.live_capacity_mcm or 0.0,
                obs_row.storage_mcm if obs_row else "-",
                obs_row.inflow_cusecs if obs_row else "-",
                obs_row.outflow_cusecs if obs_row else "-",
                obs_row.quality if obs_row else "estimated",
            ])
        return "Reservoir Storage Telemetry Report", ["Code", "Name", "Dead MCM", "Live Cap MCM", "Current MCM", "Inflow cusecs", "Outflow cusecs", "Quality"], rows, any(res_row.is_demo for res_row in res_list)

    if template_id == "optimizer_benchmark":
        b_rows = list((await db.execute(select(OptimizerBenchmark).order_by(OptimizerBenchmark.created_at.desc()).limit(100))).scalars().all())
        rows = [
            [b.solver_name, f"{b.n_villages}Vx{b.n_levels}Lx{b.n_periods}T", b.n_qubits, b.seed, round(b.objective_value, 4), round(b.optimality_gap_pct, 2), round(b.feasibility_rate * 100.0, 1), round(b.runtime_ms, 2)]
            for b in b_rows
        ]
        return "MILP vs QAOA Simulator Benchmark Report", ["Solver", "Instance", "Qubits", "Seed", "Objective", "Gap %", "Feasibility %", "Runtime ms"], rows, True

    # data_quality
    ing_rows = list((await db.execute(select(IngestionRun).order_by(IngestionRun.finished_at.desc()).limit(80))).scalars().all())
    rows = [
        [ir.connector_key, ir.status, ir.records_ingested, ir.missing_fields_count, ir.quality_badge, ir.finished_at.isoformat()]
        for ir in ing_rows
    ]
    return "Data Provenance & Feed Freshness Audit", ["Connector", "Status", "Records", "Missing", "Quality", "Finished At"], rows, any(ir.is_demo for ir in ing_rows)


@router.get("/templates", response_model=list[ReportTemplateItem])
async def list_report_templates(
    _principal: Principal = Depends(require_permission(Permission.REPORTS_READ)),
) -> list[ReportTemplateItem]:
    return REPORT_TEMPLATES


@router.get("/generate")
async def generate_report(
    template: str = Query(default="season_summary"),
    format: Literal["pdf", "xlsx", "csv"] = "pdf",
    district_lgd: int | None = None,
    season: Literal["kharif", "rabi", "zaid"] = "kharif",
    scenario: Literal["dry", "normal", "wet"] = "normal",
    principal: Principal = Depends(require_permission(Permission.REPORTS_READ)),
    db: AsyncSession = Depends(get_db_session),
) -> Response:
    if template not in {t.id for t in REPORT_TEMPLATES}:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=f"Unknown report template '{template}'.")

    title, headers, rows, is_demo = await _build_report_dataset(
        db,
        template_id=template,
        principal=principal,
        district_lgd=district_lgd,
        season=season,
        scenario=scenario,
    )
    meta = {
        "template": template,
        "district_lgd": district_lgd or "Statewide",
        "season": season,
        "scenario": scenario,
        "generated_by": principal.full_name,
        "generated_role": principal.role.value,
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "is_demo": is_demo,
    }
    raw_bytes, media_type, ext = render_tabular_report(
        template_id=template,
        title=title,
        headers=headers,
        rows=rows,
        metadata=meta,
        fmt=format,
    )
    return Response(
        content=raw_bytes,
        media_type=media_type,
        headers={"Content-Disposition": f'attachment; filename="qwater_{template}.{ext}"'},
    )


@router.get("/schedules", response_model=list[ScheduledReportItem])
async def list_scheduled_reports(
    _principal: Principal = Depends(require_permission(Permission.REPORTS_READ)),
    db: AsyncSession = Depends(get_db_session),
) -> list[ScheduledReportItem]:
    rows = list((await db.execute(select(ScheduledReport).order_by(ScheduledReport.created_at.desc()))).scalars().all())
    return [
        ScheduledReportItem(
            id=r.id,
            name=r.name,
            template_id=r.template_id,
            format=r.format,
            scope_district_lgd=r.scope_district_lgd,
            season=r.season,
            scenario=r.scenario,
            cron_expr=r.cron_expr,
            recipients=r.recipients_json or [],
            is_enabled=r.is_enabled,
            last_run_at=r.last_run_at,
            created_at=r.created_at,
        )
        for r in rows
    ]


@router.post("/schedules", response_model=ScheduledReportItem, status_code=status.HTTP_201_CREATED)
async def create_scheduled_report(
    payload: ScheduledReportCreateRequest,
    principal: Principal = Depends(require_permission(Permission.ALLOCATIONS_RUN)),
    db: AsyncSession = Depends(get_db_session),
) -> ScheduledReportItem:
    if payload.scope_district_lgd is not None:
        assert_district_in_scope(principal, payload.scope_district_lgd)
    row = ScheduledReport(
        name=payload.name,
        template_id=payload.template_id,
        format=payload.format,
        scope_district_lgd=payload.scope_district_lgd,
        season=payload.season,
        scenario=payload.scenario,
        cron_expr=payload.cron_expr,
        recipients_json=payload.recipients,
        created_by=principal.user_id,
    )
    db.add(row)
    await db.flush()
    await record_audit_event(
        db,
        action="reports.schedule_created",
        resource_type="scheduled_report",
        resource_id=row.id,
        actor_user_id=principal.user_id,
        actor_role=principal.role.value,
        district_lgd_code=row.scope_district_lgd,
        ip_address=principal.ip_address,
        outcome="allowed",
        details={"template_id": row.template_id, "recipients": row.recipients_json},
    )
    await db.commit()
    return ScheduledReportItem(
        id=row.id,
        name=row.name,
        template_id=row.template_id,
        format=row.format,
        scope_district_lgd=row.scope_district_lgd,
        season=row.season,
        scenario=row.scenario,
        cron_expr=row.cron_expr,
        recipients=row.recipients_json or [],
        is_enabled=row.is_enabled,
        last_run_at=row.last_run_at,
        created_at=row.created_at,
    )


@router.post("/schedules/{schedule_id}/trigger")
async def trigger_scheduled_report_now(
    schedule_id: str,
    principal: Principal = Depends(require_permission(Permission.ALLOCATIONS_RUN)),
    db: AsyncSession = Depends(get_db_session),
    settings: Settings = Depends(get_settings),
) -> dict[str, Any]:
    row = await db.get(ScheduledReport, schedule_id)
    if row is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Scheduled report not found.")
    if row.scope_district_lgd is not None:
        assert_district_in_scope(principal, row.scope_district_lgd)

    title, headers, data_rows, is_demo = await _build_report_dataset(
        db,
        template_id=row.template_id,
        principal=principal,
        district_lgd=row.scope_district_lgd,
        season=row.season,
        scenario=row.scenario,
    )
    raw_bytes, _, ext = render_tabular_report(
        template_id=row.template_id,
        title=title,
        headers=headers,
        rows=data_rows,
        metadata={"generated_at": datetime.now(timezone.utc).isoformat(), "generated_by": principal.full_name, "is_demo": is_demo},
        fmt=row.format,
    )
    mailer = get_email_provider(settings)
    await mailer.send_email(
        recipients=row.recipients_json or ["ops@qwater-ap.demo"],
        subject=f"[Q-WATER AP Scheduled Report] {row.name}",
        body=f"Attached {row.format.upper()} report '{title}' generated on demand by {principal.full_name}.",
        attachment_name=f"qwater_{row.template_id}.{ext}",
        attachment_bytes=raw_bytes,
    )
    row.last_run_at = datetime.now(timezone.utc)
    await record_audit_event(
        db,
        action="reports.schedule_dispatched",
        resource_type="scheduled_report",
        resource_id=row.id,
        actor_user_id=principal.user_id,
        actor_role=principal.role.value,
        ip_address=principal.ip_address,
        outcome="allowed",
        details={"recipients": row.recipients_json, "bytes": len(raw_bytes)},
    )
    await db.commit()
    return {"status": "dispatched", "provider": settings.email_provider, "recipients": row.recipients_json, "bytes": len(raw_bytes)}
