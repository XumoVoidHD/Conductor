"""Record service outcomes without persisting payloads or exception text."""
import asyncio
from functools import wraps
from app.core.database import run_db
from app.db.models.audit_event import AuditEvent
from shared.observability import dispatch_state, log_context, request_id, validated_request_id


def append_event(db, *, user_id, action, resource_type, resource_id, outcome):
    db.add(AuditEvent(user_id=user_id, action=action, resource_type=resource_type,
        resource_id=str(resource_id)[:255] if resource_id is not None else None,
        outcome=outcome, request_id=validated_request_id(request_id.get())))
    db.commit()


class UnchangedAuditResult(dict):
    """Successful no-op, already represented by the original mutation event."""


def audited(action, resource_type):
    """Wrap the actual operation, inside idempotency cache boundaries."""
    def decorate(fn):
        @wraps(fn)
        async def wrapped(self, *args, **kwargs):
            actual_action = f'node.{args[0]}' if action == 'node.action' else action
            if action == 'node.action' and args[0] not in {'run', 'halt', 'stop', 'delete'}:
                return await fn(self, *args, **kwargs)
            resource = args[1] if action == 'node.action' else (args[0] if args and isinstance(args[0], str) else None)
            if action == "node.deploy":
                resource = None  # No node exists until Conductor returns its identifier.
            token = dispatch_state.set(None)
            with log_context(request=request_id.get(), user=str(self._user_pk),
                             node=resource if resource_type == 'node' else None):
                try:
                    try:
                        result = await fn(self, *args, **kwargs)
                    except (Exception, asyncio.CancelledError):
                        outcome = dispatch_state.get() or 'failure'
                        await run_db(self._session_factory, lambda db: append_event(db,
                            user_id=self._user_pk, action=actual_action, resource_type=resource_type,
                            resource_id=resource, outcome=outcome))
                        raise
                    if isinstance(result, UnchangedAuditResult):
                        return dict(result)
                    if isinstance(result, dict):
                        resource = result.get('node_id') or result.get('slug') or resource
                    await run_db(self._session_factory, lambda db: append_event(db,
                        user_id=self._user_pk, action=actual_action, resource_type=resource_type,
                        resource_id=resource, outcome='success'))
                    return result
                finally:
                    dispatch_state.reset(token)
        return wrapped
    return decorate
