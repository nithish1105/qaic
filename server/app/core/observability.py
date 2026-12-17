"""Prometheus-compatible metrics exposition, runtime telemetry collectors & optional Sentry hook."""

from __future__ import annotations

import logging
import os
import threading
import time
from collections import defaultdict
from pathlib import Path
from typing import Any

from starlette.middleware.base import BaseHTTPMiddleware, RequestResponseEndpoint
from starlette.requests import Request
from starlette.responses import Response
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings

logger = logging.getLogger("qwater.observability")


def init_optional_sentry(settings: Settings) -> bool:
    """Enable Sentry SDK error tracking ONLY when SENTRY_DSN is explicitly configured."""
    dsn = (settings.sentry_dsn or os.getenv("SENTRY_DSN") or "").strip()
    if not dsn:
        return False
    try:
        import sentry_sdk  # type: ignore[import-not-found]

        sentry_sdk.init(
            dsn=dsn,
            environment=settings.app_env,
            release=settings.app_version,
            traces_sample_rate=0.05 if settings.app_env == "production" else 0.2,
            send_default_pii=False,
        )
        logger.info("Sentry SDK initialized cleanly (send_default_pii=False).")
        return True
    except ImportError:
        logger.warning("SENTRY_DSN set but sentry-sdk package is not installed; skipping hook.")
        return False


