<div align="center">

# Conductor

**Multi-tenant control plane for deploying, monitoring, and backtesting algorithmic trading strategies.**

[![CI](https://github.com/XumoVoidHD/Conductor/actions/workflows/ci.yml/badge.svg)](https://github.com/XumoVoidHD/Conductor/actions/workflows/ci.yml)
![Python](https://img.shields.io/badge/Python-3.12%20%7C%203.13-3776AB?logo=python&logoColor=white)
![FastAPI](https://img.shields.io/badge/FastAPI-0.115+-009688?logo=fastapi&logoColor=white)
![React](https://img.shields.io/badge/React-19%20%2B%20TypeScript-61DAFB?logo=react&logoColor=111111)
![Docker](https://img.shields.io/badge/Docker-Compose-2496ED?logo=docker&logoColor=white)

[Live Deployment](https://conductor.dpdns.org) · [Documentation](docs/README.md) · [Architecture](docs/architecture/architecture.md) · [Quickstart](docs/getting-started/quickstart.md) · [API Reference](docs/api/dashboard.md) · [Status & Roadmap](docs/status-and-roadmap.md)

</div>

---

**Conductor** turns single-node [Nautilus Trader](https://nautilustrader.io/) deployments into a multi-tenant platform with user isolation, encrypted broker credential management, reusable strategy presets, Docker worker orchestration, deterministic catalog backtesting with QuantStats reports, and a modern React workspace.

You write standard Nautilus `Strategy` classes; Conductor owns tenancy, secrets, lifecycle, quotas, and observability.

> **Live Deployment (Open Access):** [https://conductor.dpdns.org](https://conductor.dpdns.org) — sign in with the built-in demo credentials (`admin` / `admin`, via the **Fill** button on the login card) or register a new account.

---

## Key Capabilities

- **Multi-Tenant Control Plane & Auth (`backend/`)**
  - RESTful `/api/v1/*` API (with deprecated `/api/v1/dashboard/*` aliases) built on FastAPI, SQLAlchemy 2, PostgreSQL, and Alembic (`001`–`016` auto-applied on startup).
  - Argon2id password hashing, short-lived in-memory access JWTs, rotating `HttpOnly` refresh cookies (`refresh_tokens` with reuse detection), and single-use 30s Redis WebSocket log tickets.
  - Redis fixed-window rate limiting, `Idempotency-Key` deploy deduplication, `X-Request-ID` correlation tracing, secret-safe JSON/text logging, and append-only PostgreSQL `audit_events`.
- **Encrypted Broker Vault (`broker_profiles`)**
  - Per-user Fernet-encrypted credentials (`BROKER_VAULT_KEY`) with masked reads for **Binance**, **Bybit**, and **Interactive Brokers**.
  - Enforces Paper vs. Live mode compatibility and IBKR paper/live port & `DU`/`DF` account-prefix safety guards (plus optional `.env` Bybit fallback for local dev).
- **Strategy Vault & Private Presets (`strategies`, `strategy_presets`)**
  - Ships 8 ready-to-run SYSTEM strategies (`running_ping`, `hello_bars`, `ema_cross`, `rsi_cross`, `ping_bars`, `macd_cross`, `bollinger_reversion`, `donchian_breakout`).
  - Supports user registration via `local://`, `s3://`, or `gs://` artifact URIs, explicit `strategy_access` sharing, and private reusable `StrategyConfig` presets.
- **Docker Orchestration & Startup Reconciliation (`conductor_node/`)**
  - Single shared Redis-driven orchestrator managing per-user quota-capped `trading-node` containers, unique TCP control ports (`9000+`), and per-correlation Redis reply queues (`conductor:reply:{correlation_id}`).
  - Rebuilds its in-memory `NodeRegistry` and port reservations from existing Docker containers on startup (`reconcile.py`).
- **Out-of-Band Observe & Cached Results (`trading_node/snapshot.py`, `node_results.py`)**
  - Direct TCP `snapshot` / `summary` probes collect positions, orders, fills, commissions, mark-price unrealized PnL, balances, and indicators without bottlenecking the orchestrator.
  - Persists `trading_nodes.last_snapshot` on live reads and prior to `stop` / `restart` so `GET /api/v1/nodes/{node_id}/results` stays inspectable even after workers stop.
  - Streams live container logs over authenticated WebSockets (Docker `logs -f` with Redis `observe:events` fallback).
- **Isolated Nautilus Backtesting & QuantStats (`backtest-worker`, `trading_node/backtest.py`)**
  - Durable Postgres `backtest_jobs` queue executed inside ephemeral, network-disabled (`network_mode="none"`), read-only `trading-node` containers against a Nautilus `ParquetDataCatalog` (`data/catalog`).
  - Supports direct bar replay and on-the-fly **`1m → higher timeframe`** bar aggregation (`LAST-INTERNAL@1-MINUTE-EXTERNAL`), persisting QuantStats HTML tearsheets, metrics, equity curves, trades, and fills in `backtest_reports`.
- **Modern React Workspace (`frontend/`)**
  - Vite 7, React 19, TypeScript, Tailwind CSS, TanStack Query, and React Router v7 (`BrowserRouter`) served behind Nginx (`:5500`) with same-origin `/api/` HTTP & WebSocket proxying.

---

## Architecture

Conductor separates **control** (durable lifecycle commands through Redis & the shared orchestrator) from **observe** (direct TCP queries to workers + persisted snapshots) and runs **backtests** in isolated network-off containers.

```mermaid
flowchart TB
    Client["Browser (React Router v7) / Bruno"] -->|"HTTP + JWT / Cookie / WS"| Nginx["Frontend Nginx (:5500)"]
    Nginx -->|"^~ /api/ (HTTP & WS)"| API["FastAPI Backend (backend:8000)"]

    API --> PG[("PostgreSQL 16 — users, vaults, nodes, backtests, audit")]
    API <-->|"conductor:commands & conductor:reply:{id}"| Redis[("Redis 7")]

    Redis <-->|"BRPOP & Replies"| Conductor["Conductor Orchestrator (startup Docker reconcile)"]
    Conductor -->|"Spawn & TCP Control"| Nodes["Trading Nodes (Nautilus Docker / Subprocess)"]
    API -->|"Direct TCP: snapshot / summary"| Nodes
    API -->|"Docker logs -f / observe:events"| Nodes
    Nodes -->|"Live & Paper Orders / Data"| Brokers["Binance · Bybit · IBKR"]

    PG -->|"Poll queued backtest_jobs"| BTWorker["backtest-worker"]
    BTWorker -->|"Spawn network_mode=none"| BTContainer["Isolated Backtest Container (trading_node.backtest)"]
    Catalog[("ParquetDataCatalog — data/catalog (:ro)")] --> BTContainer
    BTContainer -->|"QuantStats HTML + Trades"| PG
```

> **Two layers of control:** **Node orchestration** manages the worker container/process (`deploy`, `stop`, `restart`, `delete`), while **in-node control** manages the Nautilus strategy (`run`, `halt`, `reset`). Stopping a worker captures its final snapshot and **keeps the quota slot**; deleting it destroys the runtime and **frees the slot**.

Deep dive: [Architecture](docs/architecture/architecture.md) · [Data flows](docs/architecture/data-flows.md) · [Control vs observe](docs/concepts/control-vs-observe.md)

---

## Quickstart (Docker)

Run the full stack on one host using [`conductor-core/docker-compose.yml`](conductor-core/docker-compose.yml).

### 1. Configure `.env`

Create a repo-root `.env` file (see [Environment variables](docs/getting-started/environment.md) for the full template):

```env
POSTGRES_USER=conductor
POSTGRES_PASSWORD=conductor
POSTGRES_DB=conductor

SECRET_KEY=replace-with-a-long-random-secret
# Required outside development; optional in development
BROKER_VAULT_KEY=

# Set false for local plain HTTP (http://127.0.0.1:5500); keep true behind HTTPS (e.g. Tailscale Serve)
COOKIE_SECURE=false
CORS_ORIGINS=http://127.0.0.1:5500,http://localhost:5500
```

### 2. Build & Start Services

Run from the repository root:

```bash
# Build the trading-node worker image (under the "build" profile) and core images
docker compose -f conductor-core/docker-compose.yml --profile build build trading-node
docker compose -f conductor-core/docker-compose.yml build backend conductor frontend

# Start PostgreSQL, Redis, backend (auto-runs Alembic migrations 001–016),
# backtest-worker, conductor orchestrator, and frontend
docker compose -f conductor-core/docker-compose.yml up -d
```

### 3. Verify & Open

```bash
docker compose -f conductor-core/docker-compose.yml ps
curl http://127.0.0.1:5500/api/v1/health/ready
# Expected: {"status":"ok","checks":{"postgres":"ok","redis":"ok"}}
```

- **Dashboard:** [http://127.0.0.1:5500](http://127.0.0.1:5500)
- **API (via Nginx proxy):** `http://127.0.0.1:5500/api/v1`

For your first Broker Vault profile, Preset, and Worker deployment, follow [First deploy](docs/getting-started/first-deploy.md).

### Frontend Hot-Reload Dev Server

To iterate on the React UI with Vite hot-reload (proxying `/api` to `http://127.0.0.1:8000`):

```bash
cd frontend && npm ci && npm run dev
```

See [Local development](docs/developers/local-dev.md) and [Frontend guide](docs/developers/frontend.md) for running the backend locally on port `8000`.

---

## Core Services & UI Routes

### Docker Compose Services

| Service | Container | Role | Port |
|---------|-----------|------|------|
| `postgres` | `conductor-postgres` | Users, vaults, nodes, backtests, audit log | `127.0.0.1:5432` |
| `redis` | `conductor-redis` | Command/reply queues, rate limits, idempotency, WS tickets | `127.0.0.1:6379` |
| `backend` | `conductor-backend` | FastAPI API + automatic Alembic migrations (`entrypoint.sh`) | `8000` (internal) |
| `backtest-worker` | `conductor-backtest-worker` | Executes queued backtests in `network_mode="none"` containers | — |
| `conductor` | `conductor-orchestrator` | Shared orchestrator & startup Docker reconciler (`docker.sock`) | — |
| `frontend` | `conductor-frontend` | Built React SPA + Nginx reverse proxy for `/api/` & WS | `127.0.0.1:5500` |
| `trading-node` | *(profile: `build`)* | Worker image spawned dynamically per deploy (`conductor-trading-node:latest`) | `9000+` per node |

### Frontend Workspace Routes

| Path | View | Description |
|------|------|-------------|
| `/`, `/overview`, `/strategies` | **Deploy** | Paper/Live mode switcher, Strategy cards, preset & broker deploy modal |
| `/nodes` | **Workers** | Worker status table, `Run` / `Halt`, **Results** modal, WebSocket **Logs**, **More** actions |
| `/backtests` | **Backtests** | Historical backtest launcher (`ParquetDataCatalog`) & summary metric badges |
| `/backtests/:id` | **Backtest Results** | Full QuantStats HTML tearsheet iframe, metrics, equity curve, trades/fills & CSV/HTML export |
| `/trades` | **Activity** | Paginated positions, orders, and fills filtered by worker |
| `/settings/:section` | **Settings** | `user` (account & quota), `strategies` (private presets), `brokers` (Broker Vault) |

---

## Supported Brokers & Built-in Strategies

### Broker Adapters (`trading_node/brokers/`)

| Adapter | Vault Environments | Notes |
|---------|--------------------|-------|
| **Binance** (`binance`) | `testnet`, `paper`, `demo`, `mainnet`, `live` | Spot, Margin, Isolated Margin, USDT Futures, COIN Futures |
| **Bybit** (`bybit`) | `testnet`, `paper`, `demo`, `mainnet` | Linear, Spot, Inverse, Option (plus optional `.env` fallback in dev) |
| **Interactive Brokers** (`interactive_brokers`) | `paper`, `live` | Connects to reachable TWS / IB Gateway with paper/live port & `DU`/`DF` safety guards |

### Global Seeded Strategies (`strategies/`)

| Slug | Class | Behavior |
|------|-------|----------|
| `running_ping` | `RunningPing` | Heartbeat smoke test printing `"running"` every 10s (no market data or orders) |
| `ping_bars` | `PingBars` | Subscribes to configured bars and logs every received bar (no orders) |
| `hello_bars` | `HelloBars` | Subscribes to bars and executes one small buy/sell round-trip |
| `ema_cross` | `EmaCross` | Long-only fast/slow EMA crossover with optional historical warmup & close-on-stop |
| `rsi_cross` | `RsiCross` | Long-only fast/slow RSI crossover with optional historical warmup & close-on-stop |
| `macd_cross` | `MacdCross` | Long-only MACD / signal-line EMA crossover with optional historical warmup & close-on-stop |
| `bollinger_reversion` | `BollingerReversion` | Long-only Bollinger Bands mean reversion (buy lower band, close middle or upper band) |
| `donchian_breakout` | `DonchianBreakout` | Long-only Donchian Channel (Turtle-style) breakout with configurable entry/exit channels |

---

## Repository Layout

```text
Conductor/
├── conductor-core/
│   └── docker-compose.yml       # Canonical Compose stack
├── backend/                     # FastAPI API, Alembic (001–016), Bruno collection, tests
│   ├── app/
│   │   ├── api/v1/              # auth, audit, backtests, brokers, nodes, strategies, presets, observe, logs, health
│   │   ├── services/            # business logic, backtest_worker, node_results, conductor_client
│   │   └── db/models/           # SQLAlchemy models
│   ├── bruno/                   # Bruno API test collection
│   └── entrypoint.sh            # Auto-runs `alembic upgrade head` before uvicorn
├── frontend/                    # Vite 7 + React 19 + React Router v7 + Tailwind CSS dashboard
├── conductor_node/              # Shared Redis orchestrator + startup Docker reconciliation
├── trading_node/                # Nautilus worker runtime, enriched snapshot builder, backtest runner, brokers
├── strategies/                  # Built-in Nautilus Strategy modules
├── shared/                      # Shared env, artifact URI materialization, node control & observability helpers
├── scripts/                     # CLI command runner & OpenAPI/Bruno contract checker
├── docker/                      # Dockerfiles for conductor & trading-node
└── docs/                        # Canonical technical documentation
```

---

## Testing & CI

CI runs on pushes and PRs to `main` via [`.github/workflows/ci.yml`](.github/workflows/ci.yml) across 4 jobs (`backend`, `trading`, `frontend`, and `docker` matrix builds).

```bash
# 1. Backend & orchestrator suite + OpenAPI/Bruno contract verification
#    (requires disposable PostgreSQL & Redis; see docs/phase-11-testing.md)
export PYTHONPATH=backend:.
export DATABASE_URL="postgresql+psycopg://postgres:testing@127.0.0.1:5432/conductor_test"
export TEST_DATABASE_URL="$DATABASE_URL"
export REDIS_URL="redis://127.0.0.1:6379/0"
export PHASE9_TEST_DATABASE=1 PHASE10_TEST_DATABASE=1
python -m pytest backend/tests tests -q
python scripts/check_api_contract.py /tmp/openapi.json

# 2. Trading node & backtest runner tests (in Nautilus trading environment)
PYTHONPATH=. python -m pytest -c /dev/null trading_node/tests -q

# 3. Frontend type-check & production build
cd frontend && npm ci && npm run build
```

See [Tests, contracts & CI](docs/phase-11-testing.md) for isolated container setup commands.

---

## Documentation

| Category | Guide |
|----------|-------|
| **Overview** | [Documentation Index](docs/README.md) · [Project Vision](docs/vision.md) · [Status & Roadmap](docs/status-and-roadmap.md) |
| **Getting Started** | [Quickstart (Docker)](docs/getting-started/quickstart.md) · [Environment Variables](docs/getting-started/environment.md) · [First Deploy](docs/getting-started/first-deploy.md) |
| **User Guides** | [Dashboard UI](docs/guides/dashboard.md) · [Trading Modes & Backtests](docs/guides/trading-modes.md) · [Bruno API Testing](docs/guides/bruno.md) · [Troubleshooting](docs/guides/troubleshooting.md) |
| **Architecture & Concepts** | [Architecture](docs/architecture/architecture.md) · [Data Flows](docs/architecture/data-flows.md) · [Design Decisions](docs/architecture/design-decisions.md) · [Ports & Networking](docs/architecture/ports-and-networking.md) · [Repository Layout](docs/architecture/repository.md) |
| **Core Models** | [Control vs Observe](docs/concepts/control-vs-observe.md) · [Lifecycle & Quota](docs/concepts/lifecycle-and-quota.md) · [Multi-Tenancy](docs/concepts/multi-tenancy.md) · [Strategy Vault](docs/concepts/strategy-vault.md) · [Broker Credentials](docs/concepts/broker-credentials.md) |
| **API Reference** | [Auth API](docs/api/auth.md) · [Dashboard & Nodes API](docs/api/dashboard.md) · [Traders & Snapshot API](docs/api/traders-and-snapshot.md) |
| **Developers & Ops** | [Frontend](docs/developers/frontend.md) · [Adding a Strategy](docs/developers/adding-a-strategy.md) · [Extending Conductor](docs/developers/extending.md) · [Local Dev](docs/developers/local-dev.md) · [TCP Protocol](docs/developers/tcp-protocol.md) · [Observability](docs/phase-10-observability.md) · [Tests & CI](docs/phase-11-testing.md) |
