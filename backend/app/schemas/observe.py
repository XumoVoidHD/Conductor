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
    closed_positions: list[TradeRowItem] = Field(default_factory=list)
    orders: list[TradeRowItem]
    past_orders: list[TradeRowItem] = Field(default_factory=list)
    fills: list[TradeRowItem]
    position_count: int
    closed_position_count: int = 0
    order_count: int
    past_order_count: int = 0
    fill_count: int
    total_positions: int
    total_closed_positions: int = 0
    total_orders: int
    total_past_orders: int = 0
    total_fills: int
    node_count: int
    limit: int
    offset: int
    has_more: bool
    captured_at: str


class AccountEquityPoint(BaseModel):
    timestamp: str
    equity: float
    balance: float
    realized_pnl: float = 0.0
    unrealized_pnl: float = 0.0
    return_pct: float = 0.0
    drawdown_pct: float = 0.0
    open_positions: int = 0
    running_nodes: int = 0


class AccountBrokerBalance(BaseModel):
    currency: str
    total: float
    free: float = 0.0
    locked: float = 0.0


class AccountBrokerBreakdown(BaseModel):
    account_key: str
    label: str
    broker_adapter: str
    trading_mode: str
    account_id: str | None = None
    currency: str
    balance: float
    unrealized_pnl: float
    equity: float
    open_positions: int
    node_count: int
    balances: list[AccountBrokerBalance] = Field(default_factory=list)


class OverviewNodeSummary(BaseModel):
    node_id: str
    strategy_slug: str
    strategy_name: str
    broker_adapter: str
    trading_mode: str
    status: str
    reachable: bool
    snapshot_source: str
    instrument_id: str | None = None
    currency: str = "USD"
    open_positions: int = 0
    open_orders: int = 0
    total_fills: int = 0
    realized_pnl: float = 0.0
    unrealized_pnl: float = 0.0
    total_pnl: float = 0.0
    win_rate_pct: float | None = None
    created_at: str | None = None


class AccountOverviewSummary(BaseModel):
    currency: str = "USD"
    equity: float = 0.0
    balance: float = 0.0
    realized_pnl: float = 0.0
    unrealized_pnl: float = 0.0
    total_pnl: float = 0.0
    total_commissions: float = 0.0
    equity_change: float = 0.0
    equity_change_pct: float = 0.0
    max_drawdown_pct: float = 0.0
    open_positions: int = 0
    open_orders: int = 0
    closed_trades: int = 0
    winning_trades: int = 0
    losing_trades: int = 0
    win_rate_pct: float | None = None
    profit_factor: float | None = None
    total_fills: int = 0
    total_nodes: int = 0
    running_nodes: int = 0
    ready_nodes: int = 0
    stopped_nodes: int = 0
    reachable_nodes: int = 0
    max_trading_nodes: int = 2


class AccountOverviewResponse(BaseModel):
    mode: str
    range: str
    summary: AccountOverviewSummary
    equity_curve: list[AccountEquityPoint] = Field(default_factory=list)
    accounts: list[AccountBrokerBreakdown] = Field(default_factory=list)
    nodes: list[OverviewNodeSummary] = Field(default_factory=list)
    captured_at: str
