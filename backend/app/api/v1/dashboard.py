"""Deprecated dashboard / strategy control routes (JWT required)."""
from __future__ import annotations

from typing import Any

import redis.asyncio as aioredis
from fastapi import APIRouter
from fastapi import Depends
from fastapi import Header
from fastapi import Query
from fastapi import status
from pydantic import BaseModel
from pydantic import Field
from sqlalchemy.orm import Session
from sqlalchemy.orm import sessionmaker

from app.core.deps import get_async_redis
from app.core.deps import get_current_user
from app.core.deps import get_session_factory
from app.core.errors import AppError
from app.db.models.user import User
from app.schemas.common import DashboardStatusResponse
from app.schemas.common import ErrorEnvelope
from app.schemas.common import NODE_ACTION_ERROR_RESPONSES
from app.schemas.common import NODE_DEPLOY_ERROR_RESPONSES
from app.schemas.node import DeployNodeRequest
from app.schemas.node import NodeActionResponse
from app.schemas.node import NodeDeployResponse
from app.schemas.node import NodeListResponse
from app.schemas.node import NodeSnapshotResponse
from app.schemas.observe import TradeOverviewResponse
from app.schemas.observe import TraderListResponse
from app.schemas.strategy import StrategyGrantAccessRequest
from app.schemas.strategy import StrategyGrantAccessResponse
from app.schemas.strategy import StrategyListResponse
from app.schemas.strategy import StrategyRegisterRequest
from app.schemas.strategy import StrategyResponse
from app.services.dashboard_service import DashboardService

router = APIRouter(
    prefix="/dashboard",
    tags=["dashboard"],
    dependencies=[Depends(get_current_user)],
)


class NodeActionRequest(BaseModel):
    node_id: str = Field(..., examples=["tn-abc123"])


class NodeSnapshotRequest(BaseModel):
    """Identify the trading node by node_id or Docker container name."""

    node_id: str | None = Field(default=None, examples=["tn-abc123"])
    container_name: str | None = Field(default=None, examples=["conductor-tn-abc123"])
    node: str | None = Field(
        default=None,
        description="Alias for either node_id or container_name",
        examples=["tn-abc123"],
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
    deprecated=True,
    summary="Dashboard / Redis status",
    description="Check Redis connectivity; user_id is the authenticated username.",
    response_model=DashboardStatusResponse,
)
async def dashboard_status(
    current_user: User = Depends(get_current_user),
    session_factory: sessionmaker[Session] = Depends(get_session_factory),
    redis_client: aioredis.Redis = Depends(get_async_redis),
) -> dict[str, Any]:
    return await _service(current_user, session_factory, redis_client).conductor_status()


@router.get(
    "/strategies",
    deprecated=True,
    summary="List available strategies",
    description=(
        "Strategies the user can deploy: global (SYSTEM), owned, or shared via strategy_access."
    ),
    response_model=StrategyListResponse,
)
async def get_strategies(
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
    current_user: User = Depends(get_current_user),
    session_factory: sessionmaker[Session] = Depends(get_session_factory),
    redis_client: aioredis.Redis = Depends(get_async_redis),
) -> dict[str, Any]:
    return await _service(current_user, session_factory, redis_client).list_strategies(
        limit=limit,
        offset=offset,
    )


@router.post(
    "/strategies/register",
    deprecated=True,
    status_code=status.HTTP_201_CREATED,
    summary="Register a strategy artifact",
    description=(
        "Provide either `filename` (local `strategies/` shorthand) or "
        "`source_url` + `source_path` (local://, s3://, or gs://). "
        "Full URI is source_url/source_path. ADMIN → SYSTEM/global; USER → owned."
    ),
    response_model=StrategyResponse,
    responses={
        409: {"model": ErrorEnvelope, "description": "Strategy slug already registered"},
    },
)
async def register_strategy(
    payload: StrategyRegisterRequest,
    current_user: User = Depends(get_current_user),
    session_factory: sessionmaker[Session] = Depends(get_session_factory),
    redis_client: aioredis.Redis = Depends(get_async_redis),
) -> dict[str, Any]:
    return await _service(current_user, session_factory, redis_client).register_strategy(
        filename=payload.filename,
        source_url=payload.source_url,
        source_path=payload.source_path,
    )


