"""Server-side PDF (fpdf2), XLSX (openpyxl), and CSV report generators with provenance metadata."""

from __future__ import annotations

import csv
import io
from datetime import datetime, timezone
from typing import Any

from fpdf import FPDF
from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill


def _latin(text: Any) -> str:
    """Sanitize strings cleanly for FPDF Helvetica core font without encoding errors."""
    raw = str(text if text is not None else "")
    replacements = {
        "\u00b3": "3",
        "\u2014": "-",
        "\u2013": "-",
        "\u2022": "*",
        "\u2192": "->",
        "\u2264": "<=",
        "\u2265": ">=",
    }
    for k, v in replacements.items():
        raw = raw.replace(k, v)
    return raw.encode("latin-1", "replace").decode("latin-1")


class _QWaterPDF(FPDF):
    def __init__(self, title_text: str, is_demo: bool) -> None:
        super().__init__(orientation="P", unit="mm", format="A4")
        self.title_text = _latin(title_text)
        self.is_demo = is_demo
        self.set_auto_page_break(auto=True, margin=16)

    def header(self) -> None:
        self.set_font("Helvetica", "B", 11)
        self.set_text_color(12, 45, 72)
        self.cell(0, 7, f"Q-WATER AP | {self.title_text}", new_x="LMARGIN", new_y="NEXT")
        self.set_font("Helvetica", "", 8)
        self.set_text_color(90, 110, 130)
        demo_flag = "DEMO / ESTIMATED INPUTS | " if self.is_demo else ""
        self.cell(
            0,
            5,
            f"{demo_flag}Recommendations only. Dam and canal operations remain under authorized human control.",
            new_x="LMARGIN",
            new_y="NEXT",
        )
        self.line(10, self.get_y() + 1, 200, self.get_y() + 1)
        self.ln(3)

    def footer(self) -> None:
        self.set_xy(self.l_margin, -13)
        self.set_font("Helvetica", "I", 8)
        self.set_text_color(100, 115, 130)
        self.cell(
            0,
            8,
            f"Page {self.page_no()} | Q-WATER AP Official Decision Support Export | Human Approval Ledger",
            align="C",
        )


