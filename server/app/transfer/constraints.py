"""Legal, tribunal, environmental flow, and drinking-reserve compliance checker for transfer scenarios."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from app.network.units import m3_to_mcm, m3_to_tmc
from app.optimizer.types import LegalConstraintInput, SECONDS_PER_WEEK, SourceInput, TransferLinkInput

REQUIRED_CONSTRAINT_CATEGORIES: tuple[tuple[str, str], ...] = (
    ("tribunal_ceiling", "Inter-basin tribunal award or agreement diversion ceiling (tribunal_award / agreement)"),
    ("source_environmental_flow", "Donor basin environmental / downstream flow constraint (environmental_flow)"),
    ("drinking_water_reserve", "Municipal drinking water reserve constraint (drinking_water_reserve)"),
)


@dataclass(frozen=True)
class LegalComplianceReport:
    overall_status: str  # "pass" | "fail" | "constraint_not_defined"
    feasible_allowed: bool
    missing_constraints: list[dict[str, str]] = field(default_factory=list)
    checks: list[dict[str, Any]] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "overall_status": self.overall_status,
            "feasible_allowed": self.feasible_allowed,
            "missing_constraints": self.missing_constraints,
            "checks": self.checks,
        }


def evaluate_legal_compliance(
    *,
    legal_constraints: list[LegalConstraintInput],
    transfer_links: list[TransferLinkInput],
    sources: list[SourceInput],
    horizon_weeks: int,
    total_transfer_mcm: float,
    reservoir_trajectories: list[dict[str, Any]],
    solver_failed: bool = False,
    infeasibility_diagnostics: list[dict[str, Any]] | None = None,
) -> LegalComplianceReport:
    """Verify required tribunal/env/drinking rules exist and compare solved scenario values cleanly."""
    link_ids = {lk.link_id for lk in transfer_links} | {lk.code for lk in transfer_links}
    source_ids_by_ref: dict[str, SourceInput] = {}
    godavari_refs: set[str] = set()
    for s in sources:
        source_ids_by_ref[s.reservoir_id] = s
        source_ids_by_ref[s.code] = s
        if s.basin_code == "godavari":
            godavari_refs.add(s.reservoir_id)
            godavari_refs.add(s.code)
            godavari_refs.add("godavari")
            godavari_refs.add("GODAVARI")

    has_tribunal = any(
        lc.constraint_type in {"tribunal_award", "agreement"}
        and (lc.applies_to_id in link_ids or lc.applies_to_type == "basin")
        for lc in legal_constraints
    )
    # Require explicit environmental flow protection on source/donor side or edge/reservoir
    has_source_eflow = any(
        lc.constraint_type == "environmental_flow"
        and (lc.applies_to_id in godavari_refs or lc.applies_to_type in {"reservoir", "edge", "basin"})
        for lc in legal_constraints
    )
    has_drinking_reserve = any(
        lc.constraint_type == "drinking_water_reserve"
        for lc in legal_constraints
    )

    missing: list[dict[str, str]] = []
    if not has_tribunal:
        missing.append(
            {
                "category": "tribunal_ceiling",
                "status": "constraint_not_defined",
                "message": "Inter-basin tribunal award or agreement diversion limit is not defined.",
            }
        )
    if not has_source_eflow:
        missing.append(
            {
                "category": "source_environmental_flow",
                "status": "constraint_not_defined",
                "message": "Godavari/basin minimum environmental flow constraint is not defined.",
            }
        )
    if not has_drinking_reserve:
        missing.append(
            {
                "category": "drinking_water_reserve",
                "status": "constraint_not_defined",
                "message": "Drinking water reserve constraint is not defined.",
            }
        )

    traj_by_res: dict[str, list[dict[str, Any]]] = {}
    for rt in reservoir_trajectories:
        traj_by_res.setdefault(str(rt.get("reservoir_id")), []).append(rt)

    checks: list[dict[str, Any]] = []
    any_fail = False
    for lc in legal_constraints:
        item_status = "pass"
        observed_desc = "Enforced within MILP/LP"
        limit_desc = f"{round(lc.limit_value_si, 2)} ({lc.original_unit})"

        if lc.constraint_type in {"tribunal_award", "agreement"}:
            horizon_cap_mcm = (
                m3_to_mcm(lc.limit_value_si) * (horizon_weeks / 52.0)
                if lc.period == "annual"
                else m3_to_mcm(lc.limit_value_si)
            )
            horizon_cap_tmc = m3_to_tmc(horizon_cap_mcm * 1_000_000.0)
            limit_desc = f"{horizon_cap_mcm:.2f} MCM ({horizon_cap_tmc:.3f} TMC) for {horizon_weeks}w horizon"
            observed_tmc = m3_to_tmc(total_transfer_mcm * 1_000_000.0)
            observed_desc = f"{total_transfer_mcm:.2f} MCM ({observed_tmc:.3f} TMC)"
            if solver_failed and any(
                d.get("category") == "legal_tribunal_cap" for d in (infeasibility_diagnostics or [])
            ):
                item_status = "fail"
                any_fail = True
            elif total_transfer_mcm > horizon_cap_mcm + 0.05:
                item_status = "fail"
                any_fail = True

        elif lc.constraint_type == "environmental_flow":
            req_m3s = lc.limit_value_si if lc.original_unit.lower() in {"m3/s", "cumecs", "cusecs"} else lc.limit_value_si / (365.0 * 86400.0)
            req_wk_mcm = req_m3s * SECONDS_PER_WEEK / 1_000_000.0
            limit_desc = f">= {req_wk_mcm:.2f} MCM/week ({req_m3s:.2f} m3/s)"
            src = source_ids_by_ref.get(lc.applies_to_id)
            if src is not None and src.reservoir_id in traj_by_res:
                min_rel_mcm = min((float(r["release_m3"]) / 1_000_000.0 for r in traj_by_res[src.reservoir_id]), default=0.0)
                observed_desc = f"Min weekly release {min_rel_mcm:.2f} MCM/week"
                if min_rel_mcm + 0.05 < req_wk_mcm:
                    item_status = "fail"
                    any_fail = True
            elif solver_failed and any(
                d.get("category") == "environmental_flow" for d in (infeasibility_diagnostics or [])
            ):
                item_status = "fail"
                any_fail = True
                observed_desc = "Violated minimum environmental flow"

        elif lc.constraint_type == "drinking_water_reserve":
            res_req_mcm = m3_to_mcm(lc.limit_value_si)
            limit_desc = f">= {res_req_mcm:.2f} MCM reserve above dead storage"
            src = source_ids_by_ref.get(lc.applies_to_id)
            if src is not None and src.reservoir_id in traj_by_res:
                floor_mcm = (src.dead_storage_m3 / 1_000_000.0) + min(res_req_mcm, (src.live_storage_m3 / 1_000_000.0) * 0.65)
                min_s_mcm = min((float(r["end_storage_m3"]) / 1_000_000.0 for r in traj_by_res[src.reservoir_id]), default=0.0)
                observed_desc = f"Min storage {min_s_mcm:.2f} MCM (floor {floor_mcm:.2f} MCM)"
                if min_s_mcm + 0.05 < floor_mcm:
                    item_status = "fail"
                    any_fail = True
            elif solver_failed and any(
                d.get("category") == "drinking_reserve" for d in (infeasibility_diagnostics or [])
            ):
                item_status = "fail"
                any_fail = True
                observed_desc = "Violated drinking reserve floor"

        checks.append(
            {
                "code": lc.code,
                "title": lc.title,
                "constraint_type": lc.constraint_type,
                "applies_to_type": lc.applies_to_type,
                "applies_to_id": lc.applies_to_id,
                "source_document": lc.source_document,
                "original_unit": lc.original_unit,
                "period": lc.period,
                "limit_summary": limit_desc,
                "observed_summary": observed_desc,
                "status": item_status,
            }
        )

    if solver_failed or any_fail:
        return LegalComplianceReport(
            overall_status="fail",
            feasible_allowed=False,
            missing_constraints=missing,
            checks=checks,
        )

    if missing:
        return LegalComplianceReport(
            overall_status="constraint_not_defined",
            feasible_allowed=False,
            missing_constraints=missing,
            checks=checks,
        )

    return LegalComplianceReport(
        overall_status="pass",
        feasible_allowed=True,
        missing_constraints=[],
        checks=checks,
    )
