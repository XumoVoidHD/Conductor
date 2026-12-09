"""Persistence for backtest_jobs rows."""
from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models.backtest_job import BacktestJob
from app.db.models.backtest_report import BacktestReport


class BacktestRepository:
    """Repository for per-user historical backtest job records."""

    def __init__(self, db: Session) -> None:
        self._db = db

    def list_for_user(self, user_id: uuid.UUID) -> list[BacktestJob]:
        stmt = (
            select(BacktestJob)
            .where(BacktestJob.user_id == user_id)
            .order_by(BacktestJob.created_at.desc())
        )
        return list(self._db.scalars(stmt).all())

    def get_owned(
        self,
        user_id: uuid.UUID,
        job_id: uuid.UUID,
    ) -> BacktestJob | None:
        stmt = select(BacktestJob).where(
            BacktestJob.id == job_id,
            BacktestJob.user_id == user_id,
        )
        return self._db.scalar(stmt)

    def report_ids_for_jobs(self, job_ids: list[uuid.UUID]) -> set[uuid.UUID]:
        if not job_ids:
            return set()
        stmt = select(BacktestReport.job_id).where(BacktestReport.job_id.in_(job_ids))
        return set(self._db.scalars(stmt).all())

    def get_report(self, job_id: uuid.UUID) -> BacktestReport | None:
        return self._db.get(BacktestReport, job_id)

    def create(
        self,
        *,
        user_id: uuid.UUID,
        strategy_id: uuid.UUID | None,
        strategy_slug: str,
        strategy_name: str,
        symbol: str,
        timeframe: str,
        start_date: datetime,
        end_date: datetime,
        initial_balance: float,
        config: dict[str, Any] | None = None,
        strategy_source_code: str | None = None,
        status: str = "queued",
        result_summary: dict[str, Any] | None = None,
        error_message: str | None = None,
        completed_at: datetime | None = None,
    ) -> BacktestJob:
        row = BacktestJob(
            user_id=user_id,
            strategy_id=strategy_id,
            strategy_slug=strategy_slug,
            strategy_name=strategy_name,
            symbol=symbol,
            timeframe=timeframe,
            start_date=start_date,
            end_date=end_date,
            initial_balance=initial_balance,
            config=dict(config or {}),
            strategy_source_code=strategy_source_code,
            status=status,
            result_summary=result_summary,
            error_message=error_message,
            completed_at=completed_at,
        )
        self._db.add(row)
        self._db.commit()
        self._db.refresh(row)
        return row
