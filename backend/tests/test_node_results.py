"""Tests for trading node results calculation and /api/v1/nodes/{node_id}/results."""
from __future__ import annotations

import uuid
from unittest.mock import AsyncMock
from unittest.mock import patch

import pytest
from sqlalchemy import select

from app.db.models import Strategy
from app.db.models import TradingNode
from app.services.conductor_client import ConductorClient
from app.services.node_results import compute_node_results
from tests.test_api_contracts import account


def _sample_snapshot() -> dict:
    return {
        "schema_version": 1,
        "captured_at": "2026-12-07T16:00:00+00:00",
        "node": {
            "node_id": "tn-sample1",
            "user_id": "alice",
            "trader_id": "CONDUCTOR-TN-SAMPLE1",
            "is_running": True,
            "shutting_down": False,
        },
        "health": {
            "node_running": True,
            "shutting_down": False,
            "strategy_state": "running",
        },
        "strategy": {"id": "EmaCross-000", "state": "running"},
        "positions": {
            "open": [
                {
                    "id": "P-OPEN-1",
                    "instrument_id": "BTCUSDT-PERP.BINANCE",
                    "entry": "BUY",
                    "side": "LONG",
                    "quantity": "0.002",
                    "peak_qty": "0.002",
                    "avg_px_open": 50000.0,
                    "avg_px_close": None,
                    "realized_pnl": "0.00000000 USDT",
                    "unrealized_pnl": "12.50000000 USDT",
                    "commissions": ["0.25000000 USDT"],
                    "ts_opened": "1700000300000000000",
                    "ts_closed": None,
                    "is_open": True,
                    "is_closed": False,
                },
                {
                    "id": "P-OPEN-2",
                    "instrument_id": "ETHUSDT-PERP.BINANCE",
                    "entry": "BUY",
                    "side": "LONG",
                    "quantity": "0.1",
                    "peak_qty": "0.1",
                    "avg_px_open": 2500.0,
                    "avg_px_close": None,
                    "realized_pnl": "0.0",
                    "unrealized_pnl": "<built-in method unrealized_pnl of Position object>",
                    "commissions": [],
                    "ts_opened": "1700000310000000000",
                    "ts_closed": None,
                    "is_open": True,
                    "is_closed": False,
                },
            ],
            "closed": [
                {
                    "id": "P-WIN-1",
                    "instrument_id": "BTCUSDT-PERP.BINANCE",
                    "entry": "BUY",
                    "side": "FLAT",
                    "quantity": "0.000",
                    "peak_qty": "0.002",
                    "avg_px_open": 48000.0,
                    "avg_px_close": 49000.0,
                    "realized_pnl": "10.00000000 USDT",
                    "unrealized_pnl": None,
                    "realized_return": 0.0208,
                    "commissions": ["0.20000000 USDT", "0.20000000 USDT"],
                    "duration_ns": "60000000000",
                    "ts_opened": "1700000000000000000",
                    "ts_closed": "1700000060000000000",
                    "is_open": False,
                    "is_closed": True,
                },
                {
                    "id": "P-WIN-2",
                    "instrument_id": "BTCUSDT-PERP.BINANCE",
                    "entry": "SELL",
                    "side": "FLAT",
                    "quantity": "0.000",
                    "peak_qty": "0.002",
                    "avg_px_open": 49500.0,
                    "avg_px_close": 49000.0,
                    "realized_pnl": "5.00000000 USDT",
                    "unrealized_pnl": None,
                    "realized_return": 0.0101,
                    "commissions": ["0.15000000 USDT"],
                    "duration_ns": "120000000000",
                    "ts_opened": "1700000070000000000",
                    "ts_closed": "1700000190000000000",
                    "is_open": False,
                    "is_closed": True,
                },
                {
                    "id": "P-LOSS-1",
                    "instrument_id": "BTCUSDT-PERP.BINANCE",
                    "entry": "BUY",
                    "side": "FLAT",
                    "quantity": "0.000",
                    "peak_qty": "0.002",
                    "avg_px_open": 50000.0,
                    "avg_px_close": 49750.0,
                    "realized_pnl": "-5.00000000 USDT",
                    "unrealized_pnl": None,
                    "realized_return": -0.005,
                    "commissions": ["0.10000000 USDT"],
                    "duration_ns": "180000000000",
                    "ts_opened": "1700000200000000000",
                    "ts_closed": "1700000380000000000",
                    "is_open": False,
                    "is_closed": True,
                },
                {
                    "id": "P-BE-1",
                    "instrument_id": "BTCUSDT-PERP.BINANCE",
                    "entry": "BUY",
                    "side": "FLAT",
                    "quantity": "0.000",
                    "peak_qty": "0.002",
                    "avg_px_open": 50000.0,
                    "avg_px_close": 50000.0,
                    "realized_pnl": "0.00000000 USDT",
                    "unrealized_pnl": None,
                    "realized_return": 0.0,
                    "commissions": [],
                    "duration_ns": "60000000000",
                    "ts_opened": "1700000390000000000",
                    "ts_closed": "1700000450000000000",
                    "is_open": False,
                    "is_closed": True,
                },
            ],
            "open_count": 2,
            "closed_count": 4,
        },
        "orders": {
            "open": [
                {
                    "client_order_id": "O-OPEN-1",
                    "instrument_id": "BTCUSDT-PERP.BINANCE",
                    "side": "SELL",
                    "order_type": "LIMIT",
                    "status": "ACCEPTED",
                    "quantity": "0.002",
                    "filled_qty": "0.000",
                    "leaves_qty": "0.002",
                    "price": "52000.0",
                    "avg_px": None,
                    "ts_init": "1700000305000000000",
                },
            ],
            "inflight": [],
            "closed": [
                {
                    "client_order_id": "O-OPEN-1",
                    "instrument_id": "BTCUSDT-PERP.BINANCE",
                    "side": "SELL",
                    "order_type": "LIMIT",
                    "status": "ACCEPTED",
                    "quantity": "0.002",
                    "filled_qty": "0.000",
                    "leaves_qty": "0.002",
                    "price": "52000.0",
                    "avg_px": None,
                },
                {
                    "client_order_id": "O-FILL-1",
                    "instrument_id": "BTCUSDT-PERP.BINANCE",
                    "side": "BUY",
                    "order_type": "MARKET",
                    "status": "FILLED",
                    "quantity": "0.002",
                    "filled_qty": "0.002",
                    "leaves_qty": "0.000",
                    "price": None,
                    "avg_px": 50000.0,
                    "ts_last": "1700000300000000000",
                },
                {
                    "client_order_id": "O-CANC-1",
                    "instrument_id": "BTCUSDT-PERP.BINANCE",
                    "side": "SELL",
                    "order_type": "LIMIT",
                    "status": "CANCELED",
                    "quantity": "0.002",
                    "filled_qty": "0.000",
                    "leaves_qty": "0.000",
                    "price": "53000.0",
                    "avg_px": None,
                    "ts_last": "1700000290000000000",
                },
                {
                    "client_order_id": "O-REJ-1",
                    "instrument_id": "BTCUSDT-PERP.BINANCE",
                    "side": "BUY",
                    "order_type": "MARKET",
                    "status": "REJECTED",
                    "quantity": "0.001",
                    "filled_qty": "0.000",
                    "leaves_qty": "0.000",
                    "price": None,
                    "avg_px": None,
                    "ts_last": "1700000280000000000",
                },
            ],
        },
        "fills": [
            {
                "client_order_id": "O-FILL-1",
                "instrument_id": "BTCUSDT-PERP.BINANCE",
                "side": "BUY",
                "filled_qty": "0.002",
                "avg_px": "50000.0",
                "status": "FILLED",
                "ts_last": "1700000300000000000",
            },
        ],
        "fills_total": 1,
        "balances": [
            {
                "id": "BINANCE-USDT_FUTURES-master",
                "account_type": "MARGIN",
                "balances": [
                    {
                        "currency": "USDT",
                        "total": "4_999.77613432 USDT",
                        "free": "4_999.77613432 USDT",
                        "locked": "0.00000000 USDT",
                    },
                    {
                        "currency": "BNB",
                        "total": "0.00000000 BNB",
                        "free": "0.00000000 BNB",
                        "locked": "0.00000000 BNB",
                    },
                ],
            },
        ],
        "portfolio": {},
    }


