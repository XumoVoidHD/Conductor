"""Tests for Account Overview aggregation, equity curves, JSON sanitization, and Kill Switch."""
from __future__ import annotations

from datetime import datetime
from datetime import timedelta
from datetime import timezone
import math
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch
import uuid

import pytest

from app.services.account_overview import aggregate_account_state
from app.services.account_overview import build_equity_curve
from app.services.node_service import NodeService
from app.services.node_snapshot_helpers import sanitize_json_value
from conductor_node.handlers import CommandHandler
from conductor_node.registry import NodeRegistry, RunningNode
from conductor_node.schemas import ConductorCommand


def _snap_node(
    node_id: str,
    *,
    profile_id: uuid.UUID,
    adapter: str = "binance",
    mode: str = "paper",
    status: str = "Running",
    strategy_name: str = "EmaCross",
    instrument_id: str = "BTCUSDT-PERP.BINANCE",
) -> SimpleNamespace:
    return SimpleNamespace(
        node_id=node_id,
        broker_profile_id=profile_id,
        broker_adapter=adapter,
        trading_mode=mode,
        status=status,
        strategy_slug=strategy_name.lower(),
        strategy_name=strategy_name,
        strategy_config={"instrument_id": instrument_id},
        control_host=f"conductor-{node_id}",
        control_port=9000,
        container_name=f"conductor-{node_id}",
        created_at=datetime(2026, 12, 10, 8, 0, tzinfo=timezone.utc),
    )


def _node_results(
    *,
    status: str = "Running",
    reachable: bool = True,
    snapshot_source: str = "live",
    balances: list[dict] | None = None,
    open_positions: list[dict] | None = None,
    closed_positions: list[dict] | None = None,
    placed_orders: list[dict] | None = None,
    realized_pnl: float = 0.0,
    unrealized_pnl: float = 0.0,
    total_fills: int = 0,
) -> dict:
    return {
        "status": status,
        "reachable": reachable,
        "snapshot_source": snapshot_source,
        "balances": balances or [],
        "open_positions": open_positions or [],
        "closed_positions": closed_positions or [],
        "placed_orders": placed_orders or [],
        "metrics": {
            "currency": "USDT",
            "realized_pnl": realized_pnl,
            "unrealized_pnl": unrealized_pnl,
            "total_pnl": realized_pnl + unrealized_pnl,
            "open_trades": len(open_positions or []),
            "open_orders": sum(1 for o in (placed_orders or []) if o.get("bucket") in {"open", "inflight"}),
            "total_fills": total_fills,
            "win_rate_pct": 50.0 if closed_positions else None,
        },
    }


def test_sanitize_json_value_replaces_nan_and_inf_recursively() -> None:
    raw = {
        "analyzer": {"sharpe_ratio": float("nan"), "sortino": float("inf")},
        "items": [1.0, float("-inf"), {"nested": math.nan}],
        "ok": "value",
    }
    cleaned = sanitize_json_value(raw)
    assert cleaned == {
        "analyzer": {"sharpe_ratio": None, "sortino": None},
        "items": [1.0, None, {"nested": None}],
        "ok": "value",
    }


def test_aggregate_account_state_deduplicates_shared_broker_and_sums_distinct_accounts() -> None:
    shared_profile = uuid.uuid4()
    other_profile = uuid.uuid4()

    shared_balances = [
        {"account_id": "BINANCE-FUT-1", "currency": "USDT", "total_num": 5000.0, "free": "4900", "locked": "100"},
        {"account_id": "BINANCE-FUT-1", "currency": "USDC", "total_num": 5000.0, "free": "5000", "locked": "0"},
    ]
    shared_pos = {
        "id": "POS-1",
        "instrument_id": "BTCUSDT-PERP.BINANCE",
        "unrealized_pnl_num": 25.0,
        "commissions": 0.5,
    }
    shared_closed = {
        "id": "POS-OLD",
        "instrument_id": "BTCUSDT-PERP.BINANCE",
        "closed_at": "2026-12-10T07:00:00+00:00",
        "realized_pnl_num": 100.0,
        "commissions": 1.0,
    }

    n1 = _snap_node("tn-1", profile_id=shared_profile, strategy_name="EmaCross")
    n2 = _snap_node("tn-2", profile_id=shared_profile, strategy_name="DonchianBreakout")
    n3 = _snap_node(
        "tn-3",
        profile_id=other_profile,
        adapter="bybit",
        mode="live",
        status="Ready",
        strategy_name="BollingerReversion",
        instrument_id="BTCUSDT-LINEAR.BYBIT",
    )

    entries = [
        (
            n1,
            _node_results(
                balances=shared_balances,
                open_positions=[shared_pos],
                closed_positions=[shared_closed],
                realized_pnl=100.0,
                unrealized_pnl=25.0,
                total_fills=4,
            ),
            True,
        ),
        (
            n2,
            _node_results(
                balances=shared_balances,
                open_positions=[shared_pos],
                closed_positions=[shared_closed],
                realized_pnl=100.0,
                unrealized_pnl=25.0,
                total_fills=4,
            ),
            True,
        ),
        (
            n3,
            _node_results(
                status="Ready",
                balances=[{"account_id": "BYBIT-UNIFIED", "currency": "USDT", "total_num": 2000.0, "free": "2000", "locked": "0"}],
                closed_positions=[
                    {
                        "id": "BYBIT-1",
                        "instrument_id": "BTCUSDT-LINEAR.BYBIT",
                        "closed_at": "2026-12-10T06:00:00+00:00",
                        "realized_pnl_num": -40.0,
                        "commissions": 0.25,
                    }
                ],
                realized_pnl=-40.0,
                total_fills=2,
            ),
            True,
        ),
    ]

    agg = aggregate_account_state(
        entries,
        broker_labels={str(shared_profile): "Binance Testnet", str(other_profile): "Bybit Mainnet"},
    )

    # Shared Binance account (10,000 balance + 25 unrealized) + Bybit (2,000 balance) = 12,025 equity
    assert agg["balance"] == 12000.0
    assert agg["unrealized_pnl"] == 25.0
    assert agg["equity"] == 12025.0
    assert agg["realized_pnl"] == 60.0  # 100 - 40 (not 200 - 40!)
    assert agg["open_positions"] == 1
    assert agg["closed_trades"] == 2
    assert agg["winning_trades"] == 1
    assert agg["losing_trades"] == 1
    assert agg["win_rate_pct"] == 50.0
    assert agg["profit_factor"] == 2.5
    assert agg["total_fills"] == 6
    assert agg["running_nodes"] == 2
    assert agg["ready_nodes"] == 1
    assert len(agg["accounts"]) == 2


