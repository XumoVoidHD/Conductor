"""RESTful routes for per-user strategy builder drafts (JWT required)."""
from __future__ import annotations

import uuid
from typing import Any

import redis.asyncio as aioredis
from fastapi import APIRouter, Depends, Response, status
from sqlalchemy.orm import Session, sessionmaker

from app.core.deps import get_async_redis, get_current_user, get_session_factory
from app.db.models.user import User
from app.schemas.strategy import StrategyResponse
from app.schemas.strategy_draft import (
    StrategyDraftCreateRequest,
    StrategyDraftListResponse,
    StrategyDraftMessageRequest,
    StrategyDraftPublishRequest,
    StrategyDraftResponse,
    StrategyDraftUpdateRequest,
)
from app.services.strategy_draft_service import StrategyDraftService

router = APIRouter(
    prefix="/strategy-drafts",
    tags=["strategy drafts"],
    dependencies=[Depends(get_current_user)],
)


def _service(
    user: User,
    factory: sessionmaker[Session],
    redis_client: aioredis.Redis,
) -> StrategyDraftService:
    return StrategyDraftService(user, session_factory=factory, redis_client=redis_client)


@router.get("", response_model=StrategyDraftListResponse, summary="List user's strategy drafts")
async def list_drafts(
    current_user: User = Depends(get_current_user),
    session_factory: sessionmaker[Session] = Depends(get_session_factory),
    redis_client: aioredis.Redis = Depends(get_async_redis),
) -> dict[str, Any]:
    return await _service(current_user, session_factory, redis_client).list_drafts()


@router.post(
    "",
    status_code=status.HTTP_201_CREATED,
    response_model=StrategyDraftResponse,
    summary="Create a strategy draft",
)
async def create_draft(
    payload: StrategyDraftCreateRequest,
    current_user: User = Depends(get_current_user),
    session_factory: sessionmaker[Session] = Depends(get_session_factory),
    redis_client: aioredis.Redis = Depends(get_async_redis),
) -> dict[str, Any]:
    return await _service(current_user, session_factory, redis_client).create_draft(
        name=payload.name,
        slug=payload.slug,
        source_code=payload.source_code,
    )


@router.get("/{draft_id}", response_model=StrategyDraftResponse, summary="Get a strategy draft")
async def get_draft(
    draft_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    session_factory: sessionmaker[Session] = Depends(get_session_factory),
    redis_client: aioredis.Redis = Depends(get_async_redis),
) -> dict[str, Any]:
    return await _service(current_user, session_factory, redis_client).get_draft(draft_id)


@router.put("/{draft_id}", response_model=StrategyDraftResponse, summary="Update a strategy draft")
async def update_draft(
    draft_id: uuid.UUID,
    payload: StrategyDraftUpdateRequest,
    current_user: User = Depends(get_current_user),
    session_factory: sessionmaker[Session] = Depends(get_session_factory),
    redis_client: aioredis.Redis = Depends(get_async_redis),
) -> dict[str, Any]:
    return await _service(current_user, session_factory, redis_client).update_draft(
        draft_id,
        name=payload.name,
        slug=payload.slug,
        source_code=payload.source_code,
    )


@router.delete("/{draft_id}", status_code=status.HTTP_204_NO_CONTENT, summary="Delete a strategy draft")
async def delete_draft(
    draft_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    session_factory: sessionmaker[Session] = Depends(get_session_factory),
    redis_client: aioredis.Redis = Depends(get_async_redis),
) -> Response:
    await _service(current_user, session_factory, redis_client).delete_draft(draft_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post(
    "/{draft_id}/messages",
    response_model=StrategyDraftResponse,
    summary="Append a chat message to a draft (stub)",
)
async def append_draft_message(
    draft_id: uuid.UUID,
    payload: StrategyDraftMessageRequest,
    current_user: User = Depends(get_current_user),
    session_factory: sessionmaker[Session] = Depends(get_session_factory),
    redis_client: aioredis.Redis = Depends(get_async_redis),
) -> dict[str, Any]:
    return await _service(current_user, session_factory, redis_client).append_message(
        draft_id, payload.content
    )


@router.post(
    "/{draft_id}/publish",
    response_model=StrategyResponse,
    summary="Validate and publish a draft to the Strategy Vault",
)
async def publish_draft(
    draft_id: uuid.UUID,
    payload: StrategyDraftPublishRequest,
    current_user: User = Depends(get_current_user),
    session_factory: sessionmaker[Session] = Depends(get_session_factory),
    redis_client: aioredis.Redis = Depends(get_async_redis),
) -> dict[str, Any]:
    return await _service(current_user, session_factory, redis_client).publish_draft(
        draft_id,
        slug=payload.slug,
        name=payload.name,
        description=payload.description,
        is_public=payload.is_public,
        allow_source_view=payload.allow_source_view,
    )
