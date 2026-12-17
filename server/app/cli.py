"""CLI management commands: load-boundaries, seed-demo (dev-only), export-openapi."""

from __future__ import annotations

import argparse
import asyncio
import json
import secrets
from datetime import datetime, timezone
from pathlib import Path

import pyotp
from sqlalchemy import select

from app.core.config import Settings, get_settings
from app.core.security import (
    encrypt_pii,
    generate_totp_secret,
    hash_password,
    mask_mobile,
    mobile_blind_index,
    normalize_indian_mobile,
)
from app.db.base import get_engine, get_session_factory
from app.db.triggers import ensure_sqlite_schema_and_triggers
from app.main import DEFAULT_ROLES, app
from app.models.agriculture import Crop, CropCoefficient
from app.models.auth import Role, User, UserRegionScope
from app.models.network import Canal, Reservoir
from app.models.operations import AllocationResult, AllocationRun, Notification, WaterRequest
from app.models.regions import Basin, District, Village
from app.models.timeseries import RainfallObservation, ReservoirObservation
from app.policy.rbac import RoleId
from app.services.audit import record_audit_event, verify_audit_chain
from app.services.boundaries import load_boundaries_from_dir
from app.services.retention import run_data_retention_cleanup
from app.demand.demo_seed import seed_demo_demand
from app.ingestion.crops_csv import import_village_crop_areas_csv
from app.network.demo_generator import seed_demo_network
from app.network.importer import import_network_from_yaml
from app.optimizer.demo_seed import seed_demo_optimizer
from app.services.demo_walkthrough import seed_demo_walkthrough
from app.transfer.demo_seed import seed_demo_transfer
from app.iot.demo_seed import seed_demo_iot_and_groundwater


async def _ensure_base_schema(settings: Settings) -> None:
    engine = get_engine(settings)
    if not settings.is_postgres:
        await ensure_sqlite_schema_and_triggers(engine)
    factory = get_session_factory(settings)
    async with factory() as db:
        for role_id, name, desc in DEFAULT_ROLES:
            if (await db.execute(select(Role).where(Role.id == role_id))).scalar_one_or_none() is None:
                db.add(Role(id=role_id, name=name, description=desc))
        await db.commit()


async def _cmd_load_boundaries(data_dir: Path, load_polygons: bool) -> None:
    settings = get_settings()
    await _ensure_base_schema(settings)
    factory = get_session_factory(settings)
    async with factory() as db:
        stats = await load_boundaries_from_dir(db, data_dir=data_dir, load_polygons=load_polygons)
        await db.commit()
    print(
        f"Loaded boundaries from {data_dir}: "
        f"{stats.districts_upserted} districts, {stats.mandals_upserted} mandals, "
        f"{stats.villages_upserted} villages (sha256={stats.source_checksum[:12]}...)."
    )


