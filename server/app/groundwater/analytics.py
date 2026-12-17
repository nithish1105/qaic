"""Hydrogeological analytics: station trends, IDW/Ordinary Kriging maps, signal attribution, WTF/SWB/Seepage recharge, and command-area feedback."""

from __future__ import annotations

import math
from datetime import datetime, timedelta, timezone
from statistics import mean, median
from typing import Any

import numpy as np
from scipy import stats as scipy_stats
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.demand import VillageDemandPeriod
from app.models.iot import (
    AquiferParameter,
    DeviceInstallation,
    GroundwaterStressThreshold,
    IoTDevice,
    SensorRollupDaily,
)
from app.models.network import CanalEdge, CanalNode, CommandArea
from app.models.regions import Mandal, Village
from app.models.timeseries import (
    CanalObservation,
    GroundwaterObservation,
    RainfallObservation,
    SensorReading,
)
from app.network.units import cusecs_to_m3s


def _haversine_km(lon1: float, lat1: float, lon2: float, lat2: float) -> float:
    r = 6371.0
    phi1, phi2 = math.radians(lat1), math.radians(lat2)
    dphi = math.radians(lat2 - lat1)
    dl = math.radians(lon2 - lon1)
    a = math.sin(dphi / 2.0) ** 2 + math.cos(phi1) * math.cos(phi2) * math.sin(dl / 2.0) ** 2
    return r * 2.0 * math.atan2(math.sqrt(a), math.sqrt(max(0.0, 1.0 - a)))


def compute_mann_kendall_and_ols(times_days: list[float], depths_m: list[float]) -> dict[str, Any]:
    """Compute Mann-Kendall S/Z/p, Theil-Sen median slope, and OLS depth trend (m/yr)."""
    n = len(depths_m)
    if n < 3:
        return {
            "n_points": n,
            "ols_depth_slope_m_yr": 0.0,
            "ols_p_value": 1.0,
            "sen_depth_slope_m_yr": 0.0,
            "mk_s": 0,
            "mk_z": 0.0,
            "mk_p_value": 1.0,
            "statistically_significant": False,
            "direction": "insufficient_data",
        }

    years = [t / 365.25 for t in times_days]
    ols = scipy_stats.linregress(years, depths_m)
    ols_slope = float(ols.slope) if not math.isnan(float(ols.slope)) else 0.0
    ols_p = float(ols.pvalue) if not math.isnan(float(ols.pvalue)) else 1.0

    # Pairwise slopes & Mann-Kendall S
    s_stat = 0
    slopes: list[float] = []
    for i in range(n - 1):
        for j in range(i + 1, n):
            diff = depths_m[j] - depths_m[i]
            if diff > 1e-6:
                s_stat += 1
            elif diff < -1e-6:
                s_stat -= 1
            dt_yr = years[j] - years[i]
            if dt_yr > 1e-6:
                slopes.append(diff / dt_yr)

    sen_slope = float(median(slopes)) if slopes else ols_slope
    var_s = (n * (n - 1) * (2 * n + 5)) / 18.0
    if s_stat > 0:
        z_mk = (s_stat - 1.0) / math.sqrt(max(1e-9, var_s))
    elif s_stat < 0:
        z_mk = (s_stat + 1.0) / math.sqrt(max(1e-9, var_s))
    else:
        z_mk = 0.0
    p_mk = float(2.0 * scipy_stats.norm.sf(abs(z_mk)))

    significant = (n >= 6) and (min(ols_p, p_mk) < 0.05)
    # Depth below ground increasing => water table falling; depth decreasing => water level rising
    if sen_slope <= -0.10 or ols_slope <= -0.10:
        direction = "rising"
    elif sen_slope >= 0.10 or ols_slope >= 0.10:
        direction = "falling"
    else:
        direction = "stable"

    return {
        "n_points": n,
        "ols_depth_slope_m_yr": round(ols_slope, 4),
        "ols_p_value": round(ols_p, 5),
        "sen_depth_slope_m_yr": round(sen_slope, 4),
        "mk_s": s_stat,
        "mk_z": round(z_mk, 4),
        "mk_p_value": round(p_mk, 5),
        "statistically_significant": bool(significant),
        "direction": direction,
    }


def classify_groundwater_stress(
    *,
    latest_depth_m: float,
    decline_m_year: float,
    thresholds: list[GroundwaterStressThreshold] | None = None,
) -> dict[str, Any]:
    """Classify piezometer status against configurable depth & trend thresholds."""
    ordered = sorted(thresholds or [], key=lambda x: x.min_depth_m, reverse=True)
    for thr in ordered:
        depth_hit = latest_depth_m >= thr.min_depth_m and (thr.max_depth_m is None or latest_depth_m <= thr.max_depth_m)
        trend_hit = thr.min_decline_m_year > 0 and decline_m_year >= thr.min_decline_m_year
        if depth_hit or trend_hit:
            return {"category": thr.category, "source_note": thr.source_note}

    # Built-in fallback if threshold table is empty
    if latest_depth_m > 16.0 or decline_m_year > 0.30:
        return {"category": "over_exploited", "source_note": "CGWB default norm (>16m or >0.3m/yr decline)"}
    if latest_depth_m >= 12.0 or decline_m_year >= 0.15:
        return {"category": "critical", "source_note": "CGWB default norm (12-16m)"}
    if latest_depth_m >= 8.0 or decline_m_year >= 0.05:
        return {"category": "semi_critical", "source_note": "CGWB default norm (8-12m)"}
    return {"category": "safe", "source_note": "CGWB default norm (<8m)"}


