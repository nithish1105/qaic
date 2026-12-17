"""Rule-based plain-language scenario explanation layer (no generative AI text)."""

from __future__ import annotations

from typing import Any

from app.optimizer.types import SolvedAllocationResult


def build_transfer_explanations(
    *,
    family_type: str,
    godavari_inflow: str,
    krishna_inflow: str,
    solved: SolvedAllocationResult,
    legal_compliance: dict[str, Any],
) -> dict[str, Any]:
    """Synthesize transparent rule-based explanations from binding constraints, duals, and flows."""
    reasons: list[str] = []
    what_needs_to_change: list[str] = []

    if legal_compliance.get("overall_status") == "constraint_not_defined":
        missing = legal_compliance.get("missing_constraints", [])
        names = ", ".join(m.get("category", "unknown") for m in missing)
        reasons.append(
            f"Scenario blocked from 'feasible' status because required legal constraints are not defined: {names}."
        )
        for m in missing:
            what_needs_to_change.append(
                f"Enter and verify a legal constraint record for {m.get('category')} with an official source document citation."
            )

    if solved.status == "failed" or solved.infeasibility_diagnostics:
        if solved.infeasibility_diagnostics:
            for d in solved.infeasibility_diagnostics:
                reasons.append(str(d.get("explanation", "Hard constraint infeasible.")))
                chg = d.get("what_would_need_to_change")
                if chg:
                    what_needs_to_change.append(str(chg))
        else:
            reasons.append(
                f"In the {godavari_inflow}-{krishna_inflow} inflow case, the requested transfer is infeasible under storage, carry-over, and legal limits."
            )
            what_needs_to_change.append(
                "Reduce forced transfer volumes or wait for higher donor basin inflow above essential protection thresholds."
            )
        return {
            "summary": reasons[0],
            "bullets": reasons,
            "what_would_need_to_change": what_needs_to_change,
            "binding_count": len(reasons),
        }

    tr_sum = solved.transfer_summary or {}
    weekly = tr_sum.get("weekly", [])
    tot_mcm = float(tr_sum.get("total_transfer_mcm", 0.0))
    tot_tmc = float(tr_sum.get("total_transfer_tmc", 0.0))
    g_bm = (solved.basin_metrics or {}).get("godavari", {})
    k_bm = (solved.basin_metrics or {}).get("krishna", {})

    if family_type == "no_transfer":
        reasons.append(
            f"Baseline 'No transfer' keeps Godavari end storage at {g_bm.get('end_storage_tmc', 0):.2f} TMC "
            f"(carry-over margin +{g_bm.get('carry_over_margin_mcm', 0):.1f} MCM) while Krishna meets {k_bm.get('satisfaction_pct', 0):.1f}% of demand."
        )
    elif tot_mcm <= 1e-3:
        reasons.append(
            f"In the {godavari_inflow}-{krishna_inflow} scenario, optimal transfer is 0.00 TMC because Godavari reserve/environmental/carry-over protection leaves no harvestable diversion surplus."
        )
        what_needs_to_change.append(
            "Positive diversion becomes feasible only when Godavari inflows exceed delta irrigation, environmental flow, and donor protection reserves."
        )
    else:
        reasons.append(
            f"Recommended diversion transfers {tot_tmc:.2f} TMC ({tot_mcm:.1f} MCM) over {len(weekly)} weeks, "
            f"raising Krishna satisfaction to {k_bm.get('satisfaction_pct', 0):.1f}% while holding Godavari at {g_bm.get('satisfaction_pct', 100):.1f}%."
        )

    # Translate binding shadow constraints into plain English week ranges
    binding_shadows = [s for s in solved.constraint_shadows if s.get("is_binding")]
    cap_weeks = sorted(
        int(s["period_index"])
        for s in binding_shadows
        if s.get("constraint_type") == "transfer_capacity"
    )
    if cap_weeks:
        reasons.append(
            f"Transfer is limited by link pumping/canal capacity in week(s) {cap_weeks[0]} to {cap_weeks[-1]}."
        )
    trib_binds = [s for s in binding_shadows if s.get("constraint_type") == "legal_tribunal_cap"]
    if trib_binds:
        reasons.append(
            f"Diversion reached the governing legal/tribunal award cap ({trib_binds[0].get('entity_code')})."
        )
    prot_weeks = sorted(
        int(s["period_index"])
        for s in binding_shadows
        if s.get("constraint_type") in {"source_protection", "carry_over_reserve", "source_env_flow"}
    )
    if prot_weeks:
        reasons.append(
            f"Godavari donor reserve protection or downstream flow constraint is active in week(s) {', '.join(str(w) for w in prot_weeks[:4])}."
        )

    return {
        "summary": reasons[0],
        "bullets": reasons,
        "what_would_need_to_change": what_needs_to_change,
        "binding_count": len(binding_shadows),
    }
