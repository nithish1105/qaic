"""Godavari-Krishna inter-basin transfer scenario engine package."""

from app.transfer.constraints import LegalComplianceReport, evaluate_legal_compliance
from app.transfer.engine import (
    create_and_optionally_run_scenario_set,
    evaluate_transfer_family_in_memory,
    run_transfer_scenario_set,
    validate_transfer_precheck,
)
from app.transfer.sensitivity import compute_transfer_sensitivity
from app.transfer.pdf_brief import render_transfer_decision_brief_pdf
from app.transfer.presets import (
    INFLOW_SCENARIO_PRIORS,
    TRANSFER_OBJECTIVE_PRESETS,
    matrix_prior_weight,
    resolve_preset_weights,
)

__all__ = [
    "INFLOW_SCENARIO_PRIORS",
    "LegalComplianceReport",
    "TRANSFER_OBJECTIVE_PRESETS",
    "compute_transfer_sensitivity",
    "create_and_optionally_run_scenario_set",
    "evaluate_legal_compliance",
    "evaluate_transfer_family_in_memory",
    "matrix_prior_weight",
    "render_transfer_decision_brief_pdf",
    "resolve_preset_weights",
    "run_transfer_scenario_set",
    "validate_transfer_precheck",
]
