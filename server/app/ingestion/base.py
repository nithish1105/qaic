"""Shared provenance and connector run logging helpers."""

from __future__ import annotations

import hashlib
from dataclasses import dataclass
from datetime import datetime, timezone

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.regions import DataSource
from app.models.timeseries import IngestionRun


@dataclass(frozen=True)
class ConnectorResult:
    connector_key: str
    source_name: str
    status: str  # "success" | "demo_fallback" | "failed"
    records_ingested: int
    missing_fields_count: int
    quality_badge: str  # "measured" | "modelled" | "estimated" | "demo_synthetic"
    is_demo: bool
    checksum_sha256: str
    notes: str | None = None


async def upsert_data_source(
    db: AsyncSession,
    *,
    name: str,
    provider: str,
    license_str: str,
    url: str | None = None,
    checksum_sha256: str | None = None,
    notes: str | None = None,
) -> DataSource:
    """Create or update a DataSource provenance entry."""
    existing = (await db.execute(select(DataSource).where(DataSource.name == name))).scalar_one_or_none()
    if existing is None:
        existing = DataSource(
            name=name,
            provider=provider,
            license=license_str,
            url=url,
            checksum_sha256=checksum_sha256,
            notes=notes,
        )
        db.add(existing)
        await db.flush()
    else:
        existing.checksum_sha256 = checksum_sha256 or existing.checksum_sha256
        existing.notes = notes or existing.notes
        existing.ingested_at = datetime.now(timezone.utc)
        await db.flush()
    return existing


async def log_ingestion_run(db: AsyncSession, res: ConnectorResult, *, source_id: str | None) -> IngestionRun:
    """Persist connector ingestion telemetry for Data Health monitoring."""
    now = datetime.now(timezone.utc)
    run = IngestionRun(
        connector_key=res.connector_key,
        source_id=source_id,
        status=res.status,
        records_ingested=res.records_ingested,
        missing_fields_count=res.missing_fields_count,
        quality_badge=res.quality_badge,
        is_demo=res.is_demo,
        checksum_sha256=res.checksum_sha256,
        notes=res.notes,
        started_at=now,
        finished_at=now,
    )
    db.add(run)
    await db.flush()
    return run


def sha256_text(raw: str | bytes) -> str:
    data = raw.encode("utf-8") if isinstance(raw, str) else raw
    return hashlib.sha256(data).hexdigest()
