"""Unit & physics tests: FAO-56 worked examples, Kc adjustment, effective rain, network losses, and 2-village hand check."""

from __future__ import annotations

from datetime import date, datetime, timezone

import pytest
from sqlalchemy import select

from app.demand.demo_seed import seed_demo_demand
from app.demand.fao56 import (
    CropStageProfile,
    WeatherDayInput,
    adjust_kc_for_climate,
    compute_crop_period_demand,
    compute_et0_hargreaves_samani,
    compute_et0_penman_monteith,
    compute_stage_kc_for_day,
    effective_rainfall_fixed_percentage,
    effective_rainfall_usda_scs,
)
from app.models.demand import VillageDemandPeriod
from app.models.regions import Village
from app.network.demo_generator import seed_demo_network


def test_fao56_worked_example_uccle_and_hargreaves_fallback() -> None:
    """Verify FAO-56 Example 17 (Uccle, Belgium, July 6, DOY 187) matches published ET0 = 3.9 mm/day."""
    res = compute_et0_penman_monteith(
        WeatherDayInput(
            obs_date=date(1998, 7, 6),  # DOY 187
            temp_min_c=12.3,
            temp_max_c=21.5,
            humidity_min_pct=63.0,
            humidity_max_pct=84.0,
            wind_speed_ms=2.078,  # already converted from 2.78 m/s at 10m in Box 11/Ex 17
            solar_radiation_mj_m2=22.07,
            latitude_deg=50.80,
            elevation_m=100.0,
            wind_height_m=2.0,
        )
    )
    assert res.method == "penman_monteith"
    assert res.confidence == "high"
    # FAO-56 Example 17 published result is 3.9 mm/day
    assert abs(res.et0_mm_day - 3.9) < 0.15
    assert abs(res.intermediates["ra_mj_m2_d"] - 41.1) < 0.8
    assert abs(res.intermediates["es_kpa"] - 1.997) < 0.05

    # Missing wind & humidity forces transparent Hargreaves-Samani fallback
    hg = compute_et0_penman_monteith(
        WeatherDayInput(
            obs_date=date(2025, 7, 15),
            temp_min_c=25.0,
            temp_max_c=34.0,
            latitude_deg=16.5,
        )
    )
    assert hg.method == "hargreaves_samani"
    assert hg.confidence == "low_temp_only"
    assert hg.et0_mm_day == compute_et0_hargreaves_samani(
        WeatherDayInput(obs_date=date(2025, 7, 15), temp_min_c=25.0, temp_max_c=34.0, latitude_deg=16.5)
    ).et0_mm_day
    assert 4.0 < hg.et0_mm_day < 7.5


def test_fao56_stage_kc_curve_and_climate_adjustment() -> None:
    profile = CropStageProfile(
        crop_code="COTTON",
        kc_ini=0.35,
        kc_mid=1.15,
        kc_end=0.60,
        l_ini=30,
        l_dev=50,
        l_mid=55,
        l_late=45,
        max_height_m=1.4,
    )
    st_i, kc_i, _ = compute_stage_kc_for_day(profile, day_since_sowing=10)
    assert st_i == "initial"
    assert kc_i == pytest.approx(0.35, abs=1e-4)

    st_d, kc_d, kc_b = compute_stage_kc_for_day(profile, day_since_sowing=55)
    assert st_d == "development"
    assert kc_b == pytest.approx(0.35 + (1.15 - 0.35) * (25.0 / 50.0), abs=1e-3)

    # Low RHmin (30%) and windy (4 m/s) increases Kc_mid via FAO-56 Eq. 62
    adj = adjust_kc_for_climate(1.15, u2_ms=4.0, rh_min_pct=30.0, crop_height_m=1.4)
    expected = 1.15 + (0.04 * (4.0 - 2.0) - 0.004 * (30.0 - 45.0)) * ((1.4 / 3.0) ** 0.3)
    assert adj == pytest.approx(expected, abs=1e-4)


def test_effective_rainfall_and_gross_requirement_with_network_loss() -> None:
    # USDA SCS: P_mo <= 250 vs > 250
    pe_low = effective_rainfall_usda_scs(100.0, period_days=30)
    assert pe_low == pytest.approx(100.0 * (30.4 / 30.0) * (125.0 - 0.2 * 100.0 * (30.4 / 30.0)) / 125.0 / (30.4 / 30.0), abs=0.05)
    assert 80.0 < pe_low < 85.0

    pe_high = effective_rainfall_usda_scs(320.0, period_days=30)
    assert pe_high < 160.0

    # Fixed percentage with 5 mm threshold and 70% effectiveness
    assert effective_rainfall_fixed_percentage(4.0) == 0.0
    assert effective_rainfall_fixed_percentage(25.0, fraction=0.70, threshold_mm=5.0) == pytest.approx(14.0)

    # Gross field and conveyance loss grossing up
    paddy = CropStageProfile(
        crop_code="PADDY_KHARIF",
        kc_ini=1.05,
        kc_mid=1.20,
        kc_end=0.75,
        l_ini=30,
        l_dev=30,
        l_mid=45,
        l_late=25,
        max_height_m=1.0,
        default_efficiency=0.45,
        is_paddy=True,
        puddling_mm=150.0,
        percolation_mm_day=2.5,
    )
    # 7 days @ ET0=5.0 mm/day, day 5 (initial), rain=10mm fixed 70%->3.5mm, puddling 150/2=75mm + perc 7*2.5=17.5mm
    res = compute_crop_period_demand(
        profile=paddy,
        crop_name_en="Paddy",
        area_ha=100.0,
        et0_mm_day=5.0,
        period_days=7,
        period_index=1,
        rain_mm=10.0,
        day_since_sowing=5,
        eff_rain_method="fixed_percentage",
        delivery_fraction=0.80,  # 20% canal loss along Prompt 4 path
    )
    # ETc = 1.05 * 35 = 36.75 mm; Pe = (10-5)*0.7 = 3.5 mm; special = 75 + 17.5 = 92.5 mm
    # Net = (36.75 - 3.5) + 92.5 = 125.75 mm; Gross = 125.75 / 0.45 = 279.444 mm
    # Field = 279.444 * 10 * 100 = 279,444.4 m3; At source = Field / 0.80 = 349,305.5 m3
    assert res.etc_mm == pytest.approx(36.75, abs=0.05)
    assert res.effective_rain_mm == pytest.approx(3.5, abs=0.01)
    assert res.net_irrigation_mm == pytest.approx(125.75, abs=0.05)
    assert res.field_volume_m3 == pytest.approx(279444.44, rel=1e-3)
    assert res.at_source_volume_m3 == pytest.approx(279444.44 / 0.80, rel=1e-3)


