"""Application logging and outer ASGI request context."""
from __future__ import annotations

import logging
from app.core.config import get_settings
from shared.observability import configure_logging, log_context, validated_request_id


def setup_logging() -> None:
    settings = get_settings()
    configure_logging(settings.log_format, settings.log_level.upper())


def get_logger(name: str) -> logging.Logger:
    return logging.getLogger(name)


class RequestContextMiddleware:
    """Wrap ServerErrorMiddleware too, so generated 500s retain the ID."""
    def __init__(self, app):
        self.app = app

    def __getattr__(self, name):
        return getattr(self.app, name)

    async def __call__(self, scope, receive, send):
        if scope['type'] != 'http':
            return await self.app(scope, receive, send)
        values = [v for k, v in scope.get('headers', []) if k.lower() == b'x-request-id']
        rid = validated_request_id(values[0].decode('latin1') if len(values) == 1 else None)
        async def traced_send(message):
            if message['type'] == 'http.response.start':
                message['headers'] = [(k, v) for k, v in message.get('headers', []) if k.lower() != b'x-request-id'] + [(b'x-request-id', rid.encode('ascii'))]
            await send(message)
        with log_context(request=rid):
            await self.app(scope, receive, traced_send)
