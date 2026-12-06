"""RESTful per-user encrypted broker profile vault routes (JWT required)."""
from __future__ import annotations

from typing import Any
import uuid

from fastapi import APIRouter
from fastapi import Depends
from fastapi import Query
from fastapi import status
from sqlalchemy.orm import Session
from sqlalchemy.orm import sessionmaker

from app.core.deps import get_current_user
from app.core.deps import get_session_factory
from app.db.models.user import User
from app.schemas.broker import BrokerProfileCreateRequest
from app.schemas.broker import BrokerProfileDeleteResponse
from app.schemas.broker import BrokerProfileListResponse
from app.schemas.broker import BrokerProfileResponse
from app.schemas.common import ErrorEnvelope
from app.services.broker_service import BrokerService

router = APIRouter(
    prefix="/brokers",
    tags=["brokers"],
    dependencies=[Depends(get_current_user)],
)


def _service(
    current_user: User,
    session_factory: sessionmaker[Session],
) -> BrokerService:
    return BrokerService(current_user, session_factory=session_factory)


@router.get(
    "",
    summary="List broker profiles",
    description=(
        "List encrypted broker profiles owned by the authenticated user. "
        "Secrets are always masked on read."
    ),
    response_model=BrokerProfileListResponse,
)
async def list_broker_profiles(
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
    current_user: User = Depends(get_current_user),
    session_factory: sessionmaker[Session] = Depends(get_session_factory),
) -> dict[str, Any]:
    return await _service(current_user, session_factory).list_profiles(
        limit=limit,
        offset=offset,
    )


@router.post(
    "",
    status_code=status.HTTP_201_CREATED,
    summary="Create a broker profile",
    description=(
        "Encrypt and store per-user broker credentials (Binance, Bybit, or Interactive Brokers). "
        "Returns the created profile with masked secrets."
    ),
    response_model=BrokerProfileResponse,
    responses={
        400: {"model": ErrorEnvelope, "description": "Invalid broker configuration"},
        409: {"model": ErrorEnvelope, "description": "Broker profile label already exists"},
    },
)
async def create_broker_profile(
    payload: BrokerProfileCreateRequest,
    current_user: User = Depends(get_current_user),
    session_factory: sessionmaker[Session] = Depends(get_session_factory),
) -> BrokerProfileResponse:
    return await _service(current_user, session_factory).create_profile(payload)


@router.get(
    "/{profile_id}",
    summary="Get broker profile",
    description="Return a single owned broker profile with masked secrets.",
    response_model=BrokerProfileResponse,
    responses={
        404: {"model": ErrorEnvelope, "description": "Broker profile not found"},
    },
)
async def get_broker_profile(
    profile_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    session_factory: sessionmaker[Session] = Depends(get_session_factory),
) -> BrokerProfileResponse:
    return await _service(current_user, session_factory).get_profile(profile_id)


@router.delete(
    "/{profile_id}",
    summary="Delete broker profile",
    description="Permanently delete a broker profile owned by the authenticated user.",
    response_model=BrokerProfileDeleteResponse,
    responses={
        404: {"model": ErrorEnvelope, "description": "Broker profile not found"},
    },
)
async def delete_broker_profile(
    profile_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    session_factory: sessionmaker[Session] = Depends(get_session_factory),
) -> BrokerProfileDeleteResponse:
    return await _service(current_user, session_factory).delete_profile(profile_id)


@router.put("/{profile_id}", response_model=BrokerProfileResponse, summary="Replace an owned broker profile and its credentials")
async def update_broker_profile(
    profile_id: uuid.UUID,
    payload: BrokerProfileCreateRequest,
    current_user: User = Depends(get_current_user),
    session_factory: sessionmaker[Session] = Depends(get_session_factory),
) -> BrokerProfileResponse:
    return await _service(current_user, session_factory).update_profile(profile_id, payload)
