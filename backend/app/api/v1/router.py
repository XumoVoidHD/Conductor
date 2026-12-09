"""API v1 router aggregate."""
from __future__ import annotations

from fastapi import APIRouter

from app.api.v1 import auth
from app.api.v1 import audit
from app.api.v1 import backtests
from app.api.v1 import brokers
from app.api.v1 import dashboard
from app.api.v1 import health
from app.api.v1 import logs
from app.api.v1 import nodes
from app.api.v1 import observe
from app.api.v1 import strategies
from app.api.v1 import strategy_drafts
from app.api.v1 import strategy_presets
from app.schemas.common import DEFAULT_ERROR_RESPONSES

api_router = APIRouter(responses=DEFAULT_ERROR_RESPONSES)
api_router.include_router(health.router)
api_router.include_router(auth.router)
api_router.include_router(audit.router)
api_router.include_router(brokers.router)
api_router.include_router(backtests.router)
api_router.include_router(nodes.router)
api_router.include_router(strategies.router)
api_router.include_router(observe.router)
api_router.include_router(dashboard.router)
api_router.include_router(logs.router)

api_router.include_router(strategy_presets.router)
api_router.include_router(strategy_drafts.router)
