"""Unified application exceptions and FastAPI exception handlers."""
from __future__ import annotations

from typing import Any

from fastapi import FastAPI
from fastapi import HTTPException
from fastapi import Request
from fastapi import status
from fastapi.encoders import jsonable_encoder
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

from app.core.logging import get_logger

logger = get_logger(__name__)


class AppError(Exception):
    """Base structured error rendered into the standard error envelope."""

    def __init__(
        self,
        status_code: int,
        detail: str,
        code: str,
        *,
        meta: dict[str, Any] | None = None,
        headers: dict[str, str] | None = None,
    ) -> None:
        super().__init__(detail)
        self.status_code = status_code
        self.detail = detail
        self.code = code
        self.meta: dict[str, Any] = dict(meta) if meta is not None else {}
        self.headers: dict[str, str] | None = dict(headers) if headers is not None else None


class BadRequestError(AppError):
    def __init__(
        self,
        detail: str,
        *,
        code: str = "bad_request",
        meta: dict[str, Any] | None = None,
    ) -> None:
        super().__init__(status.HTTP_400_BAD_REQUEST, detail, code, meta=meta)


class UnauthorizedError(AppError):
    def __init__(
        self,
        detail: str = "Not authenticated.",
        *,
        code: str = "unauthorized",
        meta: dict[str, Any] | None = None,
        headers: dict[str, str] | None = None,
    ) -> None:
        super().__init__(
            status.HTTP_401_UNAUTHORIZED,
            detail,
            code,
            meta=meta,
            headers=headers,
        )


class ForbiddenError(AppError):
    def __init__(
        self,
        detail: str = "Forbidden.",
        *,
        code: str = "forbidden",
        meta: dict[str, Any] | None = None,
    ) -> None:
        super().__init__(status.HTTP_403_FORBIDDEN, detail, code, meta=meta)


class NotFoundError(AppError):
    def __init__(
        self,
        detail: str,
        *,
        code: str = "not_found",
        meta: dict[str, Any] | None = None,
    ) -> None:
        super().__init__(status.HTTP_404_NOT_FOUND, detail, code, meta=meta)


class ConflictError(AppError):
    def __init__(
        self,
        detail: str,
        *,
        code: str = "conflict",
        meta: dict[str, Any] | None = None,
    ) -> None:
        super().__init__(status.HTTP_409_CONFLICT, detail, code, meta=meta)


class QuotaExceededError(AppError):
    def __init__(
        self,
        detail: str,
        *,
        code: str = "quota_exceeded",
        meta: dict[str, Any] | None = None,
    ) -> None:
        super().__init__(status.HTTP_409_CONFLICT, detail, code, meta=meta)


class NodeGoneError(AppError):
    def __init__(
        self,
        detail: str,
        *,
        code: str = "node_gone",
        meta: dict[str, Any] | None = None,
    ) -> None:
        super().__init__(status.HTTP_410_GONE, detail, code, meta=meta)


class RateLimitedError(AppError):
    def __init__(
        self,
        detail: str = "Too many requests.",
        *,
        code: str = "rate_limited",
        retry_after: int = 60,
        meta: dict[str, Any] | None = None,
    ) -> None:
        self.retry_after = retry_after
        super().__init__(
            status.HTTP_429_TOO_MANY_REQUESTS,
            detail,
            code,
            meta=meta,
            headers={"Retry-After": str(retry_after)},
        )


class BadGatewayError(AppError):
    def __init__(
        self,
        detail: str,
        *,
        code: str = "bad_gateway",
        meta: dict[str, Any] | None = None,
    ) -> None:
        super().__init__(status.HTTP_502_BAD_GATEWAY, detail, code, meta=meta)


class ServiceUnavailableError(AppError):
    def __init__(
        self,
        detail: str,
        *,
        code: str = "service_unavailable",
        meta: dict[str, Any] | None = None,
    ) -> None:
        super().__init__(status.HTTP_503_SERVICE_UNAVAILABLE, detail, code, meta=meta)


class GatewayTimeoutError(AppError):
    def __init__(
        self,
        detail: str,
        *,
        code: str = "gateway_timeout",
        meta: dict[str, Any] | None = None,
    ) -> None:
        super().__init__(status.HTTP_504_GATEWAY_TIMEOUT, detail, code, meta=meta)


def error_payload(
    detail: str,
    code: str,
    meta: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Build the standard JSON error envelope."""
    return {
        "detail": detail,
        "code": code,
        "meta": meta or {},
    }


def _normalize_http_exception(
    exc: StarletteHTTPException,
) -> tuple[str, str, dict[str, Any]]:
    fallback_code = f"http_{exc.status_code}"
    if isinstance(exc.detail, dict):
        payload = dict(exc.detail)
        raw_code = payload.pop("code", None)
        code = str(raw_code) if raw_code else fallback_code
        if payload.get("message") is not None:
            detail = str(payload.pop("message"))
        elif payload.get("detail") is not None:
            detail = str(payload.pop("detail"))
        else:
            detail = str(exc.detail)
        return detail, code, jsonable_encoder(payload)

    detail = str(exc.detail) if exc.detail is not None else ""
    return detail, fallback_code, {}


def register_exception_handlers(app: FastAPI) -> None:
    """Register uniform JSON error handlers across the FastAPI app."""

    @app.exception_handler(AppError)
    async def app_error_handler(_request: Request, exc: AppError) -> JSONResponse:
        return JSONResponse(
            status_code=exc.status_code,
            content=error_payload(
                exc.detail,
                exc.code,
                jsonable_encoder(exc.meta),
            ),
            headers=exc.headers,
        )

    async def http_exception_handler(
        _request: Request,
        exc: StarletteHTTPException,
    ) -> JSONResponse:
        detail, code, meta = _normalize_http_exception(exc)
        return JSONResponse(
            status_code=exc.status_code,
            content=error_payload(detail, code, meta),
            headers=exc.headers,
        )

    app.add_exception_handler(StarletteHTTPException, http_exception_handler)
    app.add_exception_handler(HTTPException, http_exception_handler)

    @app.exception_handler(RequestValidationError)
    async def validation_exception_handler(
        _request: Request,
        exc: RequestValidationError,
    ) -> JSONResponse:
        return JSONResponse(
            status_code=getattr(status, "HTTP_422_UNPROCESSABLE_CONTENT", 422),
            content=error_payload(
                detail="Validation failed.",
                code="validation_error",
                meta={"errors": jsonable_encoder(exc.errors())},
            ),
        )

    @app.exception_handler(Exception)
    async def unhandled_exception_handler(
        _request: Request,
        exc: Exception,
    ) -> JSONResponse:
        logger.exception("Unhandled exception: %s", exc)
        return JSONResponse(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            content=error_payload(
                detail="Internal server error.",
                code="internal_error",
            ),
        )
