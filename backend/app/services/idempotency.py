"""Redis-backed idempotency key tracking for mutating endpoints."""
from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
import hashlib
import json
import secrets
from typing import Any

import redis
import redis.asyncio as aioredis

from app.core.errors import BadRequestError
from app.core.errors import ConflictError
from app.core.errors import ServiceUnavailableError
from app.core.logging import get_logger

logger = get_logger(__name__)

_RENEW_LUA = """
local raw = redis.call('GET', KEYS[1])
if not raw then
    return 0
end
local ok, obj = pcall(cjson.decode, raw)
if not ok or type(obj) ~= 'table' then
    return 0
end
if obj['owner_token'] ~= ARGV[1] or obj['state'] ~= 'in_flight' then
    return 0
end
redis.call('EXPIRE', KEYS[1], tonumber(ARGV[2]))
return 1
"""

_CAS_SET_LUA = """
local raw = redis.call('GET', KEYS[1])
if not raw then
    return 0
end
local ok, obj = pcall(cjson.decode, raw)
if not ok or type(obj) ~= 'table' then
    return 0
end
if obj['owner_token'] ~= ARGV[1] then
    return 0
end
if ARGV[4] ~= '' and obj['state'] ~= ARGV[4] then
    return 0
end
redis.call('SET', KEYS[1], ARGV[2], 'EX', tonumber(ARGV[3]))
return 1
"""

_RELEASE_LUA = """
local raw = redis.call('GET', KEYS[1])
if not raw then
    return 0
end
local ok, obj = pcall(cjson.decode, raw)
if not ok or type(obj) ~= 'table' then
    return 0
end
if obj['owner_token'] ~= ARGV[1] or obj['state'] ~= 'in_flight' then
    return 0
end
redis.call('DEL', KEYS[1])
return 1
"""


def _is_lua_unsupported(exc: Exception) -> bool:
    if isinstance(exc, (AttributeError, NotImplementedError)):
        return True
    if isinstance(exc, redis.ResponseError):
        msg = str(exc).lower()
        return "unknown command" in msg or "eval" in msg or "lua" in msg
    return False


def _decode_entry(raw: Any) -> dict[str, Any]:
    if isinstance(raw, bytes):
        raw = raw.decode("utf-8")
    return json.loads(raw)


def request_fingerprint(payload: dict[str, Any]) -> str:
    """Return deterministic SHA-256 hex digest of a request payload dict."""
    canonical = json.dumps(payload, sort_keys=True, default=str)
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