async def _cmd_seed_demo() -> None:
    settings = get_settings()
    if settings.app_env != "development":
        raise SystemExit(
            f"Refusing to run seed-demo when APP_ENV={settings.app_env!r}. "
            "Demo accounts and demo telemetry are strictly forbidden outside development."
        )

    await _ensure_base_schema(settings)
    factory = get_session_factory(settings)
    async with factory() as db:
        # Ensure boundaries exist so demo farmers/allocations can link to real LGD codes
        existing_dist_count = len((await db.execute(select(District.lgd_code))).scalars().all())
        if existing_dist_count == 0:
            stats = await load_boundaries_from_dir(
                db,
                data_dir=Path(settings.boundary_data_dir),
                load_polygons=True,
            )
            print(
                f"Auto-loaded boundaries: {stats.districts_upserted} districts, "
                f"{stats.mandals_upserted} mandals, {stats.villages_upserted} villages."
            )

        sample_village = (
            await db.execute(select(Village).order_by(Village.lgd_code.asc()).limit(1))
        ).scalar_one_or_none()
        sample_district_lgd = sample_village.district_lgd_code if sample_village else 510

        dev_password = settings.seed_admin_password or f"QWaterDev!{secrets.token_hex(4)}"
        totp_secret = settings.seed_admin_totp_secret or generate_totp_secret()
        pw_hash = hash_password(dev_password)
        totp_enc = encrypt_pii(totp_secret, settings)

        official_specs = [
            ("super_admin@qwater-ap.demo", "Demo Super Administrator", RoleId.SUPER_ADMIN.value, []),
            ("water_admin@qwater-ap.demo", "Demo Krishna Water Admin", RoleId.WATER_ADMIN.value, [sample_district_lgd]),
            ("analyst@qwater-ap.demo", "Demo Quantum Hydrology Analyst", RoleId.ANALYST.value, []),
            ("auditor@qwater-ap.demo", "Demo Compliance Auditor", RoleId.AUDITOR.value, []),
        ]

        created_users: dict[str, User] = {}
        for email, full_name, role_id, dist_scopes in official_specs:
            existing = (await db.execute(select(User).where(User.email == email))).scalar_one_or_none()
            if existing is None:
                u = User(
                    role_id=role_id,
                    full_name=full_name,
                    email=email,
                    password_hash=pw_hash,
                    totp_secret_encrypted=totp_enc,
                    totp_enabled=True,
                    verification_status="verified",
                    verified_at=datetime.now(timezone.utc),
                    password_updated_at=datetime.now(timezone.utc),
                    is_demo=True,
                )
                db.add(u)
                await db.flush()
                for d_lgd in dist_scopes:
                    if await db.get(District, d_lgd) is not None:
                        db.add(
                            UserRegionScope(
                                user_id=u.id,
                                scope_type="district",
                                district_lgd_code=d_lgd,
                                assigned_by=u.id,
                            )
                        )
                created_users[role_id] = u
            else:
                created_users[role_id] = existing

        # Demo Farmer linked to real sample LGD village
        farmer_mobile = normalize_indian_mobile("+919876543210")
        farmer_hash = mobile_blind_index(farmer_mobile, settings)
        farmer = (await db.execute(select(User).where(User.mobile_hash == farmer_hash))).scalar_one_or_none()
        if farmer is None and sample_village is not None:
            farmer = User(
                role_id=RoleId.FARMER.value,
                full_name="Demo Krishna Farmer",
                mobile_encrypted=encrypt_pii(farmer_mobile, settings),
                mobile_hash=farmer_hash,
                mobile_masked=mask_mobile(farmer_mobile),
                village_lgd_code=sample_village.lgd_code,
                land_parcel_ref="SY-114/2B",
                land_area_acres=3.5,
                verification_status="verified",
                verified_by=created_users[RoleId.WATER_ADMIN.value].id,
                verified_at=datetime.now(timezone.utc),
                is_demo=True,
            )
            db.add(farmer)
            await db.flush()

        # Demo hydrological network + observations + allocation run flagged is_demo=True
        basin = (await db.execute(select(Basin).where(Basin.basin_code == "KRISHNA"))).scalar_one_or_none()
        if basin is None:
            basin = Basin(basin_code="KRISHNA", name_en="Krishna Basin", name_te="కృష్ణా బేసిన్", area_sq_km=258948.0)
            db.add(basin)
            await db.flush()

        resv = (await db.execute(select(Reservoir).where(Reservoir.code == "PRAKASAM_DEMO"))).scalar_one_or_none()
        if resv is None:
            resv = Reservoir(
                code="PRAKASAM_DEMO",
                name_en="Prakasam Barrage (Demo)",
                name_te="ప్రకాశం బ్యారేజ్",
                basin_id=basin.id,
                district_lgd_code=sample_district_lgd if await db.get(District, sample_district_lgd) else None,
                full_reservoir_level_m=17.39,
                dead_storage_mcm=12.0,
                live_capacity_mcm=87.0,
                location={"type": "Point", "coordinates": [80.6048, 16.5067]},
                is_demo=True,
            )
            db.add(resv)
            await db.flush()

            db.add(
                ReservoirObservation(
                    reservoir_id=resv.id,
                    observed_at=datetime.now(timezone.utc),
                    water_level_m=16.8,
                    storage_mcm=71.2,
                    inflow_cusecs=14200.0,
                    outflow_cusecs=12600.0,
                    source="DEMO_SYNTHETIC_FEED",
                    quality="demo_synthetic",
                    is_demo=True,
                )
            )
            if await db.get(District, sample_district_lgd):
                db.add(
                    RainfallObservation(
                        district_lgd_code=sample_district_lgd,
                        observed_at=datetime.now(timezone.utc),
                        rainfall_mm=14.2,
                        source="DEMO_SYNTHETIC_FEED",
                        quality="demo_synthetic",
                        is_demo=True,
                    )
                )

        canal = (await db.execute(select(Canal).where(Canal.code == "KEB_MAIN_DEMO"))).scalar_one_or_none()
        if canal is None:
            canal = Canal(
                code="KEB_MAIN_DEMO",
                name_en="Krishna Eastern Main Canal (Demo)",
                name_te="కృష్ణా తూర్పు ప్రధాన కాలువ",
                hierarchy_type="main",
                reservoir_id=resv.id,
                design_capacity_cumecs=265.0,
                length_km=82.4,
                lining_status="partial",
                is_demo=True,
            )
            db.add(canal)

        crop = (await db.execute(select(Crop).where(Crop.crop_code == "PADDY_KHARIF"))).scalar_one_or_none()
        if crop is None:
            crop = Crop(crop_code="PADDY_KHARIF", name_en="Paddy (Rice)", name_te="వరి", default_season="kharif", root_depth_m=0.6)
            db.add(crop)
            await db.flush()
            db.add(CropCoefficient(crop_id=crop.id, stage="initial", kc_value=1.05, duration_days=30, ky_stress_factor=1.0))
            db.add(CropCoefficient(crop_id=crop.id, stage="mid", kc_value=1.20, duration_days=60, ky_stress_factor=1.1))

        demo_run = (await db.execute(select(AllocationRun).where(AllocationRun.run_code == "ALLOC-DEMO-001"))).scalar_one_or_none()
        if demo_run is None and sample_village is not None:
            demo_run = AllocationRun(
                run_code="ALLOC-DEMO-001",
                title="Krishna Delta Kharif Pre-Run (Pending Human Review)",
                scope_district_lgd=sample_district_lgd,
                season="kharif",
                solver_mode="qaoa_sim",
                status="completed_pending_approval",
                objective_value=0.914,
                fairness_gini=0.14,
                metrics_json={"demo": True, "simulator": "Qiskit Statevector QAOA"},
                is_demo=True,
                created_by=created_users[RoleId.ANALYST.value].id,
                completed_at=datetime.now(timezone.utc),
            )
            db.add(demo_run)
            await db.flush()
            db.add(
                AllocationResult(
                    run_id=demo_run.id,
                    village_lgd_code=sample_village.lgd_code,
                    demand_mcm=1.84,
                    allocated_mcm=1.72,
                    deficit_mcm=0.12,
                    satisfaction_pct=93.5,
                    head_tail_position="tail",
                    rationale="Tail-end equity compensation under QAOA penalty weight.",
                )
            )

        if farmer is not None and sample_village is not None:
            req_existing = (
                await db.execute(select(WaterRequest).where(WaterRequest.reference_code == "REQ-DEMO-001"))
            ).scalar_one_or_none()
            if req_existing is None:
                db.add(
                    WaterRequest(
                        reference_code="REQ-DEMO-001",
                        farmer_user_id=farmer.id,
                        village_lgd_code=sample_village.lgd_code,
                        request_type="tail_end_deficit",
                        requested_volume_mcm=0.45,
                        crop_stage_note="Paddy vegetative tillering",
                        description="Demo request: canal level dropped at tail-end sluice gate #4.",
                        status="submitted",
                        is_demo=True,
                    )
                )
                db.add(
                    Notification(
                        recipient_user_id=farmer.id,
                        channel="in_app",
                        title="Welcome to Q-WATER AP Portal",
                        body=f"Your account is linked to LGD Village {sample_village.lgd_code} ({sample_village.name_en}).",
                        category="system",
                    )
                )

        await record_audit_event(
            db,
            action="cli.seed_demo",
            resource_type="system",
            resource_id="dev",
            actor_user_id=created_users[RoleId.SUPER_ADMIN.value].id,
            actor_role=RoleId.SUPER_ADMIN.value,
            outcome="allowed",
            details={"is_demo": True, "sample_district_lgd": sample_district_lgd},
        )
        await db.commit()

    totp_now = pyotp.TOTP(totp_secret).now()
    print("=== Q-WATER AP DEVELOPMENT DEMO ACCOUNTS SEEDED (is_demo=true) ===")
    print("Officials (email + password + TOTP):")
    for email, _name, role_id, scopes in official_specs:
        print(f"  - {role_id:12s} | email={email} | scope={scopes or ['STATEWIDE']}")
    print(f"  Dev Password   : {dev_password}")
    print(f"  Dev TOTP Secret: {totp_secret} (current code: {totp_now})")
    print(f"Demo Farmer OTP Login: mobile=+919876543210 | village_lgd={sample_village.lgd_code if sample_village else 'N/A'}")


