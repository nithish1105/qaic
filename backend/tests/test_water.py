import pytest
from app.water import crop_demand, effective_rainfall_fao_monthly, fao56_reference_et0


def test_fao56_et0_is_positive_for_valid_weather():
    value = fao56_reference_et0(25, 15, 2, 1.2, 0.19, 0.066)
    assert value > 0
    assert value < 20


def test_effective_rainfall_monthly_examples_are_nonnegative():
    assert effective_rainfall_fao_monthly(35) == pytest.approx(11)
    assert effective_rainfall_fao_monthly(5) == 0
    with pytest.raises(ValueError):
        effective_rainfall_fao_monthly(-1)


def test_crop_demand_uses_consistent_depth_to_volume_conversion():
    result = crop_demand(10, "rice", "mid_season", 5, 30, 60, 0.5)
    assert result["etc_mm_period"] == pytest.approx(180)
    assert result["demand_m3"] == pytest.approx(result["gross_irrigation_mm"] * 100)
    assert result["demand_mcm"] == pytest.approx(result["demand_m3"] / 1_000_000)


def test_non_monthly_period_requires_effective_rainfall():
    with pytest.raises(ValueError, match="monthly"):
        crop_demand(10, "maize", "initial", 5, 14, 30)
    with pytest.raises(ValueError, match="cannot exceed"):
        crop_demand(10, "maize", "initial", 5, 14, 30, effective_rain_mm=31)
