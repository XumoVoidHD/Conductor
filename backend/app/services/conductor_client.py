"""Thin Redis client for Conductor command queue and per-correlation replies."""
from __future__ import annotations

import json
import time
import uuid
from functools import lru_cache
from typing import Any

import redis
from fastapi import HTTPException
from fastapi import status

from app.core.config import get_settings
from app.core.logging import get_logger

logger = get_logger(__name__)

# Keep each BRPOP slice shorter than socket_timeout so normal waits never trigger
# a socket TimeoutError, while a dead Redis connection still fails within 10s.
_SOCKET_CONNECT_TIMEOUT_SEC = 5.0
_SOCKET_TIMEOUT_SEC = 10.0
_BRPOP_SLICE_SEC = 5.0
_MIN_BRPOP_TIMEOUT_SEC = 0.01


@lru_cache(maxsize=8)
def _get_redis_pool(
    redis_url: str,
    socket_connect_timeout: float,
    socket_timeout: float,
) -> redis.ConnectionPool:
    return redis.ConnectionPool.from_url(
        redis_url,
        decode_responses=True,
        socket_connect_timeout=socket_connect_timeout,
        socket_timeout=socket_timeout,
        socket_keepalive=True,
    )


class ConductorClient:
    def __init__(self, *, client: redis.Redis | None = None) -> None:
        settings = get_settings()
        self._settings = settings
        self._client = client or redis.Redis(
            connection_pool=_get_redis_pool(
                settings.redis_url,
                _SOCKET_CONNECT_TIMEOUT_SEC,
                _SOCKET_TIMEOUT_SEC,
            ),
        )
        self._commands_key = settings.conductor_commands_key
        self._events_key = settings.conductor_events_key
        self._reply_key_prefix = settings.conductor_reply_key_prefix.rstrip(":")

    def reply_key(self, correlation_id: str) -> str:
        return f"{self._reply_key_prefix}:{correlation_id}"

    def ping(self) -> bool:
        try:
            return bool(self._client.ping())
        except redis.RedisError:
            return False

    def enqueue(self, command: dict[str, Any]) -> str:
        correlation_id = str(command.get("correlation_id") or uuid.uuid4())
        command["correlation_id"] = correlation_id
        try:
            self._client.lpush(self._commands_key, json.dumps(command))
        except redis.RedisError as exc:
            logger.exception("Failed to enqueue Conductor command")
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail=f"Cannot reach Redis: {exc}",
            ) from exc
        logger.info(
            "Enqueued conductor command=%s correlation_id=%s",
            command.get("command"),
            correlation_id,
        )
        return correlation_id

    def wait_for_event(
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
                raw = self._client.rpop(key)
            except redis.RedisError as exc:
                logger.exception("Failed to poll Redis reply key %s", key)
                raise HTTPException(
                    status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                    detail=f"Cannot reach Redis: {exc}",
                ) from exc
        else:
            deadline = time.monotonic() + timeout
            while True:
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    break
                try:
                    if remaining < _MIN_BRPOP_TIMEOUT_SEC:
                        raw = self._client.rpop(key)
                        break
                    result = self._client.brpop(
                        key,
                        timeout=min(remaining, _BRPOP_SLICE_SEC),
                    )
                except redis.RedisError as exc:
                    logger.exception("Failed waiting for Redis reply key %s", key)
                    raise HTTPException(
                        status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                        detail=f"Cannot reach Redis: {exc}",
                    ) from exc
                if result is not None:
                    _reply_key, raw = result
                    break

        if raw is None:
            raise HTTPException(
                status_code=status.HTTP_504_GATEWAY_TIMEOUT,
                detail=(
                    "Timed out waiting for Conductor event. "
                    "Is `python -m conductor_node` running?"
                ),
            )

        try:
            return json.loads(raw)
        except json.JSONDecodeError as exc:
            logger.exception("Malformed JSON in Redis reply key %s", key)
            raise HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY,
                detail="Received malformed reply from Conductor.",
            ) from exc

    def enqueue_and_wait(
        self,
        command: dict[str, Any],
        *,
        timeout_sec: float | None = None,
    ) -> dict[str, Any]:
        correlation_id = self.enqueue(command)
        return self.wait_for_event(correlation_id, timeout_sec=timeout_sec)

    def fetch_recent_events(self, count: int = 20) -> list[dict[str, Any]]:
        try:
            raw_items = self._client.lrange(self._events_key, 0, count - 1)
        except redis.RedisError as exc:
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail=f"Cannot read Redis events: {exc}",
            ) from exc
        return [json.loads(item) for item in raw_items]
