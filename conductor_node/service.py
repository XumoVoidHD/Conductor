"""Conductor Node service loop."""
from __future__ import annotations

import time

from conductor_node.handlers import CommandHandler
from conductor_node.reconcile import reconcile_registry
from conductor_node.redis_bus import RedisBus
from conductor_node.registry import NodeRegistry
from conductor_node.schemas import ConductorCommand
from conductor_node.schemas import ConductorEvent
from conductor_node.settings import CONTROL_PORT_BASE
from conductor_node.settings import COMMANDS_KEY
from conductor_node.settings import EVENTS_KEY
from conductor_node.settings import EVENTS_MAX_LEN
from conductor_node.settings import NODE_RUNTIME
from conductor_node.settings import REDIS_URL
from conductor_node.settings import REPLY_KEY_PREFIX
from conductor_node.settings import REPLY_TTL_SEC


def _try_reconcile_startup(registry: NodeRegistry, *, attempts: int = 3, delay_sec: float = 0.5) -> tuple[bool, int]:
    last_exc: Exception | None = None
    for idx in range(attempts):
        try:
            count = reconcile_registry(registry, raise_on_error=True)
            return True, count
        except Exception as exc:  # noqa: BLE001
            last_exc = exc
            if idx + 1 < attempts:
                time.sleep(delay_sec)
    print(f"[reconcile] warning: startup reconciliation deferred ({last_exc})")
    return False, 0


def run() -> None:
    bus = RedisBus()
    if not bus.ping():
        raise SystemExit(f"Cannot connect to Redis at {REDIS_URL}")

    registry = NodeRegistry()
    registry.configure_port_base(CONTROL_PORT_BASE)
    needs_reconcile = NODE_RUNTIME == "docker"
    reconciled: int | None = None
    if needs_reconcile:
        ok, count = _try_reconcile_startup(registry)
        if ok:
            needs_reconcile = False
            reconciled = count
    handler = CommandHandler(registry)

    print("=" * 60)
    print("Conductor Node")
    print(f"Redis: {REDIS_URL}")
    print(f"Commands queue: {COMMANDS_KEY}")
    print(f"Events queue:   {EVENTS_KEY}")
    print(f"Reply keys:     {REPLY_KEY_PREFIX}:<correlation_id> (ttl={REPLY_TTL_SEC}s)")
    print(f"Events audit:   {EVENTS_KEY} (max={EVENTS_MAX_LEN})")
    print(f"Node runtime:   {NODE_RUNTIME}")
    if reconciled is not None:
        print(f"Reconciled: {reconciled} existing node(s)")
    elif needs_reconcile:
        print("Reconciled: deferred (waiting for Docker daemon)")
    print("Waiting for deploy | stop | list | run | halt | status | reset ...")
    print("=" * 60)

    while True:
        raw = bus.blocking_dequeue_command(timeout_sec=5)
        if raw is None:
            if needs_reconcile:
                try:
                    count = reconcile_registry(registry, raise_on_error=True)
                    needs_reconcile = False
                    print(f"[reconcile] recovered {count} existing node(s)")
                except Exception:  # noqa: BLE001
                    pass
            continue

        cmd = ConductorCommand.from_dict(raw)
        print(f"Command: {cmd.command} correlation_id={cmd.correlation_id} user_id={cmd.user_id}")

        if needs_reconcile:
            try:
                count = reconcile_registry(registry, raise_on_error=True)
                needs_reconcile = False
                print(f"[reconcile] recovered {count} existing node(s)")
            except Exception as exc:  # noqa: BLE001
                event = ConductorEvent(
                    correlation_id=cmd.correlation_id,
                    command=cmd.command,
                    status="error",
                    message=f"Docker daemon unavailable during registry reconciliation; retry later ({exc})",
                    user_id=cmd.user_id,
                    node_id=cmd.node_id,
                )
                bus.publish_event(event)
                print(f"Event: {event.status} — {event.message} (node_id={event.node_id})")
                continue

        event = handler.handle(cmd)
        bus.publish_event(event)
        print(f"Event: {event.status} — {event.message} (node_id={event.node_id})")
