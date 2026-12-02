# Phase 4: RESTful Routes, Typed Schemas & Uniform Errors

## What is happening in this phase
Refactor the API endpoints to follow clean RESTful resource conventions, add explicit Pydantic `response_model`s on every route, and standardize error responses across the backend.

---

## Why
Looking at [backend/app/api/v1/dashboard.py](../backend/app/api/v1/dashboard.py):
- **Mixed REST + RPC URLs:** `GET /dashboard/strategies` and `POST /dashboard/strategies/{slug}/access` are resource-oriented, while node actions use RPC verbs in paths (`POST /dashboard/deploy`, `POST /dashboard/nodes/stop`, `POST /dashboard/nodes/delete`, `POST /dashboard/nodes/snapshot`) with `node_id` stuffed in the JSON body.
- **Untyped responses:** Several routes return `dict[str, Any]` without a `response_model` and expose internal debug payloads like `"raw": event`. That breaks OpenAPI type safety and makes breaking changes easy to miss.
- **Inconsistent error shapes:** Most errors return `{"detail": "string"}`, while `node_gone` returns `{"detail": {"code": "node_gone", "message": ..., "node_count": ...}}`.

---

## Rough idea of how
1. **Clean REST resource endpoints (grouping under `/api/v1`):**
   - `GET /api/v1/nodes` — list active nodes for current user
   - `POST /api/v1/nodes` — deploy a new node (replaces `POST /dashboard/deploy`, returns `201 Created`)
   - `GET /api/v1/nodes/{node_id}` — single node status/details
   - `DELETE /api/v1/nodes/{node_id}` — delete node & free quota (replaces `POST /dashboard/nodes/delete`, returns `200` or `204`)
   - `POST /api/v1/nodes/{node_id}/run` | `stop` | `restart` | `halt` | `reset` — state-transition commands with `node_id` in the path
   - `GET /api/v1/nodes/{node_id}/snapshot` — observe snapshot (`GET` instead of `POST`, since it is read-only)
   - `GET /api/v1/traders` and `GET /api/v1/trades` (or keep under `/observe/` or `/dashboard/`)
   - *Optional transition period:* Keep deprecated aliases for old `/dashboard/*` paths with `deprecated=True` in FastAPI for one release, or migrate [frontend/src/](../frontend/src/) and [backend/bruno/](../backend/bruno/) in the same PR.
2. **Typed Pydantic schemas (`backend/app/schemas/`):**
   - Add `NodeResponse`, `NodeListResponse`, `NodeActionResponse`, `NodeSnapshotResponse`, `TraderSummaryResponse`, `TradeOverviewResponse`, and `DashboardStatusResponse`.
   - Strip `"raw": event` internal Redis structures from public responses.
3. **Standard error envelope:**
   - Standardize error payloads (e.g., `{"detail": "...", "code": "quota_exceeded" | "node_gone" | ..., "meta": {...}}`) via custom exception classes in `app/core/errors.py`.

---

## How to verify
- Open `/docs` (Swagger UI) and confirm every endpoint has typed request/response schemas and clean REST paths.
- Update [frontend/src/pages/DashboardPage.tsx](../frontend/src/pages/DashboardPage.tsx), [frontend/src/lib/api.ts](../frontend/src/lib/api.ts), and [backend/bruno/](../backend/bruno/) to use the new endpoints and verify all UI flows work end-to-end.
