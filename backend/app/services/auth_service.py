"""Authentication business logic."""
from __future__ import annotations

import uuid
from shared.observability import log_context, request_id
from datetime import UTC
from datetime import datetime
from datetime import timedelta

from fastapi import HTTPException
from fastapi import status
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.errors import ConflictError
from app.core.errors import UnauthorizedError
from app.core.logging import get_logger
from app.core.security import create_access_token
from app.core.security import generate_refresh_token
from app.core.security import hash_password
from app.core.security import hash_refresh_token
from app.core.security import verify_password
from app.db.models.refresh_token import RefreshToken
from app.services.audit import append_event
from app.db.models.user import User
from app.db.models.user import UserRole
from app.repositories.refresh_token_repository import RefreshTokenRepository
from app.repositories.user_repository import UserRepository
from app.schemas.auth import TokenResponse
from app.schemas.auth import UserLoginRequest
from app.schemas.auth import UserRegisterRequest
from app.schemas.auth import UserResponse

logger = get_logger(__name__)


class AuthService:
    def __init__(self, db: Session) -> None:
        self._db = db
        self._users = UserRepository(db)
        self._refresh_tokens = RefreshTokenRepository(db)

    def _mint_tokens(
        self,
        user: User,
        *,
        rotate_from: RefreshToken | None = None,
    ) -> tuple[TokenResponse, str]:
        """Issue an access JWT and persist (or rotate) a hashed refresh token."""
        settings = get_settings()
        raw_refresh = generate_refresh_token()
        token_hash = hash_refresh_token(raw_refresh)
        expires_at = datetime.now(UTC) + timedelta(days=settings.refresh_token_expire_days)

        if rotate_from is None:
            self._refresh_tokens.create(
                user_id=user.id,
                token_hash=token_hash,
                family_id=uuid.uuid4(),
                expires_at=expires_at,
            )
        else:
            self._refresh_tokens.rotate(
                rotate_from,
                new_token_hash=token_hash,
                expires_at=expires_at,
            )

        access_token = create_access_token(
            subject=str(user.id),
            extra_claims={"username": user.username, "role": user.role.value},
        )
        return (
            TokenResponse(
                access_token=access_token,
                token_type="bearer",
                user=UserResponse.model_validate(user),
            ),
            raw_refresh,
        )

    def register(self, payload: UserRegisterRequest) -> User:
        username = payload.username.strip()
        email = payload.email.strip().lower()
        password = payload.password

        logger.info("Registration attempt username=%s email=%s", username, email)

        if self._users.get_by_username(username) is not None:
            logger.warning("Registration conflict: username already exists")
            raise ConflictError("Username already exists.")

        if self._users.get_by_email(email) is not None:
            logger.warning("Registration conflict: email already exists")
            raise ConflictError("Email already exists.")

        try:
            password_hash = hash_password(password)
            user = self._users.create(
                username=username,
                email=email,
                password_hash=password_hash,
                role=UserRole.USER,
                trading_nodes=2,
            )
        except Exception:
            logger.exception("Unexpected error during user registration")
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail="Unable to register user.",
            ) from None

        logger.info("User registered id=%s username=%s", user.id, user.username)
        return user

    def login(self, payload: UserLoginRequest) -> tuple[TokenResponse, str]:
        username = payload.username.strip()
        user = self._users.get_by_username(username)
        actor = user.id if user is not None else None
        try:
            if user is None or not user.is_active or not verify_password(payload.password, user.password_hash):
                raise UnauthorizedError("Invalid username or password.")
            token_response, raw_refresh = self._mint_tokens(user)
        except Exception:
            self._db.rollback()
            append_event(self._db, user_id=actor, action='auth.login', resource_type='user',
                         resource_id=actor, outcome='failure')
            raise
        append_event(self._db, user_id=actor, action='auth.login', resource_type='user',
                     resource_id=actor, outcome='success')
        with log_context(request=request_id.get(), user=str(actor)):
            logger.info("Login succeeded")
        return token_response, raw_refresh

    def refresh(self, raw_refresh_token: str | None) -> tuple[TokenResponse, str]:
        """Validate, detect reuse on, and rotate a refresh token."""
        if not raw_refresh_token or not raw_refresh_token.strip():
            raise UnauthorizedError("Missing refresh token.", code="invalid_refresh_token")

        token_hash = hash_refresh_token(raw_refresh_token)
        token = self._refresh_tokens.get_by_hash(token_hash)
        if token is None:
            raise UnauthorizedError("Invalid refresh token.", code="invalid_refresh_token")

        # Serialize all rotations/revocations for this token family under the active tx,
        # then re-read with FOR UPDATE + populate_existing to observe committed changes.
        self._refresh_tokens.lock_family(token.family_id)
        token = self._refresh_tokens.get_by_hash(
            token_hash,
            for_update=True,
            populate_existing=True,
        )
        if token is None:
            raise UnauthorizedError("Invalid refresh token.", code="invalid_refresh_token")

        if token.revoked_at is not None or token.replaced_by_id is not None:
            self._refresh_tokens.revoke_family(token.family_id)
            logger.warning(
                "Refresh token reuse detected; revoked family_id=%s user_id=%s",
                token.family_id,
                token.user_id,
            )
            raise UnauthorizedError(
                "Refresh token reuse detected; session revoked.",
                code="refresh_token_reused",
            )

        expires_at = token.expires_at
        if expires_at.tzinfo is None:
            expires_at = expires_at.replace(tzinfo=UTC)
        if expires_at <= datetime.now(UTC):
            self._refresh_tokens.revoke(token)
            raise UnauthorizedError("Refresh token expired.", code="invalid_refresh_token")

        user = self._users.get_by_id(token.user_id)
        if user is None or not user.is_active:
            self._refresh_tokens.revoke_family(token.family_id)
            raise UnauthorizedError(
                "User not found or inactive.",
                code="invalid_refresh_token",
            )

        token_response, new_raw_token = self._mint_tokens(user, rotate_from=token)
        logger.info(
            "Refresh ok id=%s username=%s family_id=%s",
            user.id,
            user.username,
            token.family_id,
        )
        return token_response, new_raw_token

    def logout(self, raw_refresh_token: str | None) -> None:
        """Idempotently revoke the entire token family under the family lock."""
        if not raw_refresh_token or not raw_refresh_token.strip():
            return
        token_hash = hash_refresh_token(raw_refresh_token)
        token = self._refresh_tokens.get_by_hash(token_hash)
        if token is not None:
            self._refresh_tokens.lock_family(token.family_id)
            revoked_count = self._refresh_tokens.revoke_family(token.family_id)
            if revoked_count:
                logger.info(
                    "Logout revoked family_id=%s (%d token(s)) user_id=%s",
                    token.family_id,
                    revoked_count,
                    token.user_id,
                )
