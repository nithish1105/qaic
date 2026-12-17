"""Aggregated v1 API router."""

from fastapi import APIRouter

from app.api.v1 import (
    admin_ops,
    allocations,
    assistant,
    audit,
    auth,
    demand,
    farmer,
    groundwater,
    health,
    imports,
    iot,
    models_ml,
    network,
    notifications,
    optimizer,
    regions,
    reports,
    requests,
    soil_reports,
    stress,
    transfer,
    users,
    version,
    water,
)

api_router = APIRouter(prefix="/api/v1")
api_router.include_router(health.router)
api_router.include_router(version.router)
api_router.include_router(auth.router)
api_router.include_router(users.router)
api_router.include_router(regions.router)
api_router.include_router(network.router)
api_router.include_router(demand.router)
api_router.include_router(stress.router)
api_router.include_router(models_ml.router)
api_router.include_router(requests.router)
api_router.include_router(farmer.router)
api_router.include_router(allocations.router)
api_router.include_router(optimizer.router)
api_router.include_router(transfer.router)
api_router.include_router(iot.router)
api_router.include_router(groundwater.router)
api_router.include_router(assistant.router)
api_router.include_router(admin_ops.router)
api_router.include_router(water.router)
api_router.include_router(soil_reports.router)
api_router.include_router(reports.router)
api_router.include_router(imports.router)
api_router.include_router(notifications.router)
api_router.include_router(audit.router)
