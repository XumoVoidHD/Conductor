"""Docker runtime for trading node containers."""
from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path
from typing import Any

import docker
from docker.errors import APIError
from docker.errors import ImageNotFound
from docker.errors import NotFound
from docker.models.containers import Container
from docker.types import Mount

from conductor_node.settings import ALLOW_CUSTOM_EXTRA_HOSTS
from conductor_node.settings import ALLOWED_GATEWAY_NETWORKS
from conductor_node.settings import DOCKER_NETWORK
from conductor_node.settings import DOCKER_NODES_VOLUME
from conductor_node.settings import REDIS_URL
from conductor_node.settings import TRADING_NODE_IMAGE
from conductor_node.settings import TRADING_NODE_MAX_CPU_CORES
from conductor_node.settings import TRADING_NODE_MAX_MEMORY_MB
from conductor_node.settings import TRADING_NODE_MAX_PIDS_LIMIT
from conductor_node.settings import TRADING_NODE_MEM_LIMIT
from conductor_node.settings import TRADING_NODE_MIN_CPU_CORES
from conductor_node.settings import TRADING_NODE_MIN_MEMORY_MB
from conductor_node.settings import TRADING_NODE_MIN_PIDS_LIMIT
from conductor_node.settings import TRADING_NODE_NANO_CPUS
from conductor_node.settings import TRADING_NODE_PIDS_LIMIT


def container_name_for(node_id: str) -> str:
    return f"conductor-{node_id}"


def _client() -> docker.DockerClient:
    return docker.from_env()


def list_trading_node_containers() -> list[Container]:
    """Return all Conductor trading-node containers (running and stopped)."""
    client = _client()
    return client.containers.list(
        all=True,
        filters={"label": "conductor.role=trading-node"},
    )


def _iter_container_host_ports(container: Container) -> Iterator[int]:
    """Yield host ports bound or published on a container."""
    attrs = container.attrs or {}
    host_config = attrs.get("HostConfig") or {}
    bindings = host_config.get("PortBindings")
    if bindings is None:
        container.reload()
        attrs = container.attrs or {}
        host_config = attrs.get("HostConfig") or {}
        bindings = host_config.get("PortBindings") or {}
    for mapping in (bindings, container.ports):
        for host_binds in (mapping or {}).values():
            if not host_binds:
                continue
            for bind in host_binds:
                host_port = bind.get("HostPort")
                if host_port:
                    yield int(host_port)


def _extract_container_host_ports(container: Container) -> set[int]:
    """Return all host ports bound or published on a container."""
    return set(_iter_container_host_ports(container))


def extract_published_port(container: Container) -> int | None:
    """Return the first published host port found on a container, or None."""
    return next(_iter_container_host_ports(container), None)


def host_ports_in_use() -> set[int]:
    """Host ports already claimed by Conductor trading-node containers."""
    ports: set[int] = set()
    try:
        for container in list_trading_node_containers():
            ports.update(_extract_container_host_ports(container))
    except Exception:  # noqa: BLE001 — best-effort; allocator still checks registry
        return ports
    return ports


def ensure_network() -> None:
    client = _client()
    try:
        client.networks.get(DOCKER_NETWORK)
    except NotFound:
        client.networks.create(DOCKER_NETWORK, driver="bridge")


def _remove_stale_container(client: docker.DockerClient, name: str) -> None:
    try:
        existing = client.containers.get(name)
    except NotFound:
        return
    if existing.status == "running":
        raise ValueError(f"container {name} is already running")
    existing.remove(force=True)


def _parse_extra_host_entry(host: Any, target: Any) -> tuple[str, str]:
    host_str = str(host).strip()
    target_str = str(target).strip()
    if not host_str or not target_str:
        raise ValueError("extra_hosts entries must have non-empty host and target")
    return host_str, target_str


def normalize_extra_hosts(raw: Any) -> dict[str, str] | None:
    """Normalize optional Docker extra_hosts from a dict or list of 'host:target'."""
    if raw is None:
        return None
    if isinstance(raw, dict):
        parsed = dict(
            _parse_extra_host_entry(host, target) for host, target in raw.items()
        )
        return parsed or None
    if isinstance(raw, list):
        parsed = {}
        for item in raw:
            if not isinstance(item, str) or ":" not in item:
                raise ValueError(
                    "extra_hosts list items must be 'host:target' strings",
                )
            host, target = item.split(":", 1)
            host_str, target_str = _parse_extra_host_entry(host, target)
            parsed[host_str] = target_str
        return parsed or None
    raise ValueError("extra_hosts must be an object or list of 'host:target' strings")


def normalize_gateway_network(raw: Any) -> str | None:
    """Validate optional non-secret Docker gateway network name."""
    if raw is None:
        return None
    if not isinstance(raw, str):
        raise ValueError("gateway_network must be a string")
    network = raw.strip()
    return network or None


