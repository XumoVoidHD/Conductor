"""Observe & control-plane status routes (JWT required)."""
from __future__ import annotations

from typing import Any
from typing import Literal

import redis.asyncio as aioredis
from fastapi import APIRouter
from fastapi import Depends
from fastapi import Query
from sqlalchemy.orm import Session
from sqlalchemy.orm import sessionmaker

from app.core.deps import get_async_redis
from app.core.deps import get_current_user
from app.core.deps import get_session_factory
from app.db.models.user import User
from app.schemas.common import DashboardStatusResponse
from app.schemas.observe import AccountOverviewResponse
from app.schemas.observe import TradeOverviewResponse
from app.schemas.observe import TraderListResponse
from app.services.node_service import NodeService
from app.services.observe_service import ObserveService

router = APIRouter(
    tags=["observe"],
    dependencies=[Depends(get_current_user)],
)


def _node_service(
    current_user: User,
    session_factory: sessionmaker[Session],
    redis_client: aioredis.Redis,
) -> NodeService:
    return NodeService(
        current_user,
        session_factory=session_factory,
        redis_client=redis_client,
    )


def _service(
    current_user: User,
    session_factory: sessionmaker[Session],
    redis_client: aioredis.Redis,
) -> ObserveService:
    return ObserveService(
        current_user,
        session_factory=session_factory,
        redis_client=redis_client,
    )


@router.get(
    "/status",
    summary="Control-plane / Redis status",
    description="Check Redis connectivity; user_id is the authenticated username.",
    response_model=DashboardStatusResponse,
)
async def observe_status(
    current_user: User = Depends(get_current_user),
    session_factory: sessionmaker[Session] = Depends(get_session_factory),
    redis_client: aioredis.Redis = Depends(get_async_redis),
) -> dict[str, Any]:
    return await _node_service(current_user, session_factory, redis_client).conductor_status()


@router.get(
    "/traders",
    summary="List trader summaries for your nodes",
    description=(
        "Phase-1 observe: one lightweight summary per active trading node "
        "(trader_id, strategy state, open positions/orders, reachable). "
        "Queries nodes directly over TCP (summary, with snapshot fallback). "
        "Returns offline stubs for unreachable nodes. Filter client-side."
    ),
    response_model=TraderListResponse,
)
async def list_traders(
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
    node_id: str | None = Query(default=None),
    broker: str | None = Query(default=None),
    current_user: User = Depends(get_current_user),
    session_factory: sessionmaker[Session] = Depends(get_session_factory),
    redis_client: aioredis.Redis = Depends(get_async_redis),
) -> dict[str, Any]:
    return await _service(current_user, session_factory, redis_client).list_traders(
        limit=limit,
        offset=offset,
        node_id=node_id,
        broker=broker,
    )


@router.get(
    "/trades",
    summary="List positions, orders, and fills across your nodes",
    description=(
        "Queries each active trading node via TCP snapshot and returns flattened "
        "open positions, open/inflight orders, and fills with node/strategy context. "
        "Unreachable nodes contribute no rows. Supports pagination and filtering by "
        "node_id, broker, side, and status."
    ),
    response_model=TradeOverviewResponse,
)
async def list_trades(
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
    node_id: str | None = Query(default=None),
    broker: str | None = Query(default=None),
    instrument: str | None = Query(default=None),
    side: str | None = Query(default=None),
    status_filter: str | None = Query(default=None, alias="status"),
    current_user: User = Depends(get_current_user),
    session_factory: sessionmaker[Session] = Depends(get_session_factory),
    redis_client: aioredis.Redis = Depends(get_async_redis),
) -> dict[str, Any]:
    return await _service(current_user, session_factory, redis_client).list_trades(
        limit=limit,
        offset=offset,
        node_id=node_id,
        broker=broker,
        instrument=instrument,
        side=side,
        status_filter=status_filter,
    )


@router.get(
    "/overview",
    summary="Account-wide overview, KPIs, and equity curve",
    description=(
        "Aggregate deduplicated balances, positions, PnL, running strategy fleet, "
        "and durable historical equity curve across all trading nodes owned by "
        "the authenticated user."
    ),
    response_model=AccountOverviewResponse,
)
async def get_account_overview(
    mode: Literal["all", "paper", "live"] = Query(default="all"),
    time_range: Literal["1h", "24h", "7d", "30d", "all"] = Query(
        default="24h",
        alias="range",
    ),
    current_user: User = Depends(get_current_user),
    session_factory: sessionmaker[Session] = Depends(get_session_factory),
    redis_client: aioredis.Redis = Depends(get_async_redis),
) -> dict[str, Any]:
    return await _service(
        current_user,
        session_factory,
        redis_client,
    ).get_account_overview(mode=mode, time_range=time_range)
