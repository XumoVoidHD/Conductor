"""Spawn trading nodes as subprocesses or Docker containers."""
from __future__ import annotations

import json
import os
import subprocess
import sys
import uuid
from pathlib import Path
from typing import Any

from conductor_node.docker_runtime import container_name_for
from conductor_node.docker_runtime import delete_trading_node_container
from conductor_node.docker_runtime import normalize_extra_hosts
from conductor_node.docker_runtime import normalize_gateway_network
from conductor_node.docker_runtime import resize_trading_node_container
from conductor_node.docker_runtime import restart_trading_node_container
from conductor_node.docker_runtime import spawn_trading_node_container
from conductor_node.docker_runtime import start_trading_node_container
from conductor_node.docker_runtime import stop_trading_node_container
from conductor_node.registry import NodeRegistry
from conductor_node.registry import RunningNode
from conductor_node.schemas import DeployPayload
from conductor_node.settings import DEFAULT_CONTROL_HOST
from conductor_node.settings import DOCKER_PUBLISH_CONTROL_PORT
from conductor_node.settings import NODE_RUNTIME
from conductor_node.settings import NODES_DIR
from shared.env import REPO_ROOT


def _new_node_id() -> str:
    return f"tn-{uuid.uuid4().hex[:8]}"


def build_bootstrap_dict(
    payload: DeployPayload,
    *,
    node_id: str,
    control_port: int,
    control_host: str,
) -> dict[str, Any]:
    assert payload.broker is not None
    assert payload.strategy is not None

    trader_id = payload.trader_id or f"CONDUCTOR-{node_id.upper()}"
    broker_config = dict(payload.broker.config)
    if (
        payload.broker.adapter == "interactive_brokers"
        and payload.trading_mode == "paper"
        and broker_config.get("ibg_port") is None
    ):
        broker_config["ibg_port"] = 4002

    strategy_block: dict[str, Any] = {
        "module": payload.strategy.module,
        "class_name": payload.strategy.class_name,
        "config_class": payload.strategy.config_class,
        "config": dict(payload.strategy.config),
    }
    if payload.strategy.source_url:
        strategy_block["source_url"] = payload.strategy.source_url
    if payload.strategy.source_path:
        strategy_block["source_path"] = payload.strategy.source_path
    if payload.strategy.artifact_dir:
        strategy_block["artifact_dir"] = payload.strategy.artifact_dir

    return {
        "node_id": node_id,
        "user_id": payload.user_id,
        "trader_id": trader_id,
        "trading_mode": payload.trading_mode,
        "control_host": control_host,
        "control_port": control_port,
        "broker": {
            "adapter": payload.broker.adapter,
            "config": broker_config,
        },
        "strategy": strategy_block,
    }


def _materialize_strategy_artifact(payload: DeployPayload, node_id: str) -> None:
    """
    Materialize db:// or cloud/local strategy code into the node dir so the
    trading node can import ``strategies.<slug>`` from artifact_dir.
    """
    assert payload.strategy is not None
    source_url = payload.strategy.source_url
    source_path = payload.strategy.source_path
    if not source_url or not source_path:
        return

    dest_pkg = NODES_DIR / node_id / "artifacts" / "strategies"

    if source_url.rstrip("/") == "db://strategies":
        source_code = payload.strategy.source_code
        if not isinstance(source_code, str) or not source_code.strip():
            raise ValueError("db://strategies requires strategy.source_code")
        clean_path = source_path.strip().replace("\\", "/")
        if "/" in clean_path or ".." in clean_path:
            raise ValueError(f"invalid strategy source_path: {source_path}")
        slug = Path(clean_path).stem
        if not slug.isidentifier():
            raise ValueError(f"invalid strategy module slug: {slug}")
        dest_pkg.mkdir(parents=True, exist_ok=True)
        (dest_pkg / "__init__.py").write_text("", encoding="utf-8")
        (dest_pkg / f"{slug}.py").write_text(source_code, encoding="utf-8")
        payload.strategy.artifact_dir = (
            f"/app/data/nodes/{node_id}/artifacts"
            if runtime_is_docker()
            else str((NODES_DIR / node_id / "artifacts").resolve())
        )
        payload.strategy.module = f"strategies.{slug}"
        return

    from shared.artifacts import ArtifactLocation
    from shared.artifacts import ArtifactStoreError
    from shared.artifacts import materialize

    location = ArtifactLocation.from_parts(source_url, source_path)
    # Skip fetch when it's the baked-in repo strategies package (already on PYTHONPATH).
    if location.scheme == "local" and location.local_root_key == "strategies":
        return

    dest_pkg.mkdir(parents=True, exist_ok=True)
    (dest_pkg / "__init__.py").write_text("", encoding="utf-8")
    try:
        src_file = materialize(location, dest_dir=dest_pkg)
    except ArtifactStoreError as exc:
        raise ValueError(str(exc)) from exc

    # Ensure filename matches module stem (strategies.<slug>)
    slug = Path(source_path).stem
    target = dest_pkg / f"{slug}.py"
    if src_file.resolve() != target.resolve():
        target.write_bytes(src_file.read_bytes())

    # Parent of ``strategies/`` package — path as seen inside the trading node.
    if runtime_is_docker():
        payload.strategy.artifact_dir = f"/app/data/nodes/{node_id}/artifacts"
    else:
        payload.strategy.artifact_dir = str((NODES_DIR / node_id / "artifacts").resolve())
    payload.strategy.module = f"strategies.{slug}"


