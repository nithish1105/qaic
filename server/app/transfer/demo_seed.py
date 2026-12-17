"""Deterministic demo two-basin transfer scenario seeder (all flagged is_demo=true)."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings, get_settings
from app.models.auth import User
from app.models.network import LegalConstraint, Reservoir, TransferLink
from app.models.regions import DataSource
from app.models.transfer import TransferScenario, TransferScenarioSet
from app.network.units import cusecs_to_m3s, tmc_to_m3
from app.transfer.engine import create_and_optionally_run_scenario_set


@dataclass(frozen=True)
class DemoTransferSeedResult:
    scenario_set_id: str
    set_code: str
    scenarios_count: int
    constraints_total: int
    is_demo: bool = True


async def ensure_godavari_legal_constraints(db: AsyncSession) -> list[LegalConstraint]:
    """Ensure donor-side Godavari environmental & drinking constraints exist idempotently."""
    res_g = (
        await db.execute(select(Reservoir).where(Reservoir.code == "DEMO-RES-GDV-02"))
    ).scalar_one_or_none()
    if res_g is None:
        return list((await db.execute(select(LegalConstraint))).scalars().all())

    src_row = (await db.execute(select(DataSource).limit(1))).scalar_one_or_none()
    existing = {
        c.code: c
        for c in (await db.execute(select(LegalConstraint))).scalars().all()
    }
    to_add: list[LegalConstraint] = []
    if "DEMO-EFLOW-GDV-DOWLAISWARAM" not in existing:
        to_add.append(
            LegalConstraint(
                code="DEMO-EFLOW-GDV-DOWLAISWARAM",
                title="Godavari Delta & Estuary Minimum Environmental Flow (Demo)",
                constraint_type="environmental_flow",
                applies_to_type="reservoir",
                applies_to_id=res_g.id,
                limit_value_si=round(cusecs_to_m3s(2500.0), 4),
                original_limit_value=2500.0,
                original_unit="cusecs",
                period="continuous",
                source_document="GWDT / Dowlaishwaram Barrage Ecological Maintenance Norm (Demo)",
                notes="Minimum continuous river/estuary release before inter-basin lift diversion.",
                source_id=src_row.id if src_row else None,
                source_quality="demo_synthetic",
                is_demo=True,
            )
        )
    if "DEMO-DRINK-GDV-DELTA-RESERVE" not in existing:
        to_add.append(
            LegalConstraint(
                code="DEMO-DRINK-GDV-DELTA-RESERVE",
                title="Godavari Delta Municipal & Industrial Drinking Reserve (Demo)",
                constraint_type="drinking_water_reserve",
                applies_to_type="reservoir",
                applies_to_id=res_g.id,
                limit_value_si=tmc_to_m3(12.0),
                original_limit_value=12.0,
                original_unit="TMC",
                period="seasonal_kharif",
                source_document="APWRD / Godavari Essential Drinking Reserve Priority (Demo)",
                notes="Protected source-basin storage reserve prioritized ahead of out-of-basin diversions.",
                source_id=src_row.id if src_row else None,
                source_quality="demo_synthetic",
                is_demo=True,
            )
        )
    if to_add:
        db.add_all(to_add)
        await db.flush()
    return list((await db.execute(select(LegalConstraint))).scalars().all())


async def seed_demo_transfer(
    db: AsyncSession,
    *,
    region_lgd: int = 510,
    season: str = "kharif",
    year: int = 2025,
    seed: int = 42,
    settings: Settings | None = None,
) -> DemoTransferSeedResult:
    """Seed Godavari donor legal constraints and a complete 5-scenario demo transfer comparison set."""
    _ = settings or get_settings()
    constraints = await ensure_godavari_legal_constraints(db)

    existing_set = (
        await db.execute(
            select(TransferScenarioSet).where(TransferScenarioSet.title.like("%Krishna Kharif Inter-Basin%"))
        )
    ).scalar_one_or_none()
    if existing_set is not None:
        sc_rows = list(
            (await db.execute(select(TransferScenario).where(TransferScenario.scenario_set_id == existing_set.id)))
            .scalars()
            .all()
        )
        return DemoTransferSeedResult(
            scenario_set_id=existing_set.id,
            set_code=existing_set.set_code,
            scenarios_count=len(sc_rows),
            constraints_total=len(constraints),
            is_demo=True,
        )

    owner = (
        await db.execute(select(User).where(User.role_id.in_(["water_admin", "analyst"])))
    ).scalars().first()
    if owner is None:
        raise RuntimeError("Run seed-demo before seed-demo-transfer.")

    links = list((await db.execute(select(TransferLink))).scalars().all())
    # Create primary demo scenario set: Godavari Normal / Krishna Dry (3x3 matrix computed) + 5 families
    # Note user_defined profile requests aggressive 52 MCM/week (~14.7 TMC) across 8w to clearly illustrate
    # link capacity + annual cap binding vs No Transfer & Recommended feasible choices.
    sset = await create_and_optionally_run_scenario_set(
        db,
        created_by=owner.id,
        title="Godavari-Krishna Kharif Inter-Basin Transfer Analysis (Demo)",
        description=(
            "Baseline 'No transfer' vs Conservative, Moderate, Recommended, and Stress-Test manual profiles "
            "across the 3x3 hydrological inflow matrix. All inputs flagged Demo data."
        ),
        scope_district_lgd=region_lgd,
        season=season,
        year=year,
        horizon_weeks=8,
        inflow_mode="matrix_3x3",
        godavari_inflow_scenario="normal",
        krishna_inflow_scenario="dry",
        link_ids=[lk.id for lk in links],
        objective_preset="balanced",
        objective_mode="weighted",
        user_defined_profile_mcm=[58.0] * 8,
        random_seed=seed,
        run_immediately=True,
    )

    sc_rows = list(
        (await db.execute(select(TransferScenario).where(TransferScenario.scenario_set_id == sset.id)))
        .scalars()
        .all()
    )
    # Mark recommended scenario clearly for discussion if water_admin exists
    wa = (await db.execute(select(User).where(User.role_id == "water_admin"))).scalars().first()
    for sc in sc_rows:
        if sc.family_type == "recommended" and sc.feasibility_status == "feasible" and wa is not None:
            sc.governance_status = "recommended_for_discussion"
            sc.recommended_by = wa.id
            sc.recommended_rationale = (
                "Balances Krishna dry-season tail-reach deficit relief with full Godavari environmental flow, "
                "delta demand, and >=20% carry-over reserve protection under GWDT award ceiling."
            )
            sc.recommended_at = datetime.now(timezone.utc)

    await db.commit()
    return DemoTransferSeedResult(
        scenario_set_id=sset.id,
        set_code=sset.set_code,
        scenarios_count=len(sc_rows),
        constraints_total=len(constraints),
        is_demo=True,
    )
