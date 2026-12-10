"""Trading node request/response schemas."""
from __future__ import annotations

from typing import Any
from typing import Literal
from typing import Self
import uuid

from pydantic import BaseModel
from pydantic import Field


class DeployNodeRequest(BaseModel):
    strategy_id: str = Field(..., examples=["running_ping"])
    config: dict[str, Any] = Field(default_factory=dict)
    broker_profile_id: uuid.UUID | None = None
    mode: Literal["live", "paper", "backtest"] | None = None


class NodeResponse(BaseModel):
    node_id: str
    status: str
    alive: bool
    ready: bool
    strategy: str | None = None
    strategy_id: str | None = None
    strategy_slug: str
    strategy_name: str
    broker_adapter: str
    deploy_status: str
    created_at: str | None = None
    trading_mode: str = "live"
    broker_profile_id: str | None = None


class NodeListResponse(BaseModel):
    status: str = "ok"
    message: str
    nodes: list[NodeResponse]
    items: list[NodeResponse]
    node_count: int
    max_trading_nodes: int
    total: int
    limit: int
    offset: int
    has_more: bool


class NodeDeployResponse(BaseModel):
    status: str
    message: str
    node_id: str | None = None
    data: dict[str, Any] = Field(default_factory=dict)

    @classmethod
    def from_event(cls, event: dict[str, Any]) -> Self:
        """Build a public deploy response without internal event fields."""
        return cls(
            status=str(event.get("status") or "ok"),
            message=str(event.get("message") or ""),
            node_id=event.get("node_id"),
            data=event.get("data") or {},
        )


class NodeActionResponse(BaseModel):
    status: str
    message: str
    node_id: str | None = None
    command: str | None = None
    data: dict[str, Any] = Field(default_factory=dict)

    @classmethod
    def from_event(cls, event: dict[str, Any]) -> Self:
        """Build a public node-action response without internal event fields."""
        return cls(
            status=str(event.get("status") or "ok"),
            message=str(event.get("message") or ""),
            node_id=event.get("node_id"),
            command=event.get("command"),
            data=event.get("data") or {},
        )


class NodeSnapshotResponse(BaseModel):
    node_id: str
    container_name: str
    strategy_slug: str
    strategy_name: str
    reachable: bool
    queried_via: dict[str, Any]
    snapshot: dict[str, Any]
    captured_at: str


class NodeResultsMetrics(BaseModel):
    currency: str
    total_trades: int
    open_trades: int
    closed_trades: int
    placed_orders: int
    open_orders: int
    filled_orders: int
    canceled_orders: int
    rejected_orders: int
    buy_orders: int
    sell_orders: int
    total_fills: int
    winning_trades: int
    losing_trades: int
    breakeven_trades: int
    win_rate_pct: float | None = None
    loss_rate_pct: float | None = None
    realized_pnl: float
    unrealized_pnl: float
    total_pnl: float
    gross_profit: float
    gross_loss: float
    profit_factor: float | None = None
    avg_trade_pnl: float | None = None
    avg_win: float | None = None
    avg_loss: float | None = None
    largest_win: float | None = None
    largest_loss: float | None = None
    payoff_ratio: float | None = None
    max_win_streak: int
    max_loss_streak: int
    total_commissions: float
    avg_duration_seconds: float | None = None


class NodeResultPosition(BaseModel):
    id: str | None = None
    instrument_id: str | None = None
    side: str
    entry: str | None = None
    status: str
    outcome: str | None = None
    quantity: str | None = None
    avg_px_open: float | None = None
    avg_px_close: float | None = None
    realized_pnl: str | None = None
    realized_pnl_num: float | None = None
    unrealized_pnl: str | None = None
    unrealized_pnl_num: float | None = None
    realized_return: float | None = None
    commissions: float = 0.0
    duration_seconds: float | None = None
    opened_at: str | None = None
    closed_at: str | None = None


class NodeResultOrder(BaseModel):
    client_order_id: str | None = None
    venue_order_id: str | None = None
    position_id: str | None = None
    instrument_id: str | None = None
    side: str | None = None
    order_type: str | None = None
    status: str | None = None
    bucket: str
    quantity: str | None = None
    filled_qty: str | None = None
    leaves_qty: str | None = None
    price: str | None = None
    avg_px: float | None = None
    commissions: float = 0.0
    timestamp: str | None = None


class NodeResultFill(BaseModel):
    client_order_id: str | None = None
    instrument_id: str | None = None
    side: str | None = None
    filled_qty: str | None = None
    avg_px: float | None = None
    status: str | None = None
    timestamp: str | None = None


class NodeResultBalance(BaseModel):
    account_id: str | None = None
    account_type: str | None = None
    currency: str | None = None
    total: str | None = None
    free: str | None = None
    locked: str | None = None
    total_num: float | None = None


class NodeResultsResponse(BaseModel):
    node_id: str
    strategy_slug: str
    strategy_name: str
    broker_adapter: str
    trading_mode: str
    status: str
    reachable: bool
    snapshot_source: Literal["live", "cached", "offline"]
    captured_at: str
    offline_reason: str | None = None
    metrics: NodeResultsMetrics
    open_positions: list[NodeResultPosition]
    closed_positions: list[NodeResultPosition]
    placed_orders: list[NodeResultOrder]
    fills: list[NodeResultFill]
    balances: list[NodeResultBalance]


class NodeResourceMetrics(BaseModel):
    node_id: str
    cpu_percent: float
    memory_usage_bytes: int
    memory_limit_bytes: int
    memory_percent: float
    network_rx_bytes: int
    network_tx_bytes: int
    network_rx_bps: float | None = None
    network_tx_bps: float | None = None
    network_bps: float | None = None
    captured_at: str


class NodeMetricsMapResponse(BaseModel):
    metrics: dict[str, NodeResourceMetrics] = Field(default_factory=dict)
    captured_at: str


class NodeResourceLimits(BaseModel):
    min_cpu_cores: float = 0.25
    max_cpu_cores: float = 2.0
    step_cpu_cores: float = 0.25
    min_memory_mb: int = 256
    max_memory_mb: int = 4096
    step_memory_mb: int = 128
    min_pids_limit: int = 64
    max_pids_limit: int = 1024
    step_pids_limit: int = 32


class NodeResourcesResponse(BaseModel):
    node_id: str
    cpu_cores: float
    memory_mb: int
    pids_limit: int
    limits: NodeResourceLimits


class ResizeNodeRequest(BaseModel):
    cpu_cores: float = Field(..., gt=0, examples=[1.0])
    memory_mb: int = Field(..., gt=0, examples=[1024])
    pids_limit: int = Field(..., gt=0, examples=[256])


class KillSwitchRequest(BaseModel):
    mode: Literal["all", "paper", "live"] = "all"
    close_positions: bool = True
    stop_containers: bool = False


class KillSwitchNodeResult(BaseModel):
    node_id: str
    strategy_name: str
    trading_mode: str
    previous_status: str
    new_status: str
    ok: bool
    message: str


class KillSwitchResponse(BaseModel):
    status: str = "ok"
    message: str
    mode: str
    close_positions: bool
    stop_containers: bool
    targeted_count: int
    succeeded_count: int
    failed_count: int
    results: list[KillSwitchNodeResult] = Field(default_factory=list)
    executed_at: str
