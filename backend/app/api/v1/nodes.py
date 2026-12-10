"""RESTful trading node control routes (JWT required)."""
from __future__ import annotations

from typing import Any

import redis.asyncio as aioredis
from fastapi import APIRouter
from fastapi import Depends
from fastapi import Header
from fastapi import Query
from fastapi import status
from sqlalchemy.orm import Session
from sqlalchemy.orm import sessionmaker

from app.core.deps import get_async_redis
from app.core.deps import get_current_user
from app.core.deps import get_session_factory
from app.db.models.user import User
from app.schemas.common import ErrorEnvelope
from app.schemas.common import NODE_ACTION_ERROR_RESPONSES
from app.schemas.common import NODE_DEPLOY_ERROR_RESPONSES
from app.schemas.node import DeployNodeRequest
from app.schemas.node import KillSwitchRequest
from app.schemas.node import KillSwitchResponse
from app.schemas.node import NodeActionResponse
from app.schemas.node import NodeDeployResponse
from app.schemas.node import NodeListResponse
from app.schemas.node import NodeMetricsMapResponse
from app.schemas.node import NodeResourcesResponse
from app.schemas.node import NodeResponse
from app.schemas.node import NodeResultsResponse
from app.schemas.node import NodeSnapshotResponse
from app.schemas.node import ResizeNodeRequest
from app.services.node_service import NodeService
from app.services.observe_service import ObserveService

router = APIRouter(
    prefix="/nodes",
    tags=["nodes"],
    dependencies=[Depends(get_current_user)],
)


def _service(
    current_user: User,
    session_factory: sessionmaker[Session],
    redis_client: aioredis.Redis,
) -> NodeService:
    return NodeService(
        current_user,
        session_factory=session_factory,
        redis_client=redis_client,
    )


