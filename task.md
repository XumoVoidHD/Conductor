# Conductor — Tasks, Bug Fixes & Improvements

## 1. Critical Bug Fixes (Broken Today)

- [x] **Fix `ModuleNotFoundError: No module named 'shared'` in `conductor-backend`**
  - [backend/Dockerfile](backend/Dockerfile) only copies `alembic/` and `app/` (build context in [conductor-core/docker-compose.yml](conductor-core/docker-compose.yml) is `../backend`).
  - [backend/app/api/v1/dashboard.py](backend/app/api/v1/dashboard.py), [backend/app/services/dashboard_service.py](backend/app/services/dashboard_service.py), and [backend/app/services/strategy_discovery.py](backend/app/services/strategy_discovery.py) import `shared.artifacts` and read `strategies/`.
  - **Fix:** Build `backend` from repo root `..` (like `conductor`), copy `shared/` and `strategies/` (or install `shared/` as a package), and update `REPO_ROOT` resolution.

- [ ] **Reconcile `conductor_node` `NodeRegistry` on startup**
  - [conductor_node/service.py](conductor_node/service.py) starts with an empty in-memory `NodeRegistry()`.
  - After a `conductor-orchestrator` restart, `conductor` forgets running/stopped containers and returns `node <id> not found`, which causes `DashboardService.node_action()` to soft-delete active `trading_nodes` rows in Postgres.
  - **Fix:** On `conductor_node` startup, scan existing Docker containers with label `conductor.role=trading-node` (and/or reconcile against Postgres `trading_nodes`) to repopulate `NodeRegistry` and reserve used `control_port`s.

- [x] **Build `conductor-trading-node:latest` image**
  - `trading-node` is under `profiles: ["build"]` in [conductor-core/docker-compose.yml](conductor-core/docker-compose.yml), so `docker compose up` does not build it; deploying any node will fail with `ImageNotFound` until built (`docker compose -f conductor-core/docker-compose.yml --profile build build trading-node`).

- [x] **Run Alembic migrations automatically on `backend` startup**
  - Fresh Postgres volumes start with no tables (`relation "users" does not exist`) because [backend/Dockerfile](backend/Dockerfile) starts `uvicorn` directly without `alembic upgrade head`.
  - **Fix:** Add an entrypoint or prestart command running `alembic upgrade head` before `uvicorn`.

---

## 2. Architecture & Reliability Improvements

- [x] **Replace unbounded Redis `events` list + `LRANGE` polling**
  - [conductor_node/redis_bus.py](conductor_node/redis_bus.py) `LPUSH`es to `conductor:events` with no `LTRIM`/TTL, and [backend/app/services/conductor_client.py](backend/app/services/conductor_client.py) polls `LRANGE 0 29` every `0.25s`.
  - **Fix:** Use per-correlation reply keys (`LPUSH conductor:reply:<correlation_id>` + `EXPIRE` + `BRPOP`) or Redis Streams with consumer groups.

- [ ] **Container health & dead-node detection (Heartbeats)**
  - Currently dead containers are only detected when a user runs a command (`list`, `run`, `stop`, etc.).
  - **Fix:** Add periodic Docker container / TCP health checks or heartbeats to keep `trading_nodes.status` accurate.

- [ ] **Make `backend` Docker socket usage optional or isolated**
  - `backend` mounts `/var/run/docker.sock` solely for `DockerLogStreamService` (`docker logs -f`). Consider routing log streaming through `conductor` or Redis Streams if you want `backend` without Docker socket privileges.

---

## 3. Security Hardening

- [ ] **Access JWT (in-memory) + `HttpOnly` Refresh Token auth over Tailscale Serve HTTPS**
  - Short-lived Access JWT (10–15 min) kept in React memory (remove `localStorage` JWT storage in [frontend/src/lib/auth-context.tsx](frontend/src/lib/auth-context.tsx)).
  - Long-lived Refresh Token stored in Postgres (`refresh_tokens` with rotation + reuse detection) and sent in an `HttpOnly`, `Secure`, `SameSite=Lax` cookie via `/api/v1/auth/refresh` and `/api/v1/auth/logout`.
  - Bind `frontend` to `127.0.0.1:5500:5500` and expose via `tailscale serve --bg 5500` so `Secure` cookies and `wss://` work over HTTPS.

