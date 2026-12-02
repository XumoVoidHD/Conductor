"""Reconcile Conductor's in-memory NodeRegistry with existing Docker containers."""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from docker.errors import APIError
from docker.errors import NotFound
from docker.models.containers import Container

from conductor_node.control_client import is_control_ready
from conductor_node.control_client import send_control_command
from conductor_node.docker_runtime import container_name_for
from conductor_node.docker_runtime import extract_published_port
from conductor_node.docker_runtime import list_trading_node_containers
from conductor_node.handlers import _parse_strategy_state
from conductor_node.registry import NodeRegistry
from conductor_node.registry import RunningNode
from conductor_node.settings import NODES_DIR
from conductor_node.settings import TRADING_NODE_CONTROL_PORT


def _resolve_node_id(container: Container, labels: dict[str, Any]) -> str:
    node_id = str(labels.get("conductor.node_id") or "").strip()
    if node_id:
        return node_id
    name = str(getattr(container, "name", "") or "").lstrip("/").strip()
    if name.startswith("conductor-"):
        return name.removeprefix("conductor-")
    return name


def _load_bootstrap(bootstrap_path: Path) -> dict[str, Any] | None:
    if not bootstrap_path.is_file():
        return None
    try:
        parsed = json.loads(bootstrap_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        print(f"[reconcile] warning: failed to read {bootstrap_path}: {exc}")
        return None
    if not isinstance(parsed, dict):
        print(f"[reconcile] warning: ignoring non-object bootstrap at {bootstrap_path}")
        return None
    return parsed


def _parse_port(raw_port: Any) -> int | None:
    if raw_port is None or raw_port == "" or isinstance(raw_port, bool):
        return None
    try:
        port = int(raw_port)
    except (TypeError, ValueError):
        return None
    return port if port > 0 else None


def _resolve_control_port(
    container: Container,
    node_id: str,
    bootstrap: dict[str, Any],
) -> int:
    parsed_port = _parse_port(bootstrap.get("control_port"))
    if parsed_port is not None:
        return parsed_port
    try:
        published = extract_published_port(container)
    except (NotFound, APIError) as exc:
        print(f"[reconcile] warning: failed to inspect published port for {node_id}: {exc}")
        published = None
    return published or TRADING_NODE_CONTROL_PORT


def _probe_deploy_status(
    container: Container,
    *,
    control_host: str,
    control_port: int,
) -> str:
    if container.status != "running":
        return "STOPPED"
    if not is_control_ready(control_host, control_port, timeout_sec=1.0):
        return "INITIALIZING"
    try:
        reply = send_control_command(
            control_host,
            control_port,
            "status",
            timeout_sec=2.0,
        )
    except ConnectionError:
        return "INITIALIZING"
    return "RUNNING" if _parse_strategy_state(reply) == "running" else "READY"


def _reconcile_container(
    container: Container,
    *,
    nodes_dir: Path,
) -> RunningNode | None:
    labels = container.labels or {}
    node_id = _resolve_node_id(container, labels)
    if not node_id:
        print(
            f"[reconcile] warning: skipping container {getattr(container, 'id', '<unknown>')} "
            "(missing node_id)",
        )
        return None

    try:
        reload_fn = getattr(container, "reload", None)
        if callable(reload_fn):
            reload_fn()
    except NotFound:
        print(f"[reconcile] warning: container {node_id} disappeared; skipping")
        return None
    except APIError as exc:
        print(f"[reconcile] warning: failed to refresh container {node_id}: {exc}")

    bootstrap_path = nodes_dir / node_id / "bootstrap.json"
    bootstrap = _load_bootstrap(bootstrap_path) or {}

    user_id = str(bootstrap.get("user_id") or labels.get("conductor.user_id") or "").strip()
    if not user_id:
        print(f"[reconcile] warning: skipping container {node_id} (missing user_id)")
        return None

    default_host = container_name_for(node_id)
    control_host = str(bootstrap.get("control_host") or default_host).strip() or default_host
    control_port = _resolve_control_port(container, node_id, bootstrap)

    broker_block = bootstrap.get("broker")
    broker_from_bootstrap = broker_block.get("adapter") if isinstance(broker_block, dict) else None
    broker_adapter = (
        str(
            broker_from_bootstrap
            or labels.get("conductor.broker_adapter")
            or "bybit",
        ).strip()
        or "bybit"
    )

    deploy_status = _probe_deploy_status(
        container,
        control_host=control_host,
        control_port=control_port,
    )

    return RunningNode(
        node_id=node_id,
        user_id=user_id,
        control_host=control_host,
        control_port=control_port,
        broker_adapter=broker_adapter,
        bootstrap_path=str(bootstrap_path),
        runtime="docker",
        container_id=container.id,
        deploy_status=deploy_status,
    )


def reconcile_registry(registry: NodeRegistry, *, nodes_dir: Path = NODES_DIR) -> int:
    """Reconstruct Docker trading-node entries into registry at startup."""
    try:
        containers = list_trading_node_containers()
    except Exception as exc:  # noqa: BLE001 — startup must proceed even if Docker is unreachable
        print(f"[reconcile] warning: unable to list trading-node containers: {exc}")
        return 0

    reconciled = 0
    for container in containers:
        node = _reconcile_container(container, nodes_dir=nodes_dir)
        if node is None:
            continue
        registry.add(node, replace=True)
        reconciled += 1

    registry.sync_port_allocator()
    return reconciled
