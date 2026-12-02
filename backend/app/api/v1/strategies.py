"""RESTful strategy vault routes (JWT required)."""
from __future__ import annotations

from typing import Any

from fastapi import APIRouter
from fastapi import Depends
from fastapi import status
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.deps import get_current_user
from app.db.models.user import User
from app.schemas.common import ErrorEnvelope
from app.schemas.strategy import StrategyGrantAccessRequest
from app.schemas.strategy import StrategyGrantAccessResponse
from app.schemas.strategy import StrategyListResponse
from app.schemas.strategy import StrategyRegisterRequest
from app.schemas.strategy import StrategyResponse
from app.services.dashboard_service import DashboardService

router = APIRouter(
    prefix="/strategies",
    tags=["strategies"],
    dependencies=[Depends(get_current_user)],
)


def _service(current_user: User, db: Session) -> DashboardService:
    return DashboardService(current_user, db)


@router.get(
    "",
    summary="List available strategies",
    description=(
        "Strategies the user can deploy: global (SYSTEM), owned, or shared via strategy_access."
    ),
    response_model=StrategyListResponse,
)
def list_strategies(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    return _service(current_user, db).list_strategies()


@router.post(
    "",
    status_code=status.HTTP_201_CREATED,
    summary="Register a strategy artifact",
    description=(
        "Provide either `filename` (local `strategies/` shorthand) or "
        "`source_url` + `source_path` (local://, s3://, or gs://). "
        "Full URI is source_url/source_path. ADMIN → SYSTEM/global; USER → owned."
    ),
    response_model=StrategyResponse,
    responses={
        409: {"model": ErrorEnvelope, "description": "Strategy slug already registered"},
    },
)
def register_strategy(
    payload: StrategyRegisterRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    return _service(current_user, db).register_strategy(
        filename=payload.filename,
        source_url=payload.source_url,
        source_path=payload.source_path,
    )


@router.post(
    "/{slug}/access",
    status_code=status.HTTP_201_CREATED,
    summary="Grant another user access to your strategy",
    response_model=StrategyGrantAccessResponse,
)
def grant_strategy_access(
    slug: str,
    payload: StrategyGrantAccessRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    return _service(current_user, db).grant_strategy_access(slug, payload.username)
