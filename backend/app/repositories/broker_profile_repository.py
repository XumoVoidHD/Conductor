"""Persistence for broker_profiles rows."""
from __future__ import annotations

import uuid
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models.broker_profile import BrokerProfile


class BrokerProfileRepository:
    """Repository for per-user encrypted broker connection profiles."""

    def __init__(self, db: Session) -> None:
        self._db = db

    def list_for_user(self, user_id: uuid.UUID) -> list[BrokerProfile]:
        stmt = (
            select(BrokerProfile)
            .where(BrokerProfile.user_id == user_id)
            .order_by(BrokerProfile.created_at.desc(), BrokerProfile.label.asc())
        )
        return list(self._db.scalars(stmt).all())

    def get_owned(
        self,
        user_id: uuid.UUID,
        profile_id: uuid.UUID,
    ) -> BrokerProfile | None:
        stmt = select(BrokerProfile).where(
            BrokerProfile.id == profile_id,
            BrokerProfile.user_id == user_id,
        )
        return self._db.scalar(stmt)

    def get_by_label(
        self,
        user_id: uuid.UUID,
        label: str,
    ) -> BrokerProfile | None:
        stmt = select(BrokerProfile).where(
            BrokerProfile.user_id == user_id,
            BrokerProfile.label == label,
        )
        return self._db.scalar(stmt)

    def create(
        self,
        *,
        user_id: uuid.UUID,
        label: str,
        adapter: str,
        environment: str,
        encrypted_credentials: str,
        profile_metadata: dict[str, Any] | None = None,
    ) -> BrokerProfile:
        row = BrokerProfile(
            user_id=user_id,
            label=label,
            adapter=adapter,
            environment=environment,
            encrypted_credentials=encrypted_credentials,
            profile_metadata=dict(profile_metadata or {}),
        )
        self._db.add(row)
        self._db.commit()
        self._db.refresh(row)
        return row

    def delete_owned(
        self,
        user_id: uuid.UUID,
        profile_id: uuid.UUID,
    ) -> BrokerProfile | None:
        row = self.get_owned(user_id, profile_id)
        if row is None:
            return None
        self._db.delete(row)
        self._db.commit()
        return row
