"""Read-only, actor-scoped audit history."""
from fastapi import APIRouter, Depends, Query
from sqlalchemy import select, func
from app.core.deps import get_current_user, get_session_factory
from app.core.database import run_db
from app.db.models.audit_event import AuditEvent
from app.db.models.user import UserRole

router = APIRouter(prefix='/audit', tags=['audit'])


@router.get('')
async def list_audit(limit: int = Query(50, ge=1, le=200), offset: int = Query(0, ge=0),
                     current_user=Depends(get_current_user), factory=Depends(get_session_factory)):
    def load(db):
        filters = [] if current_user.role == UserRole.ADMIN else [AuditEvent.user_id == current_user.id]
        rows = db.scalars(select(AuditEvent).where(*filters).order_by(AuditEvent.created_at, AuditEvent.id).limit(limit).offset(offset)).all()
        return dict(items=[dict(id=str(row.id), user_id=str(row.user_id) if row.user_id else None,
            action=row.action, resource_type=row.resource_type, resource_id=row.resource_id,
            outcome=row.outcome, request_id=row.request_id, created_at=row.created_at) for row in rows],
            total=db.scalar(select(func.count()).select_from(AuditEvent).where(*filters)), limit=limit, offset=offset)
    return await run_db(factory, load)
