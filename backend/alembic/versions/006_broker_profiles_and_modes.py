"""create broker_profiles, backtest_jobs, and trading_node mode columns

Revision ID: 006_broker_profiles_and_modes
Revises: 005_refresh_tokens
Create Date: 2026-12-02

"""
from __future__ import annotations

from typing import Sequence
from typing import Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "006_broker_profiles_and_modes"
down_revision: Union[str, None] = "005_refresh_tokens"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "broker_profiles",
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("user_id", sa.UUID(), nullable=False),
        sa.Column("label", sa.String(length=128), nullable=False),
        sa.Column("adapter", sa.String(length=32), nullable=False),
        sa.Column("environment", sa.String(length=32), nullable=False),
        sa.Column("encrypted_credentials", sa.Text(), nullable=False),
        sa.Column(
            "metadata",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'{}'::jsonb"),
            nullable=False,
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("user_id", "label", name="uq_broker_profiles_user_label"),
    )
    op.create_index(
        op.f("ix_broker_profiles_user_id"),
        "broker_profiles",
        ["user_id"],
        unique=False,
    )

    op.add_column(
        "trading_nodes",
        sa.Column(
            "trading_mode",
            sa.String(length=32),
            server_default="live",
            nullable=False,
        ),
    )
    op.add_column(
        "trading_nodes",
        sa.Column("broker_profile_id", sa.UUID(), nullable=True),
    )
    op.create_foreign_key(
        "fk_trading_nodes_broker_profile_id",
        "trading_nodes",
        "broker_profiles",
        ["broker_profile_id"],
        ["id"],
        ondelete="SET NULL",
    )
    op.create_index(
        op.f("ix_trading_nodes_broker_profile_id"),
        "trading_nodes",
        ["broker_profile_id"],
        unique=False,
    )

    op.create_table(
        "backtest_jobs",
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("user_id", sa.UUID(), nullable=False),
        sa.Column("strategy_id", sa.UUID(), nullable=True),
        sa.Column("strategy_slug", sa.String(length=128), nullable=False),
        sa.Column("strategy_name", sa.String(length=255), nullable=False),
        sa.Column(
            "symbol",
            sa.String(length=64),
            server_default="BTCUSDT-LINEAR.BYBIT",
            nullable=False,
        ),
        sa.Column(
            "timeframe",
            sa.String(length=32),
            server_default="1h",
            nullable=False,
        ),
        sa.Column("start_date", sa.DateTime(timezone=True), nullable=False),
        sa.Column("end_date", sa.DateTime(timezone=True), nullable=False),
        sa.Column(
            "initial_balance",
            sa.Float(),
            server_default="10000.0",
            nullable=False,
        ),
        sa.Column(
            "config",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'{}'::jsonb"),
            nullable=False,
        ),
        sa.Column(
            "status",
            sa.String(length=32),
            server_default="queued",
            nullable=False,
        ),
        sa.Column(
            "result_summary",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=True,
        ),
        sa.Column("error_message", sa.Text(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(["strategy_id"], ["strategies.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        op.f("ix_backtest_jobs_user_id"),
        "backtest_jobs",
        ["user_id"],
        unique=False,
    )
    op.create_index(
        op.f("ix_backtest_jobs_strategy_id"),
        "backtest_jobs",
        ["strategy_id"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index(op.f("ix_backtest_jobs_strategy_id"), table_name="backtest_jobs")
    op.drop_index(op.f("ix_backtest_jobs_user_id"), table_name="backtest_jobs")
    op.drop_table("backtest_jobs")

    op.drop_index(op.f("ix_trading_nodes_broker_profile_id"), table_name="trading_nodes")
    op.drop_constraint(
        "fk_trading_nodes_broker_profile_id",
        "trading_nodes",
        type_="foreignkey",
    )
    op.drop_column("trading_nodes", "broker_profile_id")
    op.drop_column("trading_nodes", "trading_mode")

    op.drop_index(op.f("ix_broker_profiles_user_id"), table_name="broker_profiles")
    op.drop_table("broker_profiles")
