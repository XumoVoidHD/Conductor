# Environment variables

Single `.env` at **repo root**. Settings in `backend/app/core/config.py` load repo-root `.env` (plus `backend/.env` if present), and `conductor-core/docker-compose.yml` passes `.env` into `backend` and `backtest-worker`.

---

## Template

```env
# --- PostgreSQL ---
POSTGRES_HOST=127.0.0.1
POSTGRES_PORT=5432
POSTGRES_USER=conductor
POSTGRES_PASSWORD=conductor
POSTGRES_DB=conductor
# Optional full SQLAlchemy override:
# DATABASE_URL=postgresql+psycopg://conductor:conductor@127.0.0.1:5432/conductor

# --- API & Logging ---
ENVIRONMENT=development
DEBUG=false
LOG_FORMAT=text
LOG_LEVEL=INFO
CORS_ORIGINS=http://127.0.0.1:5500,http://localhost:5500,http://127.0.0.1:3000,http://localhost:3000

# --- Auth, Cookies & WebSockets ---
SECRET_KEY=change-me-to-a-long-random-string
JWT_ALGORITHM=HS256
ACCESS_TOKEN_EXPIRE_MINUTES=15
REFRESH_TOKEN_EXPIRE_DAYS=14
REFRESH_COOKIE_NAME=conductor_refresh
COOKIE_SECURE=false
COOKIE_SAMESITE=lax
WS_TICKET_TTL_SEC=30

# --- Broker Vault (Fernet key; required outside development/test) ---
BROKER_VAULT_KEY=

# --- Rate Limiting & Idempotency ---
RATE_LIMIT_ENABLED=true
RATE_LIMIT_AUTH_PER_MIN=10
RATE_LIMIT_DEPLOY_PER_MIN=5
TRUSTED_PROXY_IPS=127.0.0.1,::1,172.16.0.0/12,10.0.0.0/8
IDEMPOTENCY_TTL_SEC=300
IDEMPOTENCY_IN_FLIGHT_TTL_SEC=60

# --- Legacy Bybit Fallback (used only when deploying without a Broker Vault profile) ---
BYBIT_ENVIRONMENT=testnet
BYBIT_API_KEY=
BYBIT_API_SECRET=
BYBIT_TESTNET_API_KEY=
BYBIT_TESTNET_API_SECRET=
BYBIT_PRODUCT_TYPE=linear
BYBIT_INSTRUMENT_ID=BTCUSDT-LINEAR.BYBIT

# --- Conductor / Redis ---
REDIS_URL=redis://127.0.0.1:6379/0
CONDUCTOR_COMMANDS_KEY=conductor:commands
CONDUCTOR_EVENTS_KEY=conductor:events
CONDUCTOR_REPLY_KEY_PREFIX=conductor:reply
CONDUCTOR_REPLY_TTL_SEC=60
CONDUCTOR_EVENTS_MAX_LEN=200
CONDUCTOR_EVENT_TIMEOUT_SEC=20
OBSERVE_EVENTS_STREAM=observe:events
CONDUCTOR_NODES_DIR=data/nodes
CONDUCTOR_CONTROL_PORT_BASE=9000
CONDUCTOR_NODE_RUNTIME=subprocess
TRADING_NODE_IMAGE=conductor-trading-node:latest
DOCKER_NETWORK=conductor-net
DOCKER_PUBLISH_CONTROL_PORT=false

# --- Backtest Worker (Compose defaults shown) ---
BACKTEST_TIMEOUT_SECONDS=120
BACKTEST_OUTPUT_VOLUME=conductor-backtest-runs
BACKTEST_OUTPUT_DIR=/backtest-runs
```

> **HTTP vs HTTPS cookies:** `COOKIE_SECURE` defaults to `true` in `backend/app/core/config.py` and `conductor-core/docker-compose.yml` (`${COOKIE_SECURE:-true}`). Set `COOKIE_SECURE=false` in `.env` for local plain HTTP (`http://127.0.0.1:5500`); keep `COOKIE_SECURE=true` behind HTTPS (such as `tailscale serve`).

In `conductor-core/docker-compose.yml`, services override hostnames to service names (`postgres`, `redis`) and set `CONDUCTOR_NODE_RUNTIME=docker`, `DOCKER_PUBLISH_CONTROL_PORT=true`, `DOCKER_NODES_VOLUME=conductor-nodes`, and `CONDUCTOR_NODES_DIR=/app/data/nodes`.

---

## Variable reference

