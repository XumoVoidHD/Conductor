"""Shared keyset/cursor pagination helpers for SQL-backed list endpoints."""
from __future__ import annotations

import base64
import json
import uuid
from datetime import datetime
from datetime import timezone

from app.core.errors import BadRequestError


def _to_utc(dt: datetime) -> datetime:
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def encode_cursor(created_at: datetime, item_id: uuid.UUID) -> str:
    """Encode a deterministic ``(created_at, id)`` keyset tuple as an opaque token."""
    payload = json.dumps(
        {"c": _to_utc(created_at).isoformat(), "i": str(item_id)},
        separators=(",", ":"),
    ).encode("utf-8")
    return base64.urlsafe_b64encode(payload).decode("ascii").rstrip("=")


def decode_cursor(cursor: str) -> tuple[datetime, uuid.UUID]:
    """Decode an opaque keyset cursor or raise ``BadRequestError``."""
    raw = cursor.strip()
    if not raw:
        raise BadRequestError("Invalid pagination cursor.", code="invalid_cursor")
    try:
        padding = "=" * (-len(raw) % 4)
        decoded = base64.urlsafe_b64decode(raw + padding).decode("utf-8")
        data = json.loads(decoded)
        if not isinstance(data, dict):
            raise ValueError("Cursor payload must be an object.")
        created_raw = data.get("c")
        id_raw = data.get("i")
        if not isinstance(created_raw, str) or not isinstance(id_raw, str):
            raise ValueError("Cursor payload missing fields.")
        created_at = _to_utc(datetime.fromisoformat(created_raw))
        item_id = uuid.UUID(id_raw)
        return created_at, item_id
    except Exception as exc:
        raise BadRequestError("Invalid pagination cursor.", code="invalid_cursor") from exc


def validate_pagination_params(
    *,
    cursor: str | None,
    offset: int | None,
) -> tuple[datetime, uuid.UUID] | None:
    """Validate mutually exclusive ``cursor`` / ``offset`` params and decode cursor."""
    if cursor is not None and offset is not None:
        raise BadRequestError(
            "Cannot specify both 'cursor' and 'offset'.",
            code="invalid_pagination",
        )
    if cursor is not None:
        return decode_cursor(cursor)
    return None
