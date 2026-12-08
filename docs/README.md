# Conductor

**Conductor** is a multi-tenant control platform for running [Nautilus Trader](https://nautilus.trader/) strategies on long-lived workers and isolated backtest containers — without replacing Nautilus, inventing a new order engine, or forcing users onto a proprietary strategy framework.

This documentation is for:

| Audience | What you’ll find here |
|----------|------------------------|
| **Operators / users** | How to run the Compose stack, configure Broker Vault profiles and Strategy Presets, deploy workers, inspect node results and QuantStats backtest reports, and switch Live/Paper/Backtest modes |
| **API consumers** | Auth (in-memory JWT, rotating refresh cookies, single-use WS tickets), `/api/v1/*` endpoints, snapshot / results / traders, and Bruno collections |
| **Developers** | Why the system is shaped this way, how control and observe are split, TCP protocol details, observability, and test/CI workflows |

---

## What problem it solves

Running Nautilus in a multi-user setup usually requires managing containers or processes, securing broker credentials, isolating historical backtests, tracking per-account state, and wiring a start/stop UI. Conductor provides a **multi-tenant control plane**:

1. Users authenticate to FastAPI (in-memory JWT access tokens, rotating `HttpOnly` refresh cookies, and single-use WebSocket tickets).
2. Strategies live in a **Strategy Vault** (Postgres, with 5 bundled SYSTEM strategies plus user registration/sharing) alongside private per-user **Strategy Presets** (`strategy_presets`).
3. Broker credentials live in an encrypted per-user **Broker Vault** (`broker_profiles` for **Binance**, **Bybit**, and **Interactive Brokers**).
4. Deploying in Live or Paper mode spawns a **trading node** (Docker or subprocess) via a shared **Conductor** orchestrator with startup container reconciliation and a **per-user quota**.
5. Submitting a Backtest queues a job consumed by `backtest-worker`, which runs an isolated `network_mode="none"` Nautilus container against `data/catalog` and persists **QuantStats** HTML reports, metrics, equity curves, trades, and fills (`backtest_reports`).
6. Observe is separate from control: direct TCP `snapshot` / `summary` queries populate live responses and persisted `last_snapshot` results (`GET /api/v1/nodes/{node_id}/results`), while logs stream over WebSocket from Docker (with Redis Streams fallback).

Nautilus still owns trading and backtest simulation. Conductor owns orchestration, tenancy, vaulting, and the API/UI surface.

---

## Mental model (30 seconds)

```text
Browser (Vite + React) / Bruno
      │  HTTP (JWT + HttpOnly refresh cookie + WS ticket)
      ▼
   FastAPI (backend) ──► Postgres (users, strategies, strategy_presets, broker_profiles,
      │                            trading_nodes + last_snapshot, backtest_jobs,
      │                            backtest_reports, refresh_tokens, audit_events)
      │
      ├──► Redis: conductor:commands ──► Conductor (shared orchestrator + startup reconcile)
      │           conductor:reply:{correlation_id} ◄── per-correlation replies
      │           observe:events (log stream fallback)
      │                                        │  spawn / Docker / TCP control
      │                                        ▼
      ├──► Direct TCP (snapshot / summary) ──► Trading Nodes (Nautilus: Binance, Bybit, IBKR)
      │    (persists last_snapshot → GET /api/v1/nodes/{id}/results)
      │
      └──► Postgres backtest_jobs ──► backtest-worker (Compose service)
                                           │  isolated network-off container
                                           ▼
                                      ParquetDataCatalog (/catalog, ro) → backtest_reports (QuantStats)
```

**Two layers of control**

| Layer | Question |
|-------|----------|
| **Node orchestration** | Does this worker exist? Stop vs delete? Which port? |
| **In-node control** | Inside that worker, is the strategy running or halted? |

**Stop ≠ delete** — Stopping parks the worker (saving its final snapshot first) and **keeps the quota slot**. Delete destroys it and frees the slot.

---

## Documentation map

### Getting started

| Goal | Page |
|------|------|
| Run the Compose stack locally | [Quickstart (Docker)](getting-started/quickstart.md) |
| Deploy and run a first strategy | [First deploy](getting-started/first-deploy.md) |
| Configure `.env` variables | [Environment variables](getting-started/environment.md) |

### Product & guides

| Goal | Page |
|------|------|
| Understand product scope and non-goals | [Project vision](vision.md) |
| See shipped features vs planned work | [Status & roadmap](status-and-roadmap.md) |
| Use the React workspace UI | [Dashboard UI](guides/dashboard.md) |
| Live, Paper, and Backtest modes & Broker Vault | [Trading modes](guides/trading-modes.md) |
| Exercise endpoints with Bruno | [Bruno API testing](guides/bruno.md) |
| Debug common stack issues | [Troubleshooting](guides/troubleshooting.md) |

### Architecture & concepts

| Topic | Page |
|-------|------|
| System architecture & Docker topology | [Architecture](architecture/architecture.md) |
| Request and command sequences | [Data flows](architecture/data-flows.md) |
| Deliberate architectural trade-offs | [Design decisions](architecture/design-decisions.md) |
| Control ports and Docker networking | [Ports & networking](architecture/ports-and-networking.md) |
| Codebase directory guide | [Repository layout](architecture/repository.md) |
| Control vs observe separation | [Control vs observe](concepts/control-vs-observe.md) |
| Node states and quota accounting | [Node lifecycle & quota](concepts/lifecycle-and-quota.md) |
| Per-user tenancy model | [Multi-tenancy](concepts/multi-tenancy.md) |
| Strategy storage and resolution | [Strategy vault](concepts/strategy-vault.md) |
| Credential injection and vault model | [Broker credentials](concepts/broker-credentials.md) |

### API, operations & developers

| Topic | Page |
|-------|------|
| Auth routes and token lifecycle | [Auth API](api/auth.md) |
| Nodes, strategies, and dashboard routes | [Dashboard & nodes API](api/dashboard.md) |
| Observe, traders, and snapshots | [Traders & snapshot API](api/traders-and-snapshot.md) |
| Local non-Docker development | [Local development](developers/local-dev.md) |
| Authoring and registering strategies | [Adding a strategy](developers/adding-a-strategy.md) |
| Extension patterns | [Extending Conductor](developers/extending.md) |
| Frontend architecture | [Frontend (Vite + React)](developers/frontend.md) |
| Trading-node TCP socket protocol | [TCP protocol](developers/tcp-protocol.md) |
| Tracing, secret-safe logs & audit log | [Observability & audit history](phase-10-observability.md) |
| Test suites, OpenAPI/Bruno contracts & CI | [Tests & CI](phase-11-testing.md) |

Canonical Compose file: [`conductor-core/docker-compose.yml`](../conductor-core/docker-compose.yml). This `docs/` tree is the documentation source of truth.
