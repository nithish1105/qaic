"""Scripted end-to-end demo walkthrough seeder uniting network, reservoirs, demand, optimizer, requests, soil & approvals."""

from __future__ import annotations

import hashlib
import json
import secrets
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.v1.admin_ops import ensure_default_admin_config
from app.core.config import Settings, get_settings
from app.core.security import encrypt_pii, generate_totp_secret, hash_password
from app.demand.demo_seed import seed_demo_demand
from app.models.admin import ScheduledReport, SoilReport
from app.models.auth import User, UserRegionScope
from app.models.network import Canal, CanalNode, Reservoir
from app.models.operations import AllocationApproval, AllocationResult, AllocationRun, Notification, WaterRequest
from app.models.regions import DataSource, District
from app.models.timeseries import CanalObservation, GroundwaterObservation, IngestionRun, ReservoirObservation
from app.network.demo_generator import seed_demo_network
from app.optimizer.builder import build_problem_instance_from_db, persist_solved_allocation
from app.optimizer.classical_milp import HighsMilpSolver
from app.optimizer.demo_seed import seed_demo_optimizer
from app.optimizer.types import OptimizerConfig, OptimizerWeights
from app.ocr.pipeline import run_soil_report_ocr_pipeline
from app.services.audit import record_audit_event
from app.services.boundaries import load_boundaries_from_dir
from app.services.evidence import compute_request_evidence
from app.services.storage import get_storage_backend


@dataclass(frozen=True)
class DemoWalkthroughResult:
    approved_run_code: str
    pending_run_code: str
    reservoir_observations: int
    canal_observations: int
    water_requests: int
    soil_reports: int
    second_water_admin_email: str