def test_build_equity_curve_merges_modes_calculates_drawdown_and_downsamples() -> None:
    t0 = datetime(2026, 12, 10, 10, 0, tzinfo=timezone.utc)
    # Empty history with single live point
    pts_empty, metrics_empty = build_equity_curve(
        [],
        live_point={"timestamp": t0.isoformat(), "equity": 10000.0, "balance": 10000.0},
        mode="paper",
    )
    assert len(pts_empty) == 1
    assert pts_empty[0]["equity"] == 10000.0
    assert metrics_empty["max_drawdown_pct"] == 0.0

    # Multi-mode merge ("all") with carry-forward and drawdown calculation
    rows = [
        SimpleNamespace(trading_mode="paper", equity=10000.0, balance=10000.0, realized_pnl=0.0, unrealized_pnl=0.0, open_positions=0, running_nodes=1, captured_at=t0),
        SimpleNamespace(trading_mode="live", equity=2000.0, balance=2000.0, realized_pnl=0.0, unrealized_pnl=0.0, open_positions=0, running_nodes=1, captured_at=t0),
        SimpleNamespace(trading_mode="paper", equity=10500.0, balance=10000.0, realized_pnl=0.0, unrealized_pnl=500.0, open_positions=1, running_nodes=1, captured_at=t0 + timedelta(minutes=1)),
        SimpleNamespace(trading_mode="paper", equity=9000.0, balance=9000.0, realized_pnl=-1000.0, unrealized_pnl=0.0, open_positions=0, running_nodes=1, captured_at=t0 + timedelta(minutes=2)),
    ]
    pts, metrics = build_equity_curve(rows, mode="all")
    assert [p["equity"] for p in pts] == [12000.0, 12500.0, 11000.0]
    # Peak = 12500, trough = 11000 -> -12.0% drawdown
    assert metrics["max_drawdown_pct"] == -12.0
    assert metrics["equity_change"] == -1000.0

    # Downsampling caps output while preserving endpoints
    many = [
        SimpleNamespace(
            trading_mode="paper",
            equity=1000.0 + i,
            balance=1000.0,
            realized_pnl=float(i),
            unrealized_pnl=0.0,
            open_positions=0,
            running_nodes=1,
            captured_at=t0 + timedelta(minutes=i),
        )
        for i in range(600)
    ]
    downsampled, _ = build_equity_curve(many, mode="paper", max_points=100)
    assert len(downsampled) <= 102
    assert downsampled[0]["equity"] == 1000.0
    assert downsampled[-1]["equity"] == 1599.0


