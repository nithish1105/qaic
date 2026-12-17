"""Physics-based FAO-56 crop evapotranspiration, effective rainfall, and net/gross irrigation demand.

References:
- Allen, R. G., Pereira, L. S., Raes, D., & Smith, M. (1998). Crop evapotranspiration:
  Guidelines for computing crop water requirements. FAO Irrigation and Drainage Paper 56.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from datetime import date
from typing import Any, Literal

ET0Method = Literal["penman_monteith", "hargreaves_samani"]
EffectiveRainMethod = Literal["usda_scs", "fixed_percentage"]

STEFAN_BOLTZMANN_MJ = 4.903e-9  # MJ K^-4 m^-2 day^-1
SOLAR_CONSTANT_GSC = 0.0820  # MJ m^-2 min^-1


@dataclass(frozen=True)
class WeatherDayInput:
    """Daily meteorology required for ET0 calculation (FAO-56 Table 2 / Eq. 6)."""

    obs_date: date
    temp_min_c: float
    temp_max_c: float
    humidity_pct: float | None = None
    humidity_min_pct: float | None = None
    humidity_max_pct: float | None = None
    wind_speed_ms: float | None = None
    solar_radiation_mj_m2: float | None = None
    sunshine_hours: float | None = None
    latitude_deg: float = 16.5
    elevation_m: float = 18.0
    wind_height_m: float = 2.0


@dataclass(frozen=True)
class ET0Result:
    """Computed daily reference evapotranspiration with method provenance and intermediates."""

    et0_mm_day: float
    method: ET0Method
    confidence: str  # "high" | "low_temp_only"
    intermediates: dict[str, float] = field(default_factory=dict)


@dataclass(frozen=True)
class CropStageProfile:
    """FAO-56 four-stage piecewise crop coefficient profile."""

    crop_code: str
    kc_ini: float
    kc_mid: float
    kc_end: float
    l_ini: int
    l_dev: int
    l_mid: int
    l_late: int
    max_height_m: float = 1.0
    default_efficiency: float = 0.60
    is_paddy: bool = False
    puddling_mm: float = 0.0
    percolation_mm_day: float = 0.0


def saturation_vapour_pressure_kpa(temp_c: float) -> float:
    """FAO-56 Eq. 11: saturation vapour pressure e0(T) in kPa."""
    return 0.6108 * math.exp((17.27 * temp_c) / (temp_c + 237.3))


def slope_vapour_pressure_curve(temp_mean_c: float) -> float:
    """FAO-56 Eq. 13: slope of saturation vapour pressure curve Delta [kPa C^-1]."""
    e0 = saturation_vapour_pressure_kpa(temp_mean_c)
    return (4098.0 * e0) / ((temp_mean_c + 237.3) ** 2)


def atmospheric_pressure_kpa(elevation_m: float) -> float:
    """FAO-56 Eq. 7: atmospheric pressure P [kPa] at elevation z [m]."""
    return float(101.3 * (((293.0 - 0.0065 * elevation_m) / 293.0) ** 5.26))


def psychrometric_constant_kpa(elevation_m: float) -> float:
    """FAO-56 Eq. 8: psychrometric constant gamma [kPa C^-1]."""
    return 0.000665 * atmospheric_pressure_kpa(elevation_m)


def wind_speed_at_2m(wind_speed_ms: float, measurement_height_m: float = 2.0) -> float:
    """FAO-56 Eq. 47: logarithmic wind profile adjustment to standard 2 m height."""
    if abs(measurement_height_m - 2.0) < 1e-6 or measurement_height_m <= 0.1:
        return max(0.0, wind_speed_ms)
    denom = math.log(67.8 * measurement_height_m - 5.42)
    return max(0.0, wind_speed_ms * (4.87 / denom))


def extraterrestrial_radiation_ra(obs_date: date, latitude_deg: float) -> tuple[float, float]:
    """FAO-56 Eq. 21-25, 34: extraterrestrial radiation Ra [MJ m^-2 day^-1] and daylight hours N."""
    doy = obs_date.timetuple().tm_yday
    lat_rad = math.radians(latitude_deg)
    dr = 1.0 + 0.033 * math.cos((2.0 * math.pi / 365.0) * doy)
    decl = 0.409 * math.sin((2.0 * math.pi / 365.0) * doy - 1.39)
    cos_ws = max(-1.0, min(1.0, -math.tan(lat_rad) * math.tan(decl)))
    ws = math.acos(cos_ws)
    ra = (
        (24.0 * 60.0 / math.pi)
        * SOLAR_CONSTANT_GSC
        * dr
        * (ws * math.sin(lat_rad) * math.sin(decl) + math.cos(lat_rad) * math.cos(decl) * math.sin(ws))
    )
    daylight_hours = (24.0 / math.pi) * ws
    return max(0.0, ra), daylight_hours


def compute_et0_penman_monteith(inp: WeatherDayInput) -> ET0Result:
    """FAO-56 Eq. 6 daily Penman-Monteith reference evapotranspiration [mm/day].

    Falls back automatically to Hargreaves-Samani (flagged low_temp_only) if humidity or wind
    is missing and solar estimation isn't complete.
    """
    if inp.wind_speed_ms is None or (
        inp.humidity_pct is None and (inp.humidity_min_pct is None or inp.humidity_max_pct is None)
    ):
        return compute_et0_hargreaves_samani(inp)

    t_mean = (inp.temp_min_c + inp.temp_max_c) / 2.0
    e_tmax = saturation_vapour_pressure_kpa(inp.temp_max_c)
    e_tmin = saturation_vapour_pressure_kpa(inp.temp_min_c)
    es = (e_tmax + e_tmin) / 2.0

    if inp.humidity_min_pct is not None and inp.humidity_max_pct is not None:
        # FAO-56 Eq. 17
        ea = (e_tmin * (inp.humidity_max_pct / 100.0) + e_tmax * (inp.humidity_min_pct / 100.0)) / 2.0
    else:
        assert inp.humidity_pct is not None
        # FAO-56 Eq. 19
        ea = es * (inp.humidity_pct / 100.0)

    ea = max(0.0, min(ea, es))
    delta = slope_vapour_pressure_curve(t_mean)
    gamma = psychrometric_constant_kpa(inp.elevation_m)
    u2 = wind_speed_at_2m(inp.wind_speed_ms, inp.wind_height_m)

    ra, daylight_n = extraterrestrial_radiation_ra(inp.obs_date, inp.latitude_deg)
    rso = (0.75 + 2.0e-5 * inp.elevation_m) * ra

    if inp.solar_radiation_mj_m2 is not None:
        rs = inp.solar_radiation_mj_m2
    elif inp.sunshine_hours is not None and daylight_n > 0:
        # Angstrom formula (FAO-56 Eq. 35, as=0.25, bs=0.50)
        rs = (0.25 + 0.50 * min(1.0, max(0.0, inp.sunshine_hours / daylight_n))) * ra
    else:
        # Hargreaves radiation estimate (FAO-56 Eq. 50, kRs=0.16 interior)
        rs = 0.16 * math.sqrt(max(0.0, inp.temp_max_c - inp.temp_min_c)) * ra

    rs = max(0.0, min(rs, rso if rso > 0 else rs))
    rns = (1.0 - 0.23) * rs  # albedo alpha = 0.23 (FAO-56 Eq. 38)

    tmax_k4 = (inp.temp_max_c + 273.16) ** 4
    tmin_k4 = (inp.temp_min_c + 273.16) ** 4
    cloud_factor = max(0.05, 1.35 * (rs / max(rso, 1e-6)) - 0.35)
    rnl = STEFAN_BOLTZMANN_MJ * ((tmax_k4 + tmin_k4) / 2.0) * (0.34 - 0.14 * math.sqrt(ea)) * cloud_factor
    rn = rns - rnl
    g = 0.0  # Daily timestep soil heat flux assumed negligible (FAO-56 Eq. 42)

    numerator = 0.408 * delta * (rn - g) + gamma * (900.0 / (t_mean + 273.0)) * u2 * (es - ea)
    denominator = delta + gamma * (1.0 + 0.34 * u2)
    et0 = max(0.0, numerator / max(denominator, 1e-6))

    return ET0Result(
        et0_mm_day=round(et0, 4),
        method="penman_monteith",
        confidence="high",
        intermediates={
            "t_mean_c": round(t_mean, 3),
            "es_kpa": round(es, 4),
            "ea_kpa": round(ea, 4),
            "delta_kpa_c": round(delta, 4),
            "gamma_kpa_c": round(gamma, 5),
            "u2_ms": round(u2, 3),
            "ra_mj_m2_d": round(ra, 3),
            "rs_mj_m2_d": round(rs, 3),
            "rso_mj_m2_d": round(rso, 3),
            "rns_mj_m2_d": round(rns, 3),
            "rnl_mj_m2_d": round(rnl, 3),
            "rn_mj_m2_d": round(rn, 3),
        },
    )


def compute_et0_hargreaves_samani(inp: WeatherDayInput) -> ET0Result:
    """FAO-56 Eq. 52 Hargreaves-Samani temperature-only ET0 fallback (lower confidence)."""
    t_mean = (inp.temp_min_c + inp.temp_max_c) / 2.0
    ra, _ = extraterrestrial_radiation_ra(inp.obs_date, inp.latitude_deg)
    dt = max(0.0, inp.temp_max_c - inp.temp_min_c)
    et0 = max(0.0, 0.408 * 0.0023 * (t_mean + 17.8) * math.sqrt(dt) * ra)
    return ET0Result(
        et0_mm_day=round(et0, 4),
        method="hargreaves_samani",
        confidence="low_temp_only",
        intermediates={
            "t_mean_c": round(t_mean, 3),
            "delta_t_c": round(dt, 3),
            "ra_mj_m2_d": round(ra, 3),
        },
    )


def adjust_kc_for_climate(
    base_kc: float,
    *,
    u2_ms: float = 2.0,
    rh_min_pct: float = 45.0,
    crop_height_m: float = 1.0,
    apply_adjustment: bool = True,
) -> float:
    """FAO-56 Eq. 62 / Eq. 65 local wind speed & RHmin climate adjustment for Kc_mid & Kc_end >= 0.45."""
    if not apply_adjustment:
        return round(base_kc, 4)
    if abs(u2_ms - 2.0) < 0.05 and abs(rh_min_pct - 45.0) < 1.0:
        return round(base_kc, 4)
    u2_clamped = max(1.0, min(6.0, u2_ms))
    rh_clamped = max(20.0, min(80.0, rh_min_pct))
    h_clamped = max(0.1, min(10.0, crop_height_m))
    delta = (0.04 * (u2_clamped - 2.0) - 0.004 * (rh_clamped - 45.0)) * ((h_clamped / 3.0) ** 0.3)
    return round(float(max(0.15, base_kc + delta)), 4)


def compute_stage_kc_for_day(
    profile: CropStageProfile,
    *,
    day_since_sowing: int,
    u2_ms: float = 2.0,
    rh_min_pct: float = 45.0,
) -> tuple[str, float, float]:
    """Compute crop growth stage name, climate-adjusted Kc, and unadjusted base Kc for a given crop day."""
    kc_mid_adj = adjust_kc_for_climate(
        profile.kc_mid,
        u2_ms=u2_ms,
        rh_min_pct=rh_min_pct,
        crop_height_m=profile.max_height_m,
        apply_adjustment=True,
    )
    kc_end_adj = adjust_kc_for_climate(
        profile.kc_end,
        u2_ms=u2_ms,
        rh_min_pct=rh_min_pct,
        crop_height_m=profile.max_height_m,
        apply_adjustment=profile.kc_end >= 0.45,
    )

    d = max(0, day_since_sowing)
    b1 = profile.l_ini
    b2 = b1 + profile.l_dev
    b3 = b2 + profile.l_mid
    b4 = b3 + profile.l_late

    if d < b1:
        return "initial", round(profile.kc_ini, 4), round(profile.kc_ini, 4)
    if d < b2:
        frac = (d - b1) / max(1, profile.l_dev)
        kc_b = profile.kc_ini + (profile.kc_mid - profile.kc_ini) * frac
        kc_a = profile.kc_ini + (kc_mid_adj - profile.kc_ini) * frac
        return "development", round(kc_a, 4), round(kc_b, 4)
    if d < b3:
        return "mid", round(kc_mid_adj, 4), round(profile.kc_mid, 4)
    frac_l = min(1.0, (d - b3) / max(1, profile.l_late))
    if d <= b4:
        kc_b = profile.kc_mid + (profile.kc_end - profile.kc_mid) * frac_l
        kc_a = kc_mid_adj + (kc_end_adj - kc_mid_adj) * frac_l
        return "late", round(kc_a, 4), round(kc_b, 4)
    return "late", round(kc_end_adj, 4), round(profile.kc_end, 4)


def effective_rainfall_usda_scs(rain_mm: float, *, period_days: int = 30) -> float:
    """USDA Soil Conservation Service effective rainfall method [mm/period].

    Normalized cleanly from period_days to monthly rate P_mo (days/30.4), evaluated via
    Pe_mo = P_mo*(125 - 0.2*P_mo)/125 for P_mo <= 250 else 125 + 0.1*P_mo, and scaled back.
    """
    if rain_mm <= 0.0 or period_days <= 0:
        return 0.0
    scale = 30.4 / float(period_days)
    p_mo = rain_mm * scale
    if p_mo <= 250.0:
        pe_mo = p_mo * (125.0 - 0.2 * p_mo) / 125.0
    else:
        pe_mo = 125.0 + 0.1 * p_mo
    pe_period = pe_mo / scale
    return round(max(0.0, min(rain_mm, pe_period)), 4)


def effective_rainfall_fixed_percentage(
    rain_mm: float,
    *,
    fraction: float = 0.70,
    threshold_mm: float = 5.0,
) -> float:
    """Simple fixed-percentage effective rainfall after initial runoff/interception threshold."""
    if rain_mm <= threshold_mm:
        return 0.0
    pe = (rain_mm - threshold_mm) * max(0.0, min(1.0, fraction))
    return round(max(0.0, min(rain_mm, pe)), 4)


def compute_effective_rainfall(
    rain_mm: float,
    *,
    method: EffectiveRainMethod = "usda_scs",
    period_days: int = 7,
    fixed_fraction: float = 0.70,
    fixed_threshold_mm: float = 5.0,
) -> float:
    """Dispatch effective rainfall calculation using the selected physical method."""
    if method == "usda_scs":
        return effective_rainfall_usda_scs(rain_mm, period_days=period_days)
    if method == "fixed_percentage":
        return effective_rainfall_fixed_percentage(
            rain_mm,
            fraction=fixed_fraction,
            threshold_mm=fixed_threshold_mm,
        )
    raise ValueError(f"Unsupported effective rainfall method: {method}")


@dataclass(frozen=True)
class CropPeriodDemand:
    """Single-crop demand breakdown for one weekly or monthly period."""

    crop_code: str
    crop_name_en: str
    stage: str
    kc_base: float
    kc_adjusted: float
    area_ha: float
    et0_mm: float
    etc_mm: float
    effective_rain_mm: float
    paddy_special_mm: float
    net_irrigation_mm: float
    field_efficiency: float
    gross_field_mm: float
    field_volume_m3: float
    at_source_volume_m3: float
    delivery_loss_factor: float

    def to_dict(self) -> dict[str, Any]:
        return {
            "crop_code": self.crop_code,
            "crop_name_en": self.crop_name_en,
            "stage": self.stage,
            "kc_base": self.kc_base,
            "kc_adjusted": self.kc_adjusted,
            "area_ha": round(self.area_ha, 2),
            "et0_mm": round(self.et0_mm, 2),
            "etc_mm": round(self.etc_mm, 2),
            "effective_rain_mm": round(self.effective_rain_mm, 2),
            "paddy_special_mm": round(self.paddy_special_mm, 2),
            "net_irrigation_mm": round(self.net_irrigation_mm, 2),
            "field_efficiency": round(self.field_efficiency, 3),
            "gross_field_mm": round(self.gross_field_mm, 2),
            "field_volume_m3": round(self.field_volume_m3, 1),
            "at_source_volume_m3": round(self.at_source_volume_m3, 1),
            "delivery_loss_factor": round(self.delivery_loss_factor, 4),
        }


def compute_crop_period_demand(
    *,
    profile: CropStageProfile,
    crop_name_en: str,
    area_ha: float,
    et0_mm_day: float,
    period_days: int,
    period_index: int,
    rain_mm: float,
    day_since_sowing: int,
    u2_ms: float = 2.0,
    rh_min_pct: float = 45.0,
    eff_rain_method: EffectiveRainMethod = "usda_scs",
    delivery_fraction: float = 1.0,
) -> CropPeriodDemand:
    """Compute FAO-56 ETc, effective rain, net/paddy NIR, gross field requirement & at-source volume.

    Unit bridge: 1 mm water depth over 1 hectare (10,000 m2 * 0.001 m) = 10 m3.
    """
    stage, kc_adj, kc_base = compute_stage_kc_for_day(
        profile,
        day_since_sowing=day_since_sowing,
        u2_ms=u2_ms,
        rh_min_pct=rh_min_pct,
    )
    et0_period_mm = max(0.0, et0_mm_day) * period_days
    etc_mm = kc_adj * et0_period_mm
    pe_mm = compute_effective_rainfall(rain_mm, method=eff_rain_method, period_days=period_days)

    paddy_special = 0.0
    if profile.is_paddy:
        # Apply puddling / land-prep requirement during initial 2 weeks, plus ongoing percolation while flooded
        if day_since_sowing < 14 and period_index <= 2:
            paddy_special += profile.puddling_mm / (2.0 if period_days <= 8 else 1.0)
        if stage in {"initial", "development", "mid"}:
            paddy_special += profile.percolation_mm_day * period_days

    net_mm = max(0.0, etc_mm - pe_mm) + paddy_special
    eff = max(0.25, min(0.98, profile.default_efficiency))
    gross_mm = net_mm / eff

    # 1 mm * 1 ha = 10 m3
    field_vol_m3 = gross_mm * 10.0 * max(0.0, area_ha)
    safe_delivery = max(0.25, min(1.0, delivery_fraction))
    loss_factor = 1.0 / safe_delivery
    source_vol_m3 = field_vol_m3 * loss_factor

    return CropPeriodDemand(
        crop_code=profile.crop_code,
        crop_name_en=crop_name_en,
        stage=stage,
        kc_base=kc_base,
        kc_adjusted=kc_adj,
        area_ha=area_ha,
        et0_mm=round(et0_period_mm, 3),
        etc_mm=round(etc_mm, 3),
        effective_rain_mm=round(pe_mm, 3),
        paddy_special_mm=round(paddy_special, 3),
        net_irrigation_mm=round(net_mm, 3),
        field_efficiency=eff,
        gross_field_mm=round(gross_mm, 3),
        field_volume_m3=round(field_vol_m3, 2),
        at_source_volume_m3=round(source_vol_m3, 2),
        delivery_loss_factor=round(loss_factor, 4),
    )
