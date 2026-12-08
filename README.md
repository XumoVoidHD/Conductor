# Conductor

Multi-tenant control plane for running [Nautilus Trader](https://nautilus.trader/) strategies on long-lived workers and isolated backtest containers — without replacing Nautilus or adding a custom order engine.

**Documentation:** [`docs/`](docs/README.md)

## Platform capabilities

- **Multi-tenant FastAPI backend (`backend/`)**: RESTful `/api/v1/*` routes (with deprecated `/api/v1/dashboard/*` aliases), Argon2 passwords, short-lived in-memory access JWTs, rotating `HttpOnly` refresh cookies (`refresh_tokens`), single-use WebSocket log tickets, Redis rate limiting, `Idempotency-Key` deploy deduplication, structured secret-safe logs, immutable `audit_events`, and Alembic migrations `001`–`011`.
- **Encrypted Broker Vault (`broker_profiles`)**: Per-user Fernet-encrypted credentials (`BROKER_VAULT_KEY`) with masked reads for **Binance**, **Bybit**, and **Interactive Brokers** (plus optional `.env` Bybit fallback for local dev).
- **Strategy Vault & Private Presets (`strategies`, `strategy_presets`)**: Five bundled SYSTEM strategies (`running_ping`, `hello_bars`, `ema_cross`, `rsi_cross`, `ping_bars`), artifact registration (`local://`, `s3://`, `gs://`), `strategy_access` sharing, and private reusable `StrategyConfig` presets.
- **Isolated Nautilus Backtesting (`backtest-worker`)**: Durable Postgres-backed job queue running network-disabled (`network_mode="none"`), read-only `trading-node` containers over a native `ParquetDataCatalog` (`data/catalog`) with on-the-fly `1m` aggregation and persisted QuantStats HTML reports, metrics, equity curves, trades, and fills (`backtest_reports`).
- **Docker Orchestration (`conductor_node/`)**: Shared Redis-driven orchestrator managing per-user quota-capped `trading-node` workers, per-correlation reply queues (`conductor:reply:{correlation_id}`), unique TCP control ports, startup container registry reconciliation (`conductor_node/reconcile.py`), direct TCP `snapshot`/`summary` observe, and persisted `last_snapshot` results (`GET /api/v1/nodes/{node_id}/results`).
- **Vite + React Dashboard (`frontend/`)**: Path-based `react-router-dom` workspace (`/`, `/overview`, `/strategies`, `/nodes`, `/backtests`, `/backtests/:id`, `/trades`, `/settings/:section`), Live/Paper/Backtest mode switcher, `NodeResultsDialog`, `WorkerActionsMenu`, QuantStats tearsheet viewer, and WebSocket log streaming.

Compose entrypoint: [`conductor-core/docker-compose.yml`](conductor-core/docker-compose.yml).

## Documentation

| Topic | Page |
|-------|------|
| Documentation index | [docs/README.md](docs/README.md) |
| Project vision | [docs/vision.md](docs/vision.md) |
| Architecture | [docs/architecture/architecture.md](docs/architecture/architecture.md) |
| Quickstart (Docker) | [docs/getting-started/quickstart.md](docs/getting-started/quickstart.md) |
| Dashboard UI | [docs/guides/dashboard.md](docs/guides/dashboard.md) |
| Trading modes & backtests | [docs/guides/trading-modes.md](docs/guides/trading-modes.md) |
| Status & roadmap | [docs/status-and-roadmap.md](docs/status-and-roadmap.md) |
| Observability & audit history | [docs/phase-10-observability.md](docs/phase-10-observability.md) |
| Tests, contracts & CI | [docs/phase-11-testing.md](docs/phase-11-testing.md) |