def test_compute_node_results_metrics_and_resilience() -> None:
    snap = _sample_snapshot()
    res = compute_node_results(
        snap,
        node_id="tn-sample1",
        strategy_slug="ema_cross",
        strategy_name="EmaCross",
        broker_adapter="binance",
        trading_mode="paper",
        status="Running",
        reachable=True,
        snapshot_source="live",
        captured_at="2026-12-07T16:00:00+00:00",
    )
    m = res["metrics"]
    assert m["currency"] == "USDT"
    assert m["total_trades"] == 6
    assert m["open_trades"] == 2
    assert m["closed_trades"] == 4
    assert m["winning_trades"] == 2
    assert m["losing_trades"] == 1
    assert m["breakeven_trades"] == 1
    assert m["win_rate_pct"] == pytest.approx(50.0)
    assert m["loss_rate_pct"] == pytest.approx(25.0)
    assert m["realized_pnl"] == pytest.approx(10.0)
    assert m["unrealized_pnl"] == pytest.approx(12.5)
    assert m["total_pnl"] == pytest.approx(22.5)
    assert m["gross_profit"] == pytest.approx(15.0)
    assert m["gross_loss"] == pytest.approx(-5.0)
    assert m["profit_factor"] == pytest.approx(3.0)
    assert m["avg_trade_pnl"] == pytest.approx(2.5)
    assert m["avg_win"] == pytest.approx(7.5)
    assert m["avg_loss"] == pytest.approx(-5.0)
    assert m["largest_win"] == pytest.approx(10.0)
    assert m["largest_loss"] == pytest.approx(-5.0)
    assert m["payoff_ratio"] == pytest.approx(1.5)
    assert m["max_win_streak"] == 2
    assert m["max_loss_streak"] == 1
    assert m["total_commissions"] == pytest.approx(0.9)
    assert m["avg_duration_seconds"] == pytest.approx(105.0)

    # Deduplicated orders across open + closed
    assert m["placed_orders"] == 4
    assert m["open_orders"] == 1
    assert m["filled_orders"] == 1
    assert m["canceled_orders"] == 1
    assert m["rejected_orders"] == 1
    assert m["buy_orders"] == 2
    assert m["sell_orders"] == 2
    assert m["total_fills"] == 1

    # Closed position direction & peak_qty inferred properly
    closed_by_id = {p["id"]: p for p in res["closed_positions"]}
    assert closed_by_id["P-WIN-1"]["side"] == "LONG"
    assert closed_by_id["P-WIN-2"]["side"] == "SHORT"
    assert closed_by_id["P-WIN-2"]["quantity"] == "0.002"
    assert closed_by_id["P-WIN-1"]["outcome"] == "WIN"
    assert closed_by_id["P-LOSS-1"]["outcome"] == "LOSS"
    assert closed_by_id["P-BE-1"]["outcome"] == "BREAKEVEN"

    # Unparseable <built-in method ...> suppressed cleanly
    open_by_id = {p["id"]: p for p in res["open_positions"]}
    assert open_by_id["P-OPEN-2"]["unrealized_pnl"] is None
    assert open_by_id["P-OPEN-2"]["unrealized_pnl_num"] is None

    # Underscore-formatted balance parsed accurately
    assert res["balances"][0]["currency"] == "USDT"
    assert res["balances"][0]["total_num"] == pytest.approx(4999.77613432)


