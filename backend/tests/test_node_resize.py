"""Tests for trading-node container resource resize (orchestrator + backend service)."""
from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch
import uuid

import pytest

from app.core.errors import BadRequestError
from app.services.node_service import NodeService
from conductor_node.docker_runtime import resize_trading_node_container
from conductor_node.handlers import CommandHandler
from conductor_node.registry import NodeRegistry, RunningNode
from conductor_node.schemas import ConductorCommand


def _make_docker_node(node_id: str = "tn-resize01", user_id: str = "alice") -> RunningNode:
    return RunningNode(
        node_id=node_id,
        user_id=user_id,
        broker_adapter="binance",
        bootstrap_path="/tmp/bootstrap.json",
        control_host="conductor-tn-resize01",
        control_port=9010,
        runtime="docker",
        container_id="cid-1234",
    )


def test_orchestrator_resize_updates_container_and_returns_applied_limits() -> None:
    registry = NodeRegistry()
    node = _make_docker_node()
    registry.add(node)
    handler = CommandHandler(registry)

    cmd = ConductorCommand(
        command="resize",
        user_id="alice",
        node_id="tn-resize01",
        payload={"cpu_cores": 1.5, "memory_mb": 2048, "pids_limit": 512},
    )
    with (
        patch("conductor_node.docker_runtime.container_exists", return_value=True),
        patch(
            "conductor_node.handlers.resize_trading_node",
            return_value={"cpu_cores": 1.5, "memory_mb": 2048, "pids_limit": 512},
        ) as mock_resize,
        patch.object(
            CommandHandler,
            "_node_data",
            return_value={"status": "Running", "alive": True, "ready": True},
        ),
    ):
        event = handler.handle(cmd)

    assert event.status == "ok"
    assert event.data["resources"] == {
        "cpu_cores": 1.5,
        "memory_mb": 2048,
        "pids_limit": 512,
    }
    mock_resize.assert_called_once_with(
        node,
        cpu_cores=1.5,
        memory_mb=2048,
        pids_limit=512,
    )


def test_orchestrator_resize_rejects_wrong_user_or_missing_fields() -> None:
    registry = NodeRegistry()
    registry.add(_make_docker_node(user_id="alice"))
    handler = CommandHandler(registry)

    wrong_user = ConductorCommand(
        command="resize",
        user_id="bob",
        node_id="tn-resize01",
        payload={"cpu_cores": 1.0, "memory_mb": 1024, "pids_limit": 256},
    )
    ev_wrong = handler.handle(wrong_user)
    assert ev_wrong.status == "error"
    assert "does not belong" in ev_wrong.message

    missing_fields = ConductorCommand(
        command="resize",
        user_id="alice",
        node_id="tn-resize01",
        payload={"cpu_cores": 1.0},
    )
    with patch("conductor_node.docker_runtime.container_exists", return_value=True):
        ev_missing = handler.handle(missing_fields)
    assert ev_missing.status == "error"
    assert "cpu_cores, memory_mb, and pids_limit" in ev_missing.message


@pytest.mark.parametrize(
    "kwargs",
    [
        {"cpu_cores": 0.1, "memory_mb": 1024, "pids_limit": 256},
        {"cpu_cores": 8.0, "memory_mb": 1024, "pids_limit": 256},
        {"cpu_cores": 1.0, "memory_mb": 64, "pids_limit": 256},
        {"cpu_cores": 1.0, "memory_mb": 65536, "pids_limit": 256},
        {"cpu_cores": 1.0, "memory_mb": 1024, "pids_limit": 8},
        {"cpu_cores": 1.0, "memory_mb": 1024, "pids_limit": 9999},
    ],
)
def test_docker_runtime_resize_enforces_hard_limits(kwargs: dict) -> None:
    with pytest.raises(ValueError):
        resize_trading_node_container("cid-1234", **kwargs)


def test_docker_runtime_resize_posts_nano_cpus_memory_and_pids() -> None:
    fake_container = MagicMock()
    fake_container.id = "cid-1234"
    fake_container.attrs = {
        "HostConfig": {
            "NanoCpus": 1_500_000_000,
            "Memory": 2048 * 1024 * 1024,
            "PidsLimit": 512,
        }
    }
    fake_client = MagicMock()
    fake_client.containers.get.return_value = fake_container
    fake_client.api._url.return_value = "/containers/cid-1234/update"

    with patch("conductor_node.docker_runtime._client", return_value=fake_client):
        applied = resize_trading_node_container(
            "cid-1234",
            cpu_cores=1.5,
            memory_mb=2048,
            pids_limit=512,
        )

    assert applied == {"cpu_cores": 1.5, "memory_mb": 2048, "pids_limit": 512}
    fake_client.api._post_json.assert_called_once_with(
        "/containers/cid-1234/update",
        data={
            "NanoCpus": 1_500_000_000,
            "Memory": 2048 * 1024 * 1024,
            "MemorySwap": 2048 * 1024 * 1024,
            "PidsLimit": 512,
        },
    )


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "cpu_cores,memory_mb,pids_limit",
    [
        (0.1, 1024, 256),
        (16.0, 1024, 256),
        (1.0, 128, 256),
        (1.0, 32768, 256),
        (1.0, 1024, 16),
        (1.0, 1024, 4096),
    ],
)
async def test_node_service_resize_rejects_out_of_bounds(
    cpu_cores: float,
    memory_mb: int,
    pids_limit: int,
) -> None:
    user = SimpleNamespace(
        id=uuid.uuid4(),
        username="alice",
        role="USER",
        trading_nodes=2,
    )
    svc = NodeService(user, session_factory=MagicMock(), redis_client=MagicMock())
    with patch("app.services.audit.append_event"):
        with pytest.raises(BadRequestError):
            await svc.resize_node(
                "tn-resize01",
                cpu_cores=cpu_cores,
                memory_mb=memory_mb,
                pids_limit=pids_limit,
            )


@pytest.mark.asyncio
async def test_node_service_resize_dispatches_and_returns_resources() -> None:
    user = SimpleNamespace(
        id=uuid.uuid4(),
        username="alice",
        role="USER",
        trading_nodes=2,
    )
    svc = NodeService(user, session_factory=MagicMock(), redis_client=MagicMock())
    svc._dispatch_node_command = AsyncMock(
        return_value={
            "status": "ok",
            "data": {
                "resources": {
                    "cpu_cores": 1.25,
                    "memory_mb": 1536,
                    "pids_limit": 384,
                }
            },
        }
    )
    with (
        patch("app.services.node_service.run_db", new=AsyncMock(return_value=SimpleNamespace(node_id="tn-resize01"))),
        patch("app.services.audit.append_event"),
    ):
        result = await svc.resize_node(
            "tn-resize01",
            cpu_cores=1.25,
            memory_mb=1536,
            pids_limit=384,
        )

    assert result["node_id"] == "tn-resize01"
    assert result["cpu_cores"] == 1.25
    assert result["memory_mb"] == 1536
    assert result["pids_limit"] == 384
    assert result["limits"]["max_cpu_cores"] == 2.0
    assert result["limits"]["max_memory_mb"] == 4096
    assert result["limits"]["max_pids_limit"] == 1024