class IdempotencyService:
    """Coordinates single-execution and response replay for Idempotency-Key headers."""

    def __init__(
        self,
        redis_client: aioredis.Redis,
        *,
        ttl_sec: int = 300,
        in_flight_ttl_sec: int = 60,
    ) -> None:
        self._redis = redis_client
        self._ttl_sec = max(1, int(ttl_sec))
        self._in_flight_ttl_sec = max(1, int(in_flight_ttl_sec))

    @staticmethod
    def request_fingerprint(payload: dict[str, Any]) -> str:
        """Return deterministic SHA-256 hex digest of a request payload dict."""
        return request_fingerprint(payload)

    @staticmethod
    def _redis_key(user_id: str, scope: str, key: str) -> str:
        cleaned = key.strip()
        if not (1 <= len(cleaned) <= 128):
            raise BadRequestError("Invalid Idempotency-Key header.")
        return f"idempotency:{user_id}:{scope}:{cleaned}"

    async def acquire(
        self,
        user_id: str,
        scope: str,
        key: str,
        *,
        request_hash: str,
    ) -> tuple[bool, dict[str, Any] | None, str | None]:
        """Acquire an ownership-tagged in-flight lease or return a cached completed response."""
        rkey = self._redis_key(user_id, scope, key)
        owner_token = secrets.token_hex(16)
        in_flight_payload = json.dumps(
            {
                "state": "in_flight",
                "request_hash": request_hash,
                "owner_token": owner_token,
            },
        )
        try:
            acquired = await self._redis.set(
                rkey,
                in_flight_payload,
                nx=True,
                ex=self._in_flight_ttl_sec,
            )
            if acquired:
                return True, None, owner_token

            raw = await self._redis.get(rkey)
            if raw is None:
                acquired = await self._redis.set(
                    rkey,
                    in_flight_payload,
                    nx=True,
                    ex=self._in_flight_ttl_sec,
                )
                if acquired:
                    return True, None, owner_token
                raw = await self._redis.get(rkey)
                if raw is None:
                    raise ConflictError(
                        "A request with this Idempotency-Key is already in progress.",
                        code="idempotency_in_flight",
                    )
        except redis.RedisError as exc:
            raise ServiceUnavailableError("Redis unavailable.") from exc

        entry = _decode_entry(raw)

        if entry.get("request_hash") != request_hash:
            raise ConflictError(
                "Idempotency-Key reused with a different request payload.",
                code="idempotency_key_conflict",
            )
        state = entry.get("state")
        if state == "done":
            return False, entry.get("body"), None
        if state == "ambiguous":
            raise ConflictError(
                (
                    "A previous request with this Idempotency-Key failed after dispatch "
                    "and may have succeeded. Inspect active nodes or retry with a new key."
                ),
                code="idempotency_outcome_unknown",
            )
        raise ConflictError(
            "A request with this Idempotency-Key is already in progress.",
            code="idempotency_in_flight",
        )

    async def renew(
        self,
        user_id: str,
        scope: str,
        key: str,
        *,
        owner_token: str,
        ttl_sec: int | None = None,
    ) -> bool:
        """Extend the TTL of an active in-flight lease only if still owned by owner_token."""
        rkey = self._redis_key(user_id, scope, key)
        ttl = max(1, int(ttl_sec if ttl_sec is not None else self._in_flight_ttl_sec))
        try:
            try:
                res = await self._redis.eval(_RENEW_LUA, 1, rkey, owner_token, str(ttl))
                return bool(int(res))
            except Exception as exc:  # noqa: BLE001
                if not _is_lua_unsupported(exc):
                    raise
                raw = await self._redis.get(rkey)
                if raw is None:
                    return False
                entry = _decode_entry(raw)
                if (
                    entry.get("owner_token") != owner_token
                    or entry.get("state") != "in_flight"
                ):
                    return False
                await self._redis.expire(rkey, ttl)
                return True
        except redis.RedisError as exc:
            raise ServiceUnavailableError("Redis unavailable.") from exc

    async def _cas_replace(
        self,
        rkey: str,
        *,
        owner_token: str,
        payload: str,
        ttl_sec: int,
        required_state: str = "",
    ) -> bool:
        try:
            res = await self._redis.eval(
                _CAS_SET_LUA,
                1,
                rkey,
                owner_token,
                payload,
                str(ttl_sec),
                required_state,
            )
            return bool(int(res))
        except Exception as exc:  # noqa: BLE001
            if not _is_lua_unsupported(exc):
                raise
            raw = await self._redis.get(rkey)
            if raw is None:
                return False
            entry = _decode_entry(raw)
            if entry.get("owner_token") != owner_token:
                return False
            if required_state and entry.get("state") != required_state:
                return False
            await self._redis.set(rkey, payload, ex=ttl_sec)
            return True

    async def store(
        self,
        user_id: str,
        scope: str,
        key: str,
        *,
        request_hash: str,
        body: dict[str, Any],
        owner_token: str,
    ) -> bool:
        """Persist the completed response body if owner_token still holds the key."""
        rkey = self._redis_key(user_id, scope, key)
        payload = json.dumps(
            {
                "state": "done",
                "request_hash": request_hash,
                "owner_token": owner_token,
                "body": body,
            },
            default=str,
        )
        delays = (0.05, 0.15, 0.30)
        last_exc: Exception | None = None
        for attempt in range(len(delays) + 1):
            try:
                return await self._cas_replace(
                    rkey,
                    owner_token=owner_token,
                    payload=payload,
                    ttl_sec=self._ttl_sec,
                )
            except redis.RedisError as exc:
                last_exc = exc
                if attempt < len(delays):
                    await asyncio.sleep(delays[attempt])
        raise ServiceUnavailableError("Redis unavailable.") from last_exc

    async def mark_ambiguous(
        self,
        user_id: str,
        scope: str,
        key: str,
        *,
        request_hash: str,
        owner_token: str,
    ) -> bool:
        """Record an ambiguous post-dispatch outcome to block unsafe duplicate replays."""
        rkey = self._redis_key(user_id, scope, key)
        payload = json.dumps(
            {
                "state": "ambiguous",
                "request_hash": request_hash,
                "owner_token": owner_token,
            },
        )
        delays = (0.05, 0.15)
        last_exc: Exception | None = None
        for attempt in range(len(delays) + 1):
            try:
                return await self._cas_replace(
                    rkey,
                    owner_token=owner_token,
                    payload=payload,
                    ttl_sec=self._ttl_sec,
                    required_state="in_flight",
                )
            except redis.RedisError as exc:
                last_exc = exc
                if attempt < len(delays):
                    await asyncio.sleep(delays[attempt])
        raise ServiceUnavailableError("Redis unavailable.") from last_exc

    async def release(
        self,
        user_id: str,
        scope: str,
        key: str,
        *,
        owner_token: str,
    ) -> bool:
        """Delete an in-flight lease only if still owned by owner_token."""
        rkey = self._redis_key(user_id, scope, key)
        try:
            try:
                res = await self._redis.eval(_RELEASE_LUA, 1, rkey, owner_token)
                return bool(int(res))
            except Exception as exc:  # noqa: BLE001
                if not _is_lua_unsupported(exc):
                    raise
                raw = await self._redis.get(rkey)
                if raw is None:
                    return False
                entry = _decode_entry(raw)
                if (
                    entry.get("owner_token") != owner_token
                    or entry.get("state") != "in_flight"
                ):
                    return False
                await self._redis.delete(rkey)
                return True
        except redis.RedisError as exc:
            raise ServiceUnavailableError("Redis unavailable.") from exc

    @asynccontextmanager
    async def lease_heartbeat(
        self,
        user_id: str,
        scope: str,
        key: str,
        *,
        owner_token: str,
    ) -> AsyncIterator[None]:
        """Periodically renew an active in-flight idempotency lease while work runs."""
        interval = max(0.05, float(self._in_flight_ttl_sec) / 3.0)
        stop_event = asyncio.Event()

        async def _renew_loop() -> None:
            while not stop_event.is_set():
                try:
                    await asyncio.wait_for(stop_event.wait(), timeout=interval)
                    break
                except TimeoutError:
                    pass
                try:
                    renewed = await self.renew(
                        user_id,
                        scope,
                        key,
                        owner_token=owner_token,
                    )
                    if not renewed:
                        logger.warning(
                            "Stopped idempotency heartbeat: lease lost (scope=%s)",
                            scope,
                        )
                        break
                except Exception as exc:  # noqa: BLE001
                    logger.warning("Idempotency heartbeat renewal failed: %s", exc)

        task = asyncio.create_task(_renew_loop())
        try:
            yield
        finally:
            stop_event.set()
            task.cancel()
            try:
                await task
            except asyncio.CancelledError:
                pass
