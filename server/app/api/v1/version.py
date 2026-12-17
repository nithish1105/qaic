"""Build version, safe runtime feature flags, and metadata endpoint."""

from __future__ import annotations

import os
from typing import Any

from fastapi import APIRouter, Depends

from app.core.config import Settings, get_settings

router = APIRouter(tags=["health"])


@router.get("/version")
async def get_version_info(settings: Settings = Depends(get_settings)) -> dict[str, Any]:
    """Return semantic version, environment mode, and non-sensitive feature flag status."""
    return {
        "app_name": settings.app_name,
        "version": settings.app_version,
        "environment": settings.app_env,
        "git_sha": os.getenv("APP_GIT_SHA", "local"),
        "build_date": os.getenv("APP_BUILD_DATE", "2026-12-17"),
        "feature_flags": {
            "quantum_hardware_provider": settings.enable_quantum_hardware_provider,
            "voice_audio_retention_default": settings.assistant_retain_audio_default,
            "live_external_connectors": settings.enable_live_external_connectors,
            "sms_provider": settings.sms_provider,
            "whatsapp_provider": settings.whatsapp_provider,
            "email_provider": settings.email_provider,
            "ocr_provider": settings.ocr_provider,
            "demo_seed_allowed": settings.app_env == "development",
        },
    }
