"""RESTful strategy vault routes (JWT required)."""
from __future__ import annotations

from typing import Any

import redis.asyncio as aioredis
from fastapi import APIRouter
from fastapi import Depends
from fastapi import Query
from fastapi import status
from sqlalchemy.orm import Session
from sqlalchemy.orm import sessionmaker

from app.core.deps import get_async_redis
from app.core.deps import get_current_user
from app.core.deps import get_session_factory
from app.db.models.user import User
from app.schemas.common import ErrorEnvelope
from app.schemas.strategy import StrategyGrantAccessRequest
from app.schemas.strategy import StrategyGrantAccessResponse
from app.schemas.strategy import StrategyListResponse
from app.schemas.strategy import StrategyRegisterRequest
from app.schemas.strategy import StrategyResponse
from app.schemas.strategy import StrategySourceResponse
from app.schemas.strategy import StrategyUpdateRequest
from app.schemas.strategy import StrategyValidateRequest
from app.schemas.strategy import StrategyValidateResponse
from app.services.strategy_service import StrategyService

router = APIRouter(
    prefix="/strategies",
    tags=["strategies"],
    dependencies=[Depends(get_current_user)],
)


def _service(
    current_user: User,
    session_factory: sessionmaker[Session],
    redis_client: aioredis.Redis,
) -> StrategyService:
    return StrategyService(
        current_user,
        session_factory=session_factory,
        redis_client=redis_client,
    )


@router.get(
    "",
    summary="List available strategies",
    description=(
        "Strategies the user can deploy: global (SYSTEM), owned, or shared via strategy_access."
    ),
    response_model=StrategyListResponse,
)
async def list_strategies(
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
    "",
    status_code=status.HTTP_201_CREATED,
    summary="Register a strategy artifact or source",
    description=(
        "Provide `filename`, `source_url` + `source_path`, or `source_code` + `slug`. "
        "ADMIN can register global strategies; USER registers private strategies."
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
        source_code=payload.source_code,
        slug=payload.slug,
        name=payload.name,
        description=payload.description,
        is_public=payload.is_public,
        allow_source_view=payload.allow_source_view,
    )


@router.post(
    "/validate",
    summary="Validate strategy Python source",
    description="Static AST security + Nautilus Strategy/StrategyConfig schema check without executing code.",
    response_model=StrategyValidateResponse,
)
async def validate_strategy(
    payload: StrategyValidateRequest,
    current_user: User = Depends(get_current_user),
    session_factory: sessionmaker[Session] = Depends(get_session_factory),
    redis_client: aioredis.Redis = Depends(get_async_redis),
) -> dict[str, Any]:
    return await _service(current_user, session_factory, redis_client).validate_source(
        source_code=payload.source_code,
        slug=payload.slug,
    )


@router.get(
    "/{slug}/source",
    summary="Read strategy Python source code",
    response_model=StrategySourceResponse,
)
async def get_strategy_source(
    slug: str,
    current_user: User = Depends(get_current_user),
    session_factory: sessionmaker[Session] = Depends(get_session_factory),
    redis_client: aioredis.Redis = Depends(get_async_redis),
) -> dict[str, Any]:
    return await _service(
        current_user,
        session_factory,
        redis_client,
    ).get_strategy_source(slug)


@router.put(
    "/{slug}",
    summary="Update a database-backed strategy's source code",
    response_model=StrategyResponse,
)
async def update_strategy(
    slug: str,
    payload: StrategyUpdateRequest,
    current_user: User = Depends(get_current_user),
    session_factory: sessionmaker[Session] = Depends(get_session_factory),
    redis_client: aioredis.Redis = Depends(get_async_redis),
) -> dict[str, Any]:
    return await _service(
        current_user,
        session_factory,
        redis_client,
    ).update_strategy_source(
        slug,
        source_code=payload.source_code,
        name=payload.name,
        description=payload.description,
        allow_source_view=payload.allow_source_view,
    )


@router.post(
    "/{slug}/access",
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
