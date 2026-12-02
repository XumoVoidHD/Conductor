"""Observe & control-plane status routes (JWT required)."""
from __future__ import annotations

from typing import Any

from fastapi import APIRouter
from fastapi import Depends
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.deps import get_current_user
from app.db.models.user import User
from app.schemas.common import DashboardStatusResponse
from app.schemas.observe import TradeOverviewResponse
from app.schemas.observe import TraderListResponse
from app.services.dashboard_service import DashboardService

router = APIRouter(
    tags=["observe"],
    dependencies=[Depends(get_current_user)],
)


def _service(current_user: User, db: Session) -> DashboardService:
    return DashboardService(current_user, db)


@router.get(
    "/status",
    summary="Control-plane / Redis status",
    description="Check Redis connectivity; user_id is the authenticated username.",
    response_model=DashboardStatusResponse,
)
def observe_status(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    return _service(current_user, db).conductor_status()


@router.get(
    "/traders",
    summary="List trader summaries for your nodes",
    description=(
        "Phase-1 observe: one lightweight summary per active trading node "
        "(trader_id, strategy state, open positions/orders, reachable). "
        "Queries nodes directly over TCP (summary, with snapshot fallback). "
        "Returns offline stubs for unreachable nodes. Filter client-side."
    ),
    response_model=TraderListResponse,
)
def list_traders(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    return _service(current_user, db).list_traders()


@router.get(
    "/trades",
    summary="List positions, orders, and fills across your nodes",
    description=(
        "Queries each active trading node via TCP snapshot and returns flattened "
        "open positions, open/inflight orders, and fills with node/strategy context. "
        "Unreachable nodes contribute no rows. Filter client-side by node or broker."
    ),
    response_model=TradeOverviewResponse,
)
def list_trades(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    return _service(current_user, db).list_trades()
