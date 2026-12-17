"""Assistive rule-based evidence checker, reach clustering, and fairness/bias reporting.

STRICT WORDING RULE: Output is purely assistive for authorized officials, never an automatic rejection,
and never uses accusatory language toward farmers.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.admin import SoilReport
from app.models.auth import User
from app.models.demand import VillageDemandPeriod, VillageStressIndex
from app.models.network import Canal, VillageSourceLink
from app.models.operations import AllocationResult, AllocationRun, WaterRequest
from app.models.regions import Village
from app.models.timeseries import CanalObservation, RainfallObservation, SatelliteObservation
from app.network.units import cusecs_to_m3s


FORBIDDEN_ACCUSATORY_TERMS = (
    "fraud",
    "fraudulent",
    "liar",
    "lying",
    "fake claim",
    "false claim",
    "cheating",
    "scam",
    "fabricating",
    "dishonest",
    "bogus",
)


def assert_neutral_wording(text: str) -> str:
    """Guarantee assistive text stays factual and respectful without accusatory accusations."""
    low = text.lower()
    for term in FORBIDDEN_ACCUSATORY_TERMS:
        if term in low:
            raise ValueError(f"Non-neutral wording detected: '{term}'")
    return text


async def compute_request_evidence(
    db: AsyncSession,
    req: WaterRequest,
) -> dict[str, Any]:
    """Cross-check an additional water request against FAO-56, EO telemetry, canal flow, soil & neighbors."""
    village = await db.get(Village, req.village_lgd_code)
    district_lgd = village.district_lgd_code if village else None

    factors: list[dict[str, Any]] = []
    support_pts = 0.0
    available_checks = 0

    # 1. FAO-56 demand vs current approved village allocation gap
    dem_rows = list(
        (
            await db.execute(
                select(VillageDemandPeriod)
                .where(
                    VillageDemandPeriod.village_lgd_code == req.village_lgd_code,
                    VillageDemandPeriod.scenario == "normal",
                    VillageDemandPeriod.period_type == "weekly",
                )
                .order_by(VillageDemandPeriod.period_index.asc())
            )
        )
        .scalars()
        .all()
    )
    alloc_res = (
        await db.execute(
            select(AllocationResult, AllocationRun)
            .join(AllocationRun, AllocationRun.id == AllocationResult.run_id)
            .where(
                AllocationResult.village_lgd_code == req.village_lgd_code,
                AllocationRun.status == "approved",
            )
            .order_by(AllocationRun.created_at.desc())
            .limit(1)
        )
    ).first()

    estimated_weekly_gap_m3: float | None = None
    if dem_rows:
        available_checks += 1
        seasonal_dem_mcm = sum(float(r.total_demand_m3) for r in dem_rows) / 1e6
        weekly_dem_m3 = float(dem_rows[0].total_demand_m3)
        if alloc_res is not None:
            res_row, run_row = alloc_res
            weekly_alloc_m3 = (float(res_row.allocated_mcm) * 1e6) / max(1, run_row.horizon_weeks)
            estimated_weekly_gap_m3 = max(0.0, weekly_dem_m3 - weekly_alloc_m3)
            deficit_mcm = max(0.0, float(res_row.deficit_mcm))
            if res_row.satisfaction_pct < 85.0 or deficit_mcm > 0.005:
                verdict = "supports"
                support_pts += 1.0
                detail = (
                    f"FAO-56 baseline shows {res_row.satisfaction_pct:.0f}% satisfaction "
                    f"(deficit ~{deficit_mcm:.3f} MCM; est. weekly gap ~{estimated_weekly_gap_m3:,.0f} m³)."
                )
            elif res_row.satisfaction_pct < 98.0:
                verdict = "neutral"
                support_pts += 0.5
                detail = f"Current approved allocation satisfies {res_row.satisfaction_pct:.0f}% of estimated demand."
            else:
                verdict = "does_not_support"
                detail = (
                    f"Estimated weekly gap under current plan is low ({res_row.satisfaction_pct:.0f}% satisfied). "
                    "More information needed on local crop stage or distribution interruption."
                )
        else:
            estimated_weekly_gap_m3 = round(weekly_dem_m3 * 0.2, 1)
            verdict = "supports"
            support_pts += 0.75
            detail = (
                f"Estimated seasonal FAO-56 need is {seasonal_dem_mcm:.3f} MCM; no active approved canal release "
                "plan is published yet."
            )
        factors.append(
            {
                "factor_key": "fao56_gap",
                "label": "Crop Demand vs Approved Plan",
                "verdict": verdict,
                "detail_neutral": assert_neutral_wording(detail),
                "source_label": "FAO-56 Baseline (Estimated)",
                "is_demo": any(r.is_demo for r in dem_rows),
            }
        )
    else:
        factors.append(
            {
                "factor_key": "fao56_gap",
                "label": "Crop Demand vs Approved Plan",
                "verdict": "unavailable",
                "detail_neutral": "No computed FAO-56 demand rows were found for this village yet.",
                "source_label": "Demand Engine",
                "is_demo": True,
            }
        )

    # 2. Earth Observation (NDVI / Soil Moisture) & Recent Rainfall
    sat = (
        await db.execute(
            select(SatelliteObservation)
            .where(SatelliteObservation.village_lgd_code == req.village_lgd_code)
            .order_by(SatelliteObservation.observed_at.desc())
            .limit(1)
        )
    ).scalar_one_or_none()
    vsi = (
        await db.execute(
            select(VillageStressIndex)
            .where(VillageStressIndex.village_lgd_code == req.village_lgd_code)
            .order_by(VillageStressIndex.computed_at.desc())
            .limit(1)
        )
    ).scalar_one_or_none()
    rain_rows = []
    if district_lgd is not None:
        cutoff = datetime.now(timezone.utc) - timedelta(days=14)
        rain_rows = list(
            (
                await db.execute(
                    select(RainfallObservation).where(
                        RainfallObservation.district_lgd_code == district_lgd,
                        RainfallObservation.observed_at >= cutoff,
                    )
                )
            )
            .scalars()
            .all()
        )

    if sat is not None or vsi is not None or rain_rows:
        available_checks += 1
        rain_14d_mm = round(sum(float(r.rainfall_mm) for r in rain_rows), 1)
        dry_signals: list[str] = []
        wet_signals: list[str] = []
        if sat is not None:
            if sat.soil_moisture_index < 0.35 or sat.ndvi_anomaly < -0.05:
                dry_signals.append(
                    f"surface soil moisture index {sat.soil_moisture_index:.2f}, NDVI anomaly {sat.ndvi_anomaly:+.2f}"
                )
            else:
                wet_signals.append(
                    f"surface soil moisture index {sat.soil_moisture_index:.2f}, NDVI anomaly {sat.ndvi_anomaly:+.2f}"
                )
        if vsi is not None and vsi.stress_category in {"high", "critical"}:
            dry_signals.append(f"village water-stress category '{vsi.stress_category}'")
        if rain_rows and rain_14d_mm < 15.0:
            dry_signals.append(f"recent 14-day rainfall {rain_14d_mm:.1f} mm")
        elif rain_rows and rain_14d_mm >= 45.0:
            wet_signals.append(f"recent 14-day rainfall {rain_14d_mm:.1f} mm")

        if dry_signals:
            verdict = "supports"
            support_pts += 1.0
            detail = "Satellite and weather records show moisture pressure: " + "; ".join(dry_signals) + "."
        elif wet_signals:
            verdict = "does_not_support"
            detail = (
                "Recent weather or satellite readings appear moderate/adequate ("
                + "; ".join(wet_signals)
                + "). More information needed on local field drainage or canal closure."
            )
        else:
            verdict = "neutral"
            support_pts += 0.5
            detail = "Satellite and weather indicators are within seasonal average ranges."
        factors.append(
            {
                "factor_key": "eo_weather",
                "label": "Satellite & Rainfall Conditions",
                "verdict": verdict,
                "detail_neutral": assert_neutral_wording(detail),
                "source_label": "Sentinel-2 / Weather Baseline",
                "is_demo": bool(sat.is_demo) if sat else True,
            }
        )
    else:
        factors.append(
            {
                "factor_key": "eo_weather",
                "label": "Satellite & Rainfall Conditions",
                "verdict": "unavailable",
                "detail_neutral": "Satellite moisture and local rainfall telemetry are unavailable for this period.",
                "source_label": "EO / Weather Telemetry",
                "is_demo": True,
            }
        )

    # 3. Canal reach & gauge flow deficit check
    vsl = (
        await db.execute(select(VillageSourceLink).where(VillageSourceLink.village_lgd_code == req.village_lgd_code))
    ).scalar_one_or_none()
    if vsl is not None:
        available_checks += 1
        canal = await db.get(Canal, vsl.canal_id) if vsl.canal_id else None
        obs = (
            await db.execute(
                select(CanalObservation)
                .where(CanalObservation.canal_id == vsl.canal_id)
                .order_by(CanalObservation.observed_at.desc())
                .limit(1)
            )
        ).scalar_one_or_none() if vsl.canal_id else None
        reach = vsl.reach_position or "middle"
        obs_cumecs = round(cusecs_to_m3s(obs.flow_cusecs), 2) if obs else None
        cap = float(canal.design_capacity_cumecs) if (canal and canal.design_capacity_cumecs) else None
        if reach == "tail" or (obs_cumecs is not None and cap and obs_cumecs < cap * 0.55):
            verdict = "supports"
            support_pts += 1.0
            flow_note = f" (latest observed flow {obs_cumecs} cumecs vs {cap} cumecs capacity)" if obs_cumecs is not None and cap else ""
            detail = f"Village sits on {reach} canal reach{flow_note}, where delivery lag is more likely."
        elif obs_cumecs is not None:
            verdict = "neutral"
            support_pts += 0.5
            detail = f"Linked {reach}-reach canal has recent flow reading of {obs_cumecs} cumecs."
        else:
            verdict = "neutral"
            support_pts += 0.5
            detail = f"Linked to {reach} reach; live gauge flow telemetry is pending verification."
        factors.append(
            {
                "factor_key": "canal_reach",
                "label": "Canal Reach & Flow Status",
                "verdict": verdict,
                "detail_neutral": assert_neutral_wording(detail),
                "source_label": canal.name_en if canal else "Canal Network",
                "is_demo": bool(canal.is_demo) if canal else True,
            }
        )

    # 4. Linked or recent Village Soil Report check (supporting context only)
    soil: SoilReport | None = None
    if req.soil_report_id:
        soil = await db.get(SoilReport, req.soil_report_id)
    if soil is None:
        soil = (
            await db.execute(
                select(SoilReport)
                .where(SoilReport.village_lgd_code == req.village_lgd_code)
                .order_by(SoilReport.created_at.desc())
                .limit(1)
            )
        ).scalar_one_or_none()
    if soil is not None and soil.extracted_fields_json:
        available_checks += 1
        fields = soil.farmer_corrected_fields_json or soil.extracted_fields_json
        texture = str(fields.get("soil_texture") or "Loam")
        ec = fields.get("ec_ds_m")
        fast_drain = any(k in texture.lower() for k in ("sandy", "red", "loamy"))
        saline = isinstance(ec, (int, float)) and float(ec) > 2.0
        if fast_drain or saline:
            verdict = "supports"
            support_pts += 0.75
            notes = []
            if fast_drain:
                notes.append(f"soil texture ({texture}) holds less moisture between turns")
            if saline:
                notes.append(f"measured EC ({ec} dS/m) suggests supplementary leaching need")
            detail = f"Soil report {soil.reference_code} notes " + " and ".join(notes) + "."
        else:
            verdict = "neutral"
            support_pts += 0.5
            detail = f"Soil report {soil.reference_code} ({texture}) recorded as supporting reference."
        factors.append(
            {
                "factor_key": "soil_report",
                "label": "Soil Health Card Reference",
                "verdict": verdict,
                "detail_neutral": assert_neutral_wording(detail),
                "source_label": soil.reference_code,
                "is_demo": soil.is_demo,
            }
        )

    # 5. Neighboring / same-reach cluster pattern (helps spot shared upstream bottlenecks)
    window_start = datetime.now(timezone.utc) - timedelta(days=14)
    same_village_siblings = list(
        (
            await db.execute(
                select(WaterRequest).where(
                    WaterRequest.id != req.id,
                    WaterRequest.village_lgd_code == req.village_lgd_code,
                    WaterRequest.status.in_(["submitted", "under_review", "approved", "partially_approved"]),
                    WaterRequest.created_at >= window_start,
                )
            )
        )
        .scalars()
        .all()
    )
    cluster_count = len(same_village_siblings)
    same_canal_count = 0
    if vsl is not None and vsl.canal_id:
        peer_villages = list(
            (
                await db.execute(
                    select(VillageSourceLink.village_lgd_code).where(VillageSourceLink.canal_id == vsl.canal_id)
                )
            )
            .scalars()
            .all()
        )
        if peer_villages:
            peer_reqs = (
                await db.execute(
                    select(WaterRequest.id).where(
                        WaterRequest.id != req.id,
                        WaterRequest.village_lgd_code.in_(peer_villages),
                        WaterRequest.status.in_(["submitted", "under_review", "approved", "partially_approved"]),
                        WaterRequest.created_at >= window_start,
                    )
                )
            ).scalars().all()
            same_canal_count = len(peer_reqs)

    if cluster_count > 0 or same_canal_count >= 2:
        available_checks += 1
        support_pts += 0.75
        total_cluster = max(cluster_count, same_canal_count)
        factors.append(
            {
                "factor_key": "reach_cluster",
                "label": "Corroborating Reach Requests",
                "verdict": "supports",
                "detail_neutral": assert_neutral_wording(
                    f"{total_cluster} related request(s) in this village/canal reach within 14 days may point to a shared supply constraint."
                ),
                "source_label": "Request Pattern Check",
                "is_demo": False,
            }
        )

    # 6. Check for neutral unusual patterns / clarification suggestions (never accusatory!)
    review_flags: list[str] = []
    if estimated_weekly_gap_m3 and req.requested_volume_mcm:
        req_m3 = req.requested_volume_mcm * 1e6
        if req_m3 > max(estimated_weekly_gap_m3 * 2.5, 50_000.0):
            review_flags.append(
                "Requested volume is higher than typical weekly crop gap — ask farmer to confirm affected acreage or duration."
            )
    cutoff_24h = datetime.now(timezone.utc) - timedelta(hours=24)
    recent_dupe = (
        await db.execute(
            select(WaterRequest.reference_code).where(
                WaterRequest.id != req.id,
                WaterRequest.farmer_user_id == req.farmer_user_id,
                WaterRequest.request_type == req.request_type,
                WaterRequest.status != "withdrawn",
                WaterRequest.created_at >= cutoff_24h,
            )
        )
    ).scalars().all()
    if recent_dupe:
        review_flags.append(
            f"A similar request ({recent_dupe[0]}) was logged in the last 24 hours; verify whether this updates or supplements it."
        )

    alignment_score = round(min(1.0, support_pts / max(1, available_checks)), 2)
    if available_checks == 0:
        band = "needs_clarification"
        narrative = "Supporting field data is currently limited. More information or field verification is recommended."
    elif alignment_score >= 0.7:
        band = "strongly_supported"
        narrative = "Available crop, moisture, and canal indicators align with an additional water allocation need."
    elif alignment_score >= 0.4:
        band = "partially_supported"
        narrative = "Some environmental indicators align; administrator review of local canal schedule is recommended."
    else:
        band = "needs_clarification"
        narrative = "Available regional averages show limited gap; more information needed from field check or farmer crop notes."

    suggested_mcm = round(estimated_weekly_gap_m3 / 1e6, 4) if estimated_weekly_gap_m3 is not None else req.requested_volume_mcm
    if suggested_mcm and req.requested_volume_mcm:
        suggested_mcm = min(req.requested_volume_mcm, max(0.0005, round(suggested_mcm, 4)))

    return {
        "is_assistive_only": True,
        "human_decision_required": True,
        "alignment_score": alignment_score,
        "summary_band": band,
        "narrative_neutral": assert_neutral_wording(narrative),
        "suggested_volume_mcm": suggested_mcm,
        "estimated_weekly_gap_m3": round(estimated_weekly_gap_m3, 1) if estimated_weekly_gap_m3 is not None else None,
        "cluster_siblings_count": max(cluster_count, same_canal_count),
        "neutral_review_flags": [assert_neutral_wording(f) for f in review_flags],
        "factors": factors,
        "checked_at": datetime.now(timezone.utc).isoformat(),
    }


async def compute_evidence_fairness_audit(db: AsyncSession) -> dict[str, Any]:
    """Audit request evidence scores and approval rates across reach, village size, and preferred language."""
    reqs = list(
        (await db.execute(select(WaterRequest).where(WaterRequest.status != "draft"))).scalars().all()
    )
    if not reqs:
        return {
            "total_requests_evaluated": 0,
            "by_reach": [],
            "by_language": [],
            "by_village_size": [],
            "disparity_alerts": [],
            "note": "Assistive fairness metrics populate as farmer requests are reviewed.",
        }

    users = {u.id: u for u in (await db.execute(select(User).where(User.role_id == "farmer"))).scalars().all()}
    villages = {v.lgd_code: v for v in (await db.execute(select(Village))).scalars().all()}
    vsl_map = {v.village_lgd_code: v.reach_position for v in (await db.execute(select(VillageSourceLink))).scalars().all()}

    def _agg(bucket_fn: Any) -> list[dict[str, Any]]:
        buckets: dict[str, dict[str, Any]] = {}
        for r in reqs:
            key = bucket_fn(r)
            b = buckets.setdefault(key, {"group": key, "total": 0, "approved_or_partial": 0, "score_sum": 0.0, "scored": 0})
            b["total"] += 1
            if r.status in {"approved", "partially_approved", "included_in_run", "fulfilled"}:
                b["approved_or_partial"] += 1
            ev = r.evidence_summary_json or {}
            if isinstance(ev.get("alignment_score"), (int, float)):
                b["score_sum"] += float(ev["alignment_score"])
                b["scored"] += 1
        out: list[dict[str, Any]] = []
        for k, b in sorted(buckets.items()):
            out.append(
                {
                    "group": k,
                    "total": b["total"],
                    "approval_rate": round(b["approved_or_partial"] / max(1, b["total"]), 3),
                    "mean_evidence_score": round(b["score_sum"] / max(1, b["scored"]), 3) if b["scored"] else None,
                }
            )
        return out

    by_reach = _agg(lambda r: vsl_map.get(r.village_lgd_code) or "unassigned")
    by_lang = _agg(lambda r: (users[r.farmer_user_id].preferred_locale if r.farmer_user_id in users else "en") or "en")

    def _size_band(r: WaterRequest) -> str:
        v = villages.get(r.village_lgd_code)
        area = float(v.area_sq_km) if (v and v.area_sq_km) else 8.0
        if area < 6.0:
            return "small (<6 km2)"
        if area <= 15.0:
            return "medium (6-15 km2)"
        return "large (>15 km2)"

    by_size = _agg(_size_band)

    alerts: list[str] = []
    for label, grp in (("canal reach", by_reach), ("language", by_lang), ("village size", by_size)):
        rates = [g["approval_rate"] for g in grp if g["total"] >= 2]
        if len(rates) >= 2 and (max(rates) - min(rates)) > 0.25:
            alerts.append(
                f"Noticeable approval-rate spread ({min(rates):.0%}–{max(rates):.0%}) across {label} groups; review queue criteria for balance."
            )

    return {
        "total_requests_evaluated": len(reqs),
        "by_reach": by_reach,
        "by_language": by_lang,
        "by_village_size": by_size,
        "disparity_alerts": alerts,
        "note": "Assistive equity check across reach, village size, and preferred farmer language.",
    }