@pytest.mark.asyncio
async def test_seeded_demo_demand_matches_hand_calculation_for_two_villages(test_app, test_settings) -> None:
    """Verify Prompt 5 engine against Prompt 4 demo network & independent hand calculations for 2 real villages."""
    _app, _sm, db = test_app

    # Populate 48 villages in Krishna (510) just like live seed-demo-network
    existing_v = (await db.execute(select(Village).where(Village.district_lgd_code == 510))).scalars().all()
    next_code = 589801
    for i in range(max(0, 48 - len(existing_v))):
        db.add(
            Village(
                lgd_code=next_code + i,
                mandal_lgd_code=5034,
                district_lgd_code=510,
                name_en=f"Krishna Village {i + 1}",
                centroid_lon=80.85 + (i % 12) * 0.045,
                centroid_lat=16.05 + (i // 12) * 0.08,
                geometry_quality="polygon",
            )
        )
    await db.commit()

    await seed_demo_network(db, region_lgd=510, seed=42, village_count=48)
    seed_res = await seed_demo_demand(db, region_lgd=510, season="kharif", year=2025, seed=42, settings=test_settings)
    assert seed_res.villages_seeded >= 40
    assert seed_res.models_registered >= 2

    # Inspect two distinct seeded villages (head vs tail) in Week 5 (July 29 - Aug 4) under normal scenario
    week5_rows = list(
        (
            await db.execute(
                select(VillageDemandPeriod)
                .where(
                    VillageDemandPeriod.season == "kharif",
                    VillageDemandPeriod.year == 2025,
                    VillageDemandPeriod.period_type == "weekly",
                    VillageDemandPeriod.period_index == 5,
                    VillageDemandPeriod.scenario == "normal",
                )
                .order_by(VillageDemandPeriod.delivery_loss_factor.asc())
            )
        )
        .scalars()
        .all()
    )
    assert len(week5_rows) >= 2
    two_villages = [week5_rows[0], week5_rows[-1]]

    for row in two_villages:
        # Independent hand verification using stored period weather/rain + crop breakdown parameters
        # Check total_demand_m3 = at_source_demand_m3 + drinking + livestock + industrial
        non_ag = row.non_ag_drinking_m3 + row.non_ag_livestock_m3 + row.non_ag_industrial_m3
        assert row.total_demand_m3 == pytest.approx(row.at_source_demand_m3 + non_ag, abs=1.0)
        assert row.uncertainty_low_m3 <= row.total_demand_m3 <= row.uncertainty_high_m3

        # Hand-check every crop inside the village breakdown from ET0, Pe, efficiency, area, and loss factor
        hand_field_sum = 0.0
        hand_source_sum = 0.0
        for cb in row.crop_breakdown_json:
            hand_etc = cb["kc_adjusted"] * (row.et0_mm_day * 7.0)
            hand_pe = effective_rainfall_usda_scs(row.rainfall_mm, period_days=7)
            hand_net = max(0.0, hand_etc - hand_pe) + cb["paddy_special_mm"]
            hand_gross = hand_net / cb["field_efficiency"]
            hand_field = hand_gross * 10.0 * cb["area_ha"]
            hand_source = hand_field * row.delivery_loss_factor

            assert cb["etc_mm"] == pytest.approx(hand_etc, abs=0.5)
            assert cb["net_irrigation_mm"] == pytest.approx(hand_net, abs=0.5)
            assert cb["field_volume_m3"] == pytest.approx(hand_field, rel=0.015)
            assert cb["at_source_volume_m3"] == pytest.approx(hand_source, rel=0.015)
            hand_field_sum += hand_field
            hand_source_sum += hand_source

        assert row.field_demand_m3 == pytest.approx(hand_field_sum, rel=0.015)
        assert row.at_source_demand_m3 == pytest.approx(hand_source_sum, rel=0.015)

        # Ensure tail reach delivery loss factor is strictly >= head reach delivery loss factor
    assert week5_rows[-1].delivery_loss_factor >= week5_rows[0].delivery_loss_factor
    assert week5_rows[0].is_demo is True
