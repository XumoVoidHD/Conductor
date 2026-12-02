"""Observe / traders / trades response schemas."""
from __future__ import annotations

from typing import Any

from pydantic import BaseModel
from pydantic import ConfigDict
from pydantic import Field


class TraderSummaryItem(BaseModel):
    model_config = ConfigDict(extra="allow")

    node_id: str
    trader_id: str | None = None
    strategy_slug: str
    strategy_name: str
    broker_adapter: str
    db_status: str
    reachable: bool
    strategy_state: str | None = None
    positions_open: int = 0
    orders_open: int = 0
    queried_via: dict[str, Any] = Field(default_factory=dict)
    captured_at: str | None = None


class TraderListResponse(BaseModel):
    status: str = "ok"
    message: str
    traders: list[TraderSummaryItem]
    items: list[TraderSummaryItem]
    trader_count: int
    total: int
    limit: int
    offset: int
    has_more: bool
    captured_at: str


class TradeRowItem(BaseModel):
    model_config = ConfigDict(extra="allow")

    node_id: str
    strategy_slug: str | None = None
    strategy_name: str | None = None
    broker_adapter: str | None = None
    trader_id: str | None = None
    strategy_state: str | None = None
    reachable: bool = True


class TradeOverviewResponse(BaseModel):
    status: str = "ok"
    message: str
    positions: list[TradeRowItem]
    orders: list[TradeRowItem]
    fills: list[TradeRowItem]
    position_count: int
    order_count: int
    fill_count: int
    total_positions: int
    total_orders: int
    total_fills: int
    node_count: int
    limit: int
    offset: int
    has_more: bool
    captured_at: str