def spawn_trading_node_container(
    *,
    node_id: str,
    user_id: str,
    bootstrap_path: Path,
    control_port: int,
    publish_control_port: bool,
    broker_adapter: str = "bybit",
    trading_mode: str = "live",
    extra_hosts: dict[str, str] | list[str] | None = None,
    gateway_network: str | None = None,
) -> Container:
    gateway_network_name = normalize_gateway_network(gateway_network)
    if gateway_network_name and gateway_network_name != DOCKER_NETWORK:
        if gateway_network_name not in ALLOWED_GATEWAY_NETWORKS:
            raise ValueError(
                f"gateway docker network '{gateway_network_name}' is not in CONDUCTOR_ALLOWED_GATEWAY_NETWORKS",
            )

    resolved_extra_hosts: dict[str, str] = {"host.docker.internal": "host-gateway"}
    parsed_extra_hosts = normalize_extra_hosts(extra_hosts)
    if parsed_extra_hosts:
        if not ALLOW_CUSTOM_EXTRA_HOSTS:
            raise ValueError(
                "Custom extra_hosts are disabled unless CONDUCTOR_ALLOW_CUSTOM_EXTRA_HOSTS=true",
            )
        if "host.docker.internal" in parsed_extra_hosts:
            raise ValueError("Cannot override host.docker.internal mapping.")
        resolved_extra_hosts.update(parsed_extra_hosts)

    client = _client()
    ensure_network()

    gw_network = None
    if gateway_network_name and gateway_network_name != DOCKER_NETWORK:
        try:
            gw_network = client.networks.get(gateway_network_name)
        except NotFound as exc:
            raise ValueError(
                f"gateway docker network not found: {gateway_network_name}",
            ) from exc

    name = container_name_for(node_id)
    _remove_stale_container(client, name)

    bootstrap_dir = bootstrap_path.parent.resolve()
    container_bootstrap = f"/app/data/nodes/{node_id}/bootstrap.json"

    run_kwargs: dict[str, Any] = {
        "image": TRADING_NODE_IMAGE,
        "name": name,
        "detach": True,
        "network": DOCKER_NETWORK,
        "environment": {
            "CONDUCTOR_BOOTSTRAP": container_bootstrap,
            "CONDUCTOR_TRADING_MODE": trading_mode,
            "CONTROL_BIND_HOST": "0.0.0.0",
            "REDIS_URL": REDIS_URL,
        },
        "labels": {
            "conductor.stack": "trading",
            "conductor.role": "trading-node",
            "conductor.node_id": node_id,
            "conductor.user_id": user_id,
            "conductor.control_port": str(control_port),
            "conductor.broker_adapter": broker_adapter,
            "conductor.trading_mode": trading_mode,
        },
        "extra_hosts": resolved_extra_hosts,
        "mem_limit": TRADING_NODE_MEM_LIMIT,
        "nano_cpus": TRADING_NODE_NANO_CPUS,
        "pids_limit": TRADING_NODE_PIDS_LIMIT,
        "security_opt": ["no-new-privileges"],
    }

    if DOCKER_NODES_VOLUME:
        # Named volume — must use Mount(type="volume"). The volumes= dict treats
        # keys as host paths, not volume names.
        run_kwargs["mounts"] = [
            Mount(
                target="/app/data/nodes",
                source=DOCKER_NODES_VOLUME,
                type="volume",
                read_only=True,
            ),
        ]
    else:
        run_kwargs["volumes"] = {
            str(bootstrap_dir): {
                "bind": f"/app/data/nodes/{node_id}",
                "mode": "ro",
            },
        }

    if publish_control_port:
        # Unique host port per node → same port inside the container.
        # Conductor/backend reach nodes on the Docker network via
        # container_name:control_port; publish is for host-side access.
        run_kwargs["ports"] = {f"{control_port}/tcp": control_port}

    try:
        container = client.containers.run(**run_kwargs)
    except ImageNotFound as exc:
        raise ValueError(
            f"trading node image not found: {TRADING_NODE_IMAGE} "
            "(build with: docker compose -f conductor-core/docker-compose.yml "
            "--profile build build trading-node)",
        ) from exc
    except APIError as exc:
        raise ValueError(f"docker run failed for {name}: {exc}") from exc

    if gw_network is not None:
        try:
            gw_network.connect(container)
        except APIError as exc:
            try:
                container.remove(force=True)
            except APIError:
                pass
            raise ValueError(
                f"docker network connect failed for {name} -> {gw_network.name}: {exc}",
            ) from exc

    return container


def _graceful_shutdown(
    container: Container,
    *,
    control_host: str,
    control_port: int,
) -> bool:
    """Ask the node to shut down via TCP. Returns True if the container exited."""
    if container.status != "running":
        return True
    try:
        from conductor_node.control_client import send_control_command

        send_control_command(control_host, control_port, "shutdown", timeout_sec=10.0)
        container.wait(timeout=20)
        return True
    except (ConnectionError, APIError):
        return False


