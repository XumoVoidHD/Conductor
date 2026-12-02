"""Redis-backed fixed-window rate limiting."""
from __future__ import annotations

from collections.abc import Sequence
from functools import lru_cache
import ipaddress

import redis
import redis.asyncio as aioredis
from fastapi import Request

from app.core.config import get_settings
from app.core.errors import RateLimitedError
from app.core.logging import get_logger

logger = get_logger(__name__)

_IPAddress = ipaddress.IPv4Address | ipaddress.IPv6Address
_IPNetwork = ipaddress.IPv4Network | ipaddress.IPv6Network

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


def _normalize_ip(raw: str) -> _IPAddress | None:
    text = raw.strip()
    if not text:
        return None
    if text.startswith("[") and text.endswith("]"):
        text = text[1:-1]
    elif "." in text and ":" in text and text.count(":") == 1:
        host_part, port_part = text.rsplit(":", 1)
        if port_part.isdigit():
            text = host_part
    if "%" in text:
        text = text.split("%", 1)[0]
    try:
        addr = ipaddress.ip_address(text)
    except ValueError:
        return None
    if isinstance(addr, ipaddress.IPv6Address) and addr.ipv4_mapped is not None:
        return addr.ipv4_mapped
    return addr


@lru_cache(maxsize=32)
def _parse_trusted_networks(raw: str) -> tuple[_IPNetwork, ...]:
    nets: list[_IPNetwork] = []
    for part in raw.split(","):
        token = part.strip()
        if not token:
            continue
        try:
            net = ipaddress.ip_network(token, strict=False)
        except ValueError:
            logger.warning("Ignoring invalid trusted proxy entry: %s", token)
            continue
        if isinstance(net, ipaddress.IPv6Network) and net.network_address.ipv4_mapped is not None:
            # Map ::ffff:0:0/96 style prefixes when single host is IPv4-mapped.
            if net.prefixlen == 128:
                net = ipaddress.ip_network(f"{net.network_address.ipv4_mapped}/32", strict=False)
        nets.append(net)
    return tuple(nets)


def _is_trusted_addr(addr: _IPAddress, trusted_nets: tuple[_IPNetwork, ...]) -> bool:
    for net in trusted_nets:
        if addr.version == net.version and addr in net:
            return True
    return False


def client_ip_from_request(
    request: Request,
    *,
    trusted_proxies: Sequence[str] | str | None = None,
) -> str:
    """Extract client IP, trusting X-Forwarded-For right-to-left only from trusted proxies."""
    peer_host = request.client.host.strip() if request.client and request.client.host else ""
    if not peer_host:
        return "unknown"

    if trusted_proxies is None:
        raw_trusted = get_settings().trusted_proxy_ips
    elif isinstance(trusted_proxies, str):
        raw_trusted = trusted_proxies
    else:
        raw_trusted = ",".join(trusted_proxies)

    trusted_nets = _parse_trusted_networks(raw_trusted)
    peer_addr = _normalize_ip(peer_host)
    if peer_addr is None or not _is_trusted_addr(peer_addr, trusted_nets):
        return str(peer_addr) if peer_addr is not None else peer_host

    xff_values = request.headers.getlist("x-forwarded-for")
    if xff_values:
        hops = [
            hop.strip()
            for header_val in xff_values
            for hop in header_val.split(",")
            if hop.strip()
        ]
        for hop in reversed(hops):
            hop_addr = _normalize_ip(hop)
            if hop_addr is None:
                break
            if not _is_trusted_addr(hop_addr, trusted_nets):
                return str(hop_addr)

    return str(peer_addr)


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
