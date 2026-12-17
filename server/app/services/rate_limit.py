"""Redis rate limiter and exponential-backoff login lockout manager."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any

from fastapi import HTTPException, status

from app.core.config import Settings


async def enforce_rate_limit(
    redis_client: Any,
    *,
    bucket: str,
    max_requests: int,
    window_seconds: int,
) -> None:
    """Increment sliding counter in Redis and raise HTTP 429 when exceeded."""
    key = f"rl:{bucket}"
    current = await redis_client.incr(key)
    if current == 1:
        await redis_client.expire(key, window_seconds)
    if int(current) > max_requests:
        ttl = await redis_client.ttl(key)
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail=f"Rate limit exceeded. Retry after {max(int(ttl or window_seconds), 1)} seconds.",
            headers={"Retry-After": str(max(int(ttl or window_seconds), 1))},
        )


def compute_lockout_duration(failed_attempts: int, settings: Settings) -> timedelta | None:
    """Return exponential backoff lockout duration once threshold is reached."""
    if failed_attempts < settings.lockout_threshold:
        return None
    exponent = failed_attempts - settings.lockout_threshold
    seconds = min(settings.lockout_base_seconds * (2**exponent), settings.lockout_max_seconds)
    return timedelta(seconds=seconds)


def assert_not_locked(locked_until: datetime | None) -> None:
    """Raise HTTP 423 Locked if account backoff window is still active."""
    if locked_until is None:
        return
    now = datetime.now(timezone.utc)
    aware_locked = locked_until if locked_until.tzinfo is not None else locked_until.replace(tzinfo=timezone.utc)
    if aware_locked > now:
        remaining = max(int((aware_locked - now).total_seconds()), 1)
        raise HTTPException(
            status_code=status.HTTP_423_LOCKED,
            detail=f"Account temporarily locked due to repeated failures. Retry in {remaining}s.",
            headers={"Retry-After": str(remaining)},
        )
