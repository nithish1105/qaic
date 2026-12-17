"""Executive One-Page Decision Brief PDF generator for Inter-Basin Transfer Scenario Sets."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from app.services.reports import _QWaterPDF, _latin


def render_transfer_decision_brief_pdf(
    *,
    scenario_set: dict[str, Any],
    scenarios: list[dict[str, Any]],
) -> bytes:
    """Render concise Decision Brief PDF with scenario comparison, compliance, risk, assumptions & disclaimer."""
    is_demo = bool(scenario_set.get("is_demo", True))
    set_code = str(scenario_set.get("set_code", "TRSET"))
    pdf = _QWaterPDF(f"Transfer Decision Brief {set_code}", is_demo=is_demo)
    pdf.add_page()

    # Override / reinforce mandatory transfer authority banner immediately at top of page
    pdf.set_fill_color(242, 247, 250)
    pdf.set_draw_color(180, 130, 50)
    pdf.set_font("Helvetica", "B", 8.5)
    pdf.set_text_color(130, 75, 10)
    pdf.multi_cell(
        0,
        4.8,
        _latin(
            "NOTICE: Scenario analysis only. Water transfer decisions and operations remain with authorized authorities. "
            + ("ALL VALUES USE DEMO / ESTIMATED DATA." if is_demo else "Generated from operational inputs.")
        ),
        border=1,
        fill=True,
        new_x="LMARGIN",
        new_y="NEXT",
    )
    pdf.ln(2)

    pdf.set_font("Helvetica", "B", 12)
    pdf.set_text_color(10, 28, 46)
    pdf.cell(0, 6.5, _latin(scenario_set.get("title", "Godavari-Krishna Transfer Scenario Brief")), new_x="LMARGIN", new_y="NEXT")

    pdf.set_font("Helvetica", "", 8)
    pdf.set_text_color(45, 65, 85)
    meta = (
        f"Set Code: {set_code} | Season: {str(scenario_set.get('season', 'kharif')).title()} {scenario_set.get('year', 2025)} | "
        f"Horizon: {scenario_set.get('horizon_weeks', 8)} weeks | Inflows: GDV={scenario_set.get('godavari_inflow_scenario')} / KRS={scenario_set.get('krishna_inflow_scenario')} "
        f"({scenario_set.get('inflow_mode')}) | Policy Preset: {scenario_set.get('objective_preset')} | "
        f"Generated: {datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M UTC')}"
    )
    pdf.multi_cell(0, 4.3, _latin(meta), new_x="LMARGIN", new_y="NEXT")
    pdf.ln(2)

    # Scenario Comparison Table
    pdf.set_font("Helvetica", "B", 9.5)
    pdf.set_text_color(12, 45, 72)
    pdf.cell(0, 5.5, "1. Scenario Comparison vs No-Transfer Baseline (TMC / MCM / % Satisfaction)", new_x="LMARGIN", new_y="NEXT")

    col_w = [33, 21, 22, 27, 27, 27, 33]
    headers = ["Scenario Family", "Status", "Diversion", "GDV Sat / Stor", "KRS Sat / Def", "dDef KRS / dEnd GDV", "Governance"]
    pdf.set_font("Helvetica", "B", 7.2)
    pdf.set_fill_color(15, 42, 68)
    pdf.set_text_color(240, 250, 255)
    for w, h in zip(col_w, headers):
        pdf.cell(w, 5.5, _latin(h), border=1, fill=True)
    pdf.ln()

    pdf.set_font("Helvetica", "", 7.0)
    pdf.set_text_color(25, 35, 48)
    for sc in scenarios:
        g_imp = sc.get("godavari_impact", {})
        k_imp = sc.get("krishna_impact", {})
        vot = sc.get("value_of_transfer", {})
        kd = vot.get("krishna_deficit_delta_mcm", 0.0)
        gs = vot.get("godavari_end_storage_delta_mcm", 0.0)
        row_cells = [
            str(sc.get("family_type", ""))[:18],
            str(sc.get("feasibility_status", ""))[:13],
            f"{sc.get('total_transfer_tmc', 0):.2f}T / {sc.get('total_transfer_mcm', 0):.0f}M",
            f"{g_imp.get('satisfaction_pct', 0):.1f}% / {g_imp.get('end_storage_tmc', 0):.1f}T",
            f"{k_imp.get('satisfaction_pct', 0):.1f}% / {k_imp.get('deficit_mcm', 0):.0f}M",
            f"{kd:+.1f}M / {gs:+.1f}M",
            str(sc.get("governance_status", "analysis_only"))[:19],
        ]
        for w, val in zip(col_w, row_cells):
            pdf.cell(w, 5.0, _latin(val), border=1)
        pdf.ln()
    pdf.ln(2)

    # Highlight Recommended for Discussion or primary feasible recommendation
    rec = next(
        (s for s in scenarios if s.get("governance_status") == "recommended_for_discussion"),
        next((s for s in scenarios if s.get("family_type") == "recommended"), scenarios[0] if scenarios else None),
    )
    if rec:
        pdf.set_font("Helvetica", "B", 9.0)
        pdf.set_text_color(12, 45, 72)
        pdf.cell(0, 5.0, _latin(f"2. Highlighted Scenario ({rec.get('title')}) — Explanation, Legal Compliance & Risks"), new_x="LMARGIN", new_y="NEXT")
        pdf.set_font("Helvetica", "", 7.6)
        pdf.set_text_color(30, 45, 60)

        if rec.get("recommended_rationale"):
            pdf.multi_cell(
                0,
                4.2,
                _latin(f"Discussion Rationale ({rec.get('governance_status')}): {rec.get('recommended_rationale')}"),
                new_x="LMARGIN",
                new_y="NEXT",
            )
        if rec.get("presented_authority_name"):
            pdf.multi_cell(
                0,
                4.2,
                _latin(f"Presented To Authority: {rec.get('presented_authority_name')} ({rec.get('presented_notes', '')})"),
                new_x="LMARGIN",
                new_y="NEXT",
            )

        expl = rec.get("explanations", {})
        for b in (expl.get("bullets") or [])[:4]:
            pdf.multi_cell(0, 4.0, _latin(f"* {b}"), new_x="LMARGIN", new_y="NEXT")

        legal = rec.get("legal_compliance", {})
        pdf.multi_cell(
            0,
            4.2,
            _latin(f"Legal Compliance Status: {str(legal.get('overall_status', 'unknown')).upper()}"),
            new_x="LMARGIN",
            new_y="NEXT",
        )
        for chk in (legal.get("checks") or [])[:5]:
            pdf.multi_cell(
                0,
                3.8,
                _latin(f"  - [{str(chk.get('status')).upper()}] {chk.get('title')} ({chk.get('source_document')}): {chk.get('observed_summary')} vs {chk.get('limit_summary')}"),
                new_x="LMARGIN",
                new_y="NEXT",
            )

        risk = rec.get("risk_summary", {})
        if risk:
            pdf.multi_cell(
                0,
                4.0,
                _latin(
                    f"3x3 Hydrological Risk Matrix: Expected Transfer={risk.get('expected_transfer_tmc', 0):.2f} TMC | "
                    f"Worst-Case Godavari End Storage={risk.get('worst_case_godavari_end_tmc', 0):.2f} TMC | "
                    f"Worst-Case Krishna Deficit={risk.get('worst_case_krishna_deficit_mcm', 0):.1f} MCM"
                ),
                new_x="LMARGIN",
                new_y="NEXT",
            )

        assumptions = rec.get("assumptions", [])
        if assumptions:
            pdf.set_font("Helvetica", "B", 8.0)
            pdf.cell(0, 4.5, "3. Key Input Assumptions & Data Provenance", new_x="LMARGIN", new_y="NEXT")
            pdf.set_font("Helvetica", "", 7.2)
            for asm in assumptions[:6]:
                pdf.multi_cell(
                    0,
                    3.8,
                    _latin(f"* {asm.get('item')}: {asm.get('value')} [{asm.get('source_quality')}, demo={asm.get('is_demo')}] ({asm.get('source')})"),
                    new_x="LMARGIN",
                    new_y="NEXT",
                )

    return bytes(pdf.output())
