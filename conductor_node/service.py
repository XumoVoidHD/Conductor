"""Conductor Node service loop."""
from __future__ import annotations

from conductor_node.handlers import CommandHandler
from conductor_node.reconcile import reconcile_registry
from conductor_node.redis_bus import RedisBus
from conductor_node.registry import NodeRegistry
from conductor_node.schemas import ConductorCommand
from conductor_node.settings import CONTROL_PORT_BASE
from conductor_node.settings import COMMANDS_KEY
from conductor_node.settings import EVENTS_KEY
from conductor_node.settings import EVENTS_MAX_LEN
from conductor_node.settings import NODE_RUNTIME
from conductor_node.settings import REDIS_URL
from conductor_node.settings import REPLY_KEY_PREFIX
from conductor_node.settings import REPLY_TTL_SEC


def run() -> None:
    bus = RedisBus()
    if not bus.ping():
        raise SystemExit(f"Cannot connect to Redis at {REDIS_URL}")

    registry = NodeRegistry()
    registry.configure_port_base(CONTROL_PORT_BASE)
    reconciled: int | None = None
    if NODE_RUNTIME == "docker":
        reconciled = reconcile_registry(registry)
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
    print("Waiting for deploy | stop | list | run | halt | status | reset ...")
    print("=" * 60)

    while True:
        raw = bus.blocking_dequeue_command(timeout_sec=5)
        if raw is None:
            continue

        cmd = ConductorCommand.from_dict(raw)
        print(f"Command: {cmd.command} correlation_id={cmd.correlation_id} user_id={cmd.user_id}")

        event = handler.handle(cmd)
        bus.publish_event(event)
        print(f"Event: {event.status} — {event.message} (node_id={event.node_id})")