def _cmd_export_openapi(out_path: Path) -> None:
    out_path.parent.mkdir(parents=True, exist_ok=True)
    schema = app.openapi()
    out_path.write_text(json.dumps(schema, indent=2), encoding="utf-8")
    print(f"Exported OpenAPI schema ({len(schema.get('paths', {}))} paths) to {out_path}")


async def _cmd_seed_demo_network(region_lgd: int, seed: int, villages: int) -> None:
    settings = get_settings()
    if settings.app_env not in {"development", "test"}:
        raise SystemExit(
            f"Refusing to seed synthetic demo network when APP_ENV={settings.app_env!r}. "
            "Use import-network for real irrigation department datasets."
        )
    await _ensure_base_schema(settings)
    factory = get_session_factory(settings)
    async with factory() as db:
        existing_dist_count = len((await db.execute(select(District.lgd_code))).scalars().all())
        if existing_dist_count == 0:
            await load_boundaries_from_dir(
                db,
                data_dir=Path(settings.boundary_data_dir),
                load_polygons=False,
            )
        res = await seed_demo_network(db, region_lgd=region_lgd, seed=seed, village_count=villages)
    print(
        f"Seeded deterministic demo network (region={res.region_district_lgd}, seed={seed}, is_demo=true): "
        f"{res.reservoirs} reservoirs, {res.river_gauges} gauges, {res.canals} canals, "
        f"{res.nodes} nodes, {res.edges} edges, {res.outlets} outlets, {res.villages_linked} villages, "
        f"{res.transfer_links} transfer links, {res.constraints} legal constraints | "
        f"validation is_valid={res.validation.is_valid} (errors={res.validation.summary['errors']}, "
        f"warnings={res.validation.summary['warnings']})."
    )


