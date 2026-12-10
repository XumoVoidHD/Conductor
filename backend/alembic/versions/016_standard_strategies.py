"""Seed MacdCross, BollingerReversion, and DonchianBreakout standard strategies."""
from __future__ import annotations

import json
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "016_standard_strategies"
down_revision: Union[str, None] = "015_strategy_is_readonly"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

STANDARD_STRATEGIES = [
    {
        "id": "5c2e9f41-6b83-4d2e-9a14-7f0c3a8d1b52",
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
        "config_schema": {
            "version": 1,
            "type": "object",
            "properties": {
                "instrument_id": {"type": "string", "format": "instrument-id"},
                "bar_type": {"type": "string", "format": "bar-type"},
                "trade_size": {"type": "string", "format": "decimal"},
                "fast_period": {"type": "integer", "minimum": 1, "default": 20},
                "slow_period": {"type": "integer", "minimum": 1, "default": 50},
                "signal_period": {"type": "integer", "minimum": 1, "default": 9},
                "request_historical_bars": {"type": "boolean", "default": True},
                "close_positions_on_stop": {"type": "boolean", "default": True},
            },
            "required": ["bar_type", "instrument_id", "trade_size"],
            "additionalProperties": False,
        },
        "source_path": "macd_cross.py",
    },
    {
        "id": "8e4a1c72-3f95-4b68-a2d1-4c9e6f0b8a31",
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
        "config_schema": {
            "version": 1,
            "type": "object",
            "properties": {
                "instrument_id": {"type": "string", "format": "instrument-id"},
                "bar_type": {"type": "string", "format": "bar-type"},
                "trade_size": {"type": "string", "format": "decimal"},
                "bb_period": {"type": "integer", "minimum": 1, "default": 50},
                "bb_std": {"type": "number", "exclusiveMinimum": 0, "default": 2.5},
                "exit_at_upper": {"type": "boolean", "default": False},
                "request_historical_bars": {"type": "boolean", "default": True},
                "close_positions_on_stop": {"type": "boolean", "default": True},
            },
            "required": ["bar_type", "instrument_id", "trade_size"],
            "additionalProperties": False,
        },
        "source_path": "bollinger_reversion.py",
    },
    {
        "id": "a7d3f180-9c42-4e19-b5a8-2d6f8e3c9b04",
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
        "config_schema": {
            "version": 1,
            "type": "object",
            "properties": {
                "instrument_id": {"type": "string", "format": "instrument-id"},
                "bar_type": {"type": "string", "format": "bar-type"},
                "trade_size": {"type": "string", "format": "decimal"},
                "entry_period": {"type": "integer", "minimum": 1, "default": 40},
                "exit_period": {"type": "integer", "minimum": 1, "default": 20},
                "request_historical_bars": {"type": "boolean", "default": True},
                "close_positions_on_stop": {"type": "boolean", "default": True},
            },
            "required": ["bar_type", "instrument_id", "trade_size"],
            "additionalProperties": False,
        },
        "source_path": "donchian_breakout.py",
    },
]


def upgrade() -> None:
    stmt = sa.text(
        """
        INSERT INTO strategies
            (id, slug, name, description, module, class_name, config_class,
             default_config, config_schema, requires_market_data, is_global,
             is_readonly, allow_source_view, source_url, source_path)
        VALUES
            (:id, :slug, :name, :description, :module, :class_name, :config_class,
             CAST(:default_config AS jsonb), CAST(:config_schema AS jsonb),
             true, true, true, true, 'local://strategies', :source_path)
        ON CONFLICT (slug) DO NOTHING
        """
    )
    conn = op.get_bind()
    for row in STANDARD_STRATEGIES:
        conn.execute(
            stmt,
            {
                "id": row["id"],
                "slug": row["slug"],
                "name": row["name"],
                "description": row["description"],
                "module": row["module"],
                "class_name": row["class_name"],
                "config_class": row["config_class"],
                "default_config": json.dumps(row["default_config"]),
                "config_schema": json.dumps(row["config_schema"]),
                "source_path": row["source_path"],
            },
        )


def downgrade() -> None:
    # Preserve registrations and references from saved presets/deployments.
    pass
