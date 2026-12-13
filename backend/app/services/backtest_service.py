"""Business logic for per-user historical backtest jobs."""

from __future__ import annotations

import uuid
from typing import Any

from sqlalchemy import or_
from sqlalchemy import select
from sqlalchemy.orm import Session
from sqlalchemy.orm import sessionmaker

from app.core.database import SessionLocal
from app.core.database import run_db
from app.core.errors import BadRequestError
from app.core.errors import NotFoundError
from app.core.logging import get_logger
from app.core.pagination import encode_cursor
from app.core.pagination import validate_pagination_params
from app.db.models.strategy import DB_STRATEGY_SOURCE_URL
from app.db.models.strategy import Strategy
from app.db.models.strategy import StrategyAccess
from app.db.models.user import User
from app.repositories.backtest_repository import BacktestRepository
from app.repositories.strategy_repository import StrategyRepository
from app.schemas.backtest import BacktestCreateRequest
from app.schemas.backtest import BacktestJobResponse
from app.schemas.backtest import BacktestReportResponse

from app.services.strategy_config import resolve_strategy_config
from app.services.strategy_validator import ensure_valid_strategy_source

logger = get_logger(__name__)


def _find_accessible_strategy(
    db: Session,
    user_id: uuid.UUID,
    strategy_ref: str,
) -> Strategy | None:
    strategy = StrategyRepository(db).get_accessible_by_slug(user_id, strategy_ref)
    if strategy is not None:
        return strategy
    try:
        strategy_uuid = uuid.UUID(strategy_ref)
    except ValueError:
        return None

    shared_ids = select(StrategyAccess.strategy_id).where(
        StrategyAccess.user_id == user_id,
    )
    stmt = select(Strategy).where(
        Strategy.id == strategy_uuid,
        or_(
            Strategy.is_global.is_(True),
            Strategy.created_by_user_id == user_id,
            Strategy.id.in_(shared_ids),
        ),
    )
    return db.scalars(stmt).first()


class BacktestService:
    """Manages per-user backtest job creation and retrieval."""

    def __init__(
        self,
        user: User,
        *,
        session_factory: sessionmaker[Session] = SessionLocal,
    ) -> None:
        self._user_pk = user.id
        self._user_id = user.username
        self._session_factory = session_factory

    async def list_backtests(
        self,
        *,
        limit: int = 50,
        offset: int | None = None,
        cursor: str | None = None,
    ) -> dict[str, Any]:
        decoded_cursor = validate_pagination_params(cursor=cursor, offset=offset)
        effective_offset = offset or 0

        def _load(db: Session) -> tuple[list[BacktestJobResponse], int, bool, str | None]:
            repo = BacktestRepository(db)
            rows, total, has_more = repo.list_page_for_user(
                self._user_pk,
                limit=limit,
                offset=effective_offset,
                cursor=decoded_cursor,
            )
            report_ids = repo.report_ids_for_jobs([row.id for row in rows])
            page = [
                BacktestJobResponse.from_model(row, has_report=row.id in report_ids)
                for row in rows
            ]
            next_cursor = (
                encode_cursor(rows[-1].created_at, rows[-1].id)
                if has_more and rows
                else None
            )
            return page, total, has_more, next_cursor

        page, total, has_more, next_cursor = await run_db(self._session_factory, _load)
        return {
            "status": "ok",
            "message": f"{total} backtest(s)",
            "backtests": page,
            "items": page,
            "total": total,
            "limit": limit,
            "offset": effective_offset,
            "has_more": has_more,
            "next_cursor": next_cursor,
        }

    async def create_backtest(
        self,
        payload: BacktestCreateRequest,
    ) -> BacktestJobResponse:
        def _create(db: Session) -> BacktestJobResponse:
            strategy = _find_accessible_strategy(db, self._user_pk, payload.strategy_id)
            if strategy is None:
                raise NotFoundError(
                    f"Unknown or inaccessible strategy '{payload.strategy_id}'.",
                )

            strategy_source_code: str | None = None
            if strategy.source_url == DB_STRATEGY_SOURCE_URL:
                if not strategy.source_code:
                    raise BadRequestError(
                        f"Database strategy '{strategy.slug}' is missing source code."
                    )
                ensure_valid_strategy_source(strategy.source_code, strategy.slug)
                strategy_source_code = strategy.source_code

            merged_config = resolve_strategy_config(strategy, payload.config)

            row = BacktestRepository(db).create(
                user_id=self._user_pk,
                strategy_id=strategy.id,
                strategy_slug=strategy.slug,
                strategy_name=strategy.name,
                symbol=payload.symbol,
                timeframe=payload.timeframe,
                start_date=payload.start_date,
                end_date=payload.end_date,
                initial_balance=payload.initial_balance,
                config=merged_config,
                strategy_source_code=strategy_source_code,
                status="queued",
                result_summary=None,
                error_message=None,
                completed_at=None,
            )
            return BacktestJobResponse.from_model(row)

        job = await run_db(self._session_factory, _create)
        logger.info(
            "Created backtest job id=%s strategy=%s symbol=%s timeframe=%s user=%s",
            job.id,
            job.strategy_slug,
            job.symbol,
            job.timeframe,
            self._user_id,
        )
        return job

    async def get_backtest(self, job_id: uuid.UUID) -> BacktestJobResponse:
        def _load(db: Session) -> BacktestJobResponse:
            repo = BacktestRepository(db)
            row = repo.get_owned(self._user_pk, job_id)
            if row is None:
                raise NotFoundError(f"Backtest job '{job_id}' not found.")
            has_report = row.id in repo.report_ids_for_jobs([row.id])
            return BacktestJobResponse.from_model(row, has_report=has_report)

        return await run_db(self._session_factory, _load)

    async def get_backtest_report(self, job_id: uuid.UUID) -> BacktestReportResponse:
        def _load(db: Session) -> BacktestReportResponse:
            repo = BacktestRepository(db)
            row = repo.get_owned(self._user_pk, job_id)
            if row is None:
                raise NotFoundError(f"Backtest job '{job_id}' not found.")
            report = repo.get_report(row.id)
            job_resp = BacktestJobResponse.from_model(
                row, has_report=report is not None
            )
            if report is None:
                return BacktestReportResponse(job=job_resp, has_report=False)
            return BacktestReportResponse(
                job=job_resp,
                has_report=True,
                quantstats_html=report.quantstats_html,
                metrics=dict(report.metrics or {}),
                equity_curve=list(report.equity_curve or []),
                trades=list(report.trades or []),
                fills=list(report.fills or []),
                report_error=report.report_error,
                created_at=report.created_at.isoformat() if report.created_at else None,
            )

        return await run_db(self._session_factory, _load)
