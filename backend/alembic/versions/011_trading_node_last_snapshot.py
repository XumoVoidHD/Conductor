"""add last_snapshot columns to trading_nodes

Revision ID: 011_trading_node_last_snapshot
Revises: 010_backtest_reports
Create Date: 2026-12-07

"""
from __future__ import annotations

from typing import Sequence
from typing import Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "011_trading_node_last_snapshot"
down_revision: Union[str, None] = "010_backtest_reports"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "trading_nodes",
        sa.Column("last_snapshot", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
    )
    op.add_column(
        "trading_nodes",
        sa.Column("last_snapshot_at", sa.DateTime(timezone=True), nullable=True),
    )


def downgrade() -> None:
    op.drop_column("trading_nodes", "last_snapshot_at")
    op.drop_column("trading_nodes", "last_snapshot")
