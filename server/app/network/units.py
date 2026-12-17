"""SI unit conversion utilities for Indian irrigation engineering.

Internal canonical units in Q-WATER AP database:
- Volume: cubic meters (m3) [alongside legacy *_mcm columns where 1 MCM = 1e6 m3]
- Flow rate: cubic meters per second (m3/s)
- Area: hectares (ha)
"""

from __future__ import annotations

CUBIC_FEET_TO_M3: float = 0.3048**3  # 0.028316846592 m3
TMC_TO_M3: float = 1_000_000_000.0 * CUBIC_FEET_TO_M3  # 28,316,846.592 m3
MCM_TO_M3: float = 1_000_000.0
ACRE_FOOT_TO_M3: float = 43_560.0 * CUBIC_FEET_TO_M3  # 1,233.48183754752 m3
ACRE_TO_HECTARES: float = 0.40468564224


def tmc_to_m3(tmc: float) -> float:
    """Convert Thousand Million Cubic Feet (TMC) to SI cubic meters (m3)."""
    return tmc * TMC_TO_M3


def m3_to_tmc(m3: float) -> float:
    """Convert SI cubic meters (m3) to TMC."""
    return m3 / TMC_TO_M3


def tmc_to_mcm(tmc: float) -> float:
    """Convert TMC to Million Cubic Meters (MCM)."""
    return tmc_to_m3(tmc) / MCM_TO_M3


def mcm_to_tmc(mcm: float) -> float:
    """Convert Million Cubic Meters (MCM) to TMC."""
    return m3_to_tmc(mcm * MCM_TO_M3)


def mcm_to_m3(mcm: float) -> float:
    """Convert Million Cubic Meters (MCM) to SI m3."""
    return mcm * MCM_TO_M3


def m3_to_mcm(m3: float) -> float:
    """Convert SI m3 to Million Cubic Meters (MCM)."""
    return m3 / MCM_TO_M3


def cusecs_to_m3s(cusecs: float) -> float:
    """Convert cubic feet per second (cusecs) to SI m3/s."""
    return cusecs * CUBIC_FEET_TO_M3


def m3s_to_cusecs(m3s: float) -> float:
    """Convert SI m3/s to cubic feet per second (cusecs)."""
    return m3s / CUBIC_FEET_TO_M3


def acre_feet_to_m3(acre_feet: float) -> float:
    """Convert acre-feet to SI cubic meters (m3)."""
    return acre_feet * ACRE_FOOT_TO_M3


def m3_to_acre_feet(m3: float) -> float:
    """Convert SI cubic meters (m3) to acre-feet."""
    return m3 / ACRE_FOOT_TO_M3


def acres_to_hectares(acres: float) -> float:
    """Convert acres to SI hectares (ha)."""
    return acres * ACRE_TO_HECTARES


def hectares_to_acres(hectares: float) -> float:
    """Convert SI hectares (ha) to acres."""
    return hectares / ACRE_TO_HECTARES


def convert_volume_to_m3(value: float, unit: str) -> float:
    """Normalize volume unit ('m3', 'mcm', 'tmc', 'acre_feet') into SI m3."""
    norm = unit.strip().lower()
    if norm in {"m3", "cubic_meters"}:
        return value
    if norm == "mcm":
        return mcm_to_m3(value)
    if norm == "tmc":
        return tmc_to_m3(value)
    if norm in {"acre_feet", "acre-feet", "af"}:
        return acre_feet_to_m3(value)
    raise ValueError(f"Unsupported volume unit: {unit}")


def convert_flow_to_m3s(value: float, unit: str) -> float:
    """Normalize flow rate unit ('m3/s', 'cumecs', 'cusecs') into SI m3/s."""
    norm = unit.strip().lower()
    if norm in {"m3/s", "m3s", "cumecs"}:
        return value
    if norm in {"cusecs", "cfs"}:
        return cusecs_to_m3s(value)
    raise ValueError(f"Unsupported flow unit: {unit}")
