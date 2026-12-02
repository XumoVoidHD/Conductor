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