@router.post(
    "/strategies/{slug}/access",
    deprecated=True,
    status_code=status.HTTP_201_CREATED,
    summary="Grant another user access to your strategy",
    response_model=StrategyGrantAccessResponse,
)
async def grant_strategy_access(
    slug: str,
    payload: StrategyGrantAccessRequest,
    current_user: User = Depends(get_current_user),
    session_factory: sessionmaker[Session] = Depends(get_session_factory),
    redis_client: aioredis.Redis = Depends(get_async_redis),
) -> dict[str, Any]:
    return await _service(
        current_user,
        session_factory,
        redis_client,
    ).grant_strategy_access(
        slug,
        payload.username,
    )


@router.get(
    "/nodes",
    deprecated=True,
    summary="List trading nodes",
    description=(
        "List nodes owned by the authenticated user. "
        "Includes stopped nodes (they still count toward trading_nodes quota)."
    ),
    response_model=NodeListResponse,
)
async def get_nodes(
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
    broker: str | None = Query(default=None),
    status_filter: str | None = Query(default=None, alias="status"),
    current_user: User = Depends(get_current_user),
    session_factory: sessionmaker[Session] = Depends(get_session_factory),
    redis_client: aioredis.Redis = Depends(get_async_redis),
) -> dict[str, Any]:
    return await _service(current_user, session_factory, redis_client).list_nodes(
        limit=limit,
        offset=offset,
        broker=broker,
        status_filter=status_filter,
    )


@router.post(
    "/deploy",
    deprecated=True,
    status_code=status.HTTP_201_CREATED,
    summary="Deploy a strategy",
    description=(
        "Deploy a trading node with the selected strategy and trading mode "
        "(using an owned broker_profile_id or server .env Bybit fallback). "
        "Strategy starts STOPPED — call /run next. "
        "Fails if the user already has trading_nodes slots in use "
        "(stopped nodes still count; delete to free a slot)."
    ),
    response_model=NodeDeployResponse,
    responses={
        **NODE_DEPLOY_ERROR_RESPONSES,
        429: {"model": ErrorEnvelope, "description": "Rate limit exceeded"},
    },
)
async def deploy(
    payload: DeployNodeRequest,
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
    current_user: User = Depends(get_current_user),
    session_factory: sessionmaker[Session] = Depends(get_session_factory),
    redis_client: aioredis.Redis = Depends(get_async_redis),
) -> NodeDeployResponse:
    return await _service(
        current_user,
        session_factory,
        redis_client,
    ).deploy_with_idempotency(
        payload.strategy_id,
        config_overrides=payload.config or None,
        broker_profile_id=payload.broker_profile_id,
        mode=payload.mode,
        request_payload=payload.model_dump(mode="json"),
        idempotency_key=idempotency_key,
        redis_client=redis_client,
    )


@router.post(
    "/nodes/run",
    deprecated=True,
    summary="Start strategy (starts container if stopped)",
    response_model=NodeActionResponse,
    responses=NODE_ACTION_ERROR_RESPONSES,
)
async def run_node(
    payload: NodeActionRequest,
    current_user: User = Depends(get_current_user),
    session_factory: sessionmaker[Session] = Depends(get_session_factory),
    redis_client: aioredis.Redis = Depends(get_async_redis),
) -> NodeActionResponse:
    return NodeActionResponse.from_event(
        await _service(current_user, session_factory, redis_client).node_action(
            "run",
            payload.node_id,
        ),
    )


@router.post(
    "/nodes/stop",
    deprecated=True,
    summary="Stop trading node container/process",
    description="Stops the node but keeps the slot. Use /delete to free quota.",
    response_model=NodeActionResponse,
    responses=NODE_ACTION_ERROR_RESPONSES,
)
async def stop_node(
    payload: NodeActionRequest,
    current_user: User = Depends(get_current_user),
    session_factory: sessionmaker[Session] = Depends(get_session_factory),
    redis_client: aioredis.Redis = Depends(get_async_redis),
) -> NodeActionResponse:
    return NodeActionResponse.from_event(
        await _service(current_user, session_factory, redis_client).node_action(
            "stop",
            payload.node_id,
        ),
    )