async def seed_demo_walkthrough(
    db: AsyncSession,
    *,
    region_lgd: int = 510,
    season: str = "kharif",
    year: int = 2025,
    seed: int = 42,
    settings: Settings | None = None,
) -> DemoWalkthroughResult:
    """Seed one complete scripted operational walkthrough across all Admin Portal screens (all flagged is_demo=true)."""
    cfg = settings or get_settings()
    await ensure_default_admin_config(db)

    # Ensure boundaries, network, demand & base optimizer runs exist
    if (await db.execute(select(District.lgd_code))).scalars().first() is None:
        from pathlib import Path

        await load_boundaries_from_dir(db, data_dir=Path(cfg.boundary_data_dir), load_polygons=False)

    if (await db.execute(select(CanalNode.id))).scalars().first() is None:
        await seed_demo_network(db, region_lgd=region_lgd, seed=seed, village_count=48)

    await seed_demo_demand(db, region_lgd=region_lgd, season=season, year=year, seed=seed, settings=cfg)

    wa1 = (
        await db.execute(select(User).where(User.email == "water_admin@qwater-ap.demo"))
    ).scalar_one_or_none()
    if wa1 is None:
        raise RuntimeError("Demo accounts not seeded yet. Run `seed-demo` before `seed-demo-walkthrough`.")

    # Create a second Krishna-scoped water_admin so two-person approvals can be exercised in walkthroughs
    wa2_email = "water_admin_2@qwater-ap.demo"
    wa2 = (await db.execute(select(User).where(User.email == wa2_email))).scalar_one_or_none()
    if wa2 is None:
        now = datetime.now(timezone.utc)
        wa2 = User(
            role_id="water_admin",
            full_name="Demo Co-Approver Krishna",
            email=wa2_email,
            password_hash=wa1.password_hash or hash_password("QWaterDev!Demo123#"),
            totp_secret_encrypted=wa1.totp_secret_encrypted or encrypt_pii(generate_totp_secret(), cfg),
            totp_enabled=True,
            verification_status="verified",
            verified_at=now,
            password_updated_at=now,
            is_demo=True,
        )
        db.add(wa2)
        await db.flush()
        db.add(UserRegionScope(user_id=wa2.id, scope_type="district", district_lgd_code=region_lgd))

    # Populate 2024 + 2025 demo reservoir & canal telemetry series
    reservoirs = list((await db.execute(select(Reservoir))).scalars().all())
    now = datetime.now(timezone.utc)
    res_obs_cnt = 0
    for idx_r, r in enumerate(reservoirs):
        existing_obs = list(
            (await db.execute(select(ReservoirObservation.id).where(ReservoirObservation.reservoir_id == r.id))).scalars().all()
        )
        if len(existing_obs) < 3:
            dead = float(r.dead_storage_mcm or 50.0)
            live = float(r.live_capacity_mcm or 220.0)
            for days_ago, year_off, mult in [(365 + 21, 1, 0.62), (365 + 7, 1, 0.58), (21, 0, 0.68), (7, 0, 0.64), (1, 0, 0.59)]:
                obs_dt = now - timedelta(days=days_ago)
                stor = round(dead + live * mult, 2)
                db.add(
                    ReservoirObservation(
                        reservoir_id=r.id,
                        observed_at=obs_dt,
                        water_level_m=round((r.full_reservoir_level_m or 26.0) - (1.0 - mult) * 4.5, 2),
                        storage_mcm=stor,
                        inflow_cusecs=round(3800.0 + idx_r * 900.0 + mult * 600.0, 1),
                        outflow_cusecs=round(4100.0 + idx_r * 700.0, 1),
                        source="demo_telemetry_walkthrough",
                        quality="demo_synthetic",
                        is_demo=True,
                    )
                )
                res_obs_cnt += 1

    canals = list((await db.execute(select(Canal))).scalars().all())
    canal_obs_cnt = 0
    for idx_c, c in enumerate(canals[:10]):
        ex_c = (
            await db.execute(select(CanalObservation.id).where(CanalObservation.canal_id == c.id))
        ).scalars().first()
        if ex_c is None:
            cap_cusecs = (c.design_capacity_cumecs or 12.0) * 35.3147
            ratio = 1.04 if idx_c == 1 else (0.72 + (idx_c % 3) * 0.08)
            db.add(
                CanalObservation(
                    canal_id=c.id,
                    observed_at=now - timedelta(hours=6),
                    flow_cusecs=round(cap_cusecs * ratio, 1),
                    gauge_height_m=round(2.4 + (idx_c % 4) * 0.35, 2),
                    gate_opening_pct=round(min(100.0, ratio * 85.0), 1),
                    source="demo_scada_walkthrough",
                    quality="demo_synthetic",
                    is_demo=True,
                )
            )
            canal_obs_cnt += 1

    # Ensure at least 1 solved APPROVED plan (with results, visible to farmers) + 1 COMPLETED_PENDING_APPROVAL plan
    solved_run_ids = set((await db.execute(select(AllocationResult.run_id).distinct())).scalars().all())
    existing_runs = [
        r
        for r in (await db.execute(select(AllocationRun).order_by(AllocationRun.created_at.desc()))).scalars().all()
        if r.id in solved_run_ids and r.run_code != "ALLOC-DEMO-001"
    ]
    if not existing_runs:
        await seed_demo_optimizer(db, region_lgd=region_lgd, season=season, year=year, seed=seed, settings=cfg)
        solved_run_ids = set((await db.execute(select(AllocationResult.run_id).distinct())).scalars().all())
        existing_runs = [
            r
            for r in (await db.execute(select(AllocationRun).order_by(AllocationRun.created_at.desc()))).scalars().all()
            if r.id in solved_run_ids and r.run_code != "ALLOC-DEMO-001"
        ]

    approved_run = next((r for r in existing_runs if r.status == "approved"), None)
    if approved_run is None and existing_runs:
        approved_run = existing_runs[0]
        approved_run.status = "approved"
        approved_run.is_visible_to_farmers = True
        sig_hash = hashlib.sha256(
            json.dumps({"run_id": approved_run.id, "by": wa1.id, "at": now.isoformat()}, sort_keys=True).encode("utf-8")
        ).hexdigest()
        db.add(
            AllocationApproval(
                run_id=approved_run.id,
                approved_by=wa1.id,
                approver_role=wa1.role_id,
                decision="approved",
                justification="Demo walkthrough baseline approval enabling farmer weekly visibility.",
                signature_hash=sig_hash,
                decided_at=now,
            )
        )
        await record_audit_event(
            db,
            action="optimizer.approved",
            resource_type="allocation_run",
            resource_id=approved_run.id,
            actor_user_id=wa1.id,
            actor_role=wa1.role_id,
            district_lgd_code=region_lgd,
            outcome="allowed",
            details={"run_code": approved_run.run_code, "walkthrough": True},
        )
    elif approved_run is not None and not approved_run.is_visible_to_farmers:
        approved_run.is_visible_to_farmers = True

    pending_run = next((r for r in existing_runs if r.status == "completed_pending_approval"), None)
    if pending_run is None:
        opt_cfg = OptimizerConfig(
            horizon_weeks=4,
            scenario="dry",
            uncertainty_mode="single",
            fairness_metric="head_tail_gap",
            objective_mode="weighted",
            weights=OptimizerWeights(deficit=1.0, fairness=0.55, loss=0.08, storage=0.05, transfer=0.04),
            random_seed=seed + 1,
        )
        inst = await build_problem_instance_from_db(db, district_lgd=region_lgd, season=season, year=year, config=opt_cfg)
        solved = HighsMilpSolver().solve(inst)
        pending_code = f"OPT-WALK-{now.strftime('%Y%m%d')}-{secrets.token_hex(2).upper()}"
        pending_run = AllocationRun(
            run_code=pending_code,
            title=f"Krishna {season.title()} Dry-Contingency Head-Tail Proposal",
            scope_district_lgd=region_lgd,
            season=season,
            solver_mode="milp_highs",
            uncertainty_mode="single",
            scenario="dry",
            fairness_metric="head_tail_gap",
            objective_mode="weighted",
            horizon_weeks=4,
            status=solved.status,
            weights_json=opt_cfg.weights.__dict__,
            config_json={"year": year, "carry_over_fraction": opt_cfg.carry_over_fraction},
            input_snapshot_hash=inst.snapshot_hash(),
            random_seed=seed + 1,
            is_demo=True,
            created_by=wa1.id,
            created_at=now,
        )
        db.add(pending_run)
        await db.flush()
        await persist_solved_allocation(db, run=pending_run, solved=solved, instance=inst)

    # Seed sample farmer loop: draft request, approved request, submitted request w/ evidence, and OCR soil card
    farmer = (await db.execute(select(User).where(User.role_id == "farmer"))).scalars().first()
    v_nodes = list(
        (await db.execute(select(CanalNode.village_lgd_code).where(CanalNode.village_lgd_code.isnot(None)).limit(4)))
        .scalars()
        .all()
    )
    if farmer and v_nodes:
        # Ensure demo farmer is linked to a village inside the approved plan and has demo farm profile
        if farmer.village_lgd_code not in v_nodes:
            farmer.village_lgd_code = v_nodes[0]
        if farmer.privacy_consent_at is None:
            farmer.privacy_consent_at = now
        if farmer.onboarding_completed_at is None:
            farmer.onboarding_completed_at = now
        if not farmer.farm_profile_json:
            farmer.farm_profile_json = {
                "crops": ["Paddy (BPT-5204)"],
                "irrigation_method": "canal_turn",
                "soil_type": "Clay Loam",
            }
        await db.flush()

    req_cnt = 0
    if farmer and v_nodes:
        existing_walk_req = (
            await db.execute(select(WaterRequest.id).where(WaterRequest.reference_code == "WR-WALK-001"))
        ).scalars().first()
        if existing_walk_req is None:
            samples = [
                ("WR-WALK-001", "tail_end_deficit", 0.085, None, "Paddy flowering stage", "Tail reach minor canal pressure drop reported near culvert #4.", "submitted", 54),
                ("WR-WALK-002", "crop_stage_critical", 0.06, 0.06, "Paddy panicle initiation", "Approved supplemental irrigation turn for flowering crop.", "approved", 16),
                ("WR-WALK-003", "canal_repair", None, None, None, "Bank seepage noticed downstream of distributary bifurcation.", "under_review", 6),
                ("DRF-WALK-001", "low_rainfall", 0.04, None, "Pulses supplemental turn", "Saved offline draft awaiting field photo.", "draft", 2),
            ]
            for idx_s, (rcode, rtype, vol, app_vol, crop_n, desc, st, age_h) in enumerate(samples):
                wr = WaterRequest(
                    reference_code=rcode,
                    farmer_user_id=farmer.id,
                    village_lgd_code=v_nodes[0] if idx_s in {0, 1, 3} else v_nodes[idx_s % len(v_nodes)],
                    request_type=rtype,
                    crop_name="Paddy" if idx_s in {0, 1} else "Green Gram",
                    affected_area_acres=4.5,
                    requested_volume_mcm=vol,
                    approved_volume_mcm=app_vol,
                    crop_stage_note=crop_n,
                    description=desc,
                    status=st,
                    season=season,
                    year=year,
                    is_demo=True,
                    created_at=now - timedelta(hours=age_h),
                )
                db.add(wr)
                await db.flush()
                if st != "draft":
                    wr.evidence_summary_json = await compute_request_evidence(db, wr)
                    wr.evidence_checked_at = now
                req_cnt += 1

    soil_cnt = 0
    if v_nodes:
        ex_soil = (
            await db.execute(select(SoilReport.id).where(SoilReport.reference_code == "SOIL-WALK-001"))
        ).scalars().first()
        if ex_soil is None:
            from ml.ocr_eval.synthetic_cards import generate_synthetic_soil_card_suite

            synth_case = generate_synthetic_soil_card_suite()[0]
            s_key = "soil_reports/walkthrough/krishna_soil_lab_001.png"
            await get_storage_backend(cfg).save(key=s_key, content=synth_case.payload, content_type="image/png")
            ocr_out = run_soil_report_ocr_pipeline(payload=synth_case.payload, content_type="image/png", settings=cfg)
            ext = ocr_out.extraction

            db.add(
                SoilReport(
                    reference_code="SOIL-WALK-001",
                    farmer_user_id=farmer.id if farmer else None,
                    village_lgd_code=v_nodes[0],
                    sample_date=now - timedelta(days=2),
                    attachment_filename="krishna_soil_lab_001.png",
                    storage_key=s_key,
                    content_type="image/png",
                    file_size_bytes=len(synth_case.payload),
                    image_sha256=hashlib.sha256(synth_case.payload).hexdigest(),
                    sample_id_extracted=ext.sample_id_extracted if ext else "SHC-AP-2026-101",
                    preview_svg_note="Demo Soil Health Card PNG processed via local_structured_ocr.",
                    extracted_fields_json=ext.fields if ext else {"soil_texture": "Clay Loam", "ph": 7.4, "ec_ds_m": 0.68},
                    ocr_provider=ocr_out.ocr.provider_name if ocr_out.ocr else "local_structured_ocr",
                    ocr_raw_text=ocr_out.ocr.raw_text if ocr_out.ocr else None,
                    ocr_boxes_json=ext.boxes if ext else [],
                    ocr_field_confidences_json=ext.confidences if ext else {},
                    quality_gate_json=ocr_out.quality_gate.to_dict(),
                    ocr_status=ocr_out.ocr_status,
                    ocr_confidence=ext.overall_confidence if ext else 0.9,
                    assist_note=ocr_out.assist_note,
                    status="pending_verification",
                    is_demo=True,
                )
            )
            db.add(
                SoilReport(
                    reference_code="SOIL-WALK-002",
                    farmer_user_id=farmer.id if farmer else None,
                    village_lgd_code=v_nodes[min(1, len(v_nodes) - 1)],
                    sample_date=now - timedelta(days=5),
                    attachment_filename="krishna_soil_lab_002.png",
                    preview_svg_note="Demo alluvial soil summary awaiting officer review.",
                    extracted_fields_json={
                        "soil_texture": "Alluvial Silt",
                        "ph": 7.8,
                        "ec_ds_m": 1.12,
                        "organic_carbon_pct": 0.44,
                        "moisture_pct": 19.2,
                    },
                    ocr_status="partial",
                    ocr_confidence=0.81,
                    assist_note="Assistive OCR (demo-validated only): confirm EC value before verification.",
                    status="pending_verification",
                    is_demo=True,
                )
            )
            soil_cnt = 2

    # Seed sample DataSource, IngestionRun, GroundwaterObservation & ScheduledReport
    if (await db.execute(select(DataSource.id))).scalars().first() is None:
        db.add(
            DataSource(
                name="APWRD Demo Reservoir & Crop Baseline",
                provider="Q-WATER AP Demo Generator",
                license="CC-BY-4.0 / Synthetic Placeholder",
                notes="Synthetic operational telemetry until live APWRD / CWC / WRIS connectors are enabled.",
            )
        )
    if (await db.execute(select(IngestionRun.id))).scalars().first() is None:
        db.add(
            IngestionRun(
                connector_key="demo_walkthrough_telemetry",
                status="success",
                records_ingested=res_obs_cnt + canal_obs_cnt,
                missing_fields_count=0,
                quality_badge="demo_synthetic",
                is_demo=True,
                notes="Scripted Admin Portal walkthrough baseline.",
                started_at=now,
                finished_at=now,
            )
        )
    if v_nodes and (await db.execute(select(GroundwaterObservation.id))).scalars().first() is None:
        db.add(
            GroundwaterObservation(
                village_lgd_code=v_nodes[0],
                station_code="PZ-KRS-DEMO-01",
                observed_at=now - timedelta(days=3),
                depth_to_water_m=6.45,
                source="demo_piezometer_placeholder",
                quality="demo_synthetic",
                is_demo=True,
            )
        )
    if (await db.execute(select(ScheduledReport.id))).scalars().first() is None:
        db.add(
            ScheduledReport(
                name="Weekly Krishna Kharif Equity Digest",
                template_id="head_tail_fairness",
                format="pdf",
                scope_district_lgd=region_lgd,
                season=season,
                scenario="normal",
                cron_expr="0 7 * * 1",
                recipients_json=["water_admin@qwater-ap.demo", "auditor@qwater-ap.demo"],
                created_by=wa1.id,
            )
        )

    db.add(
        Notification(
            recipient_user_id=wa1.id,
            channel="in_app",
            title="Walkthrough Proposal Ready for Review",
            body=f"Plan {pending_run.run_code} completed MILP validation and awaits water_admin sign-off.",
            category="approval",
            reference_type="allocation_run",
            reference_id=pending_run.id,
        )
    )
    await db.commit()

    from app.transfer.demo_seed import seed_demo_transfer

    await seed_demo_transfer(
        db, region_lgd=region_lgd, season=season, year=year, seed=seed, settings=cfg
    )

    return DemoWalkthroughResult(
        approved_run_code=approved_run.run_code if approved_run else "NONE",
        pending_run_code=pending_run.run_code,
        reservoir_observations=res_obs_cnt,
        canal_observations=canal_obs_cnt,
        water_requests=req_cnt,
        soil_reports=soil_cnt,
        second_water_admin_email=wa2_email,
    )