def _seed_node(db_factory, user_id: str, node_id: str = "tn-res-1") -> None:
    with db_factory() as db:
        strat = Strategy(
            slug="ema_cross",
            name="EmaCross",
            module="strategies.ema_cross",
            class_name="EmaCross",
            config_class="EmaCrossConfig",
            source_path="ema_cross.py",
            default_config={},
            created_by_user_id=uuid.UUID(user_id),
            is_global=False,
        )
        db.add(strat)
        db.flush()
        db.add(
            TradingNode(
                node_id=node_id,
                user_id=uuid.UUID(user_id),
                strategy_id=strat.id,
                strategy_slug="ema_cross",
                strategy_name="EmaCross",
                strategy_module="strategies.ema_cross",
                strategy_class_name="EmaCross",
                strategy_config={},
                broker_adapter="binance",
                trading_mode="paper",
                status="Running",
                control_host="127.0.0.1",
                control_port=9024,
            ),
        )
        db.commit()


@pytest.mark.asyncio
async def test_node_results_endpoint_tenant_live_cached_offline_and_stop(api, db_factory) -> None:
    client, _ = api
    owner, headers_a = await account(client, "alice")
    _, headers_b = await account(client, "bob")
    _seed_node(db_factory, owner["id"], "tn-res-1")

    # Tenant isolation
    assert (await client.get("/api/v1/nodes/tn-res-1/results", headers=headers_b)).status_code == 404

    # Never-captured offline node -> snapshot_source='offline'
    with patch(
        "app.services.node_control_client.fetch_node_snapshot",
        new_callable=AsyncMock,
        side_effect=ConnectionError("down"),
    ):
        off = await client.get("/api/v1/nodes/tn-res-1/results", headers=headers_a)
    assert off.status_code == 200, off.text
    off_body = off.json()
    assert off_body["snapshot_source"] == "offline"
    assert off_body["reachable"] is False
    assert off_body["metrics"]["total_trades"] == 0

    # Live node -> computes metrics & caches last_snapshot in DB
    snap = _sample_snapshot()
    with patch(
        "app.services.node_control_client.fetch_node_snapshot",
        new_callable=AsyncMock,
        return_value=snap,
    ):
        live = await client.get("/api/v1/nodes/tn-res-1/results", headers=headers_a)
    assert live.status_code == 200, live.text
    live_body = live.json()
    assert live_body["snapshot_source"] == "live"
    assert live_body["reachable"] is True
    assert live_body["metrics"]["total_pnl"] == pytest.approx(22.5)
    assert live_body["metrics"]["placed_orders"] == 4

    with db_factory() as db:
        row = db.scalar(select(TradingNode).where(TradingNode.node_id == "tn-res-1"))
        assert row is not None
        assert row.last_snapshot is not None
        assert row.last_snapshot_at is not None

    # After node becomes unreachable -> returns cached snapshot
    with patch(
        "app.services.node_control_client.fetch_node_snapshot",
        new_callable=AsyncMock,
        side_effect=ConnectionError("stopped"),
    ):
        cached = await client.get("/api/v1/nodes/tn-res-1/results", headers=headers_a)
    assert cached.status_code == 200, cached.text
    cached_body = cached.json()
    assert cached_body["snapshot_source"] == "cached"
    assert cached_body["reachable"] is False
    assert cached_body["metrics"]["total_pnl"] == pytest.approx(22.5)
    assert cached_body["metrics"]["win_rate_pct"] == pytest.approx(50.0)

    # Stopping node captures updated live snapshot before stop
    snap2 = _sample_snapshot()
    snap2["positions"]["open"][0]["unrealized_pnl"] = "25.00000000 USDT"
    with (
        patch(
            "app.services.node_control_client.fetch_node_snapshot",
            new_callable=AsyncMock,
            return_value=snap2,
        ),
        patch.object(
            ConductorClient,
            "enqueue_and_wait",
            new_callable=AsyncMock,
            return_value={"status": "ok", "message": "stopped", "node_id": "tn-res-1", "data": {"status": "Stopped"}},
        ),
    ):
        stop_resp = await client.post("/api/v1/nodes/tn-res-1/stop", headers=headers_a)
    assert stop_resp.status_code == 200, stop_resp.text

    with patch(
        "app.services.node_control_client.fetch_node_snapshot",
        new_callable=AsyncMock,
        side_effect=ConnectionError("stopped"),
    ):
        after_stop = await client.get("/api/v1/nodes/tn-res-1/results", headers=headers_a)
    assert after_stop.status_code == 200
    assert after_stop.json()["snapshot_source"] == "cached"
    assert after_stop.json()["metrics"]["total_pnl"] == pytest.approx(35.0)


