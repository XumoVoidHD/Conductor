"""Dependency-free request context and safe process log formatting."""
from __future__ import annotations

import contextvars
import copy
import json
import logging
import re
import sys
import traceback
import uuid
from contextlib import contextmanager
from datetime import datetime, timezone

dispatch_state = contextvars.ContextVar('dispatch_state', default=None)
request_id = contextvars.ContextVar('request_id', default=None)
user_id = contextvars.ContextVar('user_id', default=None)
node_id = contextvars.ContextVar('node_id', default=None)


def validated_request_id(value: str | None) -> str:
    return value if isinstance(value, str) and value and re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9._:-]{0,127}', value) else str(uuid.uuid4())


@contextmanager
def log_context(*, request=None, user=None, node=None):
    tokens = [(var, var.set(value)) for var, value in (
        (request_id, request), (user_id, user), (node_id, node))]
    try:
        yield
    finally:
        for var, token in reversed(tokens):
            var.reset(token)


def redact(value: str) -> str:
    # Cover common credential assignments, auth schemes, URLs and JWTs. Do not
    # log payloads: arbitrary unlabelled secrets cannot be recognized reliably.
    value = re.sub(r'''(?im)\b(cookie|set-cookie|authorization|(?:conductor_)?bootstrap(?:_json)?)["']?\s*[:=]\s*[^\r\n]*''', r'\1=[REDACTED]', value)
    value = re.sub(r'(?i)([a-z][a-z0-9+.-]*://)[^\s/@]+:[^\s/@]+@', r'\1[REDACTED]@', value)
    value = re.sub(r'(?i)\b(Bearer|Basic)\s+[^\s,;]+', r'\1 [REDACTED]', value)
    value = re.sub(r'''(?ix)(["']?(?:authorization|cookie|set-cookie|password|api[_-]?key|api[_-]?secret|access[_-]?token|refresh[_-]?token|token|ticket|secret|credentials|(?:conductor_)?bootstrap(?:_json)?)["']?\s*[:=]\s*)(?:"[^"]*"|'[^']*'|[^\s,;]+)''', r'\1[REDACTED]', value)
    value = re.sub(r'\beyJ[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+', '[REDACTED]', value)
    return value


class SafeFormatter(logging.Formatter):
    def __init__(self, log_format='text'):
        super().__init__()
        self.log_format = log_format

    def format(self, record):
        record = copy.copy(record)
        # Existing call sites sometimes pass exceptions as formatting arguments.
        # Never interpolate exception values (SQL parameters can be included).
        if isinstance(record.args, tuple):
            record.args = tuple(type(arg).__name__ if isinstance(arg, BaseException) else arg for arg in record.args)
        elif isinstance(record.args, dict):
            record.args = {key: type(arg).__name__ if isinstance(arg, BaseException) else arg for key, arg in record.args.items()}
        if record.name == 'uvicorn.access':
            # Access URLs may carry websocket tickets or other opaque query
            # credentials. Keep status; application logs carry the request ID.
            status = record.args[-1] if isinstance(record.args, tuple) and record.args else None
            record.msg, record.args = 'HTTP response status=%s', (status,)
        data = dict(timestamp=datetime.fromtimestamp(record.created, timezone.utc).isoformat(),
                    level=record.levelname, logger=record.name,
                    request_id=request_id.get(), user_id=user_id.get(), node_id=node_id.get(),
                    message=redact(record.getMessage()))
        if record.exc_info:
            # Keep actionable stack locations and type; exception values/locals
            # often contain SQL parameters, bootstrap JSON or arbitrary secrets.
            data['exception'] = dict(type=record.exc_info[0].__name__,
                frames=[dict(file=f.filename, line=f.lineno, function=f.name)
                        for f in traceback.extract_tb(record.exc_info[2])])
        if self.log_format == 'json':
            return json.dumps(data, default=str, ensure_ascii=True)
        return ' | '.join(f'{key}={json.dumps(value, default=str)}' for key, value in data.items())


def configure_logging(log_format='text', level='INFO'):
    if log_format not in {'json', 'text'}:
        raise ValueError('LOG_FORMAT must be json or text')
    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(SafeFormatter(log_format))
    logging.basicConfig(handlers=[handler], level=level, force=True)
    for name in ('uvicorn', 'uvicorn.error', 'uvicorn.access'):
        logger = logging.getLogger(name)
        logger.handlers.clear()
        logger.propagate = True
    # SQL statements and bound parameters may contain secrets even in debug.
    logging.getLogger('sqlalchemy.engine').setLevel(logging.WARNING)
