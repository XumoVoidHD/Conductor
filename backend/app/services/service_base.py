"""Shared base class for tenant-scoped control-plane services."""
from __future__ import annotations

import redis.asyncio as aioredis
from sqlalchemy.orm import Session
from sqlalchemy.orm import sessionmaker

from app.core.config import get_settings
from app.core.database import SessionLocal
from app.db.models.user import User
from app.services.conductor_client import ConductorClient


class TenantServiceBase:
    """Common per-request tenant identity, DB session factory, and Conductor client."""

    def __init__(
        self,
        user: User,
        *,
        session_factory: sessionmaker[Session] = SessionLocal,
        redis_client: aioredis.Redis | None = None,
    ) -> None:
        self._settings = get_settings()
        self._session_factory = session_factory
        self._conductor = ConductorClient(redis_client=redis_client)
        # Conductor multi-tenancy key = authenticated username (never trust client body).
        self._user = user
        self._user_pk = user.id
        self._user_id = user.username
        self._user_role = user.role
        self._max_trading_nodes = user.trading_nodes

    async def aclose(self) -> None:
        await self._conductor.aclose()