async def _cmd_import_network(config_path: Path, dry_run: bool, rollback_on_error: bool) -> None:
    settings = get_settings()
    await _ensure_base_schema(settings)
    factory = get_session_factory(settings)
    async with factory() as db:
        report = await import_network_from_yaml(
            db,
            config_path=config_path,
            dry_run=dry_run,
            rollback_on_validation_error=rollback_on_error,
        )
    print(
        f"Import {'DRY-RUN' if report.dry_run else 'LIVE'} | source={report.source_name} "
        f"| committed={report.committed} | rolled_back={report.rolled_back} "
        f"| sha256={report.checksum_sha256[:12]}..."
    )
    for d in report.diffs:
        print(f"  - {d.entity}: +{d.inserted} inserted, ~{d.updated} updated")
    if report.validation:
        print(
            f"  Validation: is_valid={report.validation.is_valid} "
            f"(errors={report.validation.summary['errors']}, warnings={report.validation.summary['warnings']})"
        )
        for err in report.validation.errors[:10]:
            print(f"    [ERROR] {err.code}: {err.message}")
    for note in report.notes:
        print(f"  Note: {note}")


async def _cmd_seed_demo_demand(region_lgd: int, season: str, year: int, seed: int) -> None:
    settings = get_settings()
    if settings.app_env not in {"development", "test"}:
        raise SystemExit(
            f"Refusing to seed synthetic demo demand when APP_ENV={settings.app_env!r}."
        )
    await _ensure_base_schema(settings)
    factory = get_session_factory(settings)
    async with factory() as db:
        existing_dist = len((await db.execute(select(District.lgd_code))).scalars().all())
        if existing_dist == 0:
            await load_boundaries_from_dir(db, data_dir=Path(settings.boundary_data_dir), load_polygons=False)
        res = await seed_demo_demand(db, region_lgd=region_lgd, season=season, year=year, seed=seed, settings=settings)
    print(
        f"Seeded demo crop demand (region={region_lgd}, season={res.season}, year={res.year}, is_demo=true): "
        f"{res.villages_seeded} villages, {res.crop_rows_written} crop rows, "
        f"{res.demand_periods_written} demand periods (dry/normal/wet), "
        f"{res.stress_indices_written} stress indices, {res.models_registered} ML registry models."
    )


