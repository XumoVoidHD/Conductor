"""Add Postgres strategy storage columns and strategy_drafts table."""
from __future__ import annotations

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "013_db_strategies_and_drafts"
down_revision: Union[str, None] = "012_strategy_config_schema"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("strategies", sa.Column("source_code", sa.Text(), nullable=True))
    op.add_column(
        "strategies",
        sa.Column("version", sa.Integer(), nullable=False, server_default="1"),
    )
    op.add_column(
        "strategies",
        sa.Column("allow_source_view", sa.Boolean(), nullable=False, server_default="false"),
    )
    op.add_column(
        "backtest_jobs",
        sa.Column("strategy_source_code", sa.Text(), nullable=True),
    )
    op.create_table(
        "strategy_drafts",
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("user_id", sa.UUID(), nullable=False),
        sa.Column(
            "name",
            sa.String(length=128),
            nullable=False,
            server_default="Untitled Strategy",
        ),
        sa.Column("slug", sa.String(length=64), nullable=True),
        sa.Column("source_code", sa.Text(), nullable=False, server_default=""),
        sa.Column(
            "messages",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
            server_default=sa.text("'[]'::jsonb"),
        ),
        sa.Column("published_strategy_id", sa.UUID(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(
            ["published_strategy_id"],
            ["strategies.id"],
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_strategy_drafts_user_id", "strategy_drafts", ["user_id"])
    op.create_index(
        "ix_strategy_drafts_published_strategy_id",
        "strategy_drafts",
        ["published_strategy_id"],
    )


def downgrade() -> None:
    op.drop_index("ix_strategy_drafts_published_strategy_id", table_name="strategy_drafts")
    op.drop_index("ix_strategy_drafts_user_id", table_name="strategy_drafts")
    op.drop_table("strategy_drafts")
    op.drop_column("backtest_jobs", "strategy_source_code")
    op.drop_column("strategies", "allow_source_view")
    op.drop_column("strategies", "version")
    op.drop_column("strategies", "source_code")
