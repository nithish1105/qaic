"""Hydrogeological analytics, Kriging/IDW interpolation, recharge estimation, and farmer plain-language summaries."""

from app.groundwater.analytics import (
    classify_groundwater_stress,
    compute_mann_kendall_and_ols,
    compute_wtf_recharge,
    estimate_groundwater_recharge,
    get_allocation_feedback_loop,
    get_farmer_groundwater_and_soil_cards,
    get_groundwater_trends,
    get_level_change_surface,
    get_station_series,
)

__all__ = [
    "classify_groundwater_stress",
    "compute_mann_kendall_and_ols",
    "compute_wtf_recharge",
    "estimate_groundwater_recharge",
    "get_allocation_feedback_loop",
    "get_farmer_groundwater_and_soil_cards",
    "get_groundwater_trends",
    "get_level_change_surface",
    "get_station_series",
]
