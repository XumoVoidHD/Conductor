# Phase 1: Container Packaging, Auto-Migrations & Health Checks

## What is happening in this phase
1. Fix the `conductor-backend` Docker build so it includes the `shared/` package (and `strategies/` catalog files).
2. Make `conductor-backend` run `alembic upgrade head` automatically before starting Uvicorn.
3. Upgrade `/health` into proper liveness vs. readiness checks (verifying Postgres and Redis connectivity).

---

## Why
- **Broken endpoint in Docker:** Right now, [conductor-core/docker-compose.yml](../conductor-core/docker-compose.yml) builds `backend` with `context: ../backend`, and [backend/Dockerfile](../backend/Dockerfile) only copies `alembic/` and `app/`. However, [backend/app/api/v1/dashboard.py](../backend/app/api/v1/dashboard.py) and [backend/app/services/strategy_discovery.py](../backend/app/services/strategy_discovery.py) import `shared.artifacts`. Inside `conductor-backend`, `import shared` currently raises `ModuleNotFoundError`, breaking `POST /api/v1/dashboard/strategies/register`.
- **Fresh DB failures:** Without auto-migrations on startup, bringing up a fresh Postgres volume leaves all tables missing (`UndefinedTable: relation "users" does not exist`) until someone manually runs `alembic upgrade head`.
- **Shallow healthcheck:** `GET /health` in [backend/app/main.py](../backend/app/main.py) always returns `{"status": "ok"}` even if Postgres or Redis goes down after startup.

---

## Rough idea of how
1. **Docker build context:**
   - Change `backend.build.context` in [conductor-core/docker-compose.yml](../conductor-core/docker-compose.yml) from `../backend` to `..` and `dockerfile: backend/Dockerfile` (matching `conductor`).
   - Update [backend/Dockerfile](../backend/Dockerfile) to copy `backend/requirements.txt`, `backend/alembic.ini`, `backend/alembic/`, `backend/app/`, `shared/`, and `strategies/`, and check `REPO_ROOT` path resolution in [backend/app/core/config.py](../backend/app/core/config.py) so `REPO_ROOT / "strategies"` resolves to `/app/strategies` inside the container.
2. **Startup migrations:**
   - Add a small `backend/entrypoint.sh` (or compose command) that runs `alembic upgrade head` before `exec uvicorn app.main:app --host 0.0.0.0 --port 8000`.
3. **Health endpoints:**
   - Keep `GET /health` (or `/health/live`) fast for basic process liveness.
   - Add `GET /health/ready` executing `SELECT 1` on Postgres and `PING` on Redis, returning `200` when both are healthy or `503 Service Unavailable` with component statuses when degraded.

---

## How to verify
- Rebuild `backend` and verify `docker exec conductor-backend python -c "import shared; print(shared)"` succeeds.
- Register a strategy via `POST /api/v1/dashboard/strategies/register` against the containerized backend.
- Hit `GET /health/ready` and confirm `postgres: ok` and `redis: ok`.