def runtime_is_docker() -> bool:
    return NODE_RUNTIME == "docker"


def write_bootstrap(node_id: str, bootstrap: dict[str, Any]) -> Path:
    node_dir = NODES_DIR / node_id
    node_dir.mkdir(parents=True, exist_ok=True)
    path = node_dir / "bootstrap.json"
    path.write_text(json.dumps(bootstrap, indent=2), encoding="utf-8")
    return path


def _control_host_for_runtime(
    payload: DeployPayload,
    *,
    node_id: str,
    runtime: str,
) -> str:
    if runtime == "docker":
        return container_name_for(node_id)
    return payload.control_host or DEFAULT_CONTROL_HOST


def spawn_trading_node(
    payload: DeployPayload,
    registry: NodeRegistry,
) -> RunningNode:
    if not payload.user_id:
        raise ValueError("user_id is required")

    runtime = NODE_RUNTIME
    if runtime not in ("subprocess", "docker"):
        raise ValueError(f"unsupported CONDUCTOR_NODE_RUNTIME: {runtime}")
    node_id = payload.node_id or _new_node_id()
    existing = registry.get(node_id)
    if existing is not None and existing.is_alive():
        raise ValueError(f"node {node_id} is already running")

    assert payload.broker is not None
    control_port = registry.allocate_control_port(payload.control_port, runtime=runtime)
    control_host = _control_host_for_runtime(payload, node_id=node_id, runtime=runtime)

    try:
        _materialize_strategy_artifact(payload, node_id)

        bootstrap = build_bootstrap_dict(
            payload,
            node_id=node_id,
            control_port=control_port,
            control_host=control_host,
        )
        bootstrap_path = write_bootstrap(node_id, bootstrap)

        if runtime == "docker":
            extra_hosts = normalize_extra_hosts(payload.broker.config.get("extra_hosts"))
            gateway_network = normalize_gateway_network(
                payload.broker.config.get("gateway_network"),
            )
            docker_kwargs: dict[str, Any] = {
                "node_id": node_id,
                "user_id": payload.user_id,
                "bootstrap_path": bootstrap_path,
                "control_port": control_port,
                "publish_control_port": DOCKER_PUBLISH_CONTROL_PORT,
                "broker_adapter": payload.broker.adapter,
                "trading_mode": payload.trading_mode,
            }
            if extra_hosts is not None:
                docker_kwargs["extra_hosts"] = extra_hosts
            if gateway_network is not None:
                docker_kwargs["gateway_network"] = gateway_network
            container = spawn_trading_node_container(**docker_kwargs)
            running = RunningNode(
                node_id=node_id,
                user_id=payload.user_id,
                control_host=control_host,
                control_port=control_port,
                broker_adapter=payload.broker.adapter,
                bootstrap_path=str(bootstrap_path),
                runtime="docker",
                container_id=container.id,
            )
            running.mark_initializing()
            registry.add(running)
            return running

        env = os.environ.copy()
        env["CONDUCTOR_BOOTSTRAP"] = str(bootstrap_path)
        env["CONDUCTOR_TRADING_MODE"] = payload.trading_mode
        env["PYTHONPATH"] = str(REPO_ROOT)
        env.setdefault("REDIS_URL", os.getenv("REDIS_URL", "redis://127.0.0.1:6379/0"))

        process = subprocess.Popen(
            [sys.executable, "-m", "trading_node"],
            cwd=str(REPO_ROOT),
            env=env,
        )

        running = RunningNode(
            node_id=node_id,
            user_id=payload.user_id,
            control_host=control_host,
            control_port=control_port,
            broker_adapter=payload.broker.adapter,
            bootstrap_path=str(bootstrap_path),
            runtime="subprocess",
            process=process,
        )
        running.mark_initializing()
        registry.add(running)
        return running
    except Exception:
        registry.release_control_port(control_port)
        raise


