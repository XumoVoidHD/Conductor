"""Conductor Node service loop."""
from __future__ import annotations

import time
import logging
import os
from shared.observability import configure_logging, log_context


from conductor_node.handlers import CommandHandler
from conductor_node.reconcile import reconcile_registry
from conductor_node.redis_bus import RedisBus
from conductor_node.registry import NodeRegistry
from conductor_node.schemas import ConductorCommand
from conductor_node.schemas import ConductorEvent
from conductor_node.settings import CONTROL_PORT_BASE
from conductor_node.settings import NODE_RUNTIME

logger = logging.getLogger(__name__)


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
    logger.warning("Startup reconciliation deferred", exc_info=last_exc)
    return False, 0


def run() -> None:
    configure_logging(os.getenv("LOG_FORMAT", "text"), os.getenv("LOG_LEVEL", "INFO"))
    bus = RedisBus()
    if not bus.ping():
        raise SystemExit("Cannot connect to Redis")

    registry = NodeRegistry()
    registry.configure_port_base(CONTROL_PORT_BASE)
    needs_reconcile = NODE_RUNTIME == "docker"
    if needs_reconcile:
        ok, _ = _try_reconcile_startup(registry)
        if ok:
            needs_reconcile = False
    handler = CommandHandler(registry)

    logger.info("Conductor started runtime=%s", NODE_RUNTIME)

    while True:
        raw = bus.blocking_dequeue_command(timeout_sec=5)
        if raw is None:
            if needs_reconcile:
                try:
                    count = reconcile_registry(registry, raise_on_error=True)
                    needs_reconcile = False
                    logger.info("Reconciled %s existing nodes", count)
                except Exception:  # noqa: BLE001
                    pass
            continue

        _, needs_reconcile = process_command(raw, bus, handler, registry, needs_reconcile=needs_reconcile)


def process_command(raw, bus, handler, registry=None, *, needs_reconcile=False):
    """Process one message with context guaranteed to reset, including failures."""
    cmd = ConductorCommand.from_dict(raw)
    with log_context(request=cmd.request_id, user=cmd.user_id, node=cmd.node_id):
        logger.info("Command=%s correlation_id=%s", cmd.command, cmd.correlation_id)
        try:
            if needs_reconcile:
                reconcile_registry(registry, raise_on_error=True)
                needs_reconcile = False
            event = handler.handle(cmd)
        except Exception:
            logger.exception("Conductor command failed")
            event = ConductorEvent(correlation_id=cmd.correlation_id, command=cmd.command,
                status="error", message="Conductor command failed; see correlated logs.",
                user_id=cmd.user_id, node_id=cmd.node_id)
        bus.publish_event(event)
        logger.info("Event status=%s correlation_id=%s", event.status, cmd.correlation_id)
        return event, needs_reconcile
