"""Async Redis client for Conductor command queue and per-correlation replies."""
from __future__ import annotations

import json
import time
import uuid
from typing import Any

import redis.asyncio as aioredis
from redis.exceptions import RedisError

from app.core.config import get_settings
from app.core.errors import BadGatewayError
from app.core.errors import GatewayTimeoutError
from app.core.errors import ServiceUnavailableError
from app.core.logging import get_logger

from shared.observability import request_id, validated_request_id, dispatch_state

logger = get_logger(__name__)

# Keep each BRPOP slice shorter than socket_timeout so normal waits never trigger
# a socket TimeoutError, while a dead Redis connection still fails within 10s.
_SOCKET_CONNECT_TIMEOUT_SEC = 5.0
_SOCKET_TIMEOUT_SEC = 10.0
_BRPOP_SLICE_SEC = 5.0
_MIN_BRPOP_TIMEOUT_SEC = 0.01


class ConductorClient:
    def __init__(self, *, redis_client: aioredis.Redis | None = None) -> None:
        settings = get_settings()
        self._settings = settings
        if redis_client is not None:
            self._client = redis_client
            self._owns_client = False
        else:
            self._client = aioredis.from_url(
                settings.redis_url,
                decode_responses=True,
                socket_connect_timeout=_SOCKET_CONNECT_TIMEOUT_SEC,
                socket_timeout=_SOCKET_TIMEOUT_SEC,
                socket_keepalive=True,
            )
            self._owns_client = True
        self._commands_key = settings.conductor_commands_key
        self._events_key = settings.conductor_events_key
        self._reply_key_prefix = settings.conductor_reply_key_prefix.rstrip(":")

    async def aclose(self) -> None:
        if self._owns_client:
            await self._client.aclose()

    def reply_key(self, correlation_id: str) -> str:
        return f"{self._reply_key_prefix}:{correlation_id}"

    async def ping(self) -> bool:
        try:
            return bool(await self._client.ping())
        except RedisError:
            return False

    async def enqueue(self, command: dict[str, Any]) -> str:
        correlation_id = str(command.get("correlation_id") or uuid.uuid4())
        command["correlation_id"] = correlation_id
        command["request_id"] = validated_request_id(request_id.get())
        # A cancelled/timed-out write may already have reached Redis. Record
        # uncertain submission before awaiting I/O rather than asserting failure.
        dispatch_state.set("dispatched")
        try:
            await self._client.lpush(self._commands_key, json.dumps(command))
        except RedisError as exc:
            logger.exception("Failed to enqueue Conductor command")
            raise ServiceUnavailableError(f"Cannot reach Redis: {exc}") from exc
        logger.info(
            "Enqueued conductor command=%s correlation_id=%s",
            command.get("command"),
            correlation_id,
        )
        return correlation_id

    async def wait_for_event(
        self,
        correlation_id: str,
        *,
        timeout_sec: float | None = None,
    ) -> dict[str, Any]:
        timeout = (
            self._settings.conductor_event_timeout_sec
            if timeout_sec is None
            else timeout_sec
        )
        key = self.reply_key(correlation_id)
        raw: str | None = None

        if timeout <= 0:
            # Never pass timeout=0 to BRPOP — Redis interprets 0 as block forever.
            try:
                raw = await self._client.rpop(key)
            except RedisError as exc:
                logger.exception("Failed to poll Redis reply key %s", key)
                raise ServiceUnavailableError(f"Cannot reach Redis: {exc}") from exc
        else:
            deadline = time.monotonic() + timeout
            while True:
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    break
                try:
                    if remaining < _MIN_BRPOP_TIMEOUT_SEC:
                        raw = await self._client.rpop(key)
                        break
                    result = await self._client.brpop(
                        key,
                        timeout=min(remaining, _BRPOP_SLICE_SEC),
                    )
                except RedisError as exc:
                    logger.exception("Failed waiting for Redis reply key %s", key)
                    raise ServiceUnavailableError(f"Cannot reach Redis: {exc}") from exc
                if result is not None:
                    _reply_key, raw = result
                    break

        if raw is None:
            raise GatewayTimeoutError(
                "Timed out waiting for Conductor event. "
                "Is `python -m conductor_node` running?",
            )

        try:
            event = json.loads(raw)
            dispatch_state.set("failure" if event.get("status") == "error" else "success")
            return event
        except json.JSONDecodeError as exc:
            logger.exception("Malformed JSON in Redis reply key %s", key)
            raise BadGatewayError("Received malformed reply from Conductor.") from exc

    async def enqueue_and_wait(
        self,
        command: dict[str, Any],
        *,
        timeout_sec: float | None = None,
    ) -> dict[str, Any]:
        correlation_id = await self.enqueue(command)
        return await self.wait_for_event(correlation_id, timeout_sec=timeout_sec)

    async def fetch_recent_events(self, count: int = 20) -> list[dict[str, Any]]:
        try:
            raw_items = await self._client.lrange(self._events_key, 0, count - 1)
        except RedisError as exc:
            raise ServiceUnavailableError(f"Cannot read Redis events: {exc}") from exc
        return [json.loads(item) for item in raw_items]