def render_allocation_plan_pdf(
    *,
    run_code: str,
    title: str,
    status: str,
    season: str,
    district_lgd: int | None,
    solver_mode: str,
    fairness_metric: str,
    objective_value: float | None,
    fairness_gini: float | None,
    snapshot_hash: str | None,
    is_demo: bool,
    approvals: list[dict[str, Any]],
    villages: list[dict[str, Any]],
    binding_shadows: list[dict[str, Any]],
) -> bytes:
    """Render official auditable allocation recommendation PDF with approvers, hashes & village schedule."""
    pdf = _QWaterPDF(f"Allocation Plan {run_code}", is_demo=is_demo)
    pdf.add_page()

    pdf.set_font("Helvetica", "B", 13)
    pdf.set_text_color(10, 25, 45)
    pdf.cell(0, 8, _latin(title), new_x="LMARGIN", new_y="NEXT")

    pdf.set_font("Helvetica", "", 9)
    pdf.set_text_color(40, 55, 70)
    meta_lines = [
        f"Run Code: {run_code}   |   Status: {status.upper()}   |   Season: {season.title()}   |   District LGD: {district_lgd or 'Statewide'}",
        f"Engine: {solver_mode}   |   Fairness Metric: {fairness_metric}   |   Objective: {objective_value if objective_value is not None else 'N/A'}   |   Gini: {fairness_gini if fairness_gini is not None else 'N/A'}",
        f"Snapshot Hash: {snapshot_hash or 'N/A'}   |   Generated: {datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M UTC')}",
        f"Provenance Flag: {'DEMO DATA / ESTIMATED (not APWRD production telemetry)' if is_demo else 'Verified / Measured Inputs'}",
    ]
    for ln in meta_lines:
        pdf.set_x(pdf.l_margin)
        pdf.multi_cell(0, 5.2, _latin(ln), new_x="LMARGIN", new_y="NEXT")
    pdf.ln(3)

    # Human Approval Ledger
    pdf.set_x(pdf.l_margin)
    pdf.set_font("Helvetica", "B", 10)
    pdf.set_text_color(12, 45, 72)
    pdf.cell(0, 6.5, "Human Approval & Sign-off Chain (Immutable Records)", new_x="LMARGIN", new_y="NEXT")
    pdf.set_font("Helvetica", "", 8.5)
    pdf.set_text_color(30, 45, 60)
    if approvals:
        for idx, ap in enumerate(approvals, start=1):
            pdf.set_x(pdf.l_margin)
            pdf.multi_cell(
                0,
                4.8,
                _latin(
                    f"#{idx} {str(ap.get('decision', '')).upper()} by {ap.get('approver_name', ap.get('approved_by'))} "
                    f"({ap.get('approver_role')}) at {ap.get('decided_at')} | Sig: {str(ap.get('signature_hash', ''))[:18]}...\n"
                    f"    Comment: {ap.get('justification', '')}"
                ),
                new_x="LMARGIN",
                new_y="NEXT",
            )
    else:
        pdf.set_x(pdf.l_margin)
        pdf.cell(0, 5, "No approval signatures recorded yet (Draft / Pending Review).", new_x="LMARGIN", new_y="NEXT")
    pdf.ln(3)

    # Binding Constraints Summary
    if binding_shadows:
        pdf.set_x(pdf.l_margin)
        pdf.set_font("Helvetica", "B", 10)
        pdf.set_text_color(12, 45, 72)
        pdf.cell(0, 6.5, f"Top Binding Constraints & LP Dual Shadow Values ({len(binding_shadows)} shown)", new_x="LMARGIN", new_y="NEXT")
        pdf.set_font("Helvetica", "", 8)
        pdf.set_text_color(40, 55, 70)
        for bs in binding_shadows[:8]:
            pdf.set_x(pdf.l_margin)
            pdf.multi_cell(0, 4.8, _latin(f"- {bs.get('explanation_text', bs.get('constraint_key'))}"), new_x="LMARGIN", new_y="NEXT")
        pdf.ln(3)

    # Village Allocations Table
    pdf.set_font("Helvetica", "B", 10)
    pdf.set_text_color(12, 45, 72)
    pdf.cell(0, 6.5, f"Village Allocation Schedule ({len(villages)} villages)", new_x="LMARGIN", new_y="NEXT")
    pdf.set_fill_color(230, 244, 248)
    pdf.set_font("Helvetica", "B", 8)
    pdf.cell(20, 6, "LGD", border=1, fill=True)
    pdf.cell(52, 6, "Village", border=1, fill=True)
    pdf.cell(18, 6, "Reach", border=1, fill=True)
    pdf.cell(25, 6, "Demand MCM", border=1, align="R", fill=True)
    pdf.cell(25, 6, "Alloc MCM", border=1, align="R", fill=True)
    pdf.cell(25, 6, "Deficit MCM", border=1, align="R", fill=True)
    pdf.cell(25, 6, "Satisfied %", border=1, align="R", fill=True, new_x="LMARGIN", new_y="NEXT")

    pdf.set_font("Helvetica", "", 8)
    for v in villages:
        pdf.cell(20, 5.5, _latin(v.get("village_lgd_code", "")), border=1)
        pdf.cell(52, 5.5, _latin(str(v.get("village_name_en", ""))[:26]), border=1)
        pdf.cell(18, 5.5, _latin(str(v.get("reach_position", "-")).upper()), border=1)
        pdf.cell(25, 5.5, f"{float(v.get('demand_mcm', 0.0)):.4f}", border=1, align="R")
        pdf.cell(25, 5.5, f"{float(v.get('allocated_mcm', 0.0)):.4f}", border=1, align="R")
        pdf.cell(25, 5.5, f"{float(v.get('deficit_mcm', 0.0)):.4f}", border=1, align="R")
        pdf.cell(25, 5.5, f"{float(v.get('satisfaction_pct', 0.0)):.1f}%", border=1, align="R", new_x="LMARGIN", new_y="NEXT")

    return bytes(pdf.output())


