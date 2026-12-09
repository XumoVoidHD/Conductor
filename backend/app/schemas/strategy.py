"""Strategy request/response schemas."""
from __future__ import annotations

from typing import Any
from typing import Self

from pydantic import BaseModel
from pydantic import Field
from pydantic import model_validator


class StrategyRegisterRequest(BaseModel):
    """
    Register a strategy artifact or database-stored Python strategy source.

    Provide exactly one of:
    - ``filename`` — shorthand for local://strategies/<filename>
    - ``source_url`` + ``source_path`` — e.g. s3://bucket + users/a/foo.py
    - ``source_code`` + ``slug`` — Python source persisted in Postgres (db://strategies)
    """

    filename: str | None = Field(
        default=None,
        max_length=128,
        examples=["running_ping.py"],
        description="Local strategies/ filename (sets source_url=local://strategies).",
    )
    source_url: str | None = Field(
        default=None,
        max_length=512,
        examples=["local://strategies", "s3://my-bucket", "gs://my-bucket"],
        description="Base locator (scheme + bucket/root). Full URI = source_url/source_path.",
    )
    source_path: str | None = Field(
        default=None,
        max_length=512,
        examples=["running_ping.py", "users/alice/ema_cross.py"],
        description="Path/key within source_url.",
    )
    source_code: str | None = Field(
        default=None,
        description="Python strategy source persisted in Postgres (db://strategies).",
    )
    slug: str | None = Field(
        default=None,
        max_length=64,
        examples=["ema_scalper"],
        description="Requested strategy slug when registering via source_code.",
    )
    name: str | None = Field(default=None, max_length=128)
    description: str | None = Field(default=None, max_length=2000)
    is_public: bool | None = Field(
        default=None,
        description="Admins can register global public strategies (true) or private (false).",
    )
    allow_source_view: bool = Field(
        default=False,
        description="When true on a public strategy, other users may view its Python source.",
    )

    @model_validator(mode="after")
    def require_one_registration_mode(self) -> Self:
        has_file = bool(self.filename and self.filename.strip())
        has_parts = bool(
            self.source_url
            and self.source_url.strip()
            and self.source_path
            and self.source_path.strip(),
        )
        has_code = self.source_code is not None and bool(self.source_code.strip())
        if has_file + has_parts + has_code != 1:
            raise ValueError(
                "Provide exactly one of: filename, source_url + source_path, or source_code + slug.",
            )
        if has_code and not (self.slug and self.slug.strip()):
            raise ValueError("slug is required when registering via source_code.")
        return self


class StrategyValidateRequest(BaseModel):
    source_code: str = Field(..., min_length=1)
    slug: str | None = Field(default=None, max_length=64)


class StrategyValidationIssue(BaseModel):
    code: str
    message: str
    line: int | None = None


class StrategyValidateResponse(BaseModel):
    valid: bool
    errors: list[StrategyValidationIssue] = Field(default_factory=list)
    name: str | None = None
    description: str | None = None
    class_name: str | None = None
    config_class: str | None = None
    default_config: dict[str, Any] = Field(default_factory=dict)
    config_schema: dict[str, Any] | None = None
    requires_market_data: bool = False


class StrategyUpdateRequest(BaseModel):
    source_code: str = Field(..., min_length=1)
    name: str | None = Field(default=None, max_length=128)
    description: str | None = Field(default=None, max_length=2000)
    allow_source_view: bool | None = None


class StrategySourceResponse(BaseModel):
    slug: str
    name: str
    version: int
    is_global: bool
    allow_source_view: bool
    source_url: str
    is_readonly: bool = False
    can_edit: bool
    source_code: str


class StrategyGrantAccessRequest(BaseModel):
    username: str = Field(..., min_length=1, max_length=64, examples=["alice"])


class StrategyResponse(BaseModel):
    id: str
    slug: str
    name: str
    description: str | None
    module: str
    class_name: str
    config_class: str
    default_config: dict[str, Any]
    config_schema: dict[str, Any] | None = None
    requires_market_data: bool
    is_global: bool
    created_by: str
    source_url: str
    source_path: str
    source_uri: str
    version: int = 1
    allow_source_view: bool = False
    is_readonly: bool = False
    has_source_code: bool = False

    model_config = {"from_attributes": True}


class StrategyListResponse(BaseModel):
    strategies: list[StrategyResponse]
    items: list[StrategyResponse]
    total: int
    limit: int
    offset: int
    has_more: bool


class StrategyGrantAccessResponse(BaseModel):
    slug: str
    granted_to: str
    granted_by: str