def test_orchestrator_kill_switch_executes_emergency_halt_and_fallback() -> None:
    registry = NodeRegistry()
    node = RunningNode(
        node_id="tn-kill01",
        user_id="alice",
        broker_adapter="binance",
        bootstrap_path="/tmp/bootstrap.json",
        control_host="conductor-tn-kill01",
        control_port=9011,
        runtime="docker",
        container_id="cid-kill01",
    )
    registry.add(node)
    handler = CommandHandler(registry)

    # Wrong user rejected
    wrong_ev = handler.handle(
        ConductorCommand(command="kill_switch", user_id="bob", node_id="tn-kill01", payload={}),
    )
    assert wrong_ev.status == "error"
    assert "does not belong" in wrong_ev.message

    # Happy path with emergency_halt + stop_container=True
    with (
        patch("conductor_node.docker_runtime.container_exists", return_value=True),
        patch.object(RunningNode, "is_alive", return_value=True),
        patch("conductor_node.handlers.is_control_ready", return_value=True),
        patch(
            "conductor_node.handlers.send_control_command",
            side_effect=["OK emergency halt requested", "OK strategy=stopped"],
        ) as mock_send,
        patch("conductor_node.handlers.stop_trading_node") as mock_stop,
        patch.object(
            CommandHandler,
            "_node_data",
            return_value={"status": "Stopped", "alive": False, "ready": False},
        ),
    ):
        ev = handler.handle(
            ConductorCommand(
                command="kill_switch",
                user_id="alice",
                node_id="tn-kill01",
                payload={"close_positions": True, "stop_container": True},
            ),
        )
    assert ev.status == "ok"
    assert mock_send.call_args_list[0].args[2] == "emergency_halt"
    mock_stop.assert_called_once_with(node, graceful=True)

    # Backwards-compatible fallback to 'halt' when older container rejects 'emergency_halt'
    with (
        patch("conductor_node.docker_runtime.container_exists", return_value=True),
        patch.object(RunningNode, "is_alive", return_value=True),
        patch("conductor_node.handlers.is_control_ready", return_value=True),
        patch(
            "conductor_node.handlers.send_control_command",
            side_effect=[
                "ERROR unknown command 'emergency_halt'",
                "OK strategy stop requested",
                "OK strategy=stopped",
            ],
        ) as mock_send_fb,
        patch.object(
            CommandHandler,
            "_node_data",
            return_value={"status": "Ready", "alive": True, "ready": True},
        ),
    ):
        ev_fb = handler.handle(
            ConductorCommand(
                command="kill_switch",
                user_id="alice",
                node_id="tn-kill01",
                payload={"close_positions": False, "stop_container": False},
            ),
        )
    assert ev_fb.status == "ok"
    assert mock_send_fb.call_args_list[0].args[2] == "emergency_halt no_flatten"
    assert mock_send_fb.call_args_list[1].args[2] == "halt"


@pytest.mark.asyncio
async def test_node_service_kill_switch_filters_by_mode_and_handles_partial_errors() -> None:
    user = SimpleNamespace(
        id=uuid.uuid4(),
        username="alice",
        role="USER",
        trading_nodes=5,
    )
    svc = NodeService(user, session_factory=MagicMock(), redis_client=MagicMock())

    paper_running = _snap_node("tn-paper-1", profile_id=uuid.uuid4(), mode="paper", status="Running")
    paper_stopped = _snap_node("tn-paper-2", profile_id=uuid.uuid4(), mode="paper", status="Stopped")
    live_running = _snap_node("tn-live-1", profile_id=uuid.uuid4(), mode="live", status="Running")

    async def fake_dispatch(action: str, node_id: str, *, payload: dict | None = None):
        if node_id == "tn-live-1":
            raise RuntimeError("socket timeout")
        return {"status": "ok", "message": "kill switch executed", "data": {"status": "Ready"}}

    svc._dispatch_node_command = AsyncMock(side_effect=fake_dispatch)  # type: ignore[method-assign]

    with (
        patch("app.services.node_service.run_db", new=AsyncMock(return_value=[paper_running, paper_stopped])),
        patch("app.services.node_control_client.fetch_node_snapshot", new=AsyncMock(side_effect=ConnectionError("skip"))),
        patch("app.services.equity_sampler.sample_user_equity", new=AsyncMock(return_value=[])),
        patch("app.services.audit.append_event"),
    ):
        # First, target paper only (skips paper_stopped)
        paper_res = await svc.kill_switch(mode="paper", close_positions=True, stop_containers=False)

    assert paper_res["targeted_count"] == 1
    assert paper_res["succeeded_count"] == 1
    assert paper_res["failed_count"] == 0
    assert paper_res["results"][0]["node_id"] == "tn-paper-1"

    # Now target all modes -> tn-paper-1 succeeds, tn-live-1 reports failure cleanly without crashing
    with (
        patch("app.services.node_service.run_db", new=AsyncMock(return_value=[paper_running, live_running])),
        patch("app.services.node_control_client.fetch_node_snapshot", new=AsyncMock(side_effect=ConnectionError("skip"))),
        patch("app.services.equity_sampler.sample_user_equity", new=AsyncMock(return_value=[])),
        patch("app.services.audit.append_event"),
    ):
        all_res = await svc.kill_switch(mode="all", close_positions=True, stop_containers=False)

    assert all_res["status"] == "partial_error"
    assert all_res["targeted_count"] == 2
    assert all_res["succeeded_count"] == 1
    assert all_res["failed_count"] == 1