async def _load_validated_station_points(
    db: AsyncSession,
    *,
    station_code: str,
    device_id: str | None = None,
    days: int = 365,
) -> list[dict[str, Any]]:
    """Prefer fast daily rollups for dashboards when available, augmented with validated GW observations."""
    cutoff = datetime.now(timezone.utc) - timedelta(days=days)
    roll_rows = list(
        (
            await db.execute(
                select(SensorRollupDaily)
                .where(
                    SensorRollupDaily.sensor_id == station_code,
                    SensorRollupDaily.metric_type == "depth_to_water_m",
                    SensorRollupDaily.bucket_date >= cutoff,
                )
                .order_by(SensorRollupDaily.bucket_date.asc())
            )
        )
        .scalars()
        .all()
    )
    if len(roll_rows) >= 3:
        # Join elevation from installation if known
        inst = (
            await db.execute(select(DeviceInstallation).where(DeviceInstallation.station_code == station_code))
        ).scalar_one_or_none()
        mp_elev = (float(inst.elevation_masl) + float(inst.measuring_point_height_m)) if inst else 20.0
        pts: list[dict[str, Any]] = []
        for r in roll_rows:
            dt = r.bucket_date if r.bucket_date.tzinfo else r.bucket_date.replace(tzinfo=timezone.utc)
            pts.append(
                {
                    "date": dt.isoformat(),
                    "timestamp_sec": dt.timestamp(),
                    "depth_to_water_m": round(float(r.mean_value), 3),
                    "min_depth_m": round(float(r.min_value), 3),
                    "max_depth_m": round(float(r.max_value), 3),
                    "water_level_masl": round(mp_elev - float(r.mean_value), 3),
                    "quality": "good" if r.good_count >= r.suspect_count else "suspect",
                    "sample_count": r.sample_count,
                    "source_layer": "rollup_daily",
                }
            )
        return pts

    gw_rows = list(
        (
            await db.execute(
                select(GroundwaterObservation)
                .where(
                    GroundwaterObservation.station_code == station_code,
                    GroundwaterObservation.observed_at >= cutoff,
                    GroundwaterObservation.quality != "bad",
                )
                .order_by(GroundwaterObservation.observed_at.asc())
            )
        )
        .scalars()
        .all()
    )
    inst = (
        await db.execute(select(DeviceInstallation).where(DeviceInstallation.station_code == station_code))
    ).scalar_one_or_none()
    mp_elev = (float(inst.elevation_masl) + float(inst.measuring_point_height_m)) if inst else 20.0
    out: list[dict[str, Any]] = []
    for g in gw_rows:
        dt = g.observed_at if g.observed_at.tzinfo else g.observed_at.replace(tzinfo=timezone.utc)
        wl = g.water_level_masl if g.water_level_masl is not None else (mp_elev - float(g.depth_to_water_m))
        out.append(
            {
                "date": dt.isoformat(),
                "timestamp_sec": dt.timestamp(),
                "depth_to_water_m": round(float(g.depth_to_water_m), 3),
                "min_depth_m": round(float(g.depth_to_water_m), 3),
                "max_depth_m": round(float(g.depth_to_water_m), 3),
                "water_level_masl": round(float(wl), 3),
                "quality": g.quality,
                "sample_count": 1,
                "source_layer": "observations",
            }
        )
    return out


async def get_station_series(
    db: AsyncSession,
    *,
    station_code: str,
    days: int = 240,
) -> dict[str, Any] | None:
    """Return full station metadata, depth & head series, pre/post monsoon delta, trend, and nearby peers."""
    inst = (
        await db.execute(select(DeviceInstallation).where(DeviceInstallation.station_code == station_code))
    ).scalar_one_or_none()
    dev = await db.get(IoTDevice, inst.device_id) if inst else None

    pts = await _load_validated_station_points(db, station_code=station_code, device_id=dev.id if dev else None, days=days)
    if inst is None and not pts:
        return None

    # Exclude 'bad' from trend calculations; compute statistics only over 'good' readings when >=3 exist
    clean_pts = [p for p in pts if p["quality"] == "good"] or [p for p in pts if p["quality"] != "bad"]
    t0 = clean_pts[0]["timestamp_sec"] if clean_pts else 0.0
    t_days = [(p["timestamp_sec"] - t0) / 86400.0 for p in clean_pts]
    depths = [float(p["depth_to_water_m"]) for p in clean_pts]
    trend = compute_mann_kendall_and_ols(t_days, depths)

    # Pre vs post monsoon / early vs recent baseline comparison
    pre_depth = clean_pts[0]["depth_to_water_m"] if clean_pts else None
    post_depth = clean_pts[-1]["depth_to_water_m"] if clean_pts else None
    pre_post_rise_m = round(pre_depth - post_depth, 3) if (pre_depth is not None and post_depth is not None) else None

    # Monthly seasonal pattern
    by_month: dict[int, list[float]] = {}
    for p in clean_pts:
        m = datetime.fromisoformat(p["date"]).month
        by_month.setdefault(m, []).append(float(p["depth_to_water_m"]))
    seasonal_pattern = [
        {"month": m, "mean_depth_m": round(mean(vals), 3), "samples": len(vals)}
        for m, vals in sorted(by_month.items())
    ]

    thresholds = list((await db.execute(select(GroundwaterStressThreshold))).scalars().all())
    latest_d = float(clean_pts[-1]["depth_to_water_m"]) if clean_pts else 0.0
    stress_info = classify_groundwater_stress(
        latest_depth_m=latest_d,
        decline_m_year=float(trend["sen_depth_slope_m_yr"]),
        thresholds=thresholds,
    )

    # Nearby piezometer comparison
    nearby_peers: list[dict[str, Any]] = []
    if inst is not None:
        all_inst = list(
            (
                await db.execute(
                    select(DeviceInstallation).where(
                        DeviceInstallation.district_lgd_code == inst.district_lgd_code,
                        DeviceInstallation.station_code != station_code,
                    )
                )
            )
            .scalars()
            .all()
        )
        for peer in all_inst:
            peer_dev = await db.get(IoTDevice, peer.device_id)
            if not peer_dev or peer_dev.device_type_code != "piezometer_dwlr":
                continue
            dist_km = _haversine_km(inst.longitude, inst.latitude, peer.longitude, peer.latitude)
            peer_pts = await _load_validated_station_points(db, station_code=peer.station_code, days=days)
            peer_latest = peer_pts[-1]["depth_to_water_m"] if peer_pts else None
            nearby_peers.append(
                {
                    "station_code": peer.station_code,
                    "site_name": peer.site_name,
                    "distance_km": round(dist_km, 2),
                    "latest_depth_m": peer_latest,
                    "device_status": peer_dev.status,
                }
            )
        nearby_peers.sort(key=lambda x: x["distance_km"])

    return {
        "station_code": station_code,
        "site_name": inst.site_name if inst else station_code,
        "district_lgd_code": inst.district_lgd_code if inst else None,
        "village_lgd_code": inst.village_lgd_code if inst else None,
        "latitude": inst.latitude if inst else None,
        "longitude": inst.longitude if inst else None,
        "elevation_masl": inst.elevation_masl if inst else None,
        "measuring_point_height_m": inst.measuring_point_height_m if inst else None,
        "sensor_depth_m": inst.sensor_depth_m if inst else None,
        "aquifer_type": inst.aquifer_type if inst else None,
        "device_status": dev.status if dev else "unknown",
        "is_demo": bool(inst.is_demo if inst else True),
        "latest_depth_m": post_depth,
        "latest_head_masl": clean_pts[-1]["water_level_masl"] if clean_pts else None,
        "pre_monsoon_depth_m": pre_depth,
        "post_monsoon_depth_m": post_depth,
        "pre_to_post_rise_m": pre_post_rise_m,
        "stress": stress_info,
        "trend": trend,
        "seasonal_pattern": seasonal_pattern,
        "nearby_wells": nearby_peers[:6],
        "series": pts,
    }


