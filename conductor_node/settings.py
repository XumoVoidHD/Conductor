"""Conductor Node settings."""
from __future__ import annotations

import os
from pathlib import Path

from shared.env import REPO_ROOT
from shared.env import load_env_file

load_env_file()

REDIS_URL = os.getenv("REDIS_URL", "redis://127.0.0.1:6379/0")
COMMANDS_KEY = os.getenv("CONDUCTOR_COMMANDS_KEY", "conductor:commands")
EVENTS_KEY = os.getenv("CONDUCTOR_EVENTS_KEY", "conductor:events")
REPLY_KEY_PREFIX = os.getenv("CONDUCTOR_REPLY_KEY_PREFIX", "conductor:reply").rstrip(":")
REPLY_TTL_SEC = int(os.getenv("CONDUCTOR_REPLY_TTL_SEC", "60"))
EVENTS_MAX_LEN = int(os.getenv("CONDUCTOR_EVENTS_MAX_LEN", "200"))
_nodes_dir_env = os.getenv("CONDUCTOR_NODES_DIR", "data/nodes")
NODES_DIR = Path(_nodes_dir_env) if os.path.isabs(_nodes_dir_env) else REPO_ROOT / _nodes_dir_env
DEFAULT_CONTROL_HOST = os.getenv("CONTROL_HOST", "127.0.0.1")
CONTROL_PORT_BASE = int(os.getenv("CONDUCTOR_CONTROL_PORT_BASE", "9000"))

# subprocess (local dev) | docker (Conductor spawns sibling containers)
NODE_RUNTIME = os.getenv("CONDUCTOR_NODE_RUNTIME", "subprocess").strip().lower()
TRADING_NODE_IMAGE = os.getenv("TRADING_NODE_IMAGE", "conductor-trading-node:latest")
DOCKER_NETWORK = os.getenv("DOCKER_NETWORK", "conductor-net")
TRADING_NODE_CONTROL_PORT = int(os.getenv("TRADING_NODE_CONTROL_PORT", "9000"))
DOCKER_PUBLISH_CONTROL_PORT = os.getenv("DOCKER_PUBLISH_CONTROL_PORT", "false").lower() in {
    "1",
    "true",
    "yes",
}
# Named Docker volume for node bootstrap files (required when Conductor runs in Docker).
DOCKER_NODES_VOLUME = os.getenv("DOCKER_NODES_VOLUME", "").strip() or None
ALLOWED_GATEWAY_NETWORKS = frozenset(
    net.strip()
    for net in os.getenv("CONDUCTOR_ALLOWED_GATEWAY_NETWORKS", "").split(",")
    if net.strip()
)
ALLOW_CUSTOM_EXTRA_HOSTS = os.getenv("CONDUCTOR_ALLOW_CUSTOM_EXTRA_HOSTS", "false").lower() in {
    "1",
    "true",
    "yes",
}
TRADING_NODE_MEM_LIMIT = os.getenv("TRADING_NODE_MEM_LIMIT", "1g")
TRADING_NODE_NANO_CPUS = int(os.getenv("TRADING_NODE_NANO_CPUS", str(1_000_000_000)))
TRADING_NODE_PIDS_LIMIT = int(os.getenv("TRADING_NODE_PIDS_LIMIT", "256"))

# Allowed per-container resize bounds (enforced on live resize requests).
TRADING_NODE_MIN_CPU_CORES = float(os.getenv("TRADING_NODE_MIN_CPU_CORES", "0.25"))
TRADING_NODE_MAX_CPU_CORES = float(os.getenv("TRADING_NODE_MAX_CPU_CORES", "2.0"))
TRADING_NODE_MIN_MEMORY_MB = int(os.getenv("TRADING_NODE_MIN_MEMORY_MB", "256"))
TRADING_NODE_MAX_MEMORY_MB = int(os.getenv("TRADING_NODE_MAX_MEMORY_MB", "4096"))
TRADING_NODE_MIN_PIDS_LIMIT = int(os.getenv("TRADING_NODE_MIN_PIDS_LIMIT", "64"))
TRADING_NODE_MAX_PIDS_LIMIT = int(os.getenv("TRADING_NODE_MAX_PIDS_LIMIT", "1024"))
