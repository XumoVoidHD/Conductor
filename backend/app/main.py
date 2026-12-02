"""FastAPI application entrypoint."""
from __future__ import annotations

from contextlib import asynccontextmanager

import redis.asyncio as aioredis
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError

from app.api.v1.health import router as health_router
from app.api.v1.router import api_router
from app.core.config import get_settings
from app.core.database import engine
from app.core.errors import register_exception_handlers
from app.core.logging import get_logger
from app.core.logging import setup_logging, RequestContextMiddleware
from app.schemas.common import DEFAULT_ERROR_RESPONSES

setup_logging()
logger = get_logger(__name__)
settings = get_settings()


@asynccontextmanager
async def lifespan(_app: FastAPI):
    get_settings().validate_production_secrets()
    logger.info(
        "Starting %s (env=%s)",
        settings.app_name,
        settings.environment,
    )
    try:
        with engine.connect() as conn:
            conn.execute(text("SELECT 1"))
        logger.info("Database connection OK")
    except SQLAlchemyError:
        logger.exception("Database connection failed at startup")
        raise
    _app.state.redis = aioredis.from_url(
        settings.redis_url,
        decode_responses=True,
        socket_connect_timeout=5.0,
        socket_timeout=10.0,
        socket_keepalive=True,
    )
    try:
        yield
    finally:
        logger.info("Shutting down %s", settings.app_name)
        if getattr(_app.state, "redis", None) is not None:
            try:
                await _app.state.redis.aclose()
            finally:
                _app.state.redis = None
        engine.dispose()


app = FastAPI(
    title=settings.app_name,
    description="Conductor platform API — authentication and future control plane.",
    version="0.1.0",
    lifespan=lifespan,
    responses=DEFAULT_ERROR_RESPONSES,
)

# Browser frontends (dev). Comma-separated origins via CORS_ORIGINS env.
_cors_origins = [
    origin.strip()
    for origin in settings.cors_origins.split(",")
    if origin.strip()
]
app.add_middleware(
    CORSMiddleware,
    allow_origins=_cors_origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


register_exception_handlers(app)


app.include_router(health_router)
app.include_router(api_router, prefix=settings.api_v1_prefix)

# Wrap the complete error stack so generated 500s carry the request ID.
app = RequestContextMiddleware(app)
