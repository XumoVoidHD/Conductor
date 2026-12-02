"""Shared / common API response schemas."""
from __future__ import annotations

from typing import Any

from pydantic import BaseModel
from pydantic import Field


class ErrorEnvelope(BaseModel):
    detail: str
    code: str
    meta: dict[str, Any] = Field(default_factory=dict)


class DashboardStatusResponse(BaseModel):
    redis_ok: bool
    user_id: str
