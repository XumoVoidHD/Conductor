"""Increase ADMIN users' trading_nodes quota to 5 while keeping USER default at 2."""
from __future__ import annotations

from typing import Sequence, Union

from alembic import op

revision: str = "014_admin_trading_nodes_5"
down_revision: Union[str, None] = "013_db_strategies_and_drafts"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.execute(
        "UPDATE users SET trading_nodes = 5 WHERE role = 'ADMIN' AND trading_nodes < 5"
    )


def downgrade() -> None:
    pass
