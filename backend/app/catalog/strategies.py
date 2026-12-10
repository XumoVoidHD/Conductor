"""Default global strategies seeded as SYSTEM-owned."""

from __future__ import annotations

from typing import Any

_BYBIT_LINEAR = "BTCUSDT-LINEAR.BYBIT"
_BYBIT_BAR = "BTCUSDT-LINEAR.BYBIT-1-MINUTE-LAST-EXTERNAL"

GLOBAL_STRATEGY_SEEDS: list[dict[str, Any]] = [
    {
        "slug": "running_ping",
        "name": "RunningPing",
        "description": "Smoke test — prints 'running' every 10s. No orders.",
        "module": "strategies.running_ping",
        "class_name": "RunningPing",
        "config_class": "RunningPingConfig",
        "default_config": {},
        "requires_market_data": False,
        "is_global": True,
    },
    {
        "slug": "hello_bars",
        "name": "HelloBars",
        "description": "Logs bars and places one small buy/sell round-trip.",
        "module": "strategies.hello_bars",
        "class_name": "HelloBars",
        "config_class": "HelloBarsConfig",
        "default_config": {
            "instrument_id": _BYBIT_LINEAR,
            "bar_type": _BYBIT_BAR,
            "trade_size": "0.001",
            "buy_after_bars": 3,
            "sell_after_bars": 8,
        },
        "requires_market_data": True,
        "is_global": True,
    },
    {
        "slug": "ema_cross",
        "name": "EmaCross",
        "description": "Long-only fast/slow EMA crossover on 1-minute bars.",
        "module": "strategies.ema_cross",
        "class_name": "EmaCross",
        "config_class": "EmaCrossConfig",
        "default_config": {
            "instrument_id": _BYBIT_LINEAR,
            "bar_type": _BYBIT_BAR,
            "trade_size": "0.001",
            "fast_ema_period": 10,
            "slow_ema_period": 20,
            "request_historical_bars": True,
            "close_positions_on_stop": True,
        },
        "requires_market_data": True,
        "is_global": True,
    },
]

GLOBAL_STRATEGY_SEEDS.append(
    {
        "slug": "rsi_cross",
        "name": "RsiCross",
        "description": "Long-only fast/slow RSI crossover on 1-minute bars.",
        "module": "strategies.rsi_cross",
        "class_name": "RsiCross",
        "config_class": "RsiCrossConfig",
        "default_config": {
            "instrument_id": _BYBIT_LINEAR,
            "bar_type": _BYBIT_BAR,
            "trade_size": "0.001",
            "fast_rsi_period": 7,
            "slow_rsi_period": 14,
            "request_historical_bars": True,
            "close_positions_on_stop": True,
        },
        "requires_market_data": True,
        "is_global": True,
    }
)

GLOBAL_STRATEGY_SEEDS.append(
    {
        "slug": "ping_bars",
        "name": "PingBars",
        "description": "Logs every received bar. No orders.",
        "module": "strategies.ping_bars",
        "class_name": "PingBars",
        "config_class": "PingBarsConfig",
        "default_config": {"instrument_id": _BYBIT_LINEAR, "bar_type": _BYBIT_BAR},
        "requires_market_data": True,
        "is_global": True,
    }
)

GLOBAL_STRATEGY_SEEDS.extend(
    [
        {
            "slug": "macd_cross",
            "name": "MacdCross",
            "description": "Long-only MACD / signal-line crossover strategy.",
            "module": "strategies.macd_cross",
            "class_name": "MacdCross",
            "config_class": "MacdCrossConfig",
            "default_config": {
                "instrument_id": "ETHUSDT-PERP.BINANCE",
                "bar_type": "ETHUSDT-PERP.BINANCE-4-HOUR-LAST-EXTERNAL",
                "trade_size": "0.05",
                "fast_period": 20,
                "slow_period": 50,
                "signal_period": 9,
                "request_historical_bars": True,
                "close_positions_on_stop": True,
            },
            "requires_market_data": True,
            "is_global": True,
        },
        {
            "slug": "bollinger_reversion",
            "name": "BollingerReversion",
            "description": "Long-only Bollinger Bands mean-reversion strategy.",
            "module": "strategies.bollinger_reversion",
            "class_name": "BollingerReversion",
            "config_class": "BollingerReversionConfig",
            "default_config": {
                "instrument_id": "ETHUSDT-PERP.BINANCE",
                "bar_type": "ETHUSDT-PERP.BINANCE-1-HOUR-LAST-EXTERNAL",
                "trade_size": "0.05",
                "bb_period": 50,
                "bb_std": 2.5,
                "exit_at_upper": False,
                "request_historical_bars": True,
                "close_positions_on_stop": True,
            },
            "requires_market_data": True,
            "is_global": True,
        },
        {
            "slug": "donchian_breakout",
            "name": "DonchianBreakout",
            "description": "Long-only Donchian Channel (Turtle-style) breakout strategy.",
            "module": "strategies.donchian_breakout",
            "class_name": "DonchianBreakout",
            "config_class": "DonchianBreakoutConfig",
            "default_config": {
                "instrument_id": "BTCUSDT-PERP.BINANCE",
                "bar_type": "BTCUSDT-PERP.BINANCE-4-HOUR-LAST-EXTERNAL",
                "trade_size": "0.002",
                "entry_period": 40,
                "exit_period": 20,
                "request_historical_bars": True,
                "close_positions_on_stop": True,
            },
            "requires_market_data": True,
            "is_global": True,
        },
    ]
)


# Seed forms and validators use the exact same source metadata as registration.
# This only reads Python syntax; it never imports a trading strategy.
from app.core.config import REPO_ROOT
from app.services.config_schema import discover_config_schema

for _seed in GLOBAL_STRATEGY_SEEDS:
    _source = REPO_ROOT / "strategies" / f"{_seed['slug']}.py"
    _seed["config_schema"] = discover_config_schema(
        _source.read_text(encoding="utf-8"), _seed["config_class"]
    )
