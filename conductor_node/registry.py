"""Track spawned trading nodes (subprocess or Docker container)."""
from __future__ import annotations

import subprocess
import threading
import time
from dataclasses import dataclass
from dataclasses import field
from typing import Any
from typing import Literal

NodeRuntimeKind = Literal["subprocess", "docker"]

MIN_CONTROL_PORT = 1
MAX_CONTROL_PORT = 65535
INITIALIZING_GRACE_SEC = 10.0


@dataclass
class RunningNode:
    node_id: str
    user_id: str
    control_host: str
    control_port: int
    broker_adapter: str
    bootstrap_path: str
    runtime: NodeRuntimeKind
    deploy_status: str = "DEPLOYED"
    process: subprocess.Popen[Any] | None = None
    container_id: str | None = None
    initializing_since: float | None = None

    def mark_initializing(self) -> None:
        """Mark the node as starting/restarting with a bounded grace window."""
        self.deploy_status = "INITIALIZING"
        self.initializing_since = time.monotonic()

    def is_startup_pending(self) -> bool:
        """Return True only while a recently started runtime may still be booting."""
        if self.deploy_status not in {"INITIALIZING", "DEPLOYED"}:
            return False
        if (
            self.runtime == "subprocess"
            and self.process is not None
            and self.process.poll() is not None
        ):
            return False
        if self.initializing_since is None:
            return False
        return (time.monotonic() - self.initializing_since) < INITIALIZING_GRACE_SEC

    def is_alive(self) -> bool:
        if self.runtime == "docker":
            if not self.container_id:
                return False
            from conductor_node.docker_runtime import is_container_alive

            return is_container_alive(self.container_id)
        return self.process is not None and self.process.poll() is None


@dataclass
class NodeRegistry:
    _nodes: dict[str, RunningNode] = field(default_factory=dict)
    _lock: threading.Lock = field(default_factory=threading.Lock)
    _port_base: int = 9000
    _next_control_port: int = 9000
    # Ports handed out by allocate_control_port but not yet tied to a RunningNode
    # (or still held by a registered node). Prevents concurrent deploy races.
    _reserved_ports: set[int] = field(default_factory=set)

    def configure_port_base(self, control_port_base: int) -> None:
        if not (MIN_CONTROL_PORT <= control_port_base <= MAX_CONTROL_PORT):
            raise ValueError(
                f"control_port_base {control_port_base} out of range "
                f"({MIN_CONTROL_PORT}..{MAX_CONTROL_PORT})",
            )
        with self._lock:
            self._port_base = control_port_base
            self._next_control_port = control_port_base

    def allocate_control_port(self, requested: int | None, *, runtime: NodeRuntimeKind) -> int:
        """
        Allocate a unique control port for a new node.

        Ports are unique across *all* users and runtimes so Docker host binds
        (and local subprocess binds) never collide. Stopped-but-registered
        nodes keep their port reserved until delete.
        """
        with self._lock:
            if requested is not None:
                if not (MIN_CONTROL_PORT <= requested <= MAX_CONTROL_PORT):
                    raise ValueError(
                        f"control port {requested} out of range "
                        f"({MIN_CONTROL_PORT}..{MAX_CONTROL_PORT})",
                    )
                if self._port_taken(requested, runtime=runtime):
                    raise ValueError(f"control port {requested} is already in use")
                self._reserved_ports.add(requested)
                return requested

            if not (self._port_base <= self._next_control_port <= MAX_CONTROL_PORT):
                self._next_control_port = self._port_base

            start = self._next_control_port
            span = MAX_CONTROL_PORT - self._port_base + 1
            max_attempts = min(10_000, span)
            for _ in range(max_attempts):
                port = self._next_control_port
                self._next_control_port = port + 1 if port < MAX_CONTROL_PORT else self._port_base
                if not self._port_taken(port, runtime=runtime):
                    self._reserved_ports.add(port)
                    return port
            raise ValueError(
                f"no free control ports from base {start} "
                f"(checked {max_attempts} candidates for runtime={runtime})",
            )

    def release_control_port(self, port: int) -> None:
        """Free a port that was allocated but never registered (failed deploy)."""
        with self._lock:
            self._reserved_ports.discard(port)

    def _port_taken(self, port: int, *, runtime: NodeRuntimeKind) -> bool:
        if port in self._reserved_ports:
            return True
        if any(n.control_port == port for n in self._nodes.values()):
            return True
        if runtime == "docker":
            from conductor_node.docker_runtime import host_ports_in_use

            return port in host_ports_in_use()
        return False

    def add(self, node: RunningNode, *, replace: bool = False) -> None:
        with self._lock:
            previous = self._nodes.get(node.node_id)
            if not replace and previous is not None and previous.is_alive():
                raise ValueError(f"node_id {node.node_id} is already running")
            self._nodes[node.node_id] = node
            if (
                previous is not None
                and previous.control_port != node.control_port
                and not any(
                    other.control_port == previous.control_port
                    for other in self._nodes.values()
                )
            ):
                self._reserved_ports.discard(previous.control_port)
            self._reserved_ports.add(node.control_port)

    def sync_port_allocator(self) -> None:
        """Reserve ports of all registered nodes and advance _next_control_port."""
        with self._lock:
            for node in self._nodes.values():
                self._reserved_ports.add(node.control_port)
            if self._nodes:
                max_port = max(n.control_port for n in self._nodes.values())
                if max_port >= MAX_CONTROL_PORT:
                    self._next_control_port = self._port_base
                else:
                    next_port = max(self._next_control_port, max_port + 1)
                    self._next_control_port = (
                        next_port if next_port <= MAX_CONTROL_PORT else self._port_base
                    )

    def get(self, node_id: str) -> RunningNode | None:
        with self._lock:
            node = self._nodes.get(node_id)
            if node is None:
                return None
            if not node.is_alive() and not node.is_startup_pending():
                node.deploy_status = "STOPPED"
                node.initializing_since = None
            return node

    def remove(self, node_id: str) -> RunningNode | None:
        with self._lock:
            node = self._nodes.pop(node_id, None)
            if node is not None:
                self._reserved_ports.discard(node.control_port)
            return node

    def list_for_user(self, user_id: str) -> list[RunningNode]:
        with self._lock:
            result: list[RunningNode] = []
            for node in self._nodes.values():
                if node.user_id != user_id:
                    continue
                if not node.is_alive() and not node.is_startup_pending():
                    node.deploy_status = "STOPPED"
                    node.initializing_since = None
                result.append(node)
            return result

    def list_all(self) -> list[RunningNode]:
        with self._lock:
            for node in self._nodes.values():
                if not node.is_alive() and not node.is_startup_pending():
                    node.deploy_status = "STOPPED"
                    node.initializing_since = None
            return list(self._nodes.values())
