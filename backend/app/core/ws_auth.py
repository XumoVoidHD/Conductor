"""WebSocket auth helpers (single-use Redis tickets; browser cannot set Authorization on WS handshake)."""
from __future__ import annotations

import secrets
import uuid
from typing import Any

from fastapi import HTTPException
from fastapi import status
from sqlalchemy.orm import Session

from app.core.security import decode_access_token
from app.db.models.user import User
from app.repositories.user_repository import UserRepository

WS_TICKET_PREFIX = "ws:ticket:"


async def create_ws_ticket(
    redis_client: Any,
    *,
    user_id: uuid.UUID,
    node_id: str,
    ttl_sec: int = 30,
) -> str:
    """Issue a single-use, short-lived WebSocket auth ticket stored in Redis."""
    ticket = secrets.token_urlsafe(32)
    await redis_client.set(
        f"{WS_TICKET_PREFIX}{ticket}",
        f"{user_id}:{node_id}",
        ex=max(1, int(ttl_sec)),
    )
    return ticket


async def consume_ws_ticket(
    redis_client: Any,
    ticket: str,
) -> tuple[uuid.UUID, str] | None:
    """Atomically consume a WebSocket ticket and return (user_id, node_id) or None."""
    if not ticket or not ticket.strip():
        return None
    raw = await redis_client.getdel(f"{WS_TICKET_PREFIX}{ticket.strip()}")
    if isinstance(raw, bytes):
        raw = raw.decode("utf-8", errors="ignore")
    if not raw or ":" not in raw:
        return None
    user_id_str, node_id = raw.split(":", 1)
    if not node_id:
        return None
    try:
        user_id = uuid.UUID(user_id_str)
    except ValueError:
        return None
    return user_id, node_id


def user_from_access_token(token: str, db: Session) -> User:
    if not token or not token.strip():
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Not authenticated.",
        )

    payload = decode_access_token(token.strip())
    if payload is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired token.",
        )

    sub = payload.get("sub")
    if not sub:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid token subject.",
        )

    try:
        user_id = uuid.UUID(str(sub))
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid token subject.",
        ) from exc

    user = UserRepository(db).get_by_id(user_id)
    if user is None or not user.is_active:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="User not found or inactive.",
        )
    return user
