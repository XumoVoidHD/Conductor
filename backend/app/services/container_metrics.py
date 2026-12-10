"""Read-only Docker container resource stats (CPU, memory, network) for trading nodes."""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from datetime import timezone
import threading
import time
from typing import Any

from app.core.logging import get_logger

logger = get_logger(__name__)

_NET_LOCK = threading.Lock()
_PREV_NET_SAMPLES: dict[str, tuple[float, int, int]] = {}
_MAX_CACHED_SAMPLES = 512


def _safe_int(value: Any, default: int = 0) -> int:
    try:
        return max(0, int(value))
    except (TypeError, ValueError):
        return default


def fetch_container_resource_config(container_ref: str) -> dict[str, Any] | None:
    """Read current Docker HostConfig CPU, memory, and PIDs limits for one container."""
    try:
        import docker  # type: ignore[import-untyped]
    except Exception:  # noqa: BLE001
        return None

    client = None
    try:
        client = docker.from_env()
        container = client.containers.get(container_ref)
        host_config = (container.attrs or {}).get("HostConfig") or {}
        nano_cpus = _safe_int(host_config.get("NanoCpus"))
        memory_bytes = _safe_int(host_config.get("Memory"))
        pids_limit = _safe_int(host_config.get("PidsLimit"))
        return {
            "cpu_cores": round(nano_cpus / 1_000_000_000, 2) if nano_cpus > 0 else 1.0,
            "memory_mb": max(1, memory_bytes // (1024 * 1024)) if memory_bytes > 0 else 1024,
            "pids_limit": pids_limit if pids_limit > 0 else 256,
        }
    except Exception:  # noqa: BLE001
        return None
    finally:
        if client is not None:
            try:
                client.close()
            except Exception:  # noqa: BLE001
                pass


def parse_docker_stats(
    raw: dict[str, Any],
    *,
    node_id: str,
    prev_net: tuple[float, int, int] | None = None,
    now_monotonic: float | None = None,
    captured_at: str | None = None,
) -> tuple[dict[str, Any], tuple[float, int, int]]:
    """Parse a single Docker stats payload into normalized CPU/memory/network metrics."""
    now_ts = time.monotonic() if now_monotonic is None else now_monotonic
    iso_now = captured_at or datetime.now(timezone.utc).isoformat()

    # CPU % (standard Docker CLI calculation)
    cpu_stats = raw.get("cpu_stats") or {}
    precpu_stats = raw.get("precpu_stats") or {}
    cpu_usage = cpu_stats.get("cpu_usage") or {}
    precpu_usage = precpu_stats.get("cpu_usage") or {}

    cpu_delta = _safe_int(cpu_usage.get("total_usage")) - _safe_int(
        precpu_usage.get("total_usage")
    )
    system_delta = _safe_int(cpu_stats.get("system_cpu_usage")) - _safe_int(
        precpu_stats.get("system_cpu_usage")
    )
    online_cpus = _safe_int(cpu_stats.get("online_cpus"))
    if online_cpus <= 0:
        percpu = cpu_usage.get("percpu_usage")
        online_cpus = len(percpu) if isinstance(percpu, list) and percpu else 1

    cpu_percent = 0.0
    if system_delta > 0 and cpu_delta > 0:
        cpu_percent = round((cpu_delta / system_delta) * online_cpus * 100.0, 2)

    # Memory usage & limit (matches `docker stats` on cgroup v1 & v2)
    mem_stats = raw.get("memory_stats") or {}
    mem_detail = mem_stats.get("stats") or {}
    raw_usage = _safe_int(mem_stats.get("usage"))
    cache_bytes = _safe_int(
        mem_detail.get("inactive_file")
        if "inactive_file" in mem_detail
        else mem_detail.get("cache")
    )
    memory_usage_bytes = max(0, raw_usage - cache_bytes)
    memory_limit_bytes = _safe_int(mem_stats.get("limit"))
    memory_percent = (
        round(min(100.0, (memory_usage_bytes / memory_limit_bytes) * 100.0), 2)
        if memory_limit_bytes > 0
        else 0.0
    )

    # Network I/O across all attached interfaces
    networks = raw.get("networks") or {}
    rx_bytes = 0
    tx_bytes = 0
    if isinstance(networks, dict):
        for iface in networks.values():
            if isinstance(iface, dict):
                rx_bytes += _safe_int(iface.get("rx_bytes"))
                tx_bytes += _safe_int(iface.get("tx_bytes"))

    rx_bps: float | None = None
    tx_bps: float | None = None
    total_bps: float | None = None
    if prev_net is not None:
        prev_ts, prev_rx, prev_tx = prev_net
        dt = now_ts - prev_ts
        if dt > 0.05 and rx_bytes >= prev_rx and tx_bytes >= prev_tx:
            rx_bps = round((rx_bytes - prev_rx) / dt, 1)
            tx_bps = round((tx_bytes - prev_tx) / dt, 1)
            total_bps = round(rx_bps + tx_bps, 1)

    metrics = {
        "node_id": node_id,
        "cpu_percent": cpu_percent,
        "memory_usage_bytes": memory_usage_bytes,
        "memory_limit_bytes": memory_limit_bytes,
        "memory_percent": memory_percent,
        "network_rx_bytes": rx_bytes,
        "network_tx_bytes": tx_bytes,
        "network_rx_bps": rx_bps,
        "network_tx_bps": tx_bps,
        "network_bps": total_bps,
        "captured_at": iso_now,
    }
    return metrics, (now_ts, rx_bytes, tx_bytes)


def _read_single_container_metrics(
    client: Any,
    node_id: str,
    container_ref: str,
) -> tuple[str, dict[str, Any]] | None:
    try:
        container = client.containers.get(container_ref)
        if getattr(container, "status", None) != "running":
            return None
        raw = container.stats(stream=False)
    except Exception:  # noqa: BLE001 — degrade gracefully if container stopped/missing
        return None

    if not isinstance(raw, dict):
        return None

    cache_key = getattr(container, "id", None) or container_ref
    with _NET_LOCK:
        prev_sample = _PREV_NET_SAMPLES.get(cache_key)

    parsed, next_sample = parse_docker_stats(
        raw,
        node_id=node_id,
        prev_net=prev_sample,
    )

    with _NET_LOCK:
        if len(_PREV_NET_SAMPLES) >= _MAX_CACHED_SAMPLES:
            _PREV_NET_SAMPLES.clear()
        _PREV_NET_SAMPLES[cache_key] = next_sample

    return node_id, parsed


def fetch_containers_metrics(
    targets: list[tuple[str, str]],
) -> dict[str, dict[str, Any]]:
    """Fetch live Docker CPU/memory/network metrics for a list of (node_id, container_ref)."""
    if not targets:
        return {}

    try:
        import docker

        client = docker.from_env(timeout=5)
    except Exception as exc:  # noqa: BLE001 — non-Docker dev/test host
        logger.debug("Docker unavailable for container metrics: %s", exc)
        return {}

    results: dict[str, dict[str, Any]] = {}
    max_workers = min(8, len(targets))
    try:
        with ThreadPoolExecutor(max_workers=max_workers) as pool:
            futures = [
                pool.submit(_read_single_container_metrics, client, node_id, ref)
                for node_id, ref in targets
            ]
            for fut in futures:
                try:
                    item = fut.result(timeout=6)
                except Exception:  # noqa: BLE001
                    continue
                if item is not None:
                    node_id, metrics = item
                    results[node_id] = metrics
    finally:
        try:
            client.close()
        except Exception:  # noqa: BLE001
            pass

    return results