| Variable | Default | Used by | Purpose |
|----------|---------|---------|---------|
| `POSTGRES_HOST`, `POSTGRES_PORT`, `POSTGRES_USER`, `POSTGRES_PASSWORD`, `POSTGRES_DB`, `DATABASE_URL` | `127.0.0.1:5432`, `conductor` | `backend`, `backtest-worker` | PostgreSQL connection |
| `ENVIRONMENT`, `DEBUG` | `development`, `false` | `backend` | Runtime mode and production secret enforcement |
| `LOG_FORMAT`, `LOG_LEVEL` | `text`, `INFO` | `backend`, `conductor` | Structured `json` or `text` logging and verbosity |
| `CORS_ORIGINS` | local `:5500`/`:3000` + Tailscale host | `backend` | Allowed browser origins |
| `SECRET_KEY`, `JWT_ALGORITHM` | `change-me-in-production`, `HS256` | `backend` | JWT access token signing (>=32 chars outside `development`) |
| `ACCESS_TOKEN_EXPIRE_MINUTES` | `15` | `backend` | Short-lived JWT access token TTL |
| `REFRESH_TOKEN_EXPIRE_DAYS`, `REFRESH_COOKIE_NAME` | `14`, `conductor_refresh` | `backend` | Rotating `HttpOnly` refresh cookie lifetime and name |
| `COOKIE_SECURE`, `COOKIE_SAMESITE` | `true`, `lax` | `backend` | Refresh cookie `Secure` and `SameSite` (`lax`/`strict`/`none`) flags |
| `WS_TICKET_TTL_SEC` | `30` | `backend` | Single-use Redis WebSocket log ticket TTL (seconds) |
| `BROKER_VAULT_KEY` | `""` (dev derives from `SECRET_KEY`) | `backend` | 32-byte URL-safe base64 Fernet key for encrypting broker profiles; required outside `development`/`test` |
| `RATE_LIMIT_ENABLED`, `RATE_LIMIT_AUTH_PER_MIN`, `RATE_LIMIT_DEPLOY_PER_MIN` | `true`, `10`, `5` | `backend` | Redis-backed per-minute auth and deploy rate limits |
| `TRUSTED_PROXY_IPS` | `127.0.0.1,::1,172.16.0.0/12,10.0.0.0/8` | `backend` | CIDRs/IPs trusted to supply `X-Forwarded-For` for rate-limit client IP extraction |
| `IDEMPOTENCY_TTL_SEC`, `IDEMPOTENCY_IN_FLIGHT_TTL_SEC` | `300`, `60` | `backend` | Redis `Idempotency-Key` response cache and in-flight lock TTLs on deploy |
| `BYBIT_*` | `testnet`, `linear`, `BTCUSDT-LINEAR.BYBIT` | `backend` | Legacy shared Bybit fallback when deploying without a Broker Vault profile |
| `REDIS_URL`, `CONDUCTOR_*` | `redis://127.0.0.1:6379/0` | `backend`, `conductor` | Redis control bus keys, reply TTL, and wait timeout (`CONDUCTOR_EVENT_TIMEOUT_SEC=20`) |
| `OBSERVE_EVENTS_STREAM` | `observe:events` | `backend`, `trading-node` | Redis Streams fallback for node log observation |
| `CONDUCTOR_NODE_RUNTIME`, `CONDUCTOR_CONTROL_PORT_BASE`, `DOCKER_*`, `TRADING_NODE_IMAGE` | `subprocess`, `9000`, `conductor-net` | `conductor` | Worker spawn mode (`docker` in Compose), port allocation, image, and Docker volume/network |
| `BACKTEST_TIMEOUT_SECONDS` | `120` | `backtest-worker` | Max runtime per isolated backtest container (seconds) |
| `BACKTEST_OUTPUT_VOLUME`, `BACKTEST_OUTPUT_DIR` | `conductor-backtest-runs`, `/backtest-runs` | `backtest-worker` | Shared Docker volume and mount path for `result.json` output |

Never commit real secrets. Per-user Broker Vault profiles are the primary credential mechanism — see [Broker credentials](../concepts/broker-credentials.md).

---

## Frontend (build-time)

The Docker `frontend` image (`frontend/Dockerfile`) builds with `ARG VITE_API_BASE=""` so all API and WebSocket calls use **same-origin relative URLs** (`/api/v1/...`) routed through the nginx reverse proxy (`frontend/nginx.conf` → `http://backend:8000`).

- **Docker Compose (`frontend` service):** uses `VITE_API_BASE=""` automatically — no `frontend/.env` needed.
- **Local Vite dev (`npm run dev`):** `vite.config.ts` proxies `/api` to `http://127.0.0.1:8000` (including WebSockets) and ignores `VITE_API_BASE` (`API_BASE = ""` in dev).
- **Standalone static build on a separate host:** copy `frontend/.env.example` to `frontend/.env` and set `VITE_API_BASE=http://127.0.0.1:8000` before `npm run build`, and add the frontend origin to backend `CORS_ORIGINS`.

See [Frontend (Vite + React)](../developers/frontend.md) and [Quickstart](quickstart.md).
