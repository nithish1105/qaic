"""Transfer objective presets, policy weight disclosures, and 3x3 inflow probability priors."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from app.optimizer.types import OptimizerWeights

INFLOW_SCENARIO_PRIORS: dict[str, float] = {
    "dry": 0.25,
    "normal": 0.50,
    "wet": 0.25,
}

POLICY_DISCLOSURE = (
    "Weight selection is a policy judgment, not an engineering constant. "
    "Officials should compare scenarios across multiple presets and inspect paired basin deltas."
)


@dataclass(frozen=True)
class TransferObjectivePreset:
    key: str
    label: str
    description: str
    weights: OptimizerWeights


TRANSFER_OBJECTIVE_PRESETS: dict[str, TransferObjectivePreset] = {
    "balanced": TransferObjectivePreset(
        key="balanced",
        label="Balanced Dual-Basin Policy",
        description="Treats Godavari source-basin carry-over security and Krishna shortage relief equally while penalizing conveyance loss.",
        weights=OptimizerWeights(
            deficit=1.0,
            fairness=0.40,
            loss=0.10,
            storage=0.05,
            transfer=0.12,
            protect_godavari=0.45,
            energy=0.05,
            future_storage_godavari=0.18,
            future_storage_krishna=0.15,
        ),
    ),
    "protect_source_basin": TransferObjectivePreset(
        key="protect_source_basin",
        label="Protect Source Basin (Godavari First)",
        description="Prioritizes maximum Godavari carry-over reserve and delta security; diverts water only from clear surplus.",
        weights=OptimizerWeights(
            deficit=0.80,
            fairness=0.35,
            loss=0.15,
            storage=0.10,
            transfer=0.25,
            protect_godavari=1.25,
            energy=0.10,
            future_storage_godavari=0.55,
            future_storage_krishna=0.15,
        ),
    ),
    "maximize_shortage_relief": TransferObjectivePreset(
        key="maximize_shortage_relief",
        label="Maximize Shortage Relief (Krishna Drought)",
        description="Emphasizes closing Krishna drinking, tail-end reach, and agricultural deficits within hard legal and donor limits.",
        weights=OptimizerWeights(
            deficit=1.60,
            fairness=0.55,
            loss=0.06,
            storage=0.04,
            transfer=0.04,
            protect_godavari=0.25,
            energy=0.02,
            future_storage_godavari=0.10,
            future_storage_krishna=0.10,
        ),
    ),
    "low_transfer_cost": TransferObjectivePreset(
        key="low_transfer_cost",
        label="Low Transfer Volume, Loss & Energy Cost",
        description="Minimizes lift-pumping volume, MWh energy consumption, and link evaporation/seepage losses.",
        weights=OptimizerWeights(
            deficit=0.95,
            fairness=0.35,
            loss=0.25,
            storage=0.08,
            transfer=0.45,
            protect_godavari=0.45,
            energy=0.25,
            future_storage_godavari=0.20,
            future_storage_krishna=0.15,
        ),
    ),
}


def resolve_preset_weights(
    preset: str,
    custom_weights: dict[str, Any] | None = None,
) -> tuple[OptimizerWeights, dict[str, Any]]:
    """Resolve preset or custom policy weights along with transparency metadata."""
    base = TRANSFER_OBJECTIVE_PRESETS.get(preset, TRANSFER_OBJECTIVE_PRESETS["balanced"]).weights
    if preset != "custom" or not custom_weights:
        return base, {
            "preset": preset if preset in TRANSFER_OBJECTIVE_PRESETS else "balanced",
            "policy_disclosure": POLICY_DISCLOSURE,
            **base.__dict__,
        }

    w = OptimizerWeights(
        deficit=float(custom_weights.get("deficit", base.deficit)),
        fairness=float(custom_weights.get("fairness", base.fairness)),
        loss=float(custom_weights.get("loss", base.loss)),
        storage=float(custom_weights.get("storage", base.storage)),
        transfer=float(custom_weights.get("transfer", base.transfer)),
        protect_godavari=float(custom_weights.get("protect_godavari", base.protect_godavari)),
        energy=float(custom_weights.get("energy", base.energy)),
        future_storage_godavari=float(custom_weights.get("future_storage_godavari", base.future_storage_godavari)),
        future_storage_krishna=float(custom_weights.get("future_storage_krishna", base.future_storage_krishna)),
    )
    return w, {
        "preset": "custom",
        "policy_disclosure": POLICY_DISCLOSURE,
        **w.__dict__,
    }


def matrix_prior_weight(godavari_sc: str, krishna_sc: str) -> float:
    """Joint independent inflow probability weight across the 3x3 hydrological matrix."""
    return round(
        INFLOW_SCENARIO_PRIORS.get(godavari_sc, 0.25)
        * INFLOW_SCENARIO_PRIORS.get(krishna_sc, 0.25),
        6,
    )