def _ordinary_kriging_2d(
    xs: np.ndarray,
    ys: np.ndarray,
    zs: np.ndarray,
    qx: float,
    qy: float,
    *,
    sill: float,
    range_deg: float,
    nugget: float,
) -> tuple[float, float]:
    """Isotropic Ordinary Kriging point estimate and uncertainty std error."""
    n = len(zs)
    if n < 3:
        dists = np.hypot(xs - qx, ys - qy) + 1e-6
        w = 1.0 / (dists**2)
        est = float(np.sum(w * zs) / np.sum(w))
        return est, float(np.std(zs))

    def _gamma(h: np.ndarray) -> np.ndarray:
        hr = np.minimum(1.0, h / max(1e-4, range_deg))
        sv = np.where(h < 1e-9, 0.0, nugget + (sill - nugget) * (1.5 * hr - 0.5 * (hr**3)))
        return sv

    coords = np.column_stack([xs, ys])
    dmat = np.sqrt(np.sum((coords[:, None, :] - coords[None, :, :]) ** 2, axis=-1))
    mat = np.ones((n + 1, n + 1), dtype=float)
    mat[:n, :n] = _gamma(dmat)
    mat[n, n] = 0.0
    mat[:n, :n] += np.eye(n) * 1e-6

    d0 = np.hypot(xs - qx, ys - qy)
    rhs = np.ones(n + 1, dtype=float)
    rhs[:n] = _gamma(d0)
    try:
        sol = np.linalg.solve(mat, rhs)
        weights = sol[:n]
        lagrange = sol[n]
        est = float(np.dot(weights, zs))
        var = max(0.0, float(np.dot(weights, rhs[:n]) + lagrange))
        return est, math.sqrt(var)
    except np.linalg.LinAlgError:
        dists = np.hypot(xs - qx, ys - qy) + 1e-6
        w = 1.0 / (dists**2)
        return float(np.sum(w * zs) / np.sum(w)), float(np.std(zs))


