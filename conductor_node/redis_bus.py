"""Redis command queue and event publishing."""
from __future__ import annotations

import json
from typing import Any

import redis

from conductor_node.schemas import ConductorEvent
from conductor_node.settings import COMMANDS_KEY
from conductor_node.settings import EVENTS_KEY
from conductor_node.settings import EVENTS_MAX_LEN
from conductor_node.settings import REDIS_URL
from conductor_node.settings import REPLY_KEY_PREFIX
from conductor_node.settings import REPLY_TTL_SEC


class RedisBus:
    def __init__(
        self,
        url: str = REDIS_URL,
        *,
        commands_key: str = COMMANDS_KEY,
        events_key: str = EVENTS_KEY,
        reply_key_prefix: str = REPLY_KEY_PREFIX,
        reply_ttl_sec: int = REPLY_TTL_SEC,
        events_max_len: int = EVENTS_MAX_LEN,
    ) -> None:
        # socket_timeout=None — BRPOP manages its own wait; avoids false TimeoutError on idle poll
        self._client = redis.Redis.from_url(
            url,
            decode_responses=True,
            socket_connect_timeout=5,
            socket_timeout=None,
            socket_keepalive=True,
        )
        self._commands_key = commands_key
        self._events_key = events_key
        self._reply_key_prefix = reply_key_prefix.rstrip(":")
        self._reply_ttl_sec = max(1, int(reply_ttl_sec))
        self._events_max_len = max(0, int(events_max_len))

    def reply_key(self, correlation_id: str) -> str:
        return f"{self._reply_key_prefix}:{correlation_id}"

    def ping(self) -> bool:
        return bool(self._client.ping())

    def enqueue_command(self, command: dict[str, Any]) -> None:
        self._client.lpush(self._commands_key, json.dumps(command))

    def blocking_dequeue_command(self, timeout_sec: int = 5) -> dict[str, Any] | None:
        try:
            result = self._client.brpop(self._commands_key, timeout=timeout_sec)
        except redis.exceptions.TimeoutError:
            # redis-py can raise on BRPOP idle timeout instead of returning None
            return None
        if result is None:
            return None
        _key, raw = result
        return json.loads(raw)

    def publish_event(self, event: ConductorEvent) -> None:
        payload = json.dumps(event.to_dict())
        pipe = self._client.pipeline(transaction=True)
        if event.correlation_id:
            key = self.reply_key(event.correlation_id)
            pipe.lpush(key, payload)
            pipe.expire(key, self._reply_ttl_sec)
        if self._events_max_len > 0:
            pipe.lpush(self._events_key, payload)
            pipe.ltrim(self._events_key, 0, self._events_max_len - 1)
        pipe.execute()

    def wait_for_reply(
        self,
        correlation_id: str,
        timeout_sec: float = 20.0,
    ) -> dict[str, Any] | None:
        key = self.reply_key(correlation_id)
        if timeout_sec <= 0:
            raw = self._client.rpop(key)
            return json.loads(raw) if raw is not None else None
        try:
            # Never pass 0 to BRPOP — Redis treats 0 as block forever.
            result = self._client.brpop(key, timeout=max(float(timeout_sec), 0.01))
        except redis.exceptions.TimeoutError:
            return None
        if result is None:
            return None
        _key, raw = result
        return json.loads(raw)

    def fetch_recent_events(self, count: int = 10) -> list[dict[str, Any]]:
        raw_items = self._client.lrange(self._events_key, 0, count - 1)
        return [json.loads(item) for item in raw_items]
