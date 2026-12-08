"""Persist source-derived strategy configuration schemas."""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB

revision = "012_strategy_config_schema"
down_revision = "011_trading_node_last_snapshot"
branch_labels = depends_on = None

# Frozen at creation: future strategy changes must not change this migration.
BACKFILL = [
    {
        "module": "strategies.running_ping",
        "config_class": "RunningPingConfig",
        "schema": {"version": 1, "type": "object", "properties": {}, "required": []},
    },
    {
        "module": "strategies.hello_bars",
        "config_class": "HelloBarsConfig",
        "schema": {
            "version": 1,
            "type": "object",
            "properties": {
                "instrument_id": {"type": "string", "format": "instrument-id"},
                "bar_type": {"type": "string", "format": "bar-type"},
                "trade_size": {
                    "type": "string",
                    "format": "decimal",
                    "default": "100000",
                },
                "buy_after_bars": {"type": "integer", "default": 3},
                "sell_after_bars": {"type": "integer", "default": 8},
            },
            "required": ["bar_type", "instrument_id"],
        },
    },
    {
        "module": "strategies.ema_cross",
        "config_class": "EmaCrossConfig",
        "schema": {
            "version": 1,
            "type": "object",
            "properties": {
                "instrument_id": {"type": "string", "format": "instrument-id"},
                "bar_type": {"type": "string", "format": "bar-type"},
                "trade_size": {"type": "string", "format": "decimal"},
                "fast_ema_period": {"type": "integer", "minimum": 1, "default": 10},
                "slow_ema_period": {"type": "integer", "minimum": 1, "default": 20},
                "request_historical_bars": {"type": "boolean", "default": True},
                "close_positions_on_stop": {"type": "boolean", "default": True},
            },
            "required": ["bar_type", "instrument_id", "trade_size"],
        },
    },
    {
        "module": "strategies.rsi_cross",
        "config_class": "RsiCrossConfig",
        "schema": {
            "version": 1,
            "type": "object",
            "properties": {
                "instrument_id": {"type": "string", "format": "instrument-id"},
                "bar_type": {"type": "string", "format": "bar-type"},
                "trade_size": {"type": "string", "format": "decimal"},
                "fast_rsi_period": {"type": "integer", "minimum": 1, "default": 7},
                "slow_rsi_period": {"type": "integer", "minimum": 1, "default": 14},
                "request_historical_bars": {"type": "boolean", "default": True},
                "close_positions_on_stop": {"type": "boolean", "default": True},
            },
            "required": ["bar_type", "instrument_id", "trade_size"],
        },
    },
    {
        "module": "strategies.ping_bars",
        "config_class": "PingBarsConfig",
        "schema": {
            "version": 1,
            "type": "object",
            "properties": {
                "instrument_id": {"type": "string", "format": "instrument-id"},
                "bar_type": {"type": "string", "format": "bar-type"},
            },
            "required": ["bar_type", "instrument_id"],
        },
    },
]


def upgrade():
    op.add_column("strategies", sa.Column("config_schema", JSONB(), nullable=True))
    table = sa.table(
        "strategies",
        sa.column("module", sa.String()),
        sa.column("source_url", sa.String()),
        sa.column("source_path", sa.String()),
        sa.column("config_class", sa.String()),
        sa.column("config_schema", JSONB()),
    )
    for entry in BACKFILL:
        entry["schema"]["additionalProperties"] = False
        op.execute(
            table.update()
            .where(
                table.c.module == entry["module"],
                table.c.config_class == entry["config_class"],
                table.c.source_url == "local://strategies",
                table.c.source_path == entry["module"].split(".")[-1] + ".py",
            )
            .values(config_schema=entry["schema"])
        )


def downgrade():
    op.drop_column("strategies", "config_schema")
