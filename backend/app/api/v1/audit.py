"""Read-only, actor-scoped audit history."""
from fastapi import APIRouter, Depends, Query
from sqlalchemy import select, func, tuple_
from app.core.deps import get_current_user, get_session_factory
from app.core.database import run_db
from app.core.pagination import encode_cursor, validate_pagination_params
from app.db.models.audit_event import AuditEvent
from app.db.models.user import UserRole

router = APIRouter(prefix='/audit', tags=['audit'])


@router.get('')
async def list_audit(
    limit: int = Query(50, ge=1, le=200),
    offset: int | None = Query(None, ge=0),
    cursor: str | None = Query(
        None,
        description='Opaque keyset cursor returned as next_cursor by a previous page (mutually exclusive with offset).',
    ),
    current_user=Depends(get_current_user),
    factory=Depends(get_session_factory),
):
    decoded_cursor = validate_pagination_params(cursor=cursor, offset=offset)
    effective_offset = offset or 0

    def load(db):
        filters = [] if current_user.role == UserRole.ADMIN else [AuditEvent.user_id == current_user.id]
        stmt = select(AuditEvent).where(*filters)
        if decoded_cursor is not None:
            cursor_ts, cursor_id = decoded_cursor
            stmt = stmt.where(tuple_(AuditEvent.created_at, AuditEvent.id) > (cursor_ts, cursor_id))
        stmt = stmt.order_by(AuditEvent.created_at, AuditEvent.id)
        if decoded_cursor is None and effective_offset > 0:
            stmt = stmt.offset(effective_offset)
        fetched = list(db.scalars(stmt.limit(limit + 1)).all())
        has_more = len(fetched) > limit
        rows = fetched[:limit]
        next_cursor = encode_cursor(rows[-1].created_at, rows[-1].id) if has_more and rows else None
        return dict(
            items=[
                dict(
                    id=str(row.id),
                    user_id=str(row.user_id) if row.user_id else None,
                    action=row.action,
                    resource_type=row.resource_type,
                    resource_id=row.resource_id,
                    outcome=row.outcome,
                    request_id=row.request_id,
                    created_at=row.created_at,
                )
                for row in rows
            ],
            total=db.scalar(select(func.count()).select_from(AuditEvent).where(*filters)),
            limit=limit,
            offset=effective_offset,
            has_more=has_more,
            next_cursor=next_cursor,
        )

    return await run_db(factory, load)
