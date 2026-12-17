"""Async Redis client factory with fakeredis local dev/test fallback."""

from __future__ import annotations

from typing import Any

import redis.asyncio as aioredis

from app.core.config import Settings

_redis_client: Any = None


async def get_redis(settings: Settings) -> Any:
    """Return shared async Redis client (or FakeRedis in dev/test when REDIS_URL unset)."""
    global _redis_client
    if _redis_client is not None:
        return _redis_client

    if settings.redis_url:
        _redis_client = aioredis.from_url(settings.redis_url, decode_responses=True)  # type: ignore[no-untyped-call]
        return _redis_client

    if settings.allow_fake_redis and settings.app_env in {"development", "test"}:
        import fakeredis.aioredis

        _redis_client = fakeredis.aioredis.FakeRedis(decode_responses=True)
        return _redis_client

    raise RuntimeError("REDIS_URL is not configured and fake Redis fallback is disallowed.")


async def close_redis() -> None:
    global _redis_client
    if _redis_client is not None:
        close_fn = getattr(_redis_client, "aclose", None) or getattr(_redis_client, "close", None)
        if close_fn is not None:
            result = close_fn()
            if hasattr(result, "__await__"):
                await result
        _redis_client = None


def set_redis_for_tests(client: Any) -> None:
    global _redis_client
    _redis_client = client
