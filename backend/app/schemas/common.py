"""Shared / common API response schemas."""
from __future__ import annotations

from typing import Any

from pydantic import BaseModel
from pydantic import Field


class ErrorEnvelope(BaseModel):
    detail: str
    code: str
    meta: dict[str, Any] = Field(default_factory=dict)


DEFAULT_ERROR_RESPONSES: dict[int | str, dict[str, Any]] = {
    400: {"model": ErrorEnvelope, "description": "Bad request"},
    401: {"model": ErrorEnvelope, "description": "Authentication required or invalid token"},
    403: {"model": ErrorEnvelope, "description": "Permission denied"},
    404: {"model": ErrorEnvelope, "description": "Resource not found"},
    422: {"model": ErrorEnvelope, "description": "Validation error"},
    500: {"model": ErrorEnvelope, "description": "Internal server error"},
}

NODE_DEPLOY_ERROR_RESPONSES: dict[int | str, dict[str, Any]] = {
    409: {"model": ErrorEnvelope, "description": "Quota exceeded or resource conflict"},
    502: {"model": ErrorEnvelope, "description": "Conductor returned an error"},
    503: {"model": ErrorEnvelope, "description": "Redis unavailable"},
    504: {"model": ErrorEnvelope, "description": "Conductor reply timed out"},
}

NODE_ACTION_ERROR_RESPONSES: dict[int | str, dict[str, Any]] = {
    404: {"model": ErrorEnvelope, "description": "Node not found"},
    410: {"model": ErrorEnvelope, "description": "Node container gone (removed from account)"},
    502: {"model": ErrorEnvelope, "description": "Conductor returned an error"},
    503: {"model": ErrorEnvelope, "description": "Redis unavailable"},
    504: {"model": ErrorEnvelope, "description": "Conductor reply timed out"},
}


class DashboardStatusResponse(BaseModel):
    redis_ok: bool
    user_id: str
