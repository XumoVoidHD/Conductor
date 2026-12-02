"""Refresh token database access."""
from __future__ import annotations

import struct
import uuid
from datetime import UTC
from datetime import datetime

from sqlalchemy import select
from sqlalchemy import text
from sqlalchemy import update
from sqlalchemy.orm import Session

from app.db.models.refresh_token import RefreshToken


class RefreshTokenRepository:
    """Repository for persisted refresh token records and rotation families."""

    def __init__(self, db: Session) -> None:
        self._db = db

    def create(
        self,
        *,
        user_id: uuid.UUID,
        token_hash: str,
        family_id: uuid.UUID,
        expires_at: datetime,
    ) -> RefreshToken:
        row = RefreshToken(
            user_id=user_id,
            token_hash=token_hash,
            family_id=family_id,
            expires_at=expires_at,
        )
        self._db.add(row)
        self._db.commit()
        self._db.refresh(row)
        return row

    def lock_family(self, family_id: uuid.UUID) -> None:
        """Serialize rotations and revocations for a token family within the active tx."""
        bind = self._db.get_bind()
        dialect = bind.dialect.name if bind is not None else ""
        if dialect == "postgresql":
            lock_key = struct.unpack(">q", family_id.bytes[:8])[0]
            self._db.execute(text("SELECT pg_advisory_xact_lock(:key)"), {"key": lock_key})

    def get_by_hash(
        self,
        token_hash: str,
        *,
        for_update: bool = False,
        populate_existing: bool = False,
    ) -> RefreshToken | None:
        stmt = select(RefreshToken).where(RefreshToken.token_hash == token_hash)
        if for_update:
            stmt = stmt.with_for_update()
        if populate_existing:
            stmt = stmt.execution_options(populate_existing=True)
        return self._db.scalars(stmt).first()

    def rotate(
        self,
        old_token: RefreshToken,
        *,
        new_token_hash: str,
        expires_at: datetime,
    ) -> RefreshToken:
        """Atomically revoke old_token and link it to a newly created successor."""
        now = datetime.now(UTC)
        old_token.revoked_at = now
        new_row = RefreshToken(
            user_id=old_token.user_id,
            token_hash=new_token_hash,
            family_id=old_token.family_id,
            expires_at=expires_at,
        )
        self._db.add(new_row)
        self._db.flush()
        old_token.replaced_by_id = new_row.id
        self._db.commit()
        self._db.refresh(new_row)
        return new_row

    def revoke(self, token: RefreshToken) -> None:
        if token.revoked_at is None:
            token.revoked_at = datetime.now(UTC)
            self._db.commit()

    def revoke_family(self, family_id: uuid.UUID) -> int:
        stmt = (
            update(RefreshToken)
            .where(
                RefreshToken.family_id == family_id,
                RefreshToken.revoked_at.is_(None),
            )
            .values(revoked_at=datetime.now(UTC))
        )
        result = self._db.execute(stmt)
        self._db.commit()
        return int(result.rowcount or 0)
