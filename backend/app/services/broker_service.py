"""Business logic for per-user encrypted broker profiles."""
from __future__ import annotations

import uuid
from typing import Any

from cryptography.fernet import InvalidToken
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session
from sqlalchemy.orm import sessionmaker

from app.core.crypto import decrypt_credentials
from app.core.crypto import encrypt_credentials
from app.core.crypto import mask_credentials
from app.core.database import SessionLocal
from app.core.database import run_db
from app.core.errors import AppError
from app.core.errors import ConflictError
from app.core.errors import NotFoundError
from app.core.logging import get_logger
from app.db.models.broker_profile import BrokerProfile
from app.db.models.user import User
from app.repositories.broker_profile_repository import BrokerProfileRepository
from app.schemas.broker import BrokerProfileCreateRequest
from app.schemas.broker import BrokerProfileDeleteResponse
from app.schemas.broker import BrokerProfileResponse

logger = get_logger(__name__)


def _decrypt_and_mask(row: BrokerProfile) -> BrokerProfileResponse:
    try:
        creds = decrypt_credentials(row.encrypted_credentials)
    except (InvalidToken, ValueError) as exc:
        logger.error("Failed to decrypt broker profile id=%s: %s", row.id, type(exc).__name__)
        raise AppError(
            500,
            "Unable to decrypt stored broker credentials.",
            code="vault_decrypt_error",
        ) from exc
    return BrokerProfileResponse.from_model(row, mask_credentials(creds))


class BrokerService:
    """Manages per-user encrypted broker profiles with masked read responses."""

    def __init__(
        self,
        user: User,
        *,
        session_factory: sessionmaker[Session] = SessionLocal,
    ) -> None:
        self._user_pk = user.id
        self._user_id = user.username
        self._session_factory = session_factory

    async def list_profiles(
        self,
        *,
        limit: int = 50,
        offset: int = 0,
    ) -> dict[str, Any]:
        def _load(db: Session) -> list[BrokerProfileResponse]:
            rows = BrokerProfileRepository(db).list_for_user(self._user_pk)
            return [_decrypt_and_mask(row) for row in rows]

        items = await run_db(self._session_factory, _load)
        total = len(items)
        page = items[offset : offset + limit]
        return {
            "status": "ok",
            "message": f"{total} broker profile(s)",
            "profiles": page,
            "items": page,
            "total": total,
            "limit": limit,
            "offset": offset,
            "has_more": offset + len(page) < total,
        }

    async def create_profile(
        self,
        payload: BrokerProfileCreateRequest,
    ) -> BrokerProfileResponse:
        encrypted = encrypt_credentials(payload.credentials)
        masked = mask_credentials(payload.credentials)

        def _create(db: Session) -> BrokerProfileResponse:
            repo = BrokerProfileRepository(db)
            if repo.get_by_label(self._user_pk, payload.label) is not None:
                raise ConflictError(
                    f"Broker profile '{payload.label}' already exists.",
                )
            try:
                row = repo.create(
                    user_id=self._user_pk,
                    label=payload.label,
                    adapter=payload.adapter,
                    environment=payload.environment,
                    encrypted_credentials=encrypted,
                    profile_metadata=payload.metadata,
                )
            except IntegrityError as exc:
                db.rollback()
                raise ConflictError(
                    f"Broker profile '{payload.label}' already exists.",
                ) from exc
            return BrokerProfileResponse.from_model(row, masked)

        created = await run_db(self._session_factory, _create)
        logger.info(
            "Created broker profile id=%s label=%r adapter=%s env=%s user=%s",
            created.id,
            created.label,
            created.adapter,
            created.environment,
            self._user_id,
        )
        return created

    async def update_profile(self, profile_id: uuid.UUID, payload: BrokerProfileCreateRequest) -> BrokerProfileResponse:
        """Replace credentials atomically; masked values are never used as input."""
        encrypted = encrypt_credentials(payload.credentials)
        def update(db: Session) -> BrokerProfileResponse:
            repo = BrokerProfileRepository(db)
            row = repo.get_owned(self._user_pk, profile_id)
            if row is None:
                raise NotFoundError("Broker profile not found.")
            other = repo.get_by_label(self._user_pk, payload.label)
            if other is not None and other.id != row.id:
                raise ConflictError("Broker profile label already exists.")
            row.label = payload.label
            row.adapter = payload.adapter
            row.environment = payload.environment
            row.encrypted_credentials = encrypted
            row.profile_metadata = payload.metadata
            try:
                db.commit()
            except IntegrityError:
                db.rollback()
                raise ConflictError("Broker profile label already exists.") from None
            db.refresh(row)
            return BrokerProfileResponse.from_model(row, mask_credentials(payload.credentials))
        return await run_db(self._session_factory, update)

    async def get_profile(self, profile_id: uuid.UUID) -> BrokerProfileResponse:
        def _load(db: Session) -> BrokerProfileResponse:
            row = BrokerProfileRepository(db).get_owned(self._user_pk, profile_id)
            if row is None:
                raise NotFoundError(f"Broker profile '{profile_id}' not found.")
            return _decrypt_and_mask(row)

        return await run_db(self._session_factory, _load)

    async def delete_profile(self, profile_id: uuid.UUID) -> BrokerProfileDeleteResponse:
        def _delete(db: Session) -> tuple[str, str]:
            row = BrokerProfileRepository(db).delete_owned(self._user_pk, profile_id)
            if row is None:
                raise NotFoundError(f"Broker profile '{profile_id}' not found.")
            return str(row.id), row.label

        deleted_id, label = await run_db(self._session_factory, _delete)
        logger.info(
            "Deleted broker profile id=%s label=%r user=%s",
            deleted_id,
            label,
            self._user_id,
        )
        return BrokerProfileDeleteResponse(
            status="ok",
            message=f"Broker profile '{label}' deleted.",
            id=deleted_id,
        )
