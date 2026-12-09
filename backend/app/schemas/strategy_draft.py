"""Strategy Builder draft request and response schemas."""
from __future__ import annotations

from typing import Any

from pydantic import BaseModel
from pydantic import Field


class DraftMessageItem(BaseModel):
    id: str
    role: str
    content: str
    created_at: str


class StrategyDraftCreateRequest(BaseModel):
    name: str | None = Field(default=None, max_length=128)
    slug: str | None = Field(default=None, max_length=64)
    source_code: str | None = None


class StrategyDraftUpdateRequest(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=128)
    slug: str | None = Field(default=None, max_length=64)
    source_code: str | None = None


class StrategyDraftMessageRequest(BaseModel):
    content: str = Field(..., min_length=1, max_length=4000)


class StrategyDraftPublishRequest(BaseModel):
    slug: str | None = Field(default=None, max_length=64)
    name: str | None = Field(default=None, max_length=128)
    description: str | None = Field(default=None, max_length=2000)
    is_public: bool | None = None
    allow_source_view: bool | None = None


class StrategyDraftResponse(BaseModel):
    id: str
    name: str
    slug: str | None = None
    source_code: str
    messages: list[DraftMessageItem] = Field(default_factory=list)
    published_strategy_id: str | None = None
    published_strategy_slug: str | None = None
    created_at: str
    updated_at: str
    validation: dict[str, Any] | None = None


class StrategyDraftListResponse(BaseModel):
    items: list[StrategyDraftResponse]
    total: int
