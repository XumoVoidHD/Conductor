"""WebSocket routes for observe streams (logs)."""
from __future__ import annotations

from fastapi import APIRouter
from fastapi import Query
from fastapi import WebSocket
from fastapi import WebSocketDisconnect
import redis
import redis.asyncio as aioredis
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.database import SessionLocal
from app.core.ws_auth import consume_ws_ticket
from app.repositories.trading_node_repository import TradingNodeRepository
from app.repositories.user_repository import UserRepository
from app.services.docker_log_stream import DockerLogStreamService
from app.services.observe_log_stream import ObserveLogStreamService

router = APIRouter(tags=["logs"])


def _container_ref(row) -> str:
    return row.container_id or row.container_name or f"conductor-{row.node_id}"


async def _stream_node_logs_impl(
    websocket: WebSocket,
    node_id: str,
    ticket: str,
) -> None:
    await websocket.accept()

    settings = get_settings()
    redis_client = getattr(websocket.app.state, "redis", None)
    own_client = None
    try:
        if redis_client is None:
            own_client = aioredis.from_url(
                settings.redis_url,
                decode_responses=True,
                socket_connect_timeout=5.0,
                socket_timeout=10.0,
                socket_keepalive=True,
            )
            redis_client = own_client
        try:
            consumed = await consume_ws_ticket(redis_client, ticket)
        finally:
            if own_client is not None:
                await own_client.aclose()
    except redis.RedisError:
        await websocket.send_json({"error": "Authentication service unavailable."})
        await websocket.close(code=1011)
        return

    if consumed is None or consumed[1] != node_id:
        await websocket.send_json({"error": "Invalid or expired WebSocket ticket."})
        await websocket.close(code=4401)
        return

    ticket_user_id, _ = consumed
    auth_error: tuple[str, int] | None = None
    username = ""
    runtime = ""
    container_ref = ""
    db: Session = SessionLocal()
    try:
        user = UserRepository(db).get_by_id(ticket_user_id)
        if user is None or not user.is_active:
            auth_error = ("User not found or inactive.", 4401)
        else:
            row = TradingNodeRepository(db).get_by_node_id(node_id)
            if row is None or row.user_id != user.id:
                auth_error = ("Node not found", 4404)
            else:
                username = user.username
                runtime = row.runtime
                container_ref = _container_ref(row)
    finally:
        db.close()

    if auth_error is not None:
        err_msg, close_code = auth_error
        await websocket.send_json({"error": err_msg})
        await websocket.close(code=close_code)
        return

    try:
        await websocket.send_json({"type": "connected", "node_id": node_id})

        if runtime == "docker":
            docker_service = DockerLogStreamService()
            async for line in docker_service.stream_logs(container_ref):
                await websocket.send_json(
                    {
                        "type": "log",
                        "line": line,
                        "level": "INFO",
                        "source": "docker",
                    },
                )
            return

        observe_service = ObserveLogStreamService()
        async for event in observe_service.stream_logs(
            user_id=username,
            node_id=node_id,
        ):
            await websocket.send_json({"type": "log", **event, "source": "redis"})
    except WebSocketDisconnect:
        pass
    except Exception:
        try:
            await websocket.close(code=1011)
        except Exception:  # noqa: BLE001
            pass


@router.websocket("/nodes/{node_id}/logs/stream")
async def stream_node_logs(
    websocket: WebSocket,
    node_id: str,
    ticket: str = Query(
        ...,
        description="Single-use WebSocket ticket from POST /api/v1/auth/ws-ticket",
    ),
) -> None:
    await _stream_node_logs_impl(websocket, node_id, ticket)


@router.websocket("/dashboard/nodes/{node_id}/logs/stream")
async def stream_dashboard_node_logs(
    websocket: WebSocket,
    node_id: str,
    ticket: str = Query(
        ...,
        description="Single-use WebSocket ticket from POST /api/v1/auth/ws-ticket",
    ),
) -> None:
    await _stream_node_logs_impl(websocket, node_id, ticket)
