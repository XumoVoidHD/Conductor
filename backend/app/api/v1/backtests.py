"""RESTful historical backtest job routes (JWT required)."""
from __future__ import annotations

from typing import Any
import uuid

from fastapi import APIRouter
from fastapi import Depends
from fastapi import Query
from fastapi import status
from sqlalchemy.orm import Session
from sqlalchemy.orm import sessionmaker

from app.core.deps import get_current_user
from app.core.deps import get_session_factory
from app.db.models.user import User
from app.schemas.backtest import BacktestCreateRequest
from app.schemas.backtest import BacktestJobResponse
from app.schemas.backtest import BacktestListResponse
from app.schemas.backtest import BacktestReportResponse
from app.schemas.common import ErrorEnvelope
from app.services.backtest_service import BacktestService

router = APIRouter(
    prefix="/backtests",
    tags=["backtests"],
    dependencies=[Depends(get_current_user)],
)


def _service(
    current_user: User,
    session_factory: sessionmaker[Session],
) -> BacktestService:
    return BacktestService(current_user, session_factory=session_factory)


@router.get(
    "",
    summary="List backtest jobs",
    description="List historical backtest jobs owned by the authenticated user.",
    response_model=BacktestListResponse,
    responses={
        400: {"model": ErrorEnvelope, "description": "Invalid pagination parameters"},
    },
)
async def list_backtests(
    limit: int = Query(50, ge=1, le=200),
    offset: int | None = Query(None, ge=0),
    cursor: str | None = Query(
        None,
        description="Opaque keyset cursor returned as next_cursor by a previous page (mutually exclusive with offset).",
    ),
    current_user: User = Depends(get_current_user),
    session_factory: sessionmaker[Session] = Depends(get_session_factory),
) -> dict[str, Any]:
    return await _service(current_user, session_factory).list_backtests(
        limit=limit,
        offset=offset,
        cursor=cursor,
    )


@router.post(
    "",
    status_code=status.HTTP_201_CREATED,
    summary="Run a historical backtest",
    description=(
        "Validate strategy access and execute a deterministic historical backtest "
        "job for the authenticated user."
    ),
    response_model=BacktestJobResponse,
    responses={
        400: {"model": ErrorEnvelope, "description": "Invalid backtest request"},
        404: {"model": ErrorEnvelope, "description": "Unknown or inaccessible strategy"},
    },
)
async def create_backtest(
    payload: BacktestCreateRequest,
    current_user: User = Depends(get_current_user),
    session_factory: sessionmaker[Session] = Depends(get_session_factory),
) -> BacktestJobResponse:
    return await _service(current_user, session_factory).create_backtest(payload)


@router.get(
    "/{job_id}",
    summary="Get backtest job",
    description="Return a single backtest job owned by the authenticated user.",
    response_model=BacktestJobResponse,
    responses={
        404: {"model": ErrorEnvelope, "description": "Backtest job not found"},
    },
)
async def get_backtest(
    job_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    session_factory: sessionmaker[Session] = Depends(get_session_factory),
) -> BacktestJobResponse:
    return await _service(current_user, session_factory).get_backtest(job_id)


@router.get(
    "/{job_id}/report",
    summary="Get backtest QuantStats report and trades",
    description="Return the full QuantStats tearsheet, metrics, equity curve, trades, and order fills for a backtest job owned by the authenticated user.",
    response_model=BacktestReportResponse,
    responses={
        404: {"model": ErrorEnvelope, "description": "Backtest job not found"},
    },
)
async def get_backtest_report(
    job_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    session_factory: sessionmaker[Session] = Depends(get_session_factory),
) -> BacktestReportResponse:
    return await _service(current_user, session_factory).get_backtest_report(job_id)