async def _cmd_seed_demo_optimizer(region_lgd: int, season: str, year: int, seed: int) -> None:
    settings = get_settings()
    if settings.app_env not in {"development", "test"}:
        raise SystemExit(
            f"Refusing to seed demo optimizer runs when APP_ENV={settings.app_env!r}."
        )
    await _ensure_base_schema(settings)
    factory = get_session_factory(settings)
    async with factory() as db:
        res = await seed_demo_optimizer(db, region_lgd=region_lgd, season=season, year=year, seed=seed, settings=settings)
    print(
        f"Seeded demo optimizer (region={region_lgd}, season={season}, year={year}, is_demo=true): "
        f"MILP run={res.milp_run_code} (objective={res.milp_objective}), "
        f"QAOA sim exp={res.quantum_exp_id} (gap={res.qaoa_gap_pct}%), "
        f"Benchmark suite={res.benchmark_suite_id}."
    )


async def _cmd_seed_demo_walkthrough(region_lgd: int, season: str, year: int, seed: int) -> None:
    settings = get_settings()
    if settings.app_env not in {"development", "test"}:
        raise SystemExit(
            f"Refusing to seed demo walkthrough when APP_ENV={settings.app_env!r}."
        )
    await _ensure_base_schema(settings)
    factory = get_session_factory(settings)
    async with factory() as db:
        res = await seed_demo_walkthrough(
            db, region_lgd=region_lgd, season=season, year=year, seed=seed, settings=settings
        )
    print(
        f"Seeded demo walkthrough (region={region_lgd}, season={season}, year={year}, is_demo=true): "
        f"approved_run={res.approved_run_code}, pending_run={res.pending_run_code}, "
        f"reservoir_obs={res.reservoir_observations}, canal_obs={res.canal_observations}, "
        f"requests={res.water_requests}, soil_reports={res.soil_reports}, "
        f"co_approver={res.second_water_admin_email}."
    )


async def _cmd_seed_demo_transfer(region_lgd: int, season: str, year: int, seed: int) -> None:
    settings = get_settings()
    if settings.app_env not in {"development", "test"}:
        raise SystemExit(
            f"Refusing to seed demo transfer scenarios when APP_ENV={settings.app_env!r}."
        )
    await _ensure_base_schema(settings)
    factory = get_session_factory(settings)
    async with factory() as db:
        res = await seed_demo_transfer(
            db, region_lgd=region_lgd, season=season, year=year, seed=seed, settings=settings
        )
    print(
        f"Seeded demo transfer scenarios (region={region_lgd}, season={season}, year={year}, is_demo=true): "
        f"set_code={res.set_code}, scenarios={res.scenarios_count}, constraints={res.constraints_total}."
    )


async def _cmd_seed_demo_iot(region_lgd: int, days_history: int, seed: int) -> None:
    settings = get_settings()
    if settings.app_env not in {"development", "test"}:
        raise SystemExit(
            f"Refusing to seed demo IoT devices when APP_ENV={settings.app_env!r}."
        )
    await _ensure_base_schema(settings)
    factory = get_session_factory(settings)
    async with factory() as db:
        res = await seed_demo_iot_and_groundwater(
            db, region_lgd=region_lgd, days_history=days_history, seed=seed
        )
    print(
        f"Seeded demo IoT & groundwater network (region={region_lgd}, is_demo=true): "
        f"devices={res.devices_created}, readings={res.readings_ingested}, "
        f"suspect={res.suspect_count}, silent={res.silent_devices}, params={res.parameters_seeded}."
    )


async def _cmd_import_crops_csv(csv_path: Path, is_demo: bool) -> None:
    settings = get_settings()
    await _ensure_base_schema(settings)
    factory = get_session_factory(settings)
    csv_text = csv_path.read_text(encoding="utf-8-sig")
    async with factory() as db:
        report = await import_village_crop_areas_csv(db, csv_text=csv_text, is_demo=is_demo)
        await db.commit()
    print(
        f"Imported crop CSV {csv_path.name}: +{report.inserted} inserted, ~{report.updated} updated, "
        f"errors={len(report.errors)} (sha256={report.checksum_sha256[:12]}...)"
    )
    for err in report.errors[:10]:
        print(f"  [ERROR] {err}")


