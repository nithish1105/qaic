"""Redis JSON read-through cache, prefix invalidation, and HTTP ETag helpers."""

from __future__ import annotations

import hashlib
import json
import logging
from typing import Any

from fastapi import Request, Response

logger = logging.getLogger("qwater.cache")


async def cache_get_json(redis: Any, key: str) -> Any | None:
    """Fetch cached JSON payload by key; fail-open to None on transient Redis error."""
    if redis is None:
        return None
    try:
        raw = await redis.get(key)
        if not raw:
            return None
        return json.loads(raw)
    except Exception:
        return None


async def cache_set_json(redis: Any, key: str, value: Any, *, ttl_seconds: int = 120) -> None:
    """Store JSON payload in Redis with TTL; fail-open on transient Redis error."""
    if redis is None:
        return
    try:
        await redis.setex(key, ttl_seconds, json.dumps(value, default=str))
    except Exception:
        logger.debug("Redis cache write skipped for key=%s", key)


async def invalidate_cache_prefix(redis: Any, prefix: str) -> int:
    """Invalidate keys matching prefix cleanly via SCAN (safe across real Redis & FakeRedis)."""
    if redis is None:
        return 0
    removed = 0
    try:
        cursor = 0
        pattern = f"{prefix}*"
        while True:
            cursor, keys = await redis.scan(cursor=cursor, match=pattern, count=100)
            if keys:
                await redis.delete(*keys)
                removed += len(keys)
            if cursor == 0:
                break
    except Exception:
        return removed
    return removed


def compute_etag(payload: Any) -> str:
    """Compute weak SHA-256 ETag over deterministic JSON serialization."""
    serialized = json.dumps(payload, sort_keys=True, default=str).encode("utf-8")
    digest = hashlib.sha256(serialized).hexdigest()[:20]
    return f'W/"{digest}"'


def apply_etag_headers(
    request: Request,
    response: Response,
    payload: Any,
    *,
    max_age_seconds: int = 30,
) -> bool:
    """Attach ETag & Cache-Control headers. Returns True if client matches ETag (304 Not Modified)."""
    etag = compute_etag(payload)
    response.headers["ETag"] = etag
    response.headers["Cache-Control"] = f"private, max-age={max_age_seconds}, must-revalidate"
    inm = request.headers.get("if-none-match")
    if inm and inm.strip() == etag:
        response.status_code = 304
        return True
    return False