async def get_level_change_surface(
    db: AsyncSession,
    *,
    district_lgd: int | None = None,
    method: str = "kriging",
    grid_n: int = 8,
) -> dict[str, Any]:
    """Compute spatial water-level change surface (kriging or idw), LOO-CV RMSE, mandal summaries & station density."""
    stmt = (
        select(DeviceInstallation, IoTDevice)
        .join(IoTDevice, IoTDevice.id == DeviceInstallation.device_id)
        .where(IoTDevice.device_type_code == "piezometer_dwlr")
    )
    if district_lgd is not None:
        stmt = stmt.where(DeviceInstallation.district_lgd_code == district_lgd)
    pairs = (await db.execute(stmt)).all()

    stations_used: list[dict[str, Any]] = []
    for inst, dev in pairs:
        if dev.status in {"faulty", "revoked"}:
            continue
        pts = await _load_validated_station_points(db, station_code=inst.station_code, days=240)
        good = [p for p in pts if p["quality"] == "good"]
        if len(good) < 2:
            continue
        change_m = round(float(good[0]["depth_to_water_m"]) - float(good[-1]["depth_to_water_m"]), 3)
        stations_used.append(
            {
                "station_code": inst.station_code,
                "site_name": inst.site_name,
                "mandal_lgd_code": inst.mandal_lgd_code,
                "lon": float(inst.longitude),
                "lat": float(inst.latitude),
                "change_m": change_m,
                "latest_depth_m": float(good[-1]["depth_to_water_m"]),
            }
        )

    if len(stations_used) < 2:
        return {
            "method": method,
            "station_count": len(stations_used),
            "station_density_per_100km2": 0.0,
            "reliability_status": "unreliable_sparse_network",
            "reliability_warning": "At least 2-3 validated piezometers with good readings are needed to interpolate level change.",
            "loocv_rmse_m": None,
            "grid_points": [],
            "mandal_summaries": [],
            "stations_used": stations_used,
            "is_demo": True,
        }

    xs = np.array([s["lon"] for s in stations_used], dtype=float)
    ys = np.array([s["lat"] for s in stations_used], dtype=float)
    zs = np.array([s["change_m"] for s in stations_used], dtype=float)

    lon_span = max(0.15, float(np.max(xs) - np.min(xs)) * 1.4)
    lat_span = max(0.15, float(np.max(ys) - np.min(ys)) * 1.4)
    approx_area_km2 = max(50.0, (lon_span * 105.0) * (lat_span * 111.0))
    density_per_100km2 = round((len(stations_used) / approx_area_km2) * 100.0, 3)

    sill = max(0.05, float(np.var(zs)) * 1.15)
    nugget = sill * 0.15
    range_deg = max(0.25, math.hypot(lon_span, lat_span) * 0.75)

    # Leave-one-out CV RMSE
    sq_errs: list[float] = []
    for i in range(len(stations_used)):
        mx = np.delete(xs, i)
        my = np.delete(ys, i)
        mz = np.delete(zs, i)
        if method == "kriging" and len(mz) >= 3:
            pred, _ = _ordinary_kriging_2d(mx, my, mz, float(xs[i]), float(ys[i]), sill=sill, range_deg=range_deg, nugget=nugget)
        else:
            d = np.hypot(mx - xs[i], my - ys[i]) + 1e-6
            w = 1.0 / (d**2)
            pred = float(np.sum(w * mz) / np.sum(w))
        sq_errs.append((pred - float(zs[i])) ** 2)
    loocv_rmse = round(math.sqrt(sum(sq_errs) / max(1, len(sq_errs))), 3)

    min_x, max_x = float(np.min(xs)) - 0.04, float(np.max(xs)) + 0.04
    min_y, max_y = float(np.min(ys)) - 0.04, float(np.max(ys)) + 0.04
    gx_vals = np.linspace(min_x, max_x, grid_n)
    gy_vals = np.linspace(min_y, max_y, grid_n)

    grid_points: list[dict[str, Any]] = []
    for gx in gx_vals:
        for gy in gy_vals:
            if method == "kriging" and len(zs) >= 3:
                est, std_err = _ordinary_kriging_2d(xs, ys, zs, float(gx), float(gy), sill=sill, range_deg=range_deg, nugget=nugget)
            else:
                d = np.hypot(xs - gx, ys - gy) + 1e-6
                w = 1.0 / (d**2)
                est = float(np.sum(w * zs) / np.sum(w))
                min_dist_km = float(np.min(d)) * 110.0
                std_err = round(max(0.05, loocv_rmse * (1.0 + min_dist_km / 25.0)), 3)
            grid_points.append(
                {
                    "lon": round(float(gx), 5),
                    "lat": round(float(gy), 5),
                    "level_change_m": round(est, 3),
                    "uncertainty_m": round(std_err, 3),
                }
            )

    mandal_map = {
        m.lgd_code: m.name_en
        for m in (await db.execute(select(Mandal))).scalars().all()
    }
    by_mandal: dict[int | None, list[dict[str, Any]]] = {}
    for s in stations_used:
        by_mandal.setdefault(s["mandal_lgd_code"], []).append(s)

    mandal_summaries = [
        {
            "mandal_lgd_code": m_lgd,
            "mandal_name_en": mandal_map.get(m_lgd, "Unassigned Mandal") if m_lgd else "Unassigned Mandal",
            "station_count": len(items),
            "mean_level_change_m": round(mean(x["change_m"] for x in items), 3),
            "mean_latest_depth_m": round(mean(x["latest_depth_m"] for x in items), 3),
        }
        for m_lgd, items in by_mandal.items()
    ]

    reliable = len(stations_used) >= 3 and density_per_100km2 >= 0.5
    return {
        "method": method,
        "method_label": "Ordinary Kriging (Spherical Variogram)" if method == "kriging" else "Inverse Distance Weighting (IDW p=2)",
        "station_count": len(stations_used),
        "station_density_per_100km2": density_per_100km2,
        "reliability_status": "moderate_density" if reliable else "unreliable_sparse_network",
        "reliability_warning": (
            None
            if reliable
            else "Sparse monitoring network density (< 3 stations or < 0.5/100 km²): interpolated surface uncertainty is high."
        ),
        "loocv_rmse_m": loocv_rmse,
        "grid_points": grid_points,
        "mandal_summaries": mandal_summaries,
        "stations_used": stations_used,
        "is_demo": True,
    }