@router.post(
    "/nodes/status",
    deprecated=True,
    summary="Node / strategy status",
    response_model=NodeActionResponse,
    responses=NODE_ACTION_ERROR_RESPONSES,
)
async def status_node(
    payload: NodeActionRequest,
    current_user: User = Depends(get_current_user),
    session_factory: sessionmaker[Session] = Depends(get_session_factory),
    redis_client: aioredis.Redis = Depends(get_async_redis),
) -> NodeActionResponse:
    return NodeActionResponse.from_event(
        await _service(current_user, session_factory, redis_client).node_action(
            "status",
            payload.node_id,
        ),
    )


@router.post(
    "/nodes/restart",
    deprecated=True,
    summary="Restart trading node",
    description="Restarts the container/process. Strategy comes back STOPPED.",
    response_model=NodeActionResponse,
    responses=NODE_ACTION_ERROR_RESPONSES,
)
async def restart_node(
    payload: NodeActionRequest,
    current_user: User = Depends(get_current_user),
    session_factory: sessionmaker[Session] = Depends(get_session_factory),
    redis_client: aioredis.Redis = Depends(get_async_redis),
) -> NodeActionResponse:
    return NodeActionResponse.from_event(
        await _service(current_user, session_factory, redis_client).node_action(
            "restart",
            payload.node_id,
        ),
    )


@router.post(
    "/nodes/delete",
    deprecated=True,
    summary="Delete trading node",
    description="Destroys the container/process and frees a trading_nodes slot.",
    response_model=NodeActionResponse,
    responses=NODE_ACTION_ERROR_RESPONSES,
)
async def delete_node(
    payload: NodeActionRequest,
    current_user: User = Depends(get_current_user),
    session_factory: sessionmaker[Session] = Depends(get_session_factory),
    redis_client: aioredis.Redis = Depends(get_async_redis),
) -> NodeActionResponse:
    return NodeActionResponse.from_event(
        await _service(current_user, session_factory, redis_client).node_action(
            "delete",
            payload.node_id,
        ),
    )


@router.post(
    "/nodes/halt",
    deprecated=True,
    summary="Halt strategy only (node stays running)",
    response_model=NodeActionResponse,
    responses=NODE_ACTION_ERROR_RESPONSES,
)
async def halt_node(
    payload: NodeActionRequest,
    current_user: User = Depends(get_current_user),
    session_factory: sessionmaker[Session] = Depends(get_session_factory),
    redis_client: aioredis.Redis = Depends(get_async_redis),
) -> NodeActionResponse:
    return NodeActionResponse.from_event(
        await _service(current_user, session_factory, redis_client).node_action(
            "halt",
            payload.node_id,
        ),
    )


@router.get(
    "/traders",
    deprecated=True,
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
    deprecated=True,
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
        side=side,
        status_filter=status_filter,
    )


@router.post(
    "/nodes/snapshot",
    deprecated=True,
    summary="Full Nautilus node snapshot",
    description=(
        "On-demand observe snapshot for one trading node: positions, orders, fills, "
        "balances, portfolio stats, subscriptions, instruments, strategy state, "
        "indicators, risk, logs, errors, and health. "
        "Provide `node_id`, `container_name`, or `node` (either). "
        "Queries the trading node directly when running; if stopped/unreachable, "
        "returns an offline snapshot from the database (reachable=false)."
    ),
    response_model=NodeSnapshotResponse,
    responses={
        404: {"model": ErrorEnvelope, "description": "Node not found"},
        502: {"model": ErrorEnvelope, "description": "Trading node error"},
    },
)
async def snapshot_node(
    payload: NodeSnapshotRequest,
    current_user: User = Depends(get_current_user),
    session_factory: sessionmaker[Session] = Depends(get_session_factory),
    redis_client: aioredis.Redis = Depends(get_async_redis),
) -> dict[str, Any]:
    ref = payload.node_id or payload.container_name or payload.node
    if not ref:
        raise AppError(
            getattr(status, "HTTP_422_UNPROCESSABLE_CONTENT", 422),
            "Provide node_id, container_name, or node",
            "validation_error",
        )
    return await _service(current_user, session_factory, redis_client).get_node_snapshot(
        ref,
    )
