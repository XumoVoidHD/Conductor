"""Redis-backed fixed-window rate limiting."""
from __future__ import annotations

import redis
import redis.asyncio as aioredis
from fastapi import Request

from app.core.config import get_settings
from app.core.errors import RateLimitedError
from app.core.logging import get_logger

logger = get_logger(__name__)

_RATE_LIMIT_LUA = """
local current = redis.call('INCR', KEYS[1])
if current == 1 then
    redis.call('EXPIRE', KEYS[1], tonumber(ARGV[1]))
end
local ttl = redis.call('TTL', KEYS[1])
if ttl < 0 then
    redis.call('EXPIRE', KEYS[1], tonumber(ARGV[1]))
    ttl = tonumber(ARGV[1])
end
return {current, ttl}
"""


def client_ip_from_request(request: Request) -> str:
    """Extract client IP from X-Forwarded-For first hop or request.client.host."""
    xff = request.headers.get("x-forwarded-for") or request.headers.get("X-Forwarded-For")
    if xff:
        first_hop = xff.split(",", 1)[0].strip()
        if first_hop:
            return first_hop
    if request.client and request.client.host:
        return request.client.host
    return "unknown"


async def check_rate_limit(
    redis_client: aioredis.Redis,
    *,
    scope: str,
    identifier: str,
    max_requests: int,
    window_sec: int = 60,
) -> None:
    """Enforce a fixed-window rate limit in Redis, failing open on Redis errors."""
    if not get_settings().rate_limit_enabled or max_requests <= 0:
        return

    window = max(1, int(window_sec))
    key = f"ratelimit:{scope}:{identifier}"

    try:
        try:
            result = await redis_client.eval(_RATE_LIMIT_LUA, 1, key, str(window))
            current = int(result[0])
            raw_ttl = int(result[1])
            ttl = raw_ttl if raw_ttl > 0 else window
        except (AttributeError, NotImplementedError):
            current = int(await redis_client.incr(key))
            if current == 1:
                await redis_client.expire(key, window)
            raw_ttl = await redis_client.ttl(key)
            ttl = int(raw_ttl) if raw_ttl is not None and int(raw_ttl) > 0 else window
    except redis.RedisError as exc:
        logger.warning("Rate limit check failed open (key=%s): %s", key, exc)
        return

    if current > max_requests:
        raise RateLimitedError(
            "Too many requests. Please try again later.",
            retry_after=max(1, int(ttl or window)),
        )
