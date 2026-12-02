# Phase 10: Observability, Correlation IDs & Audit Trail

## What is happening in this phase
Add end-to-end `X-Request-ID` tracing across FastAPI → Redis → `conductor_node`, structured JSON logging, and an immutable `audit_events` API for tracking control actions.

---

## Why
- **Hard to trace failures across services:** When a deploy or stop fails, logs are scattered across `conductor-backend`, `conductor-orchestrator`, and `conductor-tn-*` with no shared request ID tying an HTTP call to a Redis command and container spawn.
- **No action history:** If a user (or admin) wants to know *when* a strategy was started, halted, deleted, or shared, Postgres only keeps the current `trading_nodes.status` and `deleted_at` timestamp — there is no audit log.

---

## Rough idea of how
1. **Request ID middleware (`backend/app/core/logging.py` & `main.py`):**
   - Read incoming `X-Request-ID` header (or generate a UUID4), store it in a Python `contextvars.ContextVar`, inject it into every log record, and echo `X-Request-ID` in every HTTP response header.
   - Pass `request_id` alongside `correlation_id` in Redis commands (`ConductorClient`) so [conductor_node/service.py](../conductor_node/service.py) logs the exact same `request_id`.
2. **Structured JSON logs:**
   - Add a `LOG_FORMAT=json|text` setting so production Docker logs emit single-line JSON (`ts`, `level`, `logger`, `request_id`, `user_id`, `node_id`, `msg`), making searching/filtering easy.
3. **Audit trail (`audit_events` table + `GET /api/v1/audit`):**
   - Record key mutations (`auth.login`, `strategy.register`, `strategy.grant_access`, `node.deploy`, `node.run`, `node.halt`, `node.stop`, `node.delete`) with `user_id`, `action`, `resource_type`, `resource_id`, `outcome`, `request_id`, and `created_at`.
   - Expose paginated `GET /api/v1/audit` (scoped to `current_user`, or all users for `ADMIN`).

---

## How to verify
- Send any API request with `-H "X-Request-ID: test-123"` and confirm:
  - The response header returns `X-Request-ID: test-123`.
  - Both `docker logs conductor-backend` and `docker logs conductor-orchestrator` include `request_id=test-123`.
- Deploy and halt a node, then query `GET /api/v1/audit` and confirm both events appear in chronological order.

Implementation details, verification and immutability limits: [Phase 10 operations](../docs/phase-10-observability.md).
