"""Add account_equity_snapshots table for durable multi-tenant equity curves."""
from __future__ import annotations

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "017_account_equity_snapshots"
down_revision: Union[str, None] = "016_standard_strategies"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "account_equity_snapshots",
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("user_id", sa.UUID(), nullable=False),
        sa.Column(
            "trading_mode",
            sa.String(length=32),
            nullable=False,
            server_default="paper",
        ),
        sa.Column(
            "currency",
            sa.String(length=16),
            nullable=False,
            server_default="USD",
        ),
        sa.Column("equity", sa.Float(), nullable=False),
        sa.Column("balance", sa.Float(), nullable=False),
        sa.Column("realized_pnl", sa.Float(), nullable=False, server_default="0"),
        sa.Column("unrealized_pnl", sa.Float(), nullable=False, server_default="0"),
        sa.Column("open_positions", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("running_nodes", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("total_nodes", sa.Integer(), nullable=False, server_default="0"),
        sa.Column(
            "breakdown",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
            server_default=sa.text("'{}'::jsonb"),
        ),
        sa.Column(
            "captured_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_account_equity_snapshots_user_id",
        "account_equity_snapshots",
        ["user_id"],
    )
    op.create_index(
        "ix_account_equity_snapshots_captured_at",
        "account_equity_snapshots",
        ["captured_at"],
    )
    op.create_index(
        "ix_account_equity_user_mode_ts",
        "account_equity_snapshots",
        ["user_id", "trading_mode", "captured_at"],
    )


def downgrade() -> None:
    op.drop_index("ix_account_equity_user_mode_ts", table_name="account_equity_snapshots")
    op.drop_index("ix_account_equity_snapshots_captured_at", table_name="account_equity_snapshots")
    op.drop_index("ix_account_equity_snapshots_user_id", table_name="account_equity_snapshots")
    op.drop_table("account_equity_snapshots")
