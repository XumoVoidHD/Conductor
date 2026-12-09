"""Add is_readonly flag to strategies and lock bundled default strategies."""
from __future__ import annotations

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "015_strategy_is_readonly"
down_revision: Union[str, None] = "014_admin_trading_nodes_5"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "strategies",
        sa.Column(
            "is_readonly",
            sa.Boolean(),
            nullable=False,
            server_default="false",
        ),
    )
    op.execute(
        "UPDATE strategies "
        "SET is_readonly = true, allow_source_view = true "
        "WHERE source_url = 'local://strategies'"
    )


def downgrade() -> None:
    op.drop_column("strategies", "is_readonly")
