"""Persistence for durable per-user account equity curve snapshots."""
from __future__ import annotations

from datetime import datetime
from datetime import timezone
import math
from typing import Any
import uuid

from sqlalchemy import delete
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models.account_equity_snapshot import AccountEquitySnapshot
from app.services.node_snapshot_helpers import sanitize_json_value


def _finite(value: float | int | None, default: float = 0.0) -> float:
    if value is None:
        return default
    num = float(value)
    return num if math.isfinite(num) else default


class EquitySnapshotRepository:
    def __init__(self, db: Session) -> None:
        self._db = db

    def record(
        self,
        *,
        user_id: uuid.UUID,
        trading_mode: str,
        currency: str,
        equity: float,
        balance: float,
        realized_pnl: float = 0.0,
        unrealized_pnl: float = 0.0,
        open_positions: int = 0,
        running_nodes: int = 0,
        total_nodes: int = 0,
        breakdown: dict[str, Any] | None = None,
        captured_at: datetime | None = None,
    ) -> AccountEquitySnapshot:
        row = AccountEquitySnapshot(
            user_id=user_id,
            trading_mode=trading_mode,
            currency=(currency or "USD")[:16],
            equity=_finite(equity),
            balance=_finite(balance),
            realized_pnl=_finite(realized_pnl),
            unrealized_pnl=_finite(unrealized_pnl),
            open_positions=max(0, int(open_positions)),
            running_nodes=max(0, int(running_nodes)),
            total_nodes=max(0, int(total_nodes)),
            breakdown=sanitize_json_value(breakdown or {}),
            captured_at=captured_at or datetime.now(timezone.utc),
        )
        self._db.add(row)
        self._db.commit()
        self._db.refresh(row)
        return row

    def get_latest(
        self,
        user_id: uuid.UUID,
        trading_mode: str,
    ) -> AccountEquitySnapshot | None:
        stmt = (
            select(AccountEquitySnapshot)
            .where(
                AccountEquitySnapshot.user_id == user_id,
                AccountEquitySnapshot.trading_mode == trading_mode,
            )
            .order_by(AccountEquitySnapshot.captured_at.desc())
            .limit(1)
        )
        return self._db.scalar(stmt)

    def list_series(
        self,
        user_id: uuid.UUID,
        *,
        trading_mode: str | None = None,
        since: datetime | None = None,
        limit: int = 5000,
    ) -> list[AccountEquitySnapshot]:
        stmt = select(AccountEquitySnapshot).where(
            AccountEquitySnapshot.user_id == user_id,
        )
        if trading_mode and trading_mode != "all":
            stmt = stmt.where(AccountEquitySnapshot.trading_mode == trading_mode)
        if since is not None:
            stmt = stmt.where(AccountEquitySnapshot.captured_at >= since)
        stmt = stmt.order_by(AccountEquitySnapshot.captured_at.asc()).limit(limit)
        return list(self._db.scalars(stmt).all())

    def prune_older_than(self, cutoff: datetime) -> int:
        stmt = delete(AccountEquitySnapshot).where(
            AccountEquitySnapshot.captured_at < cutoff,
        )
        result = self._db.execute(stmt)
        self._db.commit()
        return int(result.rowcount or 0)
