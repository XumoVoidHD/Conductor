"""Observe & control-plane status routes (JWT required)."""
from __future__ import annotations

from typing import Any

import redis.asyncio as aioredis
from fastapi import APIRouter
from fastapi import Depends
from sqlalchemy.orm import Session
from sqlalchemy.orm import sessionmaker

from app.core.deps import get_async_redis
from app.core.deps import get_current_user
from app.core.deps import get_session_factory
from app.db.models.user import User
from app.schemas.common import DashboardStatusResponse
from app.schemas.observe import TradeOverviewResponse
from app.schemas.observe import TraderListResponse
from app.services.dashboard_service import DashboardService

router = APIRouter(
    tags=["observe"],
    dependencies=[Depends(get_current_user)],
)


def _service(
    current_user: User,
    session_factory: sessionmaker[Session],
    redis_client: aioredis.Redis,
) -> DashboardService:
    return DashboardService(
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
    return await _service(current_user, session_factory, redis_client).conductor_status()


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
    current_user: User = Depends(get_current_user),
    session_factory: sessionmaker[Session] = Depends(get_session_factory),
    redis_client: aioredis.Redis = Depends(get_async_redis),
) -> dict[str, Any]:
    return await _service(current_user, session_factory, redis_client).list_traders()


@router.get(
    "/trades",
    summary="List positions, orders, and fills across your nodes",
    description=(
        "Queries each active trading node via TCP snapshot and returns flattened "
        "open positions, open/inflight orders, and fills with node/strategy context. "
        "Unreachable nodes contribute no rows. Filter client-side by node or broker."
    ),
    response_model=TradeOverviewResponse,
)
async def list_trades(
    current_user: User = Depends(get_current_user),
    session_factory: sessionmaker[Session] = Depends(get_session_factory),
    redis_client: aioredis.Redis = Depends(get_async_redis),
) -> dict[str, Any]:
    return await _service(current_user, session_factory, redis_client).list_trades()
