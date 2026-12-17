"""Health & readiness endpoint checking PostgreSQL/SQLite and Redis."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_redis_dep
from app.core.config import Settings, get_settings
from app.db.base import get_db_session
from app.schemas.domain import HealthResponse

router = APIRouter(prefix="/health", tags=["health"])


@router.get("", response_model=HealthResponse)
async def health_check(
    db: AsyncSession = Depends(get_db_session),
    redis_client: Any = Depends(get_redis_dep),
    settings: Settings = Depends(get_settings),
) -> HealthResponse:
    db_status = "ok"
    redis_status = "ok"
    try:
        await db.execute(text("SELECT 1"))
    except Exception:
        db_status = "error"

    try:
        pong = await redis_client.ping()
        if not pong:
            redis_status = "error"
    except Exception:
        redis_status = "error"

    overall = "ok" if db_status == "ok" and redis_status == "ok" else "degraded"
    return HealthResponse(
        status=overall,
        version=settings.app_version,
        env=settings.app_env,
        database=f"{db_status} ({'postgresql' if settings.is_postgres else 'sqlite'})",
        redis=f"{redis_status} ({'redis' if settings.redis_url else 'fakeredis'})",
    )