def _observe_service(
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
    "",
    summary="List trading nodes",
    description=(
        "List nodes owned by the authenticated user. "
        "Includes stopped nodes (they still count toward trading_nodes quota)."
    ),
    response_model=NodeListResponse,
)
async def list_nodes(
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
    "",
    status_code=status.HTTP_201_CREATED,
    summary="Deploy a trading node",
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
async def deploy_node(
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


@router.get(
    "/metrics",
    summary="List live container resource metrics for trading nodes",
    description=(
        "Return live Docker CPU, memory, and network usage for running trading "
        "nodes owned by the authenticated user. Stopped or unreachable nodes "
        "are omitted gracefully."
    ),
    response_model=NodeMetricsMapResponse,
)
async def list_nodes_metrics(
    current_user: User = Depends(get_current_user),
    session_factory: sessionmaker[Session] = Depends(get_session_factory),
    redis_client: aioredis.Redis = Depends(get_async_redis),
) -> dict[str, Any]:
    return await _observe_service(
        current_user,
        session_factory,
        redis_client,
    ).list_nodes_metrics()


@router.post(
    "/kill-switch",
    summary="Emergency kill switch — close/halt all strategies immediately",
    description=(
        "Concurrently cancels open orders, closes open positions (unless "
        "close_positions=false), and halts all strategies owned by the "
        "authenticated user matching the selected trading mode."
    ),
    response_model=KillSwitchResponse,
)
async def kill_switch_nodes(
    payload: KillSwitchRequest,
    current_user: User = Depends(get_current_user),
    session_factory: sessionmaker[Session] = Depends(get_session_factory),
    redis_client: aioredis.Redis = Depends(get_async_redis),
) -> dict[str, Any]:
    return await _service(
        current_user,
        session_factory,
        redis_client,
    ).kill_switch(
        mode=payload.mode,
        close_positions=payload.close_positions,
        stop_containers=payload.stop_containers,
    )


@router.get(
    "/{node_id}",
    summary="Get trading node details",
    description="Probe live status from Conductor and return node metadata.",
    response_model=NodeResponse,
    responses=NODE_ACTION_ERROR_RESPONSES,
)
async def get_node(
    node_id: str,
    current_user: User = Depends(get_current_user),
    session_factory: sessionmaker[Session] = Depends(get_session_factory),
    redis_client: aioredis.Redis = Depends(get_async_redis),
) -> dict[str, Any]:
    return await _service(current_user, session_factory, redis_client).get_node(node_id)


@router.get(
    "/{node_id}/resources",
    summary="Get trading node container resource limits",
    description=(
        "Return the current CPU, memory, and PIDs limits applied to a trading "
        "node container along with the server-enforced min/max resize bounds."
    ),
    response_model=NodeResourcesResponse,
    responses=NODE_ACTION_ERROR_RESPONSES,
)
async def get_node_resources(
    node_id: str,
    current_user: User = Depends(get_current_user),
    session_factory: sessionmaker[Session] = Depends(get_session_factory),
    redis_client: aioredis.Redis = Depends(get_async_redis),
) -> dict[str, Any]:
    return await _service(
        current_user,
        session_factory,
        redis_client,
    ).get_node_resources(node_id)


@router.patch(
    "/{node_id}/resources",
    summary="Resize trading node container resources",
    description=(
        "Update CPU cores, memory (MB), and PIDs limit on a Docker trading node "
        "container in-place within server-enforced bounds."
    ),
    response_model=NodeResourcesResponse,
    responses={
        **NODE_ACTION_ERROR_RESPONSES,
        400: {"model": ErrorEnvelope, "description": "Requested resource limit out of bounds"},
    },
)
async def resize_node_resources(
    node_id: str,
    payload: ResizeNodeRequest,
    current_user: User = Depends(get_current_user),
    session_factory: sessionmaker[Session] = Depends(get_session_factory),
    redis_client: aioredis.Redis = Depends(get_async_redis),
) -> dict[str, Any]:
    return await _service(
        current_user,
        session_factory,
        redis_client,
    ).resize_node(
        node_id,
        cpu_cores=payload.cpu_cores,
        memory_mb=payload.memory_mb,
        pids_limit=payload.pids_limit,
    )


@router.delete(
    "/{node_id}",
    summary="Delete trading node",
    description="Destroys the container/process and frees a trading_nodes slot.",
    response_model=NodeActionResponse,
    responses=NODE_ACTION_ERROR_RESPONSES,
)
async def delete_node(
    node_id: str,
    current_user: User = Depends(get_current_user),
    session_factory: sessionmaker[Session] = Depends(get_session_factory),
    redis_client: aioredis.Redis = Depends(get_async_redis),
) -> NodeActionResponse:
    return NodeActionResponse.from_event(
        await _service(current_user, session_factory, redis_client).node_action(
            "delete",
            node_id,
        ),
    )


@router.post(
    "/{node_id}/run",
    summary="Start strategy (starts container if stopped)",
    response_model=NodeActionResponse,
    responses=NODE_ACTION_ERROR_RESPONSES,
)
async def run_node(
    node_id: str,
    current_user: User = Depends(get_current_user),
    session_factory: sessionmaker[Session] = Depends(get_session_factory),
    redis_client: aioredis.Redis = Depends(get_async_redis),
) -> NodeActionResponse:
    return NodeActionResponse.from_event(
        await _service(current_user, session_factory, redis_client).node_action(
            "run",
            node_id,
        ),
    )


@router.post(
    "/{node_id}/stop",
    summary="Stop trading node container/process",
    description="Stops the node but keeps the slot. Delete the node to free quota.",
    response_model=NodeActionResponse,
    responses=NODE_ACTION_ERROR_RESPONSES,
)
async def stop_node(
    node_id: str,
    current_user: User = Depends(get_current_user),
    session_factory: sessionmaker[Session] = Depends(get_session_factory),
    redis_client: aioredis.Redis = Depends(get_async_redis),
) -> NodeActionResponse:
    return NodeActionResponse.from_event(
        await _service(current_user, session_factory, redis_client).node_action(
            "stop",
            node_id,
        ),
    )


@router.post(
    "/{node_id}/restart",
    summary="Restart trading node",
    description="Restarts the container/process. Strategy comes back STOPPED.",
    response_model=NodeActionResponse,
    responses=NODE_ACTION_ERROR_RESPONSES,
)
async def restart_node(
    node_id: str,
    current_user: User = Depends(get_current_user),
    session_factory: sessionmaker[Session] = Depends(get_session_factory),
    redis_client: aioredis.Redis = Depends(get_async_redis),
) -> NodeActionResponse:
    return NodeActionResponse.from_event(
        await _service(current_user, session_factory, redis_client).node_action(
            "restart",
            node_id,
        ),
    )


@router.post(
    "/{node_id}/halt",
    summary="Halt strategy only (node stays running)",
    response_model=NodeActionResponse,
    responses=NODE_ACTION_ERROR_RESPONSES,
)
async def halt_node(
    node_id: str,
    current_user: User = Depends(get_current_user),
    session_factory: sessionmaker[Session] = Depends(get_session_factory),
    redis_client: aioredis.Redis = Depends(get_async_redis),
) -> NodeActionResponse:
    return NodeActionResponse.from_event(
        await _service(current_user, session_factory, redis_client).node_action(
            "halt",
            node_id,
        ),
    )


@router.post(
    "/{node_id}/reset",
    summary="Reset strategy on a running trading node",
    response_model=NodeActionResponse,
    responses=NODE_ACTION_ERROR_RESPONSES,
)
async def reset_node(
    node_id: str,
    current_user: User = Depends(get_current_user),
    session_factory: sessionmaker[Session] = Depends(get_session_factory),
    redis_client: aioredis.Redis = Depends(get_async_redis),
) -> NodeActionResponse:
    return NodeActionResponse.from_event(
        await _service(current_user, session_factory, redis_client).node_action(
            "reset",
            node_id,
        ),
    )


@router.get(
    "/{node_id}/snapshot",
    summary="Full Nautilus node snapshot",
    description=(
        "On-demand observe snapshot for one trading node: positions, orders, fills, "
        "balances, portfolio stats, subscriptions, instruments, strategy state, "
        "indicators, risk, logs, errors, and health. "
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
    node_id: str,
    current_user: User = Depends(get_current_user),
    session_factory: sessionmaker[Session] = Depends(get_session_factory),
    redis_client: aioredis.Redis = Depends(get_async_redis),
) -> dict[str, Any]:
    return await _observe_service(
        current_user,
        session_factory,
        redis_client,
    ).get_node_snapshot(
        node_id,
    )


@router.get(
    "/{node_id}/results",
    summary="Trading node performance and trade results",
    description=(
        "Compute trade metrics (open trades, closed trades, placed orders, fills, "
        "balances, realized/unrealized/total PnL, win/loss counts, win rate, "
        "profit factor, streaks, commissions) from the live node or last cached snapshot."
    ),
    response_model=NodeResultsResponse,
    responses={
        404: {"model": ErrorEnvelope, "description": "Node not found"},
        502: {"model": ErrorEnvelope, "description": "Trading node error"},
    },
)
async def node_results(
    node_id: str,
    current_user: User = Depends(get_current_user),
    session_factory: sessionmaker[Session] = Depends(get_session_factory),
    redis_client: aioredis.Redis = Depends(get_async_redis),
) -> dict[str, Any]:
    return await _observe_service(
        current_user,
        session_factory,
        redis_client,
    ).get_node_results(
        node_id,
    )