def stop_trading_node_container(
    container_id: str,
    *,
    graceful: bool,
    control_host: str,
    control_port: int,
) -> None:
    """Stop the container but keep it (slot still occupied until delete)."""
    client = _client()
    try:
        container = client.containers.get(container_id)
    except NotFound:
        return

    if container.status != "running":
        return

    if graceful and _graceful_shutdown(
        container,
        control_host=control_host,
        control_port=control_port,
    ):
        return

    container.stop(timeout=15)


def start_trading_node_container(container_id: str) -> None:
    client = _client()
    try:
        container = client.containers.get(container_id)
    except NotFound as exc:
        raise ValueError(f"container {container_id} not found — redeploy the node") from exc
    if container.status == "running":
        return
    try:
        container.start()
    except APIError as exc:
        raise ValueError(f"docker start failed: {exc}") from exc


def restart_trading_node_container(container_id: str) -> None:
    client = _client()
    try:
        container = client.containers.get(container_id)
    except NotFound as exc:
        raise ValueError(f"container {container_id} not found — redeploy the node") from exc
    try:
        container.restart(timeout=15)
    except APIError as exc:
        raise ValueError(f"docker restart failed: {exc}") from exc


def delete_trading_node_container(
    container_id: str,
    *,
    graceful: bool,
    control_host: str,
    control_port: int,
) -> None:
    """Stop and remove the container (frees the user's node slot)."""
    client = _client()
    try:
        container = client.containers.get(container_id)
    except NotFound:
        return

    if graceful and container.status == "running":
        _graceful_shutdown(
            container,
            control_host=control_host,
            control_port=control_port,
        )

    try:
        container.reload()
        if container.status == "running":
            container.stop(timeout=15)
        container.remove(force=True)
    except NotFound:
        return
    except APIError as exc:
        raise ValueError(f"docker remove failed: {exc}") from exc


def resize_trading_node_container(
    container_id: str,
    *,
    cpu_cores: float,
    memory_mb: int,
    pids_limit: int,
) -> dict[str, Any]:
    """Update CPU, memory, and PIDs limits on an existing Docker container in-place."""
    if not (TRADING_NODE_MIN_CPU_CORES <= cpu_cores <= TRADING_NODE_MAX_CPU_CORES):
        raise ValueError(
            f"cpu_cores must be between {TRADING_NODE_MIN_CPU_CORES} and {TRADING_NODE_MAX_CPU_CORES}",
        )
    if not (TRADING_NODE_MIN_MEMORY_MB <= memory_mb <= TRADING_NODE_MAX_MEMORY_MB):
        raise ValueError(
            f"memory_mb must be between {TRADING_NODE_MIN_MEMORY_MB} and {TRADING_NODE_MAX_MEMORY_MB}",
        )
    if not (TRADING_NODE_MIN_PIDS_LIMIT <= pids_limit <= TRADING_NODE_MAX_PIDS_LIMIT):
        raise ValueError(
            f"pids_limit must be between {TRADING_NODE_MIN_PIDS_LIMIT} and {TRADING_NODE_MAX_PIDS_LIMIT}",
        )

    client = _client()
    try:
        container = client.containers.get(container_id)
    except NotFound as exc:
        raise ValueError(f"container {container_id} not found — redeploy the node") from exc

    nano_cpus = int(round(cpu_cores * 1_000_000_000))
    memory_bytes = int(memory_mb) * 1024 * 1024
    update_payload = {
        "NanoCpus": nano_cpus,
        "Memory": memory_bytes,
        "MemorySwap": memory_bytes,
        "PidsLimit": int(pids_limit),
    }

    try:
        url = client.api._url("/containers/{0}/update", container.id)
        res = client.api._post_json(url, data=update_payload)
        client.api._result(res, True)
        container.reload()
    except APIError as exc:
        raise ValueError(f"docker update failed: {exc}") from exc

    host_config = (container.attrs or {}).get("HostConfig") or {}
    applied_nano = int(host_config.get("NanoCpus") or nano_cpus)
    applied_mem = int(host_config.get("Memory") or memory_bytes)
    applied_pids = int(host_config.get("PidsLimit") or pids_limit)
    return {
        "cpu_cores": round(applied_nano / 1_000_000_000, 2),
        "memory_mb": max(1, applied_mem // (1024 * 1024)),
        "pids_limit": applied_pids,
    }


def is_container_alive(container_id: str) -> bool:
    client = _client()
    try:
        container = client.containers.get(container_id)
    except NotFound:
        return False
    return container.status == "running"


def container_exists(container_id: str) -> bool:
    client = _client()
    try:
        client.containers.get(container_id)
    except NotFound:
        return False
    return True
