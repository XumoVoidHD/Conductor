# Phase 8: Pagination, Filtering, Idempotency & Rate Limiting

## What is happening in this phase
Add pagination and query filtering to list endpoints, idempotency protection for node deployments, and basic rate limiting on sensitive routes.

---

## Why
1. **Unbounded list payloads:** `GET /nodes`, `GET /strategies`, and especially `GET /trades` ([backend/app/services/dashboard_service.py](../backend/app/services/dashboard_service.py)) currently return every open position, order, and **every fill** across all active nodes in a single JSON payload. Over weeks of live trading, hundreds or thousands of fills will slow down serialization and UI rendering.
2. **Duplicate deploys on network retry:** If a client clicks Deploy twice or retries after a slow connection, two separate `POST` deploy requests create two nodes and eat two quota slots.
3. **Brute-force / spam protection:** `/api/v1/auth/login`, `/api/v1/auth/register`, and deploy endpoints currently have no rate limiting.

---

## Rough idea of how
1. **Pagination & filtering:**
   - Add standard query params (`limit: int = 50`, `offset: int = 0` or `cursor`) and optional filters (`?node_id=`, `?broker=`, `?status=`, `?side=`) to `GET /trades` and `GET /nodes` / `GET /strategies`.
   - Return standardized pagination metadata (`items`, `total`, `limit`, `offset`, `has_more`) while keeping backwards-compatible list fields during transition if needed.
   - Optionally allow `trading_node`'s TCP `snapshot` / `trades` command to take a `limit` on recent fills so large histories aren't serialized over the control socket either.
2. **Idempotent deploys (`Idempotency-Key` header):**
   - Support an optional `Idempotency-Key` header on node deploy (`POST /nodes` / `/dashboard/deploy`).
   - Cache `(user_id, idempotency_key) -> response` in Redis for e.g. 5 minutes (`SET NX` lock while in flight) so duplicate retries return the original node instead of spawning a second container.
3. **Redis-backed rate limiting:**
   - Add a lightweight FastAPI dependency using Redis `INCR` + `EXPIRE` sliding/fixed window (e.g., max 10 login attempts/min per IP+username, max 5 deploys/min per user), returning `429 Too Many Requests` with `Retry-After`.

---

## How to verify
- Send two `POST` deploy calls with the same `Idempotency-Key` and verify only one container is spawned and both return the same `node_id`.
- Verify `GET /trades?limit=10&offset=0&node_id=tn-...` returns at most 10 items with accurate totals.
- Exceed the login rate limit in a test script and verify `429` + `Retry-After` is returned.
