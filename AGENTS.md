# AGENTS.md

Guidance for coding agents working in **Conductor** — a multi-tenant control plane for deploying, monitoring, and backtesting [Nautilus Trader](https://nautilustrader.io/) strategies.

---

## 1. Mental Model & Subsystem Boundaries

Conductor owns tenancy, encrypted broker vaults, lifecycle orchestration, quotas, and observability; **Nautilus Trader owns live trading and backtest simulation**.

Keep the three execution paths strictly separated:

1. **Control (durable lifecycle)** — `frontend/` → FastAPI (`backend/app/api/v1/`) → PostgreSQL + Redis (`conductor:commands` / `conductor:reply:{correlation_id}`) → `conductor_node/` (shared orchestrator) → Docker / subprocess `trading-node` (`9000+` TCP control port).
2. **Observe (out-of-band reads & logs)** — FastAPI queries running workers **directly over TCP** (`shared/node_control.py` → `trading_node/runtime.py` `snapshot` / `summary`) without going through `conductor_node/`, and caches `trading_nodes.last_snapshot` in Postgres. Logs stream via Docker `logs -f` with Redis `observe:events` fallback.
3. **Backtesting (isolated simulation)** — `POST /api/v1/backtests` enqueues a Postgres `backtest_jobs` row consumed by `backtest-worker` (`backend/app/services/backtest_worker.py`), which runs an ephemeral, network-disabled (`network_mode="none"`), read-only `trading-node` container (`trading_node/backtest.py`) against `data/catalog` and writes QuantStats reports to `backtest_reports`.

---

## 2. Repository Map & Where Changes Go

| Area | Path | Purpose |
|------|------|---------|
| HTTP API routes | `backend/app/api/v1/` | REST & WS endpoints registered in `router.py` (`dashboard.py` holds deprecated aliases only) |
| Schemas | `backend/app/schemas/` | Pydantic request/response contracts |
| Business logic | `backend/app/services/` | Domain services (`strategy_service.py`, `node_service.py`, `observe_service.py`, `backtest_service.py`, `broker_service.py`, `auth_service.py`), `deploy_broker.py`, `backtest_worker.py`, `node_results.py`, `strategy_config.py`, `conductor_client.py` |
| Data layer | `backend/app/db/models/`, `backend/app/repositories/`, `backend/alembic/versions/` | SQLAlchemy 2 models, repositories, migrations (`001`–`016`) |
| Orchestrator | `conductor_node/` | Redis command loop (`service.py`, `handlers.py`), Docker lifecycle (`deploy.py`, `docker_runtime.py`), port `registry.py`, startup `reconcile.py` |
| Trading worker & backtester | `trading_node/` | Nautilus `TradingNode` + TCP server (`runtime.py`), `snapshot.py`, `backtest.py`, `observe.py`, `brokers/` |
| Bundled strategies | `strategies/` | Built-in Nautilus `Strategy` classes (`running_ping`, `hello_bars`, `ema_cross`, `rsi_cross`, `ping_bars`, `macd_cross`, `bollinger_reversion`, `donchian_breakout`) |
| Shared cross-process helpers | `shared/` | `node_control.py` (TCP client), `env.py`, `observability.py`, `artifacts/` (`local://`, `s3://`, `gs://`) |
| Frontend SPA | `frontend/src/` | Vite + React 19 + TypeScript + Tailwind + TanStack Query + React Router v7 (`App.tsx`, `pages/`, `components/`, `lib/api.ts`) |
| Compose stack | `conductor-core/docker-compose.yml` | `postgres`, `redis`, `backend`, `backtest-worker`, `conductor`, `frontend`, and `--profile build` `trading-node` |
| API test collection & checks | `backend/bruno/`, `scripts/check_api_contract.py` | Bruno `.bru` requests + OpenAPI/Bruno contract checker |
| Docs | `docs/` | Canonical architecture, API, and developer docs (`docs/README.md`) |

**Navigation notes for large / legacy-named files:**
- `backend/app/services/dashboard_service.py` is a thin backwards-compatible composite facade over `StrategyService`, `NodeService`, and `ObserveService` (kept for deprecated `/api/v1/dashboard/*` aliases and legacy callers).
- `frontend/src/pages/DashboardPage.tsx` coordinates the main workspace shell and delegates domain views to `frontend/src/components/dashboard/` (`StrategiesSection.tsx`, `NodesSection.tsx`, `BacktestsSection.tsx`, `TradesSection.tsx`, `shared.tsx`).
- `backend/tests/test_phase9.py` (Broker Vault / guards) and `backend/tests/test_phase10.py` (observability / audit / Alembic round-trip) use legacy phase names rather than domain names.

---

## 3. Environments, Tests & Verification

This repo has **three separate runtime environments** (matching `.github/workflows/ci.yml`). Do not install `requirements-trading.txt` into the backend environment or run `trading_node/tests` with the root `pytest.ini`.

### A. Backend & Orchestrator (`Python 3.13`)
Dependencies: `backend/requirements.txt`, `backend/requirements-dev.txt`, `requirements-conductor.txt`.
Requires **disposable** PostgreSQL 16 and Redis 7 instances (never point `TEST_DATABASE_URL` or `PHASE10_TEST_DATABASE=1` at a real/dev database — `test_phase10.py` runs `alembic downgrade 006_broker_profiles_and_modes` → `upgrade head`, and `conftest.py` creates/drops schemas):

```bash
export PYTHONPATH=backend:.
export DATABASE_URL="postgresql+psycopg://postgres:testing@127.0.0.1:5432/conductor_test"
export TEST_DATABASE_URL="$DATABASE_URL"
export REDIS_URL="redis://127.0.0.1:6379/0"
export PHASE9_TEST_DATABASE=1
export PHASE10_TEST_DATABASE=1
export SECRET_KEY="ci-only-disposable-test-key"

python -m pytest backend/tests tests -q
```

### B. OpenAPI & Bruno Contract Check (No DB/Redis needed)
Run whenever modifying or adding API routes, schemas, tags, or Bruno requests:

```bash
PYTHONPATH=backend:. python scripts/check_api_contract.py /tmp/openapi.json
```

### C. Trading Node & Backtester (`Python 3.12`)
Dependencies: `requirements-trading.txt` + `pytest` (Nautilus environment).
**Must pass `-c /dev/null`** so pytest ignores the root `pytest.ini` (which includes `backend/tests`):

```bash
PYTHONPATH=. python -m pytest -c /dev/null trading_node/tests -q
```

### D. Frontend (`Node 22`, in `frontend/`)
```bash
cd frontend
npm test        # node --test tests/*.test.mjs
npm run build   # tsc --noEmit && vite build
```

### E. Docker Build Checks (when touching Dockerfiles, compose, or worker runtime)
```bash
docker compose -f conductor-core/docker-compose.yml --profile build build trading-node
docker compose -f conductor-core/docker-compose.yml build backend conductor frontend
```
> **Important:** Changes to `trading_node/` or bundled `strategies/` do not take effect in Docker workers or `backtest-worker` until you rebuild `trading-node` (`conductor-trading-node:latest`).

---

## 4. Architectural Invariants & Guardrails

- **Two-layer node lifecycle & quota:**
  - Node orchestration (`deploy`, `stop`, `restart`, `delete`) vs in-node strategy control (`run`, `halt`, `reset`).
  - **Stop ≠ delete:** `stop` captures `last_snapshot` and **keeps the user's quota slot**; `delete` destroys the container and **frees the slot**. Missing containers soft-delete (`410` / `node_gone`) and free quota.
  - Deploying starts a worker in `STOPPED` (`Ready`) state; users explicitly call `/run` to start the strategy.
- **Tenant isolation:** Always enforce user ownership (or `strategy_access` / `SYSTEM` visibility for strategies) in the service layer before dispatching commands to Redis or TCP.
- **Secret hygiene:** Broker credentials (`broker_profiles`) are Fernet-encrypted via `BROKER_VAULT_KEY` (`backend/app/core/crypto.py`, required outside dev/test) and masked on all API reads. Never log credentials, tokens, or `Cookie` headers, and keep `audit_events` append-only.
- **IBKR & trading-mode safety:** Preserve Paper vs Live compatibility checks and IBKR paper/live port (`4002`/`7497` vs `4001`/`7496`) + `DU`/`DF` account-prefix guards.
- **Observe resilience:** Backend observe endpoints (e.g., `GET /api/v1/nodes/{node_id}/results`) must degrade gracefully to persisted `last_snapshot` or offline stubs when a worker is stopped or unreachable — never 500 on a stopped node.
- **Migrations:** `backend/entrypoint.sh` runs `alembic upgrade head` automatically when the `backend` container starts. Do not use `pytest-xdist` against migration tests.
- **API additions checklist:** Update `backend/app/schemas/`, `backend/app/services/`, `backend/app/api/v1/` (registered in `router.py`), `backend/bruno/`, `scripts/check_api_contract.py` (for public contracts), tests, and `docs/api/`.

---

## 5. Key Documentation Links

- Index & mental model: `docs/README.md`
- Extending patterns: `docs/developers/extending.md`
- Local Docker / host dev loop: `docs/developers/local-dev.md`
- Testing & CI details: `docs/phase-11-testing.md`
- Architecture & data flows: `docs/architecture/architecture.md`, `docs/architecture/data-flows.md`
- TCP worker protocol: `docs/developers/tcp-protocol.md`
