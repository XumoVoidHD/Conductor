"""Liveness and readiness health check routes."""
from __future__ import annotations

from fastapi import APIRouter
from fastapi import status
from fastapi.responses import JSONResponse
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError

from app.core.database import engine
from app.services.conductor_client import ConductorClient

router = APIRouter(tags=["health"])


def _check_postgres() -> str:
    try:
        with engine.connect() as conn:
            conn.execute(text("SELECT 1"))
        return "ok"
    except SQLAlchemyError as exc:
        return f"error: {exc.__class__.__name__}"


def _check_redis() -> str:
    return "ok" if ConductorClient().ping() else "error"


@router.get("/health", summary="Liveness check (legacy path)")
@router.get("/health/live", summary="Liveness check")
def health_live() -> dict[str, str]:
    """Return 200 when the API process is alive."""
    return {"status": "ok"}


@router.get("/health/ready", summary="Readiness check")
def health_ready() -> JSONResponse:
    """Verify Postgres and Redis connectivity before marking the API ready."""
    checks = {
        "postgres": _check_postgres(),
        "redis": _check_redis(),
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
