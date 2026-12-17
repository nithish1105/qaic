"""Scheduled PII & ephemeral data retention cleanup aligned with privacy policy."""

from __future__ import annotations

import logging
import os
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path

from sqlalchemy import delete
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.models.auth import OTPAttempt, Session

logger = logging.getLogger("qwater.retention")


@dataclass(frozen=True)
class RetentionCleanupReport:
    otp_purged: int
    sessions_purged: int
    temp_audio_purged: int
    ran_at: str


async def run_data_retention_cleanup(
    db: AsyncSession,
    *,
    settings: Settings,
    otp_grace_hours: int = 24,
    session_retention_days: int = 30,
    voice_audio_retention_hours: int = 1,
) -> RetentionCleanupReport:
    """Purge expired OTP records, expired/revoked sessions, and transient voice audio artifacts."""
    now = datetime.now(timezone.utc)
    otp_cutoff = now - timedelta(hours=otp_grace_hours)
    session_cutoff = now - timedelta(days=session_retention_days)
    audio_cutoff_ts = (now - timedelta(hours=voice_audio_retention_hours)).timestamp()

    otp_res = await db.execute(delete(OTPAttempt).where(OTPAttempt.expires_at < otp_cutoff))
    otp_purged = int(getattr(otp_res, "rowcount", 0) or 0)

    sess_res = await db.execute(delete(Session).where(Session.expires_at < session_cutoff))
    sessions_purged = int(getattr(sess_res, "rowcount", 0) or 0)

    audio_purged = 0
    voice_dir = Path(settings.upload_dir) / "voice_tmp"
    if voice_dir.is_dir():
        for p in voice_dir.rglob("*"):
            if p.is_file():
                try:
                    if p.stat().st_mtime < audio_cutoff_ts:
                        os.unlink(p)
                        audio_purged += 1
                except OSError:
                    continue

    await db.flush()
    report = RetentionCleanupReport(
        otp_purged=otp_purged,
        sessions_purged=sessions_purged,
        temp_audio_purged=audio_purged,
        ran_at=now.isoformat(),
    )
    logger.info(
        "Completed scheduled data retention cleanup",
        extra={
            "extra_fields": {
                "otp_purged": otp_purged,
                "sessions_purged": sessions_purged,
                "temp_audio_purged": audio_purged,
            }
        },
    )
    return report