async def get_groundwater_trends(
    db: AsyncSession,
    *,
    district_lgd: int | None = None,
) -> dict[str, Any]:
    """Summarize station trends + transparent rainfall, canal-seepage, and pumping signal separation."""
    stmt = (
        select(DeviceInstallation, IoTDevice)
        .join(IoTDevice, IoTDevice.id == DeviceInstallation.device_id)
        .where(IoTDevice.device_type_code == "piezometer_dwlr")
    )
    if district_lgd is not None:
        stmt = stmt.where(DeviceInstallation.district_lgd_code == district_lgd)
    pairs = (await db.execute(stmt)).all()

    thresholds = list((await db.execute(select(GroundwaterStressThreshold))).scalars().all())
    station_summaries: list[dict[str, Any]] = []
    rising_deltas_all: list[float] = []
    rain_daily_by_date: dict[str, float] = {}
    canal_daily_by_date: dict[str, float] = {}

    rain_rows = list(
        (
            await db.execute(
                select(RainfallObservation).order_by(RainfallObservation.observed_at.desc()).limit(180)
            )
        )
        .scalars()
        .all()
    )
    for rr in rain_rows:
        if rr.quality != "bad":
            dkey = rr.observed_at.date().isoformat()
            rain_daily_by_date[dkey] = max(rain_daily_by_date.get(dkey, 0.0), float(rr.rainfall_mm))

    canal_rows = list(
        (
            await db.execute(
                select(CanalObservation).order_by(CanalObservation.observed_at.desc()).limit(180)
            )
        )
        .scalars()
        .all()
    )
    for cr in canal_rows:
        if cr.quality != "bad":
            dkey = cr.observed_at.date().isoformat()
            canal_daily_by_date[dkey] = canal_daily_by_date.get(dkey, 0.0) + float(cr.flow_cusecs)

    pair_rain_x: list[float] = []
    pair_gw_y: list[float] = []
    pair_canal_x: list[float] = []
    pair_canal_y: list[float] = []

    for inst, dev in pairs:
        pts = await _load_validated_station_points(db, station_code=inst.station_code, days=240)
        good = [p for p in pts if p["quality"] == "good"]
        t0 = good[0]["timestamp_sec"] if good else 0.0
        trend = compute_mann_kendall_and_ols(
            [(p["timestamp_sec"] - t0) / 86400.0 for p in good],
            [float(p["depth_to_water_m"]) for p in good],
        )
        latest_d = float(good[-1]["depth_to_water_m"]) if good else None
        st_class = (
            classify_groundwater_stress(
                latest_depth_m=latest_d,
                decline_m_year=float(trend["sen_depth_slope_m_yr"]),
                thresholds=thresholds,
            )
            if latest_d is not None
            else {"category": "unavailable", "source_note": "No validated good readings."}
        )
        pre_post = (
            round(float(good[0]["depth_to_water_m"]) - float(good[-1]["depth_to_water_m"]), 3)
            if len(good) >= 2
            else None
        )
        station_summaries.append(
            {
                "station_code": inst.station_code,
                "site_name": inst.site_name,
                "village_lgd_code": inst.village_lgd_code,
                "device_status": dev.status,
                "latest_depth_m": latest_d,
                "pre_to_post_rise_m": pre_post,
                "stress": st_class,
                "trend": trend,
                "is_demo": inst.is_demo,
            }
        )

        if len(good) >= 6:
            for idx in range(1, len(good)):
                dh = float(good[idx - 1]["depth_to_water_m"]) - float(good[idx]["depth_to_water_m"])
                rising_deltas_all.append(dh)
                d_str = good[idx]["date"][:10]
                if d_str in rain_daily_by_date:
                    pair_rain_x.append(rain_daily_by_date[d_str])
                    pair_gw_y.append(dh)
                if d_str in canal_daily_by_date:
                    pair_canal_x.append(canal_daily_by_date[d_str])
                    pair_canal_y.append(dh)

    # Simple documented correlation attribution; refuse claims when insufficient overlap/variance
    def _safe_corr(xs_l: list[float], ys_l: list[float]) -> float | None:
        if len(xs_l) < 8 or float(np.std(xs_l)) < 1e-6 or float(np.std(ys_l)) < 1e-6:
            return None
        c, _ = scipy_stats.pearsonr(xs_l, ys_l)
        return None if math.isnan(float(c)) else round(float(c), 3)

    rain_r = _safe_corr(pair_rain_x, pair_gw_y)
    canal_r = _safe_corr(pair_canal_x, pair_canal_y)
    signal_note = (
        "Correlation diagnostics compare daily water-level rise against validated rainfall and canal discharge; "
        "correlation alone does not establish causal extraction share without metered pumping logs."
    )
    if rain_r is None and canal_r is None:
        signal_status = "insufficient_data"
    else:
        signal_status = "indicative_only"

    return {
        "district_lgd": district_lgd,
        "stations": station_summaries,
        "signal_separation": {
            "status": signal_status,
            "rainfall_response_r": rain_r,
            "canal_seepage_r": canal_r,
            "pumping_meter_coverage": "unavailable",
            "note": signal_note,
        },
        "is_demo": True,
    }


def compute_wtf_recharge(
    *,
    water_level_rise_m: float,
    specific_yield: float,
    specific_yield_uncertainty: float,
    aquifer_area_ha: float,
    area_uncertainty_pct: float,
    recession_rate_m_day: float = 0.0,
    duration_days: int = 90,
) -> dict[str, Any]:
    """Pure deterministic Water-Table Fluctuation calculation with recession correction & propagated uncertainty bounds."""
    recession_corr_m = max(0.0, recession_rate_m_day * max(0, duration_days))
    eff_rise_m = max(0.0, water_level_rise_m + recession_corr_m)
    area_m2 = aquifer_area_ha * 10_000.0
    central_mcm = (area_m2 * specific_yield * eff_rise_m) / 1_000_000.0

    sy_low = max(0.005, specific_yield - specific_yield_uncertainty)
    sy_high = specific_yield + specific_yield_uncertainty
    a_low = area_m2 * max(0.1, 1.0 - area_uncertainty_pct / 100.0)
    a_high = area_m2 * (1.0 + area_uncertainty_pct / 100.0)

    low_mcm = (a_low * sy_low * eff_rise_m) / 1_000_000.0
    high_mcm = (a_high * sy_high * eff_rise_m) / 1_000_000.0

    return {
        "observed_rise_m": round(water_level_rise_m, 4),
        "recession_correction_m": round(recession_corr_m, 4),
        "effective_rise_m": round(eff_rise_m, 4),
        "recharge_mcm": round(central_mcm, 3),
        "recharge_mcm_low": round(low_mcm, 3),
        "recharge_mcm_high": round(high_mcm, 3),
    }


