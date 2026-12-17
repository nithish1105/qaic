from math import exp, log
from .demo_data import CROP_KC


def fao56_reference_et0(tmean_c: float, net_radiation_mj_m2_day: float, wind_2m_m_s: float,
                         vapor_pressure_deficit_kpa: float, delta_kpa_c: float,
                         gamma_kpa_c: float, soil_heat_flux_mj_m2_day: float = 0.0) -> float:
    """Daily FAO-56 Penman–Monteith ET0 (mm/day); inputs must be measured or sourced."""
    numerator = (0.408 * delta_kpa_c * (net_radiation_mj_m2_day - soil_heat_flux_mj_m2_day)
                 + gamma_kpa_c * (900.0 / (tmean_c + 273.0)) * wind_2m_m_s * vapor_pressure_deficit_kpa)
    denominator = delta_kpa_c + gamma_kpa_c * (1.0 + 0.34 * wind_2m_m_s)
    if denominator <= 0 or tmean_c <= -273:
        raise ValueError("Meteorological inputs produce an invalid FAO-56 denominator")
    return max(0.0, numerator / denominator)


def effective_rainfall_fao_monthly(rainfall_mm: float) -> float:
    """FAO training manual monthly empirical estimate; calibrated alternatives are preferred."""
    if rainfall_mm < 0:
        raise ValueError("Rainfall cannot be negative")
    if rainfall_mm <= 75:
        return max(0.0, 0.6 * rainfall_mm - 10.0)
    return max(0.0, 0.8 * rainfall_mm - 25.0)


def crop_demand(area_ha: float, crop: str, stage: str, et0_mm_day: float, days: int,
                rainfall_mm: float, efficiency: float = 0.65, effective_rain_mm: float | None = None,
                kc_override: float | None = None) -> dict:
    crop_key = crop.lower()
    if crop_key not in CROP_KC:
        raise ValueError(f"Unsupported crop '{crop}'. Configure crop coefficients before use.")
    if kc_override is None and stage not in CROP_KC[crop_key]:
        raise ValueError(f"Unsupported stage '{stage}' for {crop}")
    if area_ha <= 0 or et0_mm_day < 0 or days <= 0 or not 0 < efficiency <= 1:
        raise ValueError("Area, ET0, period, and irrigation efficiency are outside valid ranges")
    kc = kc_override if kc_override is not None else CROP_KC[crop_key][stage]
    if not 0 <= kc <= 2.5:
        raise ValueError("Crop coefficient must be between 0 and 2.5")
    etc_mm = kc * et0_mm_day * days
    if effective_rain_mm is not None and effective_rain_mm > rainfall_mm:
        raise ValueError("Effective rainfall cannot exceed total rainfall")
    if effective_rain_mm is None and not 28 <= days <= 31:
        raise ValueError("The built-in FAO empirical estimate is monthly; provide a period-specific effective_rain_mm for non-monthly periods")
    pe_mm = min(etc_mm, effective_rain_mm if effective_rain_mm is not None else effective_rainfall_fao_monthly(rainfall_mm))
    net_mm = max(0.0, etc_mm - pe_mm)
    gross_mm = net_mm / efficiency
    volume_m3 = gross_mm * area_ha * 10.0  # 1 mm over 1 ha = 10 m³
    return {
        "crop": crop_key, "growth_stage": stage, "kc": kc, "et0_mm_day": et0_mm_day,
        "etc_mm_period": etc_mm, "effective_rain_mm": pe_mm, "net_irrigation_mm": net_mm,
        "gross_irrigation_mm": gross_mm, "irrigation_efficiency": efficiency,
        "area_ha": area_ha, "demand_m3": volume_m3, "demand_mcm": volume_m3 / 1_000_000,
        "assumptions": ["FAO-56 single crop coefficient method", "FAO monthly effective-rainfall estimate unless an override is supplied",
                        "No capillary rise, soil-water storage change, or leaching requirement modeled"],
    }
