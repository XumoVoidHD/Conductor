# Architecture

How the system is structured, what each piece does, and how it runs today.

**Product goals:** [Vision](../vision.md) · **Status:** [Status & roadmap](../status-and-roadmap.md) · **Run:** [Quickstart](../getting-started/quickstart.md)

**Foundation:** [Nautilus Trader](https://nautilus.trader/) runs strategies, live/paper workers, and historical backtests. Conductor is a control layer around Nautilus, not a replacement.

---

## Goals

- One **shared Conductor service** for all users (`conductor_node/`)
- Many **trading nodes** (one process/container per live or paper deploy) + isolated **backtest** containers
- Deploy with a **complete command** (broker + strategy fully specified by the API or CLI)
- Multi-tenancy via **`user_id` on every command** and Postgres ownership, not one Conductor per user
- Per-user **node quota**; stop keeps the slot, delete frees it
- Separate **control** (Redis lists + per-correlation replies) from **observe** (direct TCP `snapshot`/`summary`, cached `last_snapshot` in Postgres, Docker/Redis log streams)

---

## High-level picture

```text
┌─────────────────────────────────────────────────────────────────────────┐
│             Frontend (React Router v7, nginx :5500) / Bruno             │
│   In-memory access JWT + HttpOnly refresh cookie · /api/ proxy + WS     │
└────────────────────────────────────┬────────────────────────────────────┘
                                     │ HTTP / WS (backend:8000 on conductor-net)
                                     ▼
┌─────────────────────────────────────────────────────────────────────────┐
│                             Backend API                                 │
│  auth · refresh rotation · audit · broker vault · strategy vault/presets│
│  trading_nodes (last_snapshot cache) · backtest_jobs / backtest_reports │
└──────┬─────────────────────────────┬──────────────────────────┬─────────┘
       │ control (Redis lists +      │ direct TCP               │ Postgres queue
       │ conductor:reply:{corr_id})  │ (snapshot / summary)     │ (backtest_jobs)
       ▼                             │ + Docker/Redis log WS    ▼
┌───────────────────────────┐        │                 ┌──────────────────┐
│     Conductor Node        │        │                 │ backtest-worker  │
│  (ONE for all users)      │        │                 │ isolated no-net  │
│  startup Docker reconcile │        │                 │ trading-node job │
│  deploy · stop · restart  │        │                 │ → QuantStats     │
│  delete · list · run/halt │        │                 └──────────────────┘
└─────────────┬─────────────┘        │
              │ spawn / tear down    │
              ▼                      ▼
┌────────────────────────────────────────────────────┐
│                   Trading Nodes                    │
│  Nautilus + broker (binance/bybit/IBKR) + strategy │
│  TCP control & observe · observe:events fallback   │
└─────────────────────────┬──────────────────────────┘
                          ▼
               Broker / TWS / IB Gateway
```

---

## Implementation status (summary)

| Piece | Status |
|-------|--------|
| Conductor + trading node | Done — subprocess or Docker (`binance`, `bybit`, `interactive_brokers`) |
| Conductor startup reconcile | Done — `conductor_node/reconcile.py` rebuilds `NodeRegistry` from Docker |
| Redis control & replies | Done — `conductor:commands` + per-correlation `conductor:reply:{correlation_id}` |
| Unique control ports | Done — allocated across all users (`CONDUCTOR_CONTROL_PORT_BASE=9000`) |
| Auth, refresh & WS tickets | Done — Argon2, in-memory access JWT, `HttpOnly` refresh cookie, single-use WS tickets |
| Strategy Vault & Presets | Done — 5 global seeds, user-owned/shared strategies, private `strategy_presets` |
| Encrypted Broker Vault | Done — Fernet-encrypted `broker_profiles` (`/api/v1/brokers`), masked reads, `.env` Bybit fallback |
| Quota stop vs delete | Done — durable `trading_nodes` soft-delete |
| Observe (`snapshot`, `results`, logs) | Done — live TCP + `last_snapshot` DB cache (`node_results.py`), Docker/Redis WS logs |
| Backtests & QuantStats | Done — `backtest-worker` + isolated `trading_node.backtest` + `backtest_reports` |
| Frontend UI | Done — React Router v7 SPA, Settings hub, `NodeResultsDialog`, `BacktestResultsPage` |
| IBKR Gateway sidecar / Observe Streams v2 | Planned — dockerized IB Gateway companion container and continuous position/heartbeat Streams |

Full detail: [Status & roadmap](../status-and-roadmap.md).

---

## Component notes

### Frontend (`frontend/`)

**Vite + React 19 + React Router v7** path-based dashboard served by `nginx` on `127.0.0.1:5500` (proxies `^~ /api/` HTTP and WebSockets to `http://backend:8000`):

- **Auth & session**: short-lived access JWT kept **in memory** (NOT `localStorage`) paired with an `HttpOnly` refresh cookie (`POST /api/v1/auth/refresh`) and cross-tab `BroadcastChannel` sync (`frontend/src/lib/auth-context.tsx`, `frontend/src/lib/api.ts`).
- **Workspace views**: `/` Deploy (with **Live / Paper / Backtest** mode switcher), `/nodes` Workers (Run/Halt + `WorkerActionsMenu` **More** menu + `NodeResultsDialog` + `LogDialog`), `/backtests` & `/backtests/:id` (`BacktestResultsPage` with QuantStats HTML tearsheet, equity curve, trades, fills), and `/trades` Activity.
- **Settings hub (`/settings/{user,strategies,brokers}`)**: User quota/account details, private **Strategy Presets** (`StrategyConfigEditor`), and **Broker Vault** (`BrokerVault`).

See [Frontend](../developers/frontend.md) and [Dashboard UI](../guides/dashboard.md).

### Backend (`backend/`)

FastAPI (`app/main.py`) plus the `backtest-worker` Compose service (`app/services/backtest_worker.py`). Handles auth, refresh token rotation, single-use WebSocket tickets (`ws_auth.py`), append-only audit history (`audit_events`), encrypted Broker Vault, Strategy Vault & Presets, node quota/soft-delete/idempotency, direct TCP observe (`snapshot`, `summary`, and `node_results.py` with `last_snapshot` DB caching), and Docker/Redis log WebSockets.

### Conductor (`conductor_node/`)

`BRPOP` commands on `conductor:commands` → `handlers.py` → `deploy.py` / `docker_runtime.py` / `control_client.py` → publishes replies to per-correlation Redis keys (`conductor:reply:{correlation_id}`) and appends to `conductor:events`. On startup in Docker mode, `conductor_node/reconcile.py` scans labeled trading-node containers, probes their status, reconstructs the in-memory `NodeRegistry`, and syncs the port allocator (retrying in `service.py` if Docker is not yet ready).

### Trading node (`trading_node/`)

- **Live/paper worker (`trading_node/runtime.py`)**: reads bootstrap → builds Nautilus `TradingNode` with `binance`, `bybit`, or `interactive_brokers` adapter (`trading_node/brokers/`) → strategy starts `STOPPED` until `run`. TCP commands: `run`, `halt`, `status`, `reset`, `shutdown`, `kill`, `snapshot`, `summary`. `trading_node/snapshot.py` captures enriched positions, unrealized PnL, commissions, balances, portfolio analyzer stats, indicators, risk, and recent logs.
- **Backtest runner (`trading_node/backtest.py`)**: runs inside an isolated, network-disabled `conductor-trading-node` container against read-only `data/catalog` (`ParquetDataCatalog`). Supports direct bar replay and on-the-fly **`1m -> higher timeframe`** aggregation (`INTERNAL@1-MINUTE-EXTERNAL`), recording bar-level equity and generating QuantStats HTML reports and metrics.

### Database

PostgreSQL + Alembic in `backend/alembic/versions/` — migrations `001_create_users` through `011_trading_node_last_snapshot`. `backend/entrypoint.sh` automatically runs `alembic upgrade head` (with DB wait retries) before starting the API server.

---

## Docker grouping

| Group | How | Labels / role |
|-------|-----|---------------|
| **conductor-core** | Compose project (`postgres`, `redis`, `backend`, `backtest-worker`, `conductor`, `frontend`) | `conductor.stack=core`, `conductor.role=<service>` |
| **Trading nodes** | Spawned on deploy (`conductor-trading-node:latest`) | `conductor.stack=trading`, `conductor.role=trading-node` |
| **Backtest runs** | Ephemeral network-disabled containers spawned by `backtest-worker` | `conductor.role=backtest` |

```bash
docker compose -f conductor-core/docker-compose.yml --profile build build trading-node
docker compose -f conductor-core/docker-compose.yml up -d
```

`backend/entrypoint.sh` applies Alembic migrations `001`–`011` automatically on `backend` startup (you can still run `docker compose -f conductor-core/docker-compose.yml run --rm backend alembic upgrade head` manually if needed).

---

## Design rules (short)

1. Complete deploy commands — Conductor does not invent broker fields or read Postgres.
2. Opaque `broker.config` — only `trading_node/brokers/` adapters interpret exchange payloads.
3. One Conductor, many nodes — multi-tenancy via `user_id` and Postgres ownership.
4. Control ≠ observe.
5. Don’t expose trading-node sockets to the public internet (and run backtest containers with `network_mode="none"`).
6. Nautilus-native trading and backtesting — no custom order engine.
7. Stop ≠ delete.

Deep dive: [Design decisions](design-decisions.md), [Data flows](data-flows.md), [Ports & networking](ports-and-networking.md).