class MetricsRegistry:
    """Thread-safe in-process Prometheus metrics collector."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self.http_requests_total: dict[tuple[str, str, int], int] = defaultdict(int)
        self.http_errors_total: dict[tuple[str, str], int] = defaultdict(int)
        self.http_duration_sum_sec: dict[tuple[str, str], float] = defaultdict(float)
        self.http_duration_count: dict[tuple[str, str], int] = defaultdict(int)
        self.http_duration_buckets: dict[tuple[str, str, str], int] = defaultdict(int)
        self.optimizer_runs_total: dict[str, int] = defaultdict(int)
        self.optimizer_duration_sum_sec: float = 0.0
        self.optimizer_duration_count: int = 0
        self.iot_ingest_readings_total: int = 0
        self.iot_last_ingest_epoch: float = 0.0
        self.slow_queries_total: int = 0

    _BUCKETS = (0.01, 0.05, 0.1, 0.25, 0.5, 1.0, 2.5, 5.0, 15.0)

    def observe_http(self, *, method: str, path: str, status_code: int, duration_sec: float) -> None:
        norm_path = self._normalize_path(path)
        with self._lock:
            self.http_requests_total[(method, norm_path, status_code)] += 1
            if status_code >= 500:
                self.http_errors_total[(method, norm_path)] += 1
            self.http_duration_sum_sec[(method, norm_path)] += duration_sec
            self.http_duration_count[(method, norm_path)] += 1
            for bound in self._BUCKETS:
                if duration_sec <= bound:
                    self.http_duration_buckets[(method, norm_path, str(bound))] += 1
            self.http_duration_buckets[(method, norm_path, "+Inf")] += 1
            if duration_sec > 0.5:
                self.slow_queries_total += 1

    def observe_optimizer(self, *, status: str, duration_sec: float) -> None:
        with self._lock:
            self.optimizer_runs_total[status] += 1
            self.optimizer_duration_sum_sec += max(0.0, duration_sec)
            self.optimizer_duration_count += 1

    def observe_iot_ingest(self, count: int) -> None:
        if count <= 0:
            return
        with self._lock:
            self.iot_ingest_readings_total += count
            self.iot_last_ingest_epoch = time.time()

    @staticmethod
    def _normalize_path(path: str) -> str:
        parts = [p for p in path.split("/") if p]
        out: list[str] = []
        for p in parts[:6]:
            if len(p) >= 24 and "-" in p:
                out.append(":id")
            elif p.isdigit() and len(p) >= 5:
                out.append(":lgd")
            else:
                out.append(p)
        return "/" + "/".join(out)

    async def render_prometheus(self, db: AsyncSession, settings: Settings) -> str:
        from app.models.demand import DemandJob
        from app.models.iot import IoTDevice
        from app.models.operations import AllocationRun
        from app.models.timeseries import SensorReading

        # Gather database queue / device / size gauges safely
        opt_queued = int(
            (
                await db.execute(
                    select(func.count(AllocationRun.id)).where(AllocationRun.status.in_(["queued", "running"]))
                )
            ).scalar()
            or 0
        )
        opt_failed = int(
            (
                await db.execute(
                    select(func.count(AllocationRun.id)).where(AllocationRun.status == "failed")
                )
            ).scalar()
            or 0
        )
        demand_failed = int(
            (await db.execute(select(func.count(DemandJob.id)).where(DemandJob.status == "failed"))).scalar() or 0
        )
        total_dev = int((await db.execute(select(func.count(IoTDevice.id)))).scalar() or 0)
        online_dev = int(
            (await db.execute(select(func.count(IoTDevice.id)).where(IoTDevice.status == "active"))).scalar() or 0
        )
        reading_count = int((await db.execute(select(func.count(SensorReading.id)))).scalar() or 0)

        db_size_bytes = 0
        if not settings.is_postgres and "sqlite" in settings.database_url:
            db_path_str = settings.database_url.split("///", 1)[-1]
            p = Path(db_path_str)
            if p.is_file():
                db_size_bytes = p.stat().st_size

        lines: list[str] = [
            "# HELP qwater_http_requests_total Total HTTP requests handled by Q-WATER AP API.",
            "# TYPE qwater_http_requests_total counter",
        ]
        with self._lock:
            for (method, path, code), val in sorted(self.http_requests_total.items()):
                lines.append(
                    f'qwater_http_requests_total{{method="{method}",route="{path}",status="{code}"}} {val}'
                )
            lines.extend(
                [
                    "# HELP qwater_http_errors_5xx_total Total 5xx internal HTTP errors.",
                    "# TYPE qwater_http_errors_5xx_total counter",
                ]
            )
            for (method, path), val in sorted(self.http_errors_total.items()):
                lines.append(f'qwater_http_errors_5xx_total{{method="{method}",route="{path}"}} {val}')
            lines.extend(
                [
                    "# HELP qwater_http_request_duration_seconds HTTP request duration histogram.",
                    "# TYPE qwater_http_request_duration_seconds histogram",
                ]
            )
            seen_routes = sorted(self.http_duration_count.keys())
            for method, path in seen_routes:
                for b in (*[str(x) for x in self._BUCKETS], "+Inf"):
                    c_b = self.http_duration_buckets.get((method, path, b), 0)
                    lines.append(
                        f'qwater_http_request_duration_seconds_bucket{{method="{method}",route="{path}",le="{b}"}} {c_b}'
                    )
                lines.append(
                    f'qwater_http_request_duration_seconds_sum{{method="{method}",route="{path}"}} {self.http_duration_sum_sec[(method, path)]:.6f}'
                )
                lines.append(
                    f'qwater_http_request_duration_seconds_count{{method="{method}",route="{path}"}} {self.http_duration_count[(method, path)]}'
                )
            ingest_lag_sec = (
                max(0.0, time.time() - self.iot_last_ingest_epoch) if self.iot_last_ingest_epoch > 0 else 0.0
            )
            opt_sum = self.optimizer_duration_sum_sec
            opt_cnt = self.optimizer_duration_count
            slow_q = self.slow_queries_total
            iot_tot = self.iot_ingest_readings_total

        device_ratio = (online_dev / total_dev) if total_dev > 0 else 1.0
        lines.extend(
            [
                "# HELP qwater_optimizer_queue_depth Pending/running optimizer jobs in queue.",
                "# TYPE qwater_optimizer_queue_depth gauge",
                f"qwater_optimizer_queue_depth {opt_queued}",
                "# HELP qwater_failed_jobs_total Current count of failed optimizer + demand jobs.",
                "# TYPE qwater_failed_jobs_total gauge",
                f'qwater_failed_jobs_total{{kind="optimizer"}} {opt_failed}',
                f'qwater_failed_jobs_total{{kind="demand"}} {demand_failed}',
                "# HELP qwater_optimizer_duration_seconds_sum Cumulative optimizer run time.",
                "# TYPE qwater_optimizer_duration_seconds_sum counter",
                f"qwater_optimizer_duration_seconds_sum {opt_sum:.4f}",
                "# HELP qwater_optimizer_duration_seconds_count Optimizer run count.",
                "# TYPE qwater_optimizer_duration_seconds_count counter",
                f"qwater_optimizer_duration_seconds_count {opt_cnt}",
                "# HELP qwater_iot_readings_ingested_total IoT readings ingested via API/MQTT in process.",
                "# TYPE qwater_iot_readings_ingested_total counter",
                f"qwater_iot_readings_ingested_total {iot_tot}",
                "# HELP qwater_iot_ingestion_lag_seconds Seconds since last IoT telemetry ingest.",
                "# TYPE qwater_iot_ingestion_lag_seconds gauge",
                f"qwater_iot_ingestion_lag_seconds {ingest_lag_sec:.2f}",
                "# HELP qwater_iot_device_online_ratio Ratio of active IoT devices to total registered.",
                "# TYPE qwater_iot_device_online_ratio gauge",
                f"qwater_iot_device_online_ratio {device_ratio:.4f}",
                "# HELP qwater_sensor_readings_stored Total sensor readings stored in time-series table.",
                "# TYPE qwater_sensor_readings_stored gauge",
                f"qwater_sensor_readings_stored {reading_count}",
                "# HELP qwater_database_size_bytes Database footprint bytes (SQLite file size when local).",
                "# TYPE qwater_database_size_bytes gauge",
                f"qwater_database_size_bytes {db_size_bytes}",
                "# HELP qwater_slow_requests_over_500ms_total Requests exceeding 500ms latency threshold.",
                "# TYPE qwater_slow_requests_over_500ms_total counter",
                f"qwater_slow_requests_over_500ms_total {slow_q}",
                "",
            ]
        )
        return "\n".join(lines)


METRICS = MetricsRegistry()


class MetricsHttpMiddleware(BaseHTTPMiddleware):
    """Record Prometheus HTTP request counts, 5xx errors, and latency buckets."""

    async def dispatch(self, request: Request, call_next: RequestResponseEndpoint) -> Response:
        if request.url.path == "/metrics":
            return await call_next(request)
        t0 = time.perf_counter()
        status_code = 500
        try:
            response = await call_next(request)
            status_code = response.status_code
            return response
        finally:
            METRICS.observe_http(
                method=request.method,
                path=request.url.path,
                status_code=status_code,
                duration_sec=time.perf_counter() - t0,
            )
