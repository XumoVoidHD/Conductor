# Local development

---

## Layout

| Path | Role |
|------|------|
| `conductor-core/docker-compose.yml` | Full stack (`postgres`, `redis`, `backend`, `backtest-worker`, `conductor`, `frontend`, plus `--profile build` `trading-node`) |
| `backend/` | FastAPI API, Alembic migrations (`entrypoint.sh`), and `backtest_worker` |
| `conductor_node/` | Orchestrator (`docker_runtime`, port registry, reconciliation) |
| `trading_node/` | Worker runtime, brokers, TCP control server, and backtest runner |
| `strategies/` | Bundled Nautilus strategies (`strategies.*`) |
| `shared/` | Shared artifact store and TCP client helpers |
| `frontend/` | Vite 7 + React 19 UI (served by nginx on `:5500` in Docker) |
| `docs/` | Project documentation |

---

## Typical loop

1. Build the worker image (required before deploying live/paper nodes or running backtests):
   ```bash
   docker compose -f conductor-core/docker-compose.yml --profile build build trading-node
   ```
2. Start the core stack:
   ```bash
   docker compose -f conductor-core/docker-compose.yml up -d --build
   ```
   - `backend/entrypoint.sh` runs `alembic upgrade head` automatically on startup (retrying while Postgres initializes) before launching `uvicorn`.
   - `backtest-worker` reuses `conductor-backend:latest` and starts once `backend` is healthy (`depends_on: backend`).
   - `frontend` runs nginx on `http://127.0.0.1:5500` and proxies `/api/` (HTTP + WebSockets) directly to `http://backend:8000` over `conductor-net`.
3. Rebuild services after code changes:
   - **Backend / backtest worker:** rebuild `backend` and recreate `backtest-worker` if needed (`up -d --build --no-deps backend && docker compose -f conductor-core/docker-compose.yml up -d --force-recreate backtest-worker`).
   - **Conductor:** `docker compose -f conductor-core/docker-compose.yml up -d --build --no-deps conductor`.
   - **Frontend (Docker):** `docker compose -f conductor-core/docker-compose.yml up -d --build --no-deps frontend`.
   - **Trading node:** re-run `--profile build build trading-node` after `trading_node/` or bundled `strategies/` changes, then redeploy workers.
4. **Host-side Vite / FastAPI dev:** `conductor-core/docker-compose.yml` keeps `backend` internal on `conductor-net` (not published on host `:8000`). If running `cd frontend && npm ci && npm run dev`, Vite proxies `/api` to `http://127.0.0.1:8000`, so run `uvicorn app.main:app --reload --port 8000` (with `PYTHONPATH=backend:.`) against compose `postgres` and `redis`.
5. Open `http://127.0.0.1:5500`, or use [Bruno](../guides/bruno.md) when the backend is exposed on `:8000`.

---

## Hot tips

- **Frontend:** see [Frontend (Vite + React)](frontend.md)
- **Manual migrations:** `backend/entrypoint.sh` auto-migrates on container start; run `docker compose -f conductor-core/docker-compose.yml run --rm backend alembic upgrade head` manually only when targeting a fresh DB from a host `uvicorn` process.
- **Port allocator:** unique host ports require Conductor rebuild; delete old nodes if stuck.
- **Quota ghosts:** soft-delete via `DELETE /api/v1/nodes/{node_id}` or gone-node path.

---

## Tests & quality

Use the [isolated automated test setup](../phase-11-testing.md) for `backend/tests/`, `tests/`, `scripts/check_api_contract.py`, `trading_node/tests/`, and frontend build checks. [Bruno](../guides/bruno.md) requests in `backend/bruno/` support manual API testing.

---

## Docs

Edit Markdown under `docs/`.
