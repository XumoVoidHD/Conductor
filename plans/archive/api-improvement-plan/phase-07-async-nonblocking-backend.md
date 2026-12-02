# Phase 7: True Async Non-Blocking Backend & DB Session Hygiene

## What is happening in this phase
Convert blocking network I/O in `ConductorClient` and `node_control_client` to `asyncio`, replace `ThreadPoolExecutor` workarounds with `asyncio.gather`, and stop holding Postgres connections open while waiting on Redis or TCP sockets.

---

## Why
- **Blocked worker threads & held DB connections:** Currently [backend/app/api/v1/dashboard.py](../backend/app/api/v1/dashboard.py) uses synchronous `def` routes with `Depends(get_db)`. When `deploy`, `list_nodes`, `list_traders`, or `list_trades` runs, a FastAPI thread-pool thread stays blocked waiting on Redis (`up to 20s`) or multiple trading-node TCP sockets (`up to 15s`), **and** holds a SQLAlchemy DB pool connection checked out the entire time.
- Under concurrent load (e.g., dashboard polling `/nodes` and `/trades` every few seconds across users), this can exhaust the SQLAlchemy connection pool (`QueuePool` limit) and AnyIO worker thread pool.
- Meanwhile, [backend/app/api/v1/logs.py](../backend/app/api/v1/logs.py) already uses `async def` and `redis.asyncio`, so moving the rest of the I/O to async unifies the codebase.

---

## Rough idea of how
1. **Async Redis & TCP clients:**
   - Replace sync `redis.Redis` in [backend/app/services/conductor_client.py](../backend/app/services/conductor_client.py) with a shared `redis.asyncio.Redis` pool initialized in FastAPI `lifespan` (`app.state.redis`).
   - Replace blocking `socket.create_connection` in [backend/app/services/node_control_client.py](../backend/app/services/node_control_client.py) with `asyncio.open_connection` + `asyncio.wait_for(..., timeout=...)`.
2. **Async bounded concurrency for observe fan-out:**
   - Convert `list_traders` and `list_trades` in [backend/app/services/dashboard_service.py](../backend/app/services/dashboard_service.py) to `async def` using `asyncio.Semaphore(5)` + `asyncio.gather(...)` instead of `ThreadPoolExecutor`.
3. **Short-lived DB transactions (release before slow I/O):**
   - Structure `deploy_strategy` and `node_action` so DB reads (quota check, ownership check, strategy lookup) finish and release/commit before awaiting Redis/TCP, then perform the final DB status write in a quick follow-up session/transaction.

---

## How to verify
- Run concurrent requests (e.g., 20 simultaneous `GET /nodes` + `GET /trades` + `POST /nodes` calls with a slow/unreachable trading node) and confirm the backend stays responsive and never hits SQLAlchemy pool timeout errors.
