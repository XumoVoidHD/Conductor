"""Unit tests for Docker container resource metrics parsing."""
from __future__ import annotations

from app.services.container_metrics import parse_docker_stats


def test_parse_docker_stats_cpu_memory_and_network_rate() -> None:
    raw = {
        "cpu_stats": {
            "cpu_usage": {"total_usage": 2_000_000_000},
            "system_cpu_usage": 20_000_000_000,
            "online_cpus": 4,
        },
        "precpu_stats": {
            "cpu_usage": {"total_usage": 1_500_000_000},
            "system_cpu_usage": 10_000_000_000,
        },
        "memory_stats": {
            "usage": 300 * 1024 * 1024,
            "limit": 2 * 1024 * 1024 * 1024,
            "stats": {"inactive_file": 44 * 1024 * 1024},
        },
        "networks": {
            "eth0": {"rx_bytes": 15_000, "tx_bytes": 5_000},
            "eth1": {"rx_bytes": 5_000, "tx_bytes": 2_000},
        },
    }

    # First sample (no previous network sample -> bps is None)
    first, sample = parse_docker_stats(
        raw,
        node_id="tn-abc",
        prev_net=None,
        now_monotonic=100.0,
        captured_at="2026-12-09T12:00:00+00:00",
    )
    assert first["node_id"] == "tn-abc"
    # (0.5e9 / 10e9) * 4 * 100 = 20.0%
    assert first["cpu_percent"] == 20.0
    # 300MiB - 44MiB = 256MiB
    assert first["memory_usage_bytes"] == 256 * 1024 * 1024
    assert first["memory_limit_bytes"] == 2 * 1024 * 1024 * 1024
    assert first["memory_percent"] == 12.5
    assert first["network_rx_bytes"] == 20_000
    assert first["network_tx_bytes"] == 7_000
    assert first["network_bps"] is None
    assert sample == (100.0, 20_000, 7_000)

    # Second sample 5 seconds later with +10_000 rx and +5_000 tx -> 3_000 B/s
    raw2 = {
        **raw,
        "networks": {
            "eth0": {"rx_bytes": 25_000, "tx_bytes": 10_000},
            "eth1": {"rx_bytes": 5_000, "tx_bytes": 2_000},
        },
    }
    second, _ = parse_docker_stats(
        raw2,
        node_id="tn-abc",
        prev_net=sample,
        now_monotonic=105.0,
        captured_at="2026-12-09T12:00:05+00:00",
    )
    assert second["network_rx_bps"] == 2000.0
    assert second["network_tx_bps"] == 1000.0
    assert second["network_bps"] == 3000.0


def test_parse_docker_stats_handles_empty_payload_gracefully() -> None:
    parsed, sample = parse_docker_stats(
        {},
        node_id="tn-empty",
        prev_net=None,
        now_monotonic=10.0,
        captured_at="2026-12-09T12:00:00+00:00",
    )
    assert parsed["cpu_percent"] == 0.0
    assert parsed["memory_usage_bytes"] == 0
    assert parsed["memory_limit_bytes"] == 0
    assert parsed["memory_percent"] == 0.0
    assert parsed["network_rx_bytes"] == 0
    assert parsed["network_tx_bytes"] == 0
    assert parsed["network_bps"] is None
    assert sample == (10.0, 0, 0)