def _shutdown_subprocess(node: RunningNode, *, graceful: bool) -> None:
    assert node.process is not None
    if node.process.poll() is not None:
        return

    if graceful:
        try:
            from conductor_node.control_client import send_control_command

            send_control_command(node.control_host, node.control_port, "shutdown", timeout_sec=10.0)
        except ConnectionError:
            node.process.terminate()
    else:
        try:
            from conductor_node.control_client import send_control_command

            send_control_command(node.control_host, node.control_port, "kill", timeout_sec=5.0)
        except ConnectionError:
            node.process.kill()

    try:
        node.process.wait(timeout=15)
    except subprocess.TimeoutExpired:
        node.process.kill()
        node.process.wait(timeout=5)


def stop_trading_node(node: RunningNode, *, graceful: bool = True) -> None:
    """Stop the node process/container but keep the registry slot occupied."""
    if node.runtime == "docker":
        from conductor_node.docker_runtime import container_exists

        if node.container_id and not container_exists(node.container_id):
            raise ValueError(
                f"container {node.container_id} not found — redeploy the node",
            )
        if not node.is_alive():
            node.deploy_status = "STOPPED"
            return
        assert node.container_id is not None
        stop_trading_node_container(
            node.container_id,
            graceful=graceful,
            control_host=node.control_host,
            control_port=node.control_port,
        )
        node.deploy_status = "STOPPED"
        return

    if not node.is_alive():
        node.deploy_status = "STOPPED"
        return

    _shutdown_subprocess(node, graceful=graceful)
    node.deploy_status = "STOPPED"


def start_trading_node(node: RunningNode, *, wait: bool = True) -> None:
    """Start a previously stopped node (same slot)."""
    if node.is_alive():
        node.deploy_status = "DEPLOYED"
        return

    if node.runtime == "docker":
        from conductor_node.docker_runtime import container_exists

        if not node.container_id or not container_exists(node.container_id):
            raise ValueError(
                f"container {node.container_id or node.node_id} not found — redeploy the node",
            )
        start_trading_node_container(node.container_id)
        if wait:
            from conductor_node.control_client import wait_for_control

            wait_for_control(node.control_host, node.control_port)
            node.deploy_status = "DEPLOYED"
            node.initializing_since = None
        else:
            node.mark_initializing()
        return

    env = os.environ.copy()
    env["CONDUCTOR_BOOTSTRAP"] = node.bootstrap_path
    env["PYTHONPATH"] = str(REPO_ROOT)
    node.process = subprocess.Popen(
        [sys.executable, "-m", "trading_node"],
        cwd=str(REPO_ROOT),
        env=env,
    )
    if wait:
        from conductor_node.control_client import wait_for_control

        wait_for_control(node.control_host, node.control_port)
        node.deploy_status = "DEPLOYED"
        node.initializing_since = None
    else:
        node.mark_initializing()


def restart_trading_node(node: RunningNode) -> None:
    """Restart the container/process; strategy comes back STOPPED (Initializing until control is ready)."""
    if node.runtime == "docker":
        from conductor_node.docker_runtime import container_exists

        if not node.container_id or not container_exists(node.container_id):
            raise ValueError(
                f"container {node.container_id or node.node_id} not found — redeploy the node",
            )
        restart_trading_node_container(node.container_id)
        node.mark_initializing()
        return

    stop_trading_node(node, graceful=True)
    start_trading_node(node, wait=False)


def resize_trading_node(
    node: RunningNode,
    *,
    cpu_cores: float,
    memory_mb: int,
    pids_limit: int,
) -> dict[str, Any]:
    """Update CPU, memory, and PIDs limits for a Docker-backed trading node."""
    if node.runtime != "docker":
        raise ValueError("Container resizing is only supported for Docker trading nodes")
    from conductor_node.docker_runtime import container_exists

    if not node.container_id or not container_exists(node.container_id):
        raise ValueError(
            f"container {node.container_id or node.node_id} not found — redeploy the node",
        )
    return resize_trading_node_container(
        node.container_id,
        cpu_cores=cpu_cores,
        memory_mb=memory_mb,
        pids_limit=pids_limit,
    )


def delete_trading_node(node: RunningNode, *, graceful: bool = True) -> None:
    """Destroy the container/process. Caller must remove the registry entry (frees slot)."""
    if node.runtime == "docker":
        if node.container_id:
            delete_trading_node_container(
                node.container_id,
                graceful=graceful,
                control_host=node.control_host,
                control_port=node.control_port,
            )
        node.deploy_status = "DELETED"
        return

    if node.is_alive():
        _shutdown_subprocess(node, graceful=graceful)
    node.deploy_status = "DELETED"