async def estimate_groundwater_recharge(
    db: AsyncSession,
    *,
    district_lgd: int = 510,
    duration_days: int = 90,
    include_swb: bool = True,
    include_seepage: bool = True,
) -> dict[str, Any]:
    """Compute clearly caveated groundwater recharge estimate; REFUSE volume output if required parameters are missing."""
    param = (
        await db.execute(
            select(AquiferParameter)
            .where(AquiferParameter.district_lgd_code == district_lgd)
            .order_by(AquiferParameter.updated_at.desc())
        )
    ).scalars().first()

    missing_params: list[str] = []
    if param is None:
        missing_params.extend(["aquifer_parameter_record", "specific_yield", "aquifer_area_ha"])
    else:
        if param.specific_yield is None or param.specific_yield <= 0:
            missing_params.append("specific_yield")
        if param.aquifer_area_ha is None or param.aquifer_area_ha <= 0:
            missing_params.append("aquifer_area_ha")

    # Gather average validated water-level rise across non-faulty piezometers in district
    stmt = (
        select(DeviceInstallation, IoTDevice)
        .join(IoTDevice, IoTDevice.id == DeviceInstallation.device_id)
        .where(
            DeviceInstallation.district_lgd_code == district_lgd,
            IoTDevice.device_type_code == "piezometer_dwlr",
            IoTDevice.status.notin_(["faulty", "revoked"]),
        )
    )
    pz_pairs = (await db.execute(stmt)).all()
    rises_m: list[float] = []
    for inst, _ in pz_pairs:
        pts = await _load_validated_station_points(db, station_code=inst.station_code, days=240)
        good = [p for p in pts if p["quality"] == "good"]
        if len(good) >= 2:
            rises_m.append(float(good[0]["depth_to_water_m"]) - float(good[-1]["depth_to_water_m"]))

    if not rises_m:
        missing_params.append("validated_piezometer_pre_post_observations")

    if missing_params:
        return {
            "status": "parameters_missing",
            "district_lgd": district_lgd,
            "missing_parameters": sorted(set(missing_params)),
            "method": "Water-Table Fluctuation (WTF) — Blocked",
            "recharge_mcm": None,
            "recharge_range_mcm": None,
            "statement": (
                "Refused to compute recharge volume because required hydrogeological inputs are missing: "
                + ", ".join(sorted(set(missing_params)))
            ),
            "assumptions": [
                "Water-level rise alone does not prove recharge volume without calibrated specific yield and effective aquifer area."
            ],
            "is_demo": True,
        }

    assert param is not None and param.specific_yield is not None and param.aquifer_area_ha is not None
    mean_rise_m = max(0.0, float(mean(rises_m)))
    wtf = compute_wtf_recharge(
        water_level_rise_m=mean_rise_m,
        specific_yield=float(param.specific_yield),
        specific_yield_uncertainty=float(param.specific_yield_uncertainty),
        aquifer_area_ha=float(param.aquifer_area_ha),
        area_uncertainty_pct=float(param.area_uncertainty_pct),
        recession_rate_m_day=float(param.recession_rate_m_day),
        duration_days=duration_days,
    )

    # Optional Soil-Water Balance (Prompt 5 rainfall & crop ETc comparison)
    swb_block: dict[str, Any] | None = None
    if include_swb:
        rain_rows = list(
            (
                await db.execute(
                    select(RainfallObservation).where(
                        RainfallObservation.district_lgd_code == district_lgd,
                        RainfallObservation.quality != "bad",
                    )
                )
            )
            .scalars()
            .all()
        )
        dem_rows = list(
            (await db.execute(select(VillageDemandPeriod).limit(200))).scalars().all()
        )
        if rain_rows and dem_rows:
            mean_rain_mm = float(mean(r.rainfall_mm for r in rain_rows)) * min(60, len(rain_rows)) / max(1, len(rain_rows))
            total_rain_mm = max(mean_rain_mm * 30.0, sum(r.rainfall_mm for r in rain_rows[:30]))
            etc_mm = min(total_rain_mm * 0.72, float(mean(d.et0_mm_day for d in dem_rows)) * duration_days)
            runoff_mm = total_rain_mm * 0.14
            net_inf_mm = max(0.0, total_rain_mm - etc_mm - runoff_mm)
            swb_mcm = (param.aquifer_area_ha * 10_000.0 * (net_inf_mm / 1000.0)) / 1_000_000.0
            swb_block = {
                "method": "Soil-Water Balance (Indicative Cross-Check)",
                "estimated_recharge_mcm": round(swb_mcm, 3),
                "rain_mm_proxy": round(total_rain_mm, 1),
                "etc_mm_proxy": round(etc_mm, 1),
                "quality": "estimated",
            }

    # Optional Canal Seepage Component (Prompt 4 canal losses * measured flows)
    seepage_block: dict[str, Any] | None = None
    if include_seepage:
        c_nodes = list((await db.execute(select(CanalNode).where(CanalNode.district_lgd_code == district_lgd))).scalars().all())
        canal_ids = list({cn.canal_id for cn in c_nodes if cn.canal_id})
        edges = list(
            (await db.execute(select(CanalEdge).where(CanalEdge.canal_id.in_(canal_ids or ["__NONE__"])))).scalars().all()
        )
        c_obs = list(
            (await db.execute(select(CanalObservation).where(CanalObservation.canal_id.in_(canal_ids or ["__NONE__"])))).scalars().all()
        )
        if c_obs and edges:
            avg_loss = float(mean((e.loss_coefficient if e.loss_coefficient is not None else 0.15) for e in edges))
            avg_flow_m3s = cusecs_to_m3s(float(mean(c.flow_cusecs for c in c_obs)))
            horizon_del_mcm = (avg_flow_m3s * duration_days * 86400.0) / 1_000_000.0
            seep_recharge_mcm = horizon_del_mcm * avg_loss * float(param.canal_seepage_recharge_fraction)
            seepage_block = {
                "method": "Canal Seepage Fraction",
                "canal_delivery_mcm": round(horizon_del_mcm, 3),
                "mean_loss_fraction": round(avg_loss, 3),
                "estimated_seepage_recharge_mcm": round(seep_recharge_mcm, 3),
                "quality": "estimated",
            }

    statement = (
        f"Based on the water-table fluctuation method with assumed specific yield of "
        f"{param.specific_yield:.3f} (+/- {param.specific_yield_uncertainty:.3f}); "
        f"indicative rough estimate only ({wtf['recharge_mcm_low']:.2f}-{wtf['recharge_mcm_high']:.2f} MCM)."
    )

    return {
        "status": "estimated_rough",
        "label": "Rough Estimate (Indicative Only)",
        "district_lgd": district_lgd,
        "aquifer_unit": param.aquifer_unit,
        "method": "Water-Table Fluctuation (WTF) + Recession Correction",
        "specific_yield": param.specific_yield,
        "specific_yield_uncertainty": param.specific_yield_uncertainty,
        "specific_yield_confidence": param.specific_yield_confidence,
        "aquifer_area_ha": param.aquifer_area_ha,
        "area_confidence": param.area_confidence,
        "source_reference": param.source_reference,
        "stations_sampled": len(rises_m),
        "recharge_mcm": wtf["recharge_mcm"],
        "recharge_range_mcm": [wtf["recharge_mcm_low"], wtf["recharge_mcm_high"]],
        "wtf_details": wtf,
        "soil_water_balance": swb_block,
        "canal_seepage": seepage_block,
        "statement": statement,
        "assumptions": [
            f"Specific yield Sy = {param.specific_yield} ({param.specific_yield_confidence} confidence; {param.source_reference})",
            f"Effective aquifer area = {param.aquifer_area_ha:,.0f} ha (+/- {param.area_uncertainty_pct:.1f}%)",
            f"Dry-season natural recession rate = {param.recession_rate_m_day:.4f} m/day over {duration_days} days",
            "Water-level rise in observation wells does not isolate lateral groundwater inflow or unmeasured pumping.",
        ],
        "is_demo": bool(param.is_demo),
    }


