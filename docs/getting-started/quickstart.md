# Quickstart (Docker)

Bring up Conductor on a single machine with Docker Compose.

Canonical file: `conductor-core/docker-compose.yml`.

---

## Prerequisites

- Docker + Docker Compose
- Repo-root `.env` with at least `SECRET_KEY` (plus `BROKER_VAULT_KEY` outside `development`, and optional `BYBIT_TESTNET_*` keys only if deploying without a Broker Vault profile)
- Set `COOKIE_SECURE=false` in `.env` when opening the UI over plain HTTP (`http://127.0.0.1:5500`); keep `COOKIE_SECURE=true` (Compose default) when serving over HTTPS (for example via `tailscale serve`)
- Run all commands from the repo root

---

## First time

```bash
# 1. Configure secrets in repo-root .env
#    Set SECRET_KEY, POSTGRES_*, and COOKIE_SECURE=false for local HTTP

# 2. Build images (trading-node uses the "build" Compose profile)
docker compose -f conductor-core/docker-compose.yml --profile build build trading-node
docker compose -f conductor-core/docker-compose.yml build conductor backend frontend
```

On startup, `backend/entrypoint.sh` automatically runs `alembic upgrade head` (retrying up to 10 times while PostgreSQL initializes) before starting `uvicorn`. You can also run migrations explicitly before bringing up the stack:

```bash
docker compose -f conductor-core/docker-compose.yml up -d postgres
docker compose -f conductor-core/docker-compose.yml run --rm backend alembic upgrade head
```

---

## Start core services

```bash
docker compose -f conductor-core/docker-compose.yml up -d
# or selectively: postgres → redis → backend → backtest-worker → conductor → frontend
```

| Service | Role | Host port |
|---------|------|-----------|
| `postgres` | Users, strategies, presets, broker profiles, `trading_nodes`, backtests, audit | `5432` |
| `redis` | Control bus, rate limits, idempotency, WS tickets | `6379` |
| `backend` | FastAPI API (internal on `conductor-net`:8000, proxied via nginx `/api/`) | — |
| `backtest-worker` | Queued historical backtest runner (`docker.sock`, `/catalog`) | — |
| `conductor` | Shared orchestrator (`docker.sock`) | — |
| `frontend` | Vite + React UI + nginx `/api/` reverse proxy | **5500** |

Trading nodes appear dynamically after **deploy** (`conductor.role=trading-node`), and ephemeral backtest containers run during queued jobs (`conductor.role=backtest`).

---

## Verify

```bash
docker compose -f conductor-core/docker-compose.yml ps
curl http://127.0.0.1:5500/api/v1/health/ready
```

- UI: http://127.0.0.1:5500
- API (via nginx proxy): http://127.0.0.1:5500/api/v1

**Frontend development** (hot reload, `/api` proxy to local backend on `:8000`):

```bash
cd frontend && npm install && npm run dev
```

See [Frontend (Vite + React)](../developers/frontend.md).

Next: [First deploy](first-deploy.md) · [Environment](environment.md) · [Troubleshooting](../guides/troubleshooting.md)

---

## Rebuild after code changes

```bash
docker compose -f conductor-core/docker-compose.yml build backend
docker compose -f conductor-core/docker-compose.yml up -d --force-recreate backend backtest-worker

docker compose -f conductor-core/docker-compose.yml build frontend
docker compose -f conductor-core/docker-compose.yml up -d --force-recreate frontend

docker compose -f conductor-core/docker-compose.yml build conductor
docker compose -f conductor-core/docker-compose.yml up -d --force-recreate conductor

docker compose -f conductor-core/docker-compose.yml --profile build build trading-node
# Redeploy workers (and re-run backtests) to pick up a new trading-node image
```

---

## Stop

```bash
docker compose -f conductor-core/docker-compose.yml down
# Also remove spawned trading nodes:
docker ps -q --filter label=conductor.role=trading-node | xargs -r docker rm -f
```