def render_tabular_report(
    *,
    template_id: str,
    title: str,
    headers: list[str],
    rows: list[list[Any]],
    metadata: dict[str, Any],
    fmt: str,
) -> tuple[bytes, str, str]:
    """Generate CSV, XLSX, or PDF report bytes + media_type + file extension."""
    ext = fmt.lower()
    is_demo = bool(metadata.get("is_demo", True))

    if ext == "csv":
        buf = io.StringIO()
        writer = csv.writer(buf)
        writer.writerow(["# Q-WATER AP Report", title, f"Template={template_id}", f"Demo={is_demo}", f"Generated={metadata.get('generated_at')}"])
        writer.writerow(["# Notice: Recommendations only. Dam and canal operations remain under authorized human control."])
        writer.writerow(headers)
        for r in rows:
            writer.writerow(["" if x is None else str(x) for x in r])
        return buf.getvalue().encode("utf-8"), "text/csv", "csv"

    if ext == "xlsx":
        wb = Workbook()
        ws = wb.active
        assert ws is not None
        ws.title = template_id[:28]
        ws.append([f"Q-WATER AP - {title}"])
        ws.append(["Notice: Recommendations only. Dam and canal operations remain under authorized human control."])
        ws.append([f"Generated: {metadata.get('generated_at')}", f"Generated By: {metadata.get('generated_by')}", f"Is Demo/Estimated: {is_demo}"])
        ws.append([])
        ws.append(headers)
        hdr_row = ws[5]
        fill = PatternFill(start_color="0F4C5C", end_color="0F4C5C", fill_type="solid")
        font = Font(bold=True, color="FFFFFF")
        for cell in hdr_row:
            cell.fill = fill
            cell.font = font
        for r in rows:
            ws.append(list(r))
        meta_ws = wb.create_sheet("Provenance")
        meta_ws.append(["Key", "Value"])
        for k, v in metadata.items():
            meta_ws.append([str(k), str(v)])
        out = io.BytesIO()
        wb.save(out)
        return out.getvalue(), "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", "xlsx"

    # Default PDF
    pdf = _QWaterPDF(title, is_demo=is_demo)
    pdf.add_page()
    pdf.set_font("Helvetica", "B", 12)
    pdf.cell(0, 7, _latin(title), new_x="LMARGIN", new_y="NEXT")
    pdf.set_font("Helvetica", "", 8.5)
    for k, v in metadata.items():
        pdf.cell(0, 5, _latin(f"{k}: {v}"), new_x="LMARGIN", new_y="NEXT")
    pdf.ln(3)

    n_cols = max(1, len(headers))
    col_w = 190.0 / float(n_cols)
    pdf.set_fill_color(230, 244, 248)
    pdf.set_font("Helvetica", "B", 7.5)
    for h_i, h in enumerate(headers):
        nx = "LMARGIN" if h_i == n_cols - 1 else "RIGHT"
        ny = "NEXT" if h_i == n_cols - 1 else "TOP"
        pdf.cell(col_w, 6, _latin(h[:18]), border=1, fill=True, new_x=nx, new_y=ny)
    pdf.set_font("Helvetica", "", 7.5)
    for row in rows[:200]:
        for c_i, val in enumerate(row[:n_cols]):
            nx = "LMARGIN" if c_i == n_cols - 1 else "RIGHT"
            ny = "NEXT" if c_i == n_cols - 1 else "TOP"
            pdf.cell(col_w, 5.2, _latin(str(val if val is not None else "")[:20]), border=1, new_x=nx, new_y=ny)
    return bytes(pdf.output()), "application/pdf", "pdf"
