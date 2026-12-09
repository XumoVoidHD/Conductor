"""
Tables:

  strategies
    Vault of runnable Nautilus strategy definitions.
    Columns:
      id, slug (unique), name, description
      module, class_name, config_class   — import paths for the trading node
      default_config (JSONB)
      requires_market_data
      is_global                         — True = everyone can use
      created_by_user_id                — NULL means created by SYSTEM
      source_url                        — base locator (local://strategies | s3://bucket | gs://bucket)
      source_path                       — object/path within that base
      created_at, updated_at
    Full artifact URI is always source_url + '/' + source_path (see source_uri).

  strategy_access
    Shares a non-global strategy with another user.
    Columns:
      id, strategy_id, user_id, granted_by_user_id, created_at
    Unique (strategy_id, user_id).
"""
from __future__ import annotations

import uuid
from datetime import datetime
from typing import TYPE_CHECKING
from typing import Any

from sqlalchemy import Boolean
from sqlalchemy import DateTime
from sqlalchemy import ForeignKey
from sqlalchemy import Integer
from sqlalchemy import String
from sqlalchemy import Text
from sqlalchemy import UniqueConstraint
from sqlalchemy import func
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped
from sqlalchemy.orm import mapped_column
from sqlalchemy.orm import relationship

from app.db.base import Base

if TYPE_CHECKING:
    from app.db.models.user import User

SYSTEM_CREATOR = "SYSTEM"
DEFAULT_LOCAL_SOURCE_URL = "local://strategies"
DB_STRATEGY_SOURCE_URL = "db://strategies"


class Strategy(Base):
    """Runnable Nautilus strategy definition (global or user-owned)."""

    __tablename__ = "strategies"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
    )
    slug: Mapped[str] = mapped_column(String(64), unique=True, nullable=False, index=True)
    name: Mapped[str] = mapped_column(String(128), nullable=False)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    module: Mapped[str] = mapped_column(String(255), nullable=False)
    class_name: Mapped[str] = mapped_column(String(128), nullable=False)
    config_class: Mapped[str] = mapped_column(String(128), nullable=False)
    default_config: Mapped[dict[str, Any]] = mapped_column(
        JSONB,
        nullable=False,
        server_default="{}",
    )
    config_schema: Mapped[dict[str, Any] | None] = mapped_column(JSONB, nullable=True)
    requires_market_data: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        default=False,
        server_default="false",
    )
    is_global: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        default=False,
        server_default="false",
    )
    # NULL creator = SYSTEM (global strategies only).
    created_by_user_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    # Artifact location — full URI = source_url + "/" + source_path
    source_url: Mapped[str] = mapped_column(
        String(512),
        nullable=False,
        server_default=DEFAULT_LOCAL_SOURCE_URL,
    )
    source_path: Mapped[str] = mapped_column(String(512), nullable=False)
    # shortcut: single source_code column + version counter on strategies (snapshotted per backtest/node); add strategy_versions table when version rollback UI is needed
    source_code: Mapped[str | None] = mapped_column(Text, nullable=True)
    version: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        default=1,
        server_default="1",
    )
    allow_source_view: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        default=False,
        server_default="false",
    )
    is_readonly: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        default=False,
        server_default="false",
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
        onupdate=func.now(),
    )

    created_by: Mapped[User | None] = relationship(
        "User",
        back_populates="created_strategies",
        foreign_keys=[created_by_user_id],
    )
    access_grants: Mapped[list[StrategyAccess]] = relationship(
        back_populates="strategy",
        cascade="all, delete-orphan",
    )

    @property
    def source_uri(self) -> str:
        """Full artifact locator built from source_url + source_path."""
        base = (self.source_url or "").rstrip("/")
        path = (self.source_path or "").lstrip("/")
        return f"{base}/{path}"

    @property
    def creator_label(self) -> str:
        if self.created_by_user_id is None:
            return SYSTEM_CREATOR
        if self.created_by is not None:
            return self.created_by.username
        return SYSTEM_CREATOR

    def __repr__(self) -> str:
        return f"<Strategy slug={self.slug!r} global={self.is_global} uri={self.source_uri!r}>"


class StrategyAccess(Base):
    """Grants a user access to a non-global strategy owned by someone else."""

    __tablename__ = "strategy_access"
    __table_args__ = (
        UniqueConstraint("strategy_id", "user_id", name="uq_strategy_access_strategy_user"),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
    )
    strategy_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("strategies.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    granted_by_user_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )

    strategy: Mapped[Strategy] = relationship(back_populates="access_grants")
    user: Mapped[User] = relationship(
        "User",
        foreign_keys=[user_id],
        back_populates="strategy_access_grants",
    )
    granted_by: Mapped[User | None] = relationship(
        "User",
        foreign_keys=[granted_by_user_id],
    )
