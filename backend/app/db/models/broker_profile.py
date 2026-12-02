"""
Table: broker_profiles

Per-user encrypted broker credentials and metadata for Bybit / Interactive Brokers.
Credentials are encrypted at rest with Fernet (BROKER_VAULT_KEY).
"""
from __future__ import annotations

import uuid
from datetime import datetime
from typing import TYPE_CHECKING
from typing import Any

from sqlalchemy import DateTime
from sqlalchemy import ForeignKey
from sqlalchemy import String
from sqlalchemy import Text
from sqlalchemy import UniqueConstraint
from sqlalchemy import func
from sqlalchemy import text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped
from sqlalchemy.orm import mapped_column
from sqlalchemy.orm import relationship

from app.db.base import Base

if TYPE_CHECKING:
    from app.db.models.user import User


class BrokerProfile(Base):
    """Per-user encrypted broker connection profile."""

    __tablename__ = "broker_profiles"
    __table_args__ = (
        UniqueConstraint("user_id", "label", name="uq_broker_profiles_user_label"),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    label: Mapped[str] = mapped_column(String(128), nullable=False)
    adapter: Mapped[str] = mapped_column(String(32), nullable=False)
    environment: Mapped[str] = mapped_column(String(32), nullable=False)
    encrypted_credentials: Mapped[str] = mapped_column(Text, nullable=False)
    profile_metadata: Mapped[dict[str, Any]] = mapped_column(
        "metadata",
        JSONB,
        nullable=False,
        default=dict,
        server_default=text("'{}'::jsonb"),
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )

    user: Mapped[User] = relationship("User")

    def __repr__(self) -> str:
        return (
            f"<BrokerProfile id={self.id} user_id={self.user_id} "
            f"label={self.label!r} adapter={self.adapter!r} env={self.environment!r}>"
        )
