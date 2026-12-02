"""FastAPI auth and shared resource dependencies."""
from __future__ import annotations

import uuid

import redis.asyncio as aioredis
from fastapi import Depends
from fastapi import Request
from fastapi.security import HTTPAuthorizationCredentials
from fastapi.security import HTTPBearer
from sqlalchemy.orm import Session
from sqlalchemy.orm import sessionmaker

from app.core.config import get_settings
from app.core.database import SessionLocal
from app.core.errors import ForbiddenError
from app.core.errors import UnauthorizedError
from app.core.security import decode_access_token
from app.db.models.user import User
from app.db.models.user import UserRole
from app.repositories.user_repository import UserRepository

bearer_scheme = HTTPBearer(auto_error=False)


def get_session_factory() -> sessionmaker[Session]:
    return SessionLocal


async def get_async_redis(request: Request) -> aioredis.Redis:
    client = getattr(request.app.state, "redis", None)
    if client is None:
        client = aioredis.from_url(
            get_settings().redis_url,
            decode_responses=True,
            socket_connect_timeout=5.0,
            socket_timeout=10.0,
            socket_keepalive=True,
        )
        request.app.state.redis = client
    return client


def get_current_user(
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
    session_factory: sessionmaker[Session] = Depends(get_session_factory),
) -> User:
    if credentials is None or credentials.scheme.lower() != "bearer":
        raise UnauthorizedError(
            "Not authenticated.",
            headers={"WWW-Authenticate": "Bearer"},
        )

    payload = decode_access_token(credentials.credentials)
    if payload is None:
        raise UnauthorizedError(
            "Invalid or expired token.",
            headers={"WWW-Authenticate": "Bearer"},
        )

    sub = payload.get("sub")
    if not sub:
        raise UnauthorizedError(
            "Invalid token subject.",
            headers={"WWW-Authenticate": "Bearer"},
        )

    try:
        user_id = uuid.UUID(str(sub))
    except ValueError as exc:
        raise UnauthorizedError(
            "Invalid token subject.",
            headers={"WWW-Authenticate": "Bearer"},
        ) from exc

    with session_factory() as db:
        user = UserRepository(db).get_by_id(user_id)
        if user is None or not user.is_active:
            raise UnauthorizedError(
                "User not found or inactive.",
                headers={"WWW-Authenticate": "Bearer"},
            )
        db.expunge(user)
    return user


def require_admin(current_user: User = Depends(get_current_user)) -> User:
    if current_user.role != UserRole.ADMIN:
        raise ForbiddenError("Admin privileges required.")
    return current_user