- [ ] **Remove broker secrets from container env vars**
  - [conductor_node/docker_runtime.py](conductor_node/docker_runtime.py) passes full `bootstrap.json` (including Bybit API key/secret) in `CONDUCTOR_BOOTSTRAP_JSON`, exposing secrets via `docker inspect`. Since `conductor-nodes` volume is already mounted, read from `/app/data/nodes/<node_id>/bootstrap.json` only.

- [ ] **Lock down internal service ports & secrets**
  - Bind `postgres` (`5432`) and `redis` (`6379`) in [conductor-core/docker-compose.yml](conductor-core/docker-compose.yml) to `127.0.0.1` (or remove host port mappings if not needed outside Docker).
  - Set a strong `SECRET_KEY` in `.env` instead of the `"change-me-in-production"` default in [backend/app/core/config.py](backend/app/core/config.py).
  - Restrict `CORS_ORIGINS` in production/Tailscale deployments (or rely exclusively on the Nginx same-origin proxy).
  - Replace `?token=<jwt>` on WebSocket log URLs ([backend/app/core/ws_auth.py](backend/app/core/ws_auth.py)) with short-lived single-use WS tickets so JWTs don't land in Nginx/proxy logs.

---

## 4. Repo Cleanup & Testing

- [ ] **Remove committed build artifacts & legacy frontend**
  - Untrack/remove `frontend/dist/` (add to `.gitignore`) and archive/remove `frontend/legacy/` if no longer used.

- [ ] **Clean up stale root scripts & compose references**
  - Fix or remove [worker.py](worker.py) (currently imports gitignored `learn.run_ibkr_live`) and [control.py](control.py) if superseded by `trading_node/` + `conductor_node/`.
  - Update deprecated notices in root [docker-compose.yml](docker-compose.yml) and [db/docker-compose.yml](db/docker-compose.yml) from `conductor-core/compose.yaml` to `conductor-core/docker-compose.yml`.

- [ ] **Add automated test suites**
  - Add `pytest` tests for `backend` (auth, quotas, strategy discovery, mock conductor client), `conductor_node` (registry, port allocation, command handlers), and `trading_node` (bootstrap, TCP command protocol).
  - Add frontend unit/integration tests (`vitest` / React Testing Library) + CI workflow.

---

## 5. Features to Implement

### Credentials & Multi-Broker Support
- [ ] **Per-user encrypted Broker Vault** (DB model + masked REST endpoints) so users bring their own Bybit / IBKR credentials instead of sharing `.env` keys.
- [ ] **Remove hardcoded `"bybit"` adapter** in `DashboardService.deploy_strategy` and let users choose broker profile at deploy time.
- [ ] **IBKR Gateway sidecar lifecycle** managed by `conductor_node` (per-user IB login, paper/live ports).

### Trading Modes & Strategy Lifecycle
- [ ] **Wire Paper mode** (Nautilus sandbox profile) from the header mode switcher through `deploy_strategy` → `trading_node`.
- [ ] **Wire Backtest mode** (backtest job runner API + results/metrics view in dashboard).
- [ ] **Strategy Vault enhancements:** Zip/package upload and strategy versioning/revisions.
- [ ] **Runtime strategy actions:** Expose `halt` and `reset` buttons in the UI (API already exists), plus runtime `attach` / `detach` / `apply_config`.

### Observe & UI
- [ ] **Live WebSocket trades/positions feed** (push updates instead of polling `GET /dashboard/trades`).
- [ ] **Full Redis Streams observe pipeline** for decoupled metrics, fills, and logs.
- [ ] **Command/event audit log** per user/node (track who deployed, started, halted, or deleted a node and when).
