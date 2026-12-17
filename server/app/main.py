"""FastAPI application entrypoint for Q-WATER AP."""

from __future__ import annotations

import logging
import time
import uuid
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Request, Response
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import select

from app.api.v1.router import api_router
from app.core.config import Settings, get_settings
from app.core.logging import configure_logging, request_id_ctx
from app.db.base import get_engine, get_session_factory
from app.db.triggers import ensure_sqlite_schema_and_triggers
from app.models.auth import Role
from app.models.regions import Village
from app.services.boundaries import load_boundaries_from_dir
from app.services.redis_client import close_redis, get_redis

logger = logging.getLogger("qwater.http")

DEFAULT_ROLES = [
    ("super_admin", "Super Administrator", "Manages users, RBAC roles, scopes, and system settings."),
    (
        "water_admin",
        "Water Resources Administrator",
        "Manages water network, reviews requests, runs & approves allocations (human-in-the-loop).",
    ),
    ("analyst", "Hydrology & Quantum Analyst", "Read-only analytics and scenario optimizer execution without approval."),
    ("auditor", "Compliance & Transparency Auditor", "Read-only access to immutable audit logs and provenance."),
    ("farmer", "Farmer Stakeholder", "Views own village water status, submits requests, and receives alerts."),
]


async def ensure_roles_seeded(settings: Settings) -> None:
    factory = get_session_factory(settings)
    async with factory() as db:
        for role_id, name, desc in DEFAULT_ROLES:
            if (await db.execute(select(Role).where(Role.id == role_id))).scalar_one_or_none() is None:
                db.add(Role(id=role_id, name=name, description=desc))
        await db.commit()


async def ensure_dev_boundaries_seeded(settings: Settings) -> None:
    if settings.app_env != "development":
        return
    data_dir = Path(settings.boundary_data_dir)
    if not data_dir.exists():
        return
    factory = get_session_factory(settings)
    async with factory() as db:
        has_village = (await db.execute(select(Village.lgd_code).limit(1))).scalar_one_or_none()
        if has_village is None:
            await load_boundaries_from_dir(db, data_dir=data_dir, load_polygons=False)
            await db.commit()


def create_app(custom_settings: Settings | None = None) -> FastAPI:
    settings = custom_settings or get_settings()
    configure_logging(settings.log_level)

    @asynccontextmanager
    async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
        engine = get_engine(settings)
        if not settings.is_postgres:
            await ensure_sqlite_schema_and_triggers(engine)
        await ensure_roles_seeded(settings)
        await ensure_dev_boundaries_seeded(settings)
        await get_redis(settings)
        yield
        await close_redis()
        await engine.dispose()

    app = FastAPI(
        title=settings.app_name,
        version=settings.app_version,
        openapi_url="/api/v1/openapi.json",
        docs_url="/docs",
        redoc_url="/redoc",
        lifespan=lifespan,
    )

    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_credentials=True,
        allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
        allow_headers=["Authorization", "Content-Type", "X-CSRF-Token", "Idempotency-Key"],
    )

    @app.middleware("http")
    async def request_context_and_security_headers(
        request: Request,
        call_next: Callable[[Request], Awaitable[Response]],
    ) -> Response:
        req_id = request.headers.get("x-request-id") or str(uuid.uuid4())
        token = request_id_ctx.set(req_id)
        start = time.perf_counter()
        try:
            response = await call_next(request)
        finally:
            duration_ms = round((time.perf_counter() - start) * 1000.0, 2)
            request_id_ctx.reset(token)

        response.headers["X-Request-ID"] = req_id
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
        if settings.app_env in {"staging", "production"}:
            response.headers["Strict-Transport-Security"] = "max-age=63072000; includeSubDomains"

        logger.info(
            "HTTP request completed",
            extra={
                "extra_fields": {
                    "method": request.method,
                    "path": request.url.path,
                    "status_code": response.status_code,
                    "duration_ms": duration_ms,
                }
            },
        )
        return response

    from app.api.metrics_routes import router as metrics_router
    from app.core.observability import MetricsHttpMiddleware, init_optional_sentry

    init_optional_sentry(settings)
    app.add_middleware(MetricsHttpMiddleware)
    app.include_router(metrics_router)
    app.include_router(api_router)
    return app


app = create_app()