async def get_allocation_feedback_loop(
    db: AsyncSession,
    *,
    district_lgd: int = 510,
) -> dict[str, Any]:
    """Read-only analytics loop: Canal Delivery -> Estimated Seepage -> GW Response -> Estimated Recharge, labelling every step."""
    command_areas = list(
        (await db.execute(select(CommandArea).where(CommandArea.district_lgd_code == district_lgd))).scalars().all()
    )
    if not command_areas:
        command_areas = list((await db.execute(select(CommandArea).limit(3))).scalars().all())

    recharge_summary = await estimate_groundwater_recharge(db, district_lgd=district_lgd)
    rows: list[dict[str, Any]] = []

    for ca in command_areas:
        c_obs = (
            list(
                (
                    await db.execute(
                        select(CanalObservation).where(CanalObservation.canal_id == ca.canal_id).limit(50)
                    )
                )
                .scalars()
                .all()
            )
            if ca.canal_id
            else []
        )
        edges = (
            list((await db.execute(select(CanalEdge).where(CanalEdge.canal_id == ca.canal_id))).scalars().all())
            if ca.canal_id
            else []
        )
        del_status = "measured" if c_obs else "unavailable"
        del_mcm = (
            round((cusecs_to_m3s(float(mean(o.flow_cusecs for o in c_obs))) * 30 * 86400.0) / 1_000_000.0, 2)
            if c_obs
            else None
        )
        loss_coeff = float(mean((e.loss_coefficient if e.loss_coefficient is not None else 0.15) for e in edges)) if edges else None
        seep_status = "estimated" if (del_mcm is not None and loss_coeff is not None) else "unavailable"
        seep_mcm = round(del_mcm * loss_coeff, 2) if (del_mcm is not None and loss_coeff is not None) else None

        gw_insts = list(
            (
                await db.execute(
                    select(DeviceInstallation).where(
                        DeviceInstallation.district_lgd_code == ca.district_lgd_code,
                    )
                )
            )
            .scalars()
            .all()
        )
        pz_codes = [i.station_code for i in gw_insts if "PZ" in i.station_code]
        gw_rises: list[float] = []
        for sc in pz_codes[:4]:
            pts = await _load_validated_station_points(db, station_code=sc, days=120)
            good = [p for p in pts if p["quality"] == "good"]
            if len(good) >= 2:
                gw_rises.append(float(good[0]["depth_to_water_m"]) - float(good[-1]["depth_to_water_m"]))
        gw_resp_status = "measured" if gw_rises else "unavailable"
        gw_resp_m = round(float(mean(gw_rises)), 3) if gw_rises else None

        rech_status = "estimated" if recharge_summary.get("recharge_mcm") is not None else "unavailable"
        gaps: list[str] = []
        if del_status == "unavailable":
            gaps.append("Canal delivery flow meter unavailable")
        if seep_status == "unavailable":
            gaps.append("Canal loss coefficient unavailable")
        if gw_resp_status == "unavailable":
            gaps.append("No validated piezometer in command area")
        if rech_status == "unavailable":
            gaps.append("Calibrated aquifer specific yield/area missing")

        rows.append(
            {
                "command_area_id": ca.id,
                "command_area_code": ca.code,
                "command_area_name": ca.name_en,
                "canal_delivery": {"value_mcm_30d": del_mcm, "status": del_status},
                "estimated_seepage": {"value_mcm_30d": seep_mcm, "status": seep_status},
                "groundwater_response": {"mean_rise_m": gw_resp_m, "status": gw_resp_status},
                "estimated_recharge": {
                    "value_mcm": recharge_summary.get("recharge_mcm"),
                    "range_mcm": recharge_summary.get("recharge_range_mcm"),
                    "status": rech_status,
                },
                "gaps": gaps,
                "is_demo": ca.is_demo,
            }
        )

    return {
        "district_lgd": district_lgd,
        "wsi_integration_version": "gw-stress-v2-validated-rollups",
        "note": "Read-only analytical feedback loop. Each stage transparently tags measured vs estimated vs unavailable.",
        "command_areas": rows,
        "is_demo": True,
    }


