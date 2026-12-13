"""Backtest job request and response schemas."""
from __future__ import annotations

from datetime import datetime
from datetime import timezone
from typing import TYPE_CHECKING
from typing import Any
from typing import Self

from pydantic import BaseModel
from pydantic import Field
from pydantic import model_validator

if TYPE_CHECKING:
    from app.db.models.backtest_job import BacktestJob


def _ensure_utc(dt: datetime) -> datetime:
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


class BacktestCreateRequest(BaseModel):
    strategy_id: str = Field(..., min_length=1, max_length=128, examples=["running_ping"])
    symbol: str = Field(
        default="BTCUSDT.EXTERNAL",
        min_length=1,
        max_length=64,
        examples=["BTCUSDT.EXTERNAL"],
    )
    timeframe: str = Field(default="1h", min_length=1, max_length=32, examples=["1h"])
    start_date: datetime
    end_date: datetime
    initial_balance: float = Field(default=10000.0, gt=0)
    config: dict[str, Any] = Field(default_factory=dict)

    @model_validator(mode="after")
    def validate_window_and_fields(self) -> Self:
        self.strategy_id = self.strategy_id.strip()
        if not self.strategy_id:
            raise ValueError("strategy_id must not be blank.")
        self.symbol = self.symbol.strip()
        if not self.symbol:
            raise ValueError("symbol must not be blank.")
        self.timeframe = self.timeframe.strip()
        if not self.timeframe:
            raise ValueError("timeframe must not be blank.")

        self.start_date = _ensure_utc(self.start_date)
        self.end_date = _ensure_utc(self.end_date)
        if self.end_date <= self.start_date:
            raise ValueError("end_date must be after start_date.")
        return self


class BacktestJobResponse(BaseModel):
    id: str
    strategy_id: str | None = None
    strategy_slug: str
    strategy_name: str
    symbol: str
    timeframe: str
    start_date: str
    end_date: str
    initial_balance: float
    config: dict[str, Any] = Field(default_factory=dict)
    status: str
    result_summary: dict[str, Any] | None = None
    error_message: str | None = None
    created_at: str
    completed_at: str | None = None
    has_report: bool = False

    @classmethod
    def from_model(cls, row: BacktestJob, *, has_report: bool = False) -> Self:
        return cls(
            id=str(row.id),
            strategy_id=str(row.strategy_id) if row.strategy_id is not None else None,
            strategy_slug=row.strategy_slug,
            strategy_name=row.strategy_name,
            symbol=row.symbol,
            timeframe=row.timeframe,
            start_date=row.start_date.isoformat(),
            end_date=row.end_date.isoformat(),
            initial_balance=float(row.initial_balance),
            config=dict(row.config or {}),
            status=row.status,
            result_summary=row.result_summary,
            error_message=row.error_message,
            created_at=row.created_at.isoformat() if row.created_at else "",
            completed_at=row.completed_at.isoformat() if row.completed_at else None,
            has_report=has_report,
        )


class BacktestReportResponse(BaseModel):
    job: BacktestJobResponse
    has_report: bool
    quantstats_html: str | None = None
    metrics: dict[str, Any] = Field(default_factory=dict)
    equity_curve: list[dict[str, Any]] = Field(default_factory=list)
    trades: list[dict[str, Any]] = Field(default_factory=list)
    fills: list[dict[str, Any]] = Field(default_factory=list)
    report_error: str | None = None
    created_at: str | None = None


class BacktestListResponse(BaseModel):
    status: str = "ok"
    message: str
    backtests: list[BacktestJobResponse]
    items: list[BacktestJobResponse]
    total: int
    limit: int
    offset: int
    has_more: bool
    next_cursor: str | None = None
