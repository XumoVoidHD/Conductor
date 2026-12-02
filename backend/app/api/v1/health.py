"""Liveness and readiness health check routes."""
from __future__ import annotations

import asyncio

import redis.asyncio as aioredis
from fastapi import APIRouter
from fastapi import Depends
from fastapi import status
from fastapi.responses import JSONResponse
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError

from app.core.database import engine
from app.core.deps import get_async_redis
from app.services.conductor_client import ConductorClient

router = APIRouter(tags=["health"])


def _check_postgres() -> str:
    try:
        with engine.connect() as conn:
            conn.execute(text("SELECT 1"))
        return "ok"
    except SQLAlchemyError as exc:
        return f"error: {exc.__class__.__name__}"


async def _check_redis(redis_client: aioredis.Redis) -> str:
    return "ok" if await ConductorClient(redis_client=redis_client).ping() else "error"


@router.get("/health", summary="Liveness check (legacy path)")
@router.get("/health/live", summary="Liveness check")
def health_live() -> dict[str, str]:
    """Return 200 when the API process is alive."""
    return {"status": "ok"}


@router.get("/health/ready", summary="Readiness check")
async def health_ready(
    redis_client: aioredis.Redis = Depends(get_async_redis),
) -> JSONResponse:
    """Verify Postgres and Redis connectivity before marking the API ready."""
    postgres_status, redis_status = await asyncio.gather(
        asyncio.to_thread(_check_postgres),
        _check_redis(redis_client),
    )
    checks = {
        "postgres": postgres_status,
        "redis": redis_status,
    }
    all_ok = all(value == "ok" for value in checks.values())
    code = status.HTTP_200_OK if all_ok else status.HTTP_503_SERVICE_UNAVAILABLE
    return JSONResponse(
        status_code=code,
        content={
            "status": "ok" if all_ok else "degraded",
            "checks": checks,
        },
    )