async def _cmd_verify_audit_chain() -> None:
    settings = get_settings()
    await _ensure_base_schema(settings)
    factory = get_session_factory(settings)
    async with factory() as db:
        res = await verify_audit_chain(db)
    print(
        f"Audit chain verification: intact={res.intact}, checked_entries={res.checked_entries}, "
        f"broken_entry_id={res.broken_entry_id}, latest_hash={res.latest_hash}"
    )
    if not res.intact:
        raise SystemExit(1)


async def _cmd_run_retention(otp_hours: int, session_days: int, audio_hours: int) -> None:
    settings = get_settings()
    await _ensure_base_schema(settings)
    factory = get_session_factory(settings)
    async with factory() as db:
        rep = await run_data_retention_cleanup(
            db,
            settings=settings,
            otp_grace_hours=otp_hours,
            session_retention_days=session_days,
            voice_audio_retention_hours=audio_hours,
        )
        await db.commit()
    print(
        f"Retention cleanup complete: otp_purged={rep.otp_purged}, "
        f"sessions_purged={rep.sessions_purged}, temp_audio_purged={rep.temp_audio_purged}"
    )


def main() -> None:
    parser = argparse.ArgumentParser(description="Q-WATER AP Server CLI")
    sub = parser.add_subparsers(dest="command", required=True)

    p_bounds = sub.add_parser("load-boundaries", help="Load Prompt 2 hierarchy & GeoJSON boundaries into DB")
    p_bounds.add_argument(
        "--data-dir",
        type=Path,
        default=Path(get_settings().boundary_data_dir),
        help="Path containing hierarchy.json and lookup/",
    )
    p_bounds.add_argument("--no-polygons", action="store_true", help="Skip GeoJSON polygon parsing (metadata only)")

    sub.add_parser("seed-demo", help="Seed development demo accounts & telemetry (APP_ENV=development only)")

    p_net_demo = sub.add_parser("seed-demo-network", help="Generate deterministic demo water network on real villages")
    p_net_demo.add_argument("--region", type=int, default=510, help="District LGD code (default 510 Krishna)")
    p_net_demo.add_argument("--seed", type=int, default=42, help="Deterministic RNG seed")
    p_net_demo.add_argument("--villages", type=int, default=48, help="Target village count (40-80)")

    p_imp = sub.add_parser("import-network", help="Import real network files mapped by YAML with validation")
    p_imp.add_argument("--config", type=Path, required=True, help="Path to network_import.yaml")
    p_imp.add_argument("--dry-run", action="store_true", help="Validate & diff without committing DB changes")
    p_imp.add_argument(
        "--no-rollback-on-error",
        action="store_true",
        help="Persist staged entities even when graph validation flags errors",
    )

    p_dem_demo = sub.add_parser("seed-demo-demand", help="Seed deterministic demo crop-water demand & ML models")
    p_dem_demo.add_argument("--region", type=int, default=510, help="District LGD code (default 510 Krishna)")
    p_dem_demo.add_argument("--season", type=str, default="kharif", choices=["kharif", "rabi", "zaid"])
    p_dem_demo.add_argument("--year", type=int, default=2025)
    p_dem_demo.add_argument("--seed", type=int, default=42)

    p_crops_csv = sub.add_parser("import-crops-csv", help="Import village crop acreages from validated CSV")
    p_crops_csv.add_argument("--file", type=Path, required=True, help="Path to village_crop_areas CSV file")
    p_crops_csv.add_argument("--demo", action="store_true", help="Flag imported rows as is_demo=true")

    p_opt_demo = sub.add_parser(
        "seed-demo-optimizer",
        help="Seed deterministic demo MILP allocation run, QAOA experiment & benchmark suite",
    )
    p_opt_demo.add_argument("--region", type=int, default=510, help="District LGD code (default 510 Krishna)")
    p_opt_demo.add_argument("--season", type=str, default="kharif", choices=["kharif", "rabi", "zaid"])
    p_opt_demo.add_argument("--year", type=int, default=2025)
    p_opt_demo.add_argument("--seed", type=int, default=42)

    p_walk_demo = sub.add_parser(
        "seed-demo-walkthrough",
        help="Seed complete operational Admin Portal walkthrough across reservoirs, requests, soil reports, schedules & runs",
    )
    p_walk_demo.add_argument("--region", type=int, default=510, help="District LGD code (default 510 Krishna)")
    p_walk_demo.add_argument("--season", type=str, default="kharif", choices=["kharif", "rabi", "zaid"])
    p_walk_demo.add_argument("--year", type=int, default=2025)
    p_walk_demo.add_argument("--seed", type=int, default=42)

    p_farmer_loop = sub.add_parser(
        "seed-demo-farmer-loop",
        help="Seed complete Farmer + Admin Portal operational loop (demo farmer, published plan, draft, approved req, OCR soil card)",
    )
    p_farmer_loop.add_argument("--region", type=int, default=510, help="District LGD code (default 510 Krishna)")
    p_farmer_loop.add_argument("--season", type=str, default="kharif", choices=["kharif", "rabi", "zaid"])
    p_farmer_loop.add_argument("--year", type=int, default=2025)
    p_farmer_loop.add_argument("--seed", type=int, default=42)

    p_transfer_demo = sub.add_parser(
        "seed-demo-transfer",
        help="Seed Godavari-Krishna two-basin demo transfer scenario set (5 scenarios across 3x3 inflow matrix, is_demo=true)",
    )
    p_transfer_demo.add_argument("--region", type=int, default=510, help="District LGD code (default 510 Krishna)")
    p_transfer_demo.add_argument("--season", type=str, default="kharif", choices=["kharif", "rabi", "zaid"])
    p_transfer_demo.add_argument("--year", type=int, default=2025)
    p_transfer_demo.add_argument("--seed", type=int, default=42)

    p_iot_demo = sub.add_parser(
        "seed-demo-iot",
        help="Seed simulated IoT sensor network, rollups, fault scenarios, aquifer parameters & thresholds (is_demo=true)",
    )
    p_iot_demo.add_argument("--region", type=int, default=510, help="District LGD code (default 510 Krishna)")
    p_iot_demo.add_argument("--days", type=int, default=90)
    p_iot_demo.add_argument("--seed", type=int, default=42)

    p_openapi = sub.add_parser("export-openapi", help="Write FastAPI OpenAPI JSON schema")
    p_openapi.add_argument(
        "--out",
        type=Path,
        default=Path("openapi.json"),
        help="Output OpenAPI schema file path",
    )

    sub.add_parser("verify-audit-chain", help="Verify SHA-256 append-only audit log integrity")
    p_ret = sub.add_parser("run-retention", help="Run PII & ephemeral OTP/session/voice retention cleanup")
    p_ret.add_argument("--otp-hours", type=int, default=24)
    p_ret.add_argument("--session-days", type=int, default=30)
    p_ret.add_argument("--audio-hours", type=int, default=1)

    args = parser.parse_args()
    if args.command == "load-boundaries":
        asyncio.run(_cmd_load_boundaries(args.data_dir, not args.no_polygons))
    elif args.command == "seed-demo":
        asyncio.run(_cmd_seed_demo())
    elif args.command == "seed-demo-network":
        asyncio.run(_cmd_seed_demo_network(args.region, args.seed, args.villages))
    elif args.command == "import-network":
        asyncio.run(_cmd_import_network(args.config, args.dry_run, not args.no_rollback_on_error))
    elif args.command == "seed-demo-demand":
        asyncio.run(_cmd_seed_demo_demand(args.region, args.season, args.year, args.seed))
    elif args.command == "import-crops-csv":
        asyncio.run(_cmd_import_crops_csv(args.file, args.demo))
    elif args.command == "seed-demo-optimizer":
        asyncio.run(_cmd_seed_demo_optimizer(args.region, args.season, args.year, args.seed))
    elif args.command in {"seed-demo-walkthrough", "seed-demo-farmer-loop"}:
        asyncio.run(_cmd_seed_demo_walkthrough(args.region, args.season, args.year, args.seed))
    elif args.command == "seed-demo-transfer":
        asyncio.run(_cmd_seed_demo_transfer(args.region, args.season, args.year, args.seed))
    elif args.command == "seed-demo-iot":
        asyncio.run(_cmd_seed_demo_iot(args.region, args.days, args.seed))
    elif args.command == "export-openapi":
        _cmd_export_openapi(args.out)
    elif args.command == "verify-audit-chain":
        asyncio.run(_cmd_verify_audit_chain())
    elif args.command == "run-retention":
        asyncio.run(_cmd_run_retention(args.otp_hours, args.session_days, args.audio_hours))


if __name__ == "__main__":
    main()
