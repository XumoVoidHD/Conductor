"""Redis-backed idempotency key tracking for mutating endpoints."""
from __future__ import annotations

import hashlib
import json
from typing import Any

import redis
import redis.asyncio as aioredis

from app.core.errors import BadRequestError
from app.core.errors import ConflictError
from app.core.errors import ServiceUnavailableError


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
    ) -> tuple[bool, dict[str, Any] | None]:
        """Acquire an in-flight lock or return a cached completed response."""
        rkey = self._redis_key(user_id, scope, key)
        in_flight_payload = json.dumps(
            {"state": "in_flight", "request_hash": request_hash},
        )
        try:
            acquired = await self._redis.set(
                rkey,
                in_flight_payload,
                nx=True,
                ex=self._in_flight_ttl_sec,
            )
            if acquired:
                return True, None

            raw = await self._redis.get(rkey)
            if raw is None:
                acquired = await self._redis.set(
                    rkey,
                    in_flight_payload,
                    nx=True,
                    ex=self._in_flight_ttl_sec,
                )
                if acquired:
                    return True, None
                raw = await self._redis.get(rkey)
                if raw is None:
                    raise ConflictError(
                        "A request with this Idempotency-Key is already in progress.",
                        code="idempotency_in_flight",
                    )
        except redis.RedisError as exc:
            raise ServiceUnavailableError("Redis unavailable.") from exc

        if isinstance(raw, bytes):
            raw = raw.decode("utf-8")
        entry = json.loads(raw)

        if entry.get("request_hash") != request_hash:
            raise ConflictError(
                "Idempotency-Key reused with a different request payload.",
                code="idempotency_key_conflict",
            )
        if entry.get("state") == "done":
            return False, entry.get("body")
        raise ConflictError(
            "A request with this Idempotency-Key is already in progress.",
            code="idempotency_in_flight",
        )

    async def store(
        self,
        user_id: str,
        scope: str,
        key: str,
        *,
        request_hash: str,
        body: dict[str, Any],
    ) -> None:
        """Persist the completed response body for future idempotent replay."""
        rkey = self._redis_key(user_id, scope, key)
        payload = json.dumps(
            {"state": "done", "request_hash": request_hash, "body": body},
            default=str,
        )
        try:
            await self._redis.set(rkey, payload, ex=self._ttl_sec)
        except redis.RedisError as exc:
            raise ServiceUnavailableError("Redis unavailable.") from exc

    async def release(self, user_id: str, scope: str, key: str) -> None:
        """Delete an idempotency lock (used to clean up failed requests)."""
        rkey = self._redis_key(user_id, scope, key)
        await self._redis.delete(rkey)
