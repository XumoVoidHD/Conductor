"""Authentication routes."""
from __future__ import annotations

from fastapi import APIRouter
from fastapi import Depends
from fastapi import Request
from fastapi import Response
from fastapi import status
from fastapi.responses import JSONResponse
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.database import get_db
from app.core.deps import get_current_user
from app.core.errors import UnauthorizedError
from app.core.errors import error_payload
from app.db.models.user import User
from app.schemas.auth import LogoutResponse
from app.schemas.auth import TokenResponse
from app.schemas.auth import UserLoginRequest
from app.schemas.auth import UserRegisterRequest
from app.schemas.auth import UserResponse
from app.schemas.common import ErrorEnvelope
from app.services.auth_service import AuthService

router = APIRouter(prefix="/auth", tags=["auth"])


def _set_refresh_cookie(response: Response, raw_token: str) -> None:
    settings = get_settings()
    response.set_cookie(
        key=settings.refresh_cookie_name,
        value=raw_token,
        httponly=True,
        secure=settings.cookie_secure,
        samesite=settings.cookie_samesite,
        path="/api/v1/auth",
        max_age=settings.refresh_token_expire_days * 86400,
    )


def _clear_refresh_cookie(response: Response) -> None:
    settings = get_settings()
    response.delete_cookie(
        key=settings.refresh_cookie_name,
        path="/api/v1/auth",
        httponly=True,
        secure=settings.cookie_secure,
        samesite=settings.cookie_samesite,
    )


@router.post(
    "/register",
    response_model=UserResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Register a new user",
    description=(
        "Create a new account. Password is hashed before storage. "
        "Username and email must be unique."
    ),
    responses={
        status.HTTP_409_CONFLICT: {
            "model": ErrorEnvelope,
            "description": "Username or email already exists",
        },
    },
)
def register(
    payload: UserRegisterRequest,
    db: Session = Depends(get_db),
) -> UserResponse:
    service = AuthService(db)
    user = service.register(payload)
    return UserResponse.model_validate(user)


@router.post(
    "/login",
    response_model=TokenResponse,
    summary="Log in",
    description=(
        "Authenticate with username and password. Returns a short-lived JWT access token "
        "and sets an HttpOnly refresh cookie. Send the access token as "
        "`Authorization: Bearer <token>` on protected routes."
    ),
    responses={
        status.HTTP_401_UNAUTHORIZED: {
            "model": ErrorEnvelope,
            "description": "Invalid credentials",
        },
    },
)
def login(
    payload: UserLoginRequest,
    response: Response,
    db: Session = Depends(get_db),
) -> TokenResponse:
    token_resp, raw_refresh = AuthService(db).login(payload)
    _set_refresh_cookie(response, raw_refresh)
    return token_resp


@router.post(
    "/refresh",
    response_model=TokenResponse,
    summary="Refresh access token",
    description=(
        "Validate and rotate the HttpOnly refresh cookie, returning a fresh JWT access token. "
        "Reusing an already rotated refresh token revokes the entire token family."
    ),
    responses={
        status.HTTP_401_UNAUTHORIZED: {
            "model": ErrorEnvelope,
            "description": "Invalid, expired, or reused refresh token",
        },
    },
)
def refresh(
    request: Request,
    response: Response,
    db: Session = Depends(get_db),
) -> TokenResponse | JSONResponse:
    settings = get_settings()
    raw_token = request.cookies.get(settings.refresh_cookie_name)
    try:
        token_resp, new_raw = AuthService(db).refresh(raw_token)
    except UnauthorizedError as exc:
        err_resp = JSONResponse(
            status_code=status.HTTP_401_UNAUTHORIZED,
            content=error_payload(exc.detail, exc.code, exc.meta),
        )
        _clear_refresh_cookie(err_resp)
        return err_resp
    _set_refresh_cookie(response, new_raw)
    return token_resp


@router.post(
    "/logout",
    response_model=LogoutResponse,
    summary="Log out",
    description="Revoke the current refresh token (if present) and clear the refresh cookie.",
)
def logout(
    request: Request,
    response: Response,
    db: Session = Depends(get_db),
) -> LogoutResponse:
    settings = get_settings()
    raw_token = request.cookies.get(settings.refresh_cookie_name)
    AuthService(db).logout(raw_token)
    _clear_refresh_cookie(response)
    return LogoutResponse(detail="Logged out.")


@router.get(
    "/me",
    response_model=UserResponse,
    summary="Current user",
    description="Return the authenticated user from the Bearer token.",
)
def me(current_user: User = Depends(get_current_user)) -> UserResponse:
    return UserResponse.model_validate(current_user)
