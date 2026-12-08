"""Backwards-compatible composite facade over StrategyService, NodeService, and ObserveService."""
from __future__ import annotations

from app.services.node_service import NodeService
from app.services.observe_service import ObserveService
from app.services.strategy_service import StrategyService


class DashboardService(StrategyService, NodeService, ObserveService):
    """Composite service retained for deprecated `/api/v1/dashboard/*` aliases and legacy callers."""


__all__ = [
    "DashboardService",
    "NodeService",
    "ObserveService",
    "StrategyService",
]