async def get_farmer_groundwater_and_soil_cards(
    db: AsyncSession,
    *,
    village_lgd_code: int,
) -> dict[str, Any]:
    """Plain-language farmer groundwater & soil moisture cards using ONLY good-quality local readings."""
    village = await db.get(Village, village_lgd_code)
    if village is None:
        return {
            "groundwater": {"available": False, "message": "No nearby measurement available", "series": [], "is_demo": False},
            "soil_moisture": {"available": False, "message": "No nearby measurement available", "is_demo": False},
        }

    # Find piezometers & soil moisture sensors attached to this village (or nearest within same district <= 15 km)
    insts = list(
        (
            await db.execute(
                select(DeviceInstallation).where(DeviceInstallation.district_lgd_code == village.district_lgd_code)
            )
        )
        .scalars()
        .all()
    )
    dev_map = {
        d.id: d
        for d in (
            await db.execute(select(IoTDevice).where(IoTDevice.id.in_([i.device_id for i in insts] or ["__NONE__"])))
        )
        .scalars()
        .all()
    }

    v_lon = float(village.centroid["coordinates"][0]) if isinstance(village.centroid, dict) else None
    v_lat = float(village.centroid["coordinates"][1]) if isinstance(village.centroid, dict) else None

    pz_candidates: list[tuple[float, DeviceInstallation, IoTDevice]] = []
    sm_candidates: list[tuple[float, DeviceInstallation, IoTDevice]] = []
    for inst in insts:
        dev = dev_map.get(inst.device_id)
        if not dev or dev.status in {"faulty", "revoked", "maintenance"}:
            continue
        same_v = inst.village_lgd_code == village_lgd_code
        dist = 0.0 if same_v else (_haversine_km(v_lon, v_lat, inst.longitude, inst.latitude) if (v_lon and v_lat) else 99.0)
        if not same_v and dist > 15.0:
            continue
        if dev.device_type_code == "piezometer_dwlr":
            pz_candidates.append((dist, inst, dev))
        elif dev.device_type_code == "soil_moisture_sensor":
            sm_candidates.append((dist, inst, dev))

    pz_candidates.sort(key=lambda x: x[0])
    sm_candidates.sort(key=lambda x: x[0])

    # Groundwater card: strictly require quality == 'good'
    gw_card: dict[str, Any] = {
        "available": False,
        "direction": "unavailable",
        "message": "No nearby measurement available",
        "station_name": None,
        "last_reading_date": None,
        "series": [],
        "is_demo": False,
    }
    for _, inst, _ in pz_candidates:
        pts = await _load_validated_station_points(db, station_code=inst.station_code, days=180)
        good = [p for p in pts if p["quality"] == "good"]
        if len(good) >= 2:
            delta_rise = float(good[0]["depth_to_water_m"]) - float(good[-1]["depth_to_water_m"])
            if delta_rise >= 0.25:
                word = "up"
                msg = "Groundwater near your village: level has gone up since last season."
            elif delta_rise <= -0.25:
                word = "down"
                msg = "Groundwater near your village: level has gone down since last season."
            else:
                word = "stayed_the_same"
                msg = "Groundwater near your village: level has stayed the same since last season."
            gw_card = {
                "available": True,
                "direction": word,
                "message": msg,
                "station_name": inst.site_name,
                "last_reading_date": good[-1]["date"][:10],
                "series": [{"date": p["date"][:10], "depth_m": p["depth_to_water_m"]} for p in good[-12:]],
                "is_demo": bool(inst.is_demo),
            }
            break

    # Soil moisture card: strictly require latest quality == 'good'
    soil_card: dict[str, Any] = {
        "available": False,
        "state": "unavailable",
        "message": "No nearby measurement available",
        "last_reading_date": None,
        "is_demo": False,
    }
    for _, inst, _ in sm_candidates:
        sm_rows = list(
            (
                await db.execute(
                    select(SensorReading)
                    .where(
                        SensorReading.sensor_id == inst.station_code,
                        SensorReading.metric_type == "soil_moisture_pct",
                        SensorReading.quality == "good",
                    )
                    .order_by(SensorReading.observed_at.desc())
                    .limit(1)
                )
            )
            .scalars()
            .all()
        )
        if sm_rows:
            pct = float(sm_rows[0].metric_value)
            if pct < 22.0:
                st = "dry"
                msg = "Soil near your village is dry."
            elif pct <= 42.0:
                st = "moderate"
                msg = "Soil near your village is moderate."
            else:
                st = "wet"
                msg = "Soil near your village is wet."
            soil_card = {
                "available": True,
                "state": st,
                "message": msg,
                "reading_pct": round(pct, 1),
                "station_name": inst.site_name,
                "last_reading_date": sm_rows[0].observed_at.date().isoformat(),
                "is_demo": bool(inst.is_demo),
            }
            break

    return {"groundwater": gw_card, "soil_moisture": soil_card}