def test_compute_node_results_reconstructs_netting_closed_trades_from_orders() -> None:
    snap = {
        "positions": {
            "open": [
                {
                    "id": "BTCUSDT-PERP.BINANCE-BOTH",
                    "instrument_id": "BTCUSDT-PERP.BINANCE",
                    "side": "LONG",
                    "entry": "BUY",
                    "quantity": "0.0020",
                    "avg_px_open": 48000.0,
                    "realized_pnl": "-0.04000000 USDT",
                    "unrealized_pnl": "0.20000000 USDT",
                    "commissions": ["0.04000000 USDT"],
                    "ts_opened": 1_700_000_300_000_000_000,
                },
            ],
            "closed": [],
        },
        "orders": {
            "open": [],
            "inflight": [],
            "closed": [
                {
                    "client_order_id": "O-1",
                    "position_id": "BTCUSDT-PERP.BINANCE-BOTH",
                    "instrument_id": "BTCUSDT-PERP.BINANCE",
                    "side": "BUY",
                    "order_type": "MARKET",
                    "status": "FILLED",
                    "quantity": "0.0020",
                    "filled_qty": "0.0020",
                    "leaves_qty": "0.0000",
                    "avg_px": 47000.0,
                    "commissions": ["0.04000000 USDT"],
                    "ts_last": 1_700_000_000_000_000_000,
                },
                {
                    "client_order_id": "O-2",
                    "position_id": "BTCUSDT-PERP.BINANCE-BOTH",
                    "instrument_id": "BTCUSDT-PERP.BINANCE",
                    "side": "SELL",
                    "order_type": "MARKET",
                    "status": "FILLED",
                    "quantity": "0.0020",
                    "filled_qty": "0.0020",
                    "leaves_qty": "0.0000",
                    "avg_px": 47500.0,
                    "commissions": ["0.04000000 USDT"],
                    "ts_last": 1_700_000_060_000_000_000,
                },
                {
                    "client_order_id": "O-3",
                    "position_id": "BTCUSDT-PERP.BINANCE-BOTH",
                    "instrument_id": "BTCUSDT-PERP.BINANCE",
                    "side": "BUY",
                    "order_type": "MARKET",
                    "status": "FILLED",
                    "quantity": "0.0020",
                    "filled_qty": "0.0020",
                    "leaves_qty": "0.0000",
                    "avg_px": 48000.0,
                    "commissions": ["0.04000000 USDT"],
                    "ts_last": 1_700_000_120_000_000_000,
                },
                {
                    "client_order_id": "O-4",
                    "position_id": "BTCUSDT-PERP.BINANCE-BOTH",
                    "instrument_id": "BTCUSDT-PERP.BINANCE",
                    "side": "SELL",
                    "order_type": "MARKET",
                    "status": "FILLED",
                    "quantity": "0.0020",
                    "filled_qty": "0.0020",
                    "leaves_qty": "0.0000",
                    "avg_px": 47800.0,
                    "commissions": ["0.04000000 USDT"],
                    "ts_last": 1_700_000_240_000_000_000,
                },
                {
                    "client_order_id": "O-5",
                    "position_id": "BTCUSDT-PERP.BINANCE-BOTH",
                    "instrument_id": "BTCUSDT-PERP.BINANCE",
                    "side": "BUY",
                    "order_type": "MARKET",
                    "status": "FILLED",
                    "quantity": "0.0020",
                    "filled_qty": "0.0020",
                    "leaves_qty": "0.0000",
                    "avg_px": 48000.0,
                    "commissions": ["0.04000000 USDT"],
                    "ts_last": 1_700_000_300_000_000_000,
                },
            ],
        },
        "fills": [],
        "balances": [],
        "portfolio": {},
    }

    res = compute_node_results(
        snap,
        node_id="tn-netting",
        strategy_slug="ema_cross",
        strategy_name="EmaCross",
        broker_adapter="binance",
        trading_mode="paper",
        status="Running",
        reachable=True,
        snapshot_source="live",
        captured_at="2026-12-08T12:20:00+00:00",
    )
    m = res["metrics"]
    assert m["closed_trades"] == 2
    assert m["open_trades"] == 1
    assert m["total_trades"] == 3
    assert m["winning_trades"] == 1
    assert m["losing_trades"] == 1
    assert m["win_rate_pct"] == pytest.approx(50.0)
    # Trade 1: (47500-47000)*0.002 - 0.08 = +0.92; Trade 2: (47800-48000)*0.002 - 0.08 = -0.48
    assert m["gross_profit"] == pytest.approx(0.92)
    assert m["gross_loss"] == pytest.approx(-0.48)
    assert m["profit_factor"] == pytest.approx(0.92 / 0.48)
    assert m["avg_win"] == pytest.approx(0.92)
    assert m["avg_loss"] == pytest.approx(-0.48)
    assert m["largest_win"] == pytest.approx(0.92)
    assert m["largest_loss"] == pytest.approx(-0.48)
    assert m["max_win_streak"] == 1
    assert m["max_loss_streak"] == 1
    assert m["avg_duration_seconds"] == pytest.approx(90.0)
    assert m["total_commissions"] == pytest.approx(0.20)
