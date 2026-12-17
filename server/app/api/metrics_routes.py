"""Root-level liveness, readiness, and Prometheus /metrics exposition routes."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Response, status
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings, get_settings
from app.core.observability import METRICS
from app.db.base import get_db_session
from app.services.redis_client import get_redis

router = APIRouter(tags=["observability"])


@router.get("/health/live")
@router.get("/api/v1/health/live")
async def liveness_probe() -> dict[str, str]:
    """Fast process liveness check (no external dependencies)."""
    return {"status": "alive"}


@router.get("/health/ready")
@router.get("/api/v1/health/ready")
async def readiness_probe(
    db: AsyncSession = Depends(get_db_session),
    settings: Settings = Depends(get_settings),
) -> dict[str, Any]:
    """Readiness check verifying database connectivity, Redis, and writable upload storage."""
    checks: dict[str, str] = {"database": "error", "redis": "error", "upload_dir": "error"}
    try:
        await db.execute(text("SELECT 1"))
        checks["database"] = "ok"
    except Exception:
        checks["database"] = "error"

    try:
        redis = await get_redis(settings)
        await redis.ping()
        checks["redis"] = "ok"
    except Exception:
        checks["redis"] = "error"

    try:
        up = Path(settings.upload_dir)
        up.mkdir(parents=True, exist_ok=True)
        checks["upload_dir"] = "ok" if up.is_dir() else "error"
    except OSError:
        checks["upload_dir"] = "error"

    if any(v != "ok" for v in checks.values()):
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail={"status": "not_ready", "checks": checks},
        )
    return {"status": "ready", "version": settings.app_version, "checks": checks}


@router.get("/metrics", include_in_schema=False)
async def prometheus_metrics(
    db: AsyncSession = Depends(get_db_session),
    settings: Settings = Depends(get_settings),
) -> Response:
    """Expose Prometheus text-format metrics for local Docker Compose / Kubernetes scraping."""
    body = await METRICS.render_prometheus(db, settings)
    return Response(content=body, media_type="text/plain; version=0.0.4; charset=utf-8")
