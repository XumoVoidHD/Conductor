"""Append-only history; identifiers deliberately have no cascading foreign keys."""
import uuid
from datetime import datetime
from sqlalchemy import DateTime, String, Uuid, func, Index
from sqlalchemy.orm import Mapped, mapped_column
from app.db.base import Base


class AuditEvent(Base):
    __tablename__ = 'audit_events'
    __table_args__ = (Index('ix_audit_events_user_created_id', 'user_id', 'created_at', 'id'),
                      Index('ix_audit_events_created_id', 'created_at', 'id'))
    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, nullable=True)
    action: Mapped[str] = mapped_column(String(64))
    resource_type: Mapped[str] = mapped_column(String(32))
    resource_id: Mapped[str | None] = mapped_column(String(255), nullable=True)
    outcome: Mapped[str] = mapped_column(String(32))
    request_id: Mapped[str] = mapped_column(String(128))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
