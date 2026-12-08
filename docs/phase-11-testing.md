# Tests, contracts, and CI

Conductor’s automated test suite validates the FastAPI HTTP surface, database models and migrations (`001`–`011`), Conductor orchestration, Nautilus trading/backtest execution, frontend builds, and OpenAPI/Bruno contract coverage using isolated fixtures — without connecting to live brokers or submitting real orders.

---

## Test suites

### Backend & orchestrator (`backend/tests/`, `tests/`)

- `backend/tests/test_api_contracts.py` — full ASGI HTTP tests through real routers and JWT auth: registration/duplicate username & email, login, `/me`, login → refresh rotation → logout → revoked-token replay, single-use `ws-ticket` consumption, tenant denial before command dispatch, strategy grants, pagination, stopped-node quota, delete/`node_gone` quota recovery, and Redis-backed `Idempotency-Key` replay/conflict/user-scoping.
- `backend/tests/test_strategy_artifacts.py` — strategy discovery and registration from `local://`, `s3://`, and `gs://` artifacts (mocked cloud SDKs) plus path-traversal rejection.
- `backend/tests/test_settings.py` — private `strategy_presets` CRUD, tenant isolation, launch snapshot independence, structured config type validation, and `broker_profiles` replacement/encryption/safety guards.
- `backend/tests/test_ping_bars.py` — discovery, validation, preset creation, and deploy dispatch for the log-only `PingBars` strategy (ensuring no order-sizing parameters leak).
- `backend/tests/test_backtest_worker.py` — `backtest_worker` job claiming/completion/re-queue report replacement, isolated container output-volume execution, missing data/timeout/missing image handling, and `GET /api/v1/backtests/{job_id}/report` ownership.
- `backend/tests/test_node_results.py` — `compute_node_results` metrics (commissions, mark-price `unrealized_pnl`, timestamps, win/loss streaks, profit factor) and `GET /api/v1/nodes/{node_id}/results` live/cached/offline behavior including `last_snapshot` persistence on live capture and stop.
- `backend/tests/test_phase9.py` — Fernet vault masking, fail-closed `BROKER_VAULT_KEY`, IBKR/Binance/Bybit validation and deploy guards, plus opt-in PostgreSQL vault ownership & queued backtest checks (`PHASE9_TEST_DATABASE=1`).
- `backend/tests/test_phase10.py` — `X-Request-ID` middleware, Redis correlation/context propagation, audited outcomes/cancellations, secret-safe exception/cookie/access-log formatting, `audit_events` append-only trigger, and `alembic` `006` ↔ `head` migration round-trip (`PHASE10_TEST_DATABASE=1`).
- `tests/test_orchestrator.py` — concurrent port allocation, stopped reservations, release/exhaustion, stopped-container reconciliation recovery, and handler command validation/ownership (Docker socket mocked).

### Trading runtime & backtester (`trading_node/tests/`)

Trading tests import the real `nautilus_trader` runtime using fake nodes/loops or local temporary `ParquetDataCatalog`s without connecting to live brokers or accessing Docker:

- `trading_node/tests/test_protocol.py` — bootstrap file/environment loading, TCP command state guards, scheduling, JSON framing, and ephemeral loopback TCP server tests (with stubbed snapshot/summary builders).
- `trading_node/tests/test_binance.py` — Binance spot/futures environment, account type, and instrument provider validation.
- `trading_node/tests/test_interactive_brokers.py` — IBKR paper/live account prefix (`DU`/`DF`) and port (`4001`/`7496` vs `4002`/`7497`) safety guards.
- `trading_node/tests/test_ping_bars.py` — `PingBars` subscription and full bar logging without order capabilities.
- `trading_node/tests/test_backtest.py` — native `ParquetDataCatalog` replay, coverage/gap validation, QuantStats HTML report & equity curve generation, `EmaCross` trade/fill extraction, `BACKTEST_OUTPUT_PATH` file output, and on-the-fly `1m` → `5m` bar aggregation.

---

## Local execution

Use **Python 3.13** for backend/conductor (matching `backend/Dockerfile`), **Python 3.12** for trading (matching `docker/Dockerfile.trading-node`), and **Node 22** for frontend (matching `frontend/Dockerfile`). Install `backend/requirements.txt`, `backend/requirements-dev.txt`, and `requirements-conductor.txt` in the backend environment, and `requirements-trading.txt` plus `pytest` in a separate trading environment.

Start disposable PostgreSQL and Redis containers on a dedicated Docker network (never point `PHASE9_TEST_DATABASE` or `PHASE10_TEST_DATABASE` at an application database):

```sh
docker network create conductor-test-net
docker run -d --name conductor-test-postgres --network conductor-test-net \
  -e POSTGRES_USER=postgres -e POSTGRES_PASSWORD=testing \
  -e POSTGRES_DB=conductor_test postgres:16-alpine
docker run -d --name conductor-test-redis --network conductor-test-net redis:7-alpine
```

Wait for `docker exec conductor-test-postgres pg_isready -U postgres` to succeed. From a test runner on `conductor-test-net` with the repo mounted:

```sh
export PYTHONPATH=backend:.
export DATABASE_URL=postgresql+psycopg://postgres:testing@conductor-test-postgres/conductor_test
export TEST_DATABASE_URL="$DATABASE_URL"
export REDIS_URL=redis://conductor-test-redis:6379/0
export PHASE9_TEST_DATABASE=1 PHASE10_TEST_DATABASE=1
export SECRET_KEY=ci-only-disposable-test-key
python -m pytest backend/tests tests -q
python scripts/check_api_contract.py /tmp/openapi.json
```

**Fixture isolation notes (`backend/tests/conftest.py`):**

- `TEST_DATABASE_URL` is mandatory for the `db_factory` fixture; omitting it fails tests immediately rather than silently skipping.
- `db_factory` creates and drops a random PostgreSQL schema with a private `search_path`. Phase 9 likewise uses a private schema.
- Phase 10 (`test_phase10.py`) runs `alembic upgrade head` and a `downgrade 006_broker_profiles_and_modes` → `upgrade head` round-trip against the whole configured disposable DB; do not run multiple full suites concurrently against the same database or use `pytest-xdist` for migration tests.
- The `api` fixture overrides both `get_db` (used by `/auth/refresh` and `/auth/logout`) and `get_session_factory` plus `get_async_redis` (defaulting to `fakeredis`, while idempotency and Phase 10 tests exercise real Redis) and runs without FastAPI lifespan startup.

**Trading suite** (in the separate Python 3.12 trading environment, from repo root):

```sh
PYTHONPATH=. python -m pytest -c /dev/null trading_node/tests -q
```

Passing `-c /dev/null` avoids loading backend `pytest` configuration when running in the trading-only environment.

**Frontend build check:**

```sh
cd frontend && npm ci && npm run build
```

**Docker image build checks** (from repo root):

```sh
docker build -f backend/Dockerfile -t conductor-test-backend .
docker build -f docker/Dockerfile.conductor -t conductor-test-orchestrator .
docker build -f docker/Dockerfile.trading-node -t conductor-test-trading .
docker build -f frontend/Dockerfile -t conductor-test-frontend frontend
```

**Cleanup:**

```sh
docker rm -f conductor-test-postgres conductor-test-redis
docker network rm conductor-test-net
```

---

## Contracts and CI

`scripts/check_api_contract.py` imports the FastAPI application without startup, exports the OpenAPI schema, asserts response models and tags for core auth, node lifecycle/snapshot, and strategy contracts, and verifies that every `.bru` request under `backend/bruno/` resolves to a valid FastAPI route and covers the asserted contracts. When running Bruno deploys manually, set a fresh `idempotencyKey` environment variable before each new deploy and reuse it only when retrying the same request.

`.github/workflows/ci.yml` runs on pushes to `main` and pull requests with four jobs:

1. **`backend`** (Python 3.13 + health-checked `postgres:16-alpine` and `redis:7-alpine` services) — installs `backend/requirements.txt`, `backend/requirements-dev.txt`, and `requirements-conductor.txt`; runs `python -m pytest backend/tests tests -q` with `PHASE9_TEST_DATABASE=1` and `PHASE10_TEST_DATABASE=1`; runs `python scripts/check_api_contract.py openapi.json`; uploads `openapi.json` as an artifact.
2. **`trading`** (Python 3.12) — installs `requirements-trading.txt` and `pytest`; runs `PYTHONPATH=. python -m pytest -c /dev/null trading_node/tests -q`.
3. **`frontend`** (Node 22 in `frontend/`) — runs `npm ci` and `npm run build`.
4. **`docker`** — builds all four repository Dockerfiles (`backend/Dockerfile`, `docker/Dockerfile.conductor`, `docker/Dockerfile.trading-node`, and `frontend/Dockerfile` with context `frontend`) without pushing to a registry.

## Source-derived strategy configuration verification (2026-12-08)

Branch `fix/strategy-config-schema` replaces name-based editor and sizing assumptions
with persisted schemas discovered statically from each strategy's config class.
Verification through commit `4c99f9b`:

- Backend: 71 tests and 10 subtests passed against disposable PostgreSQL/Redis,
  including migration round trips, API validation, preset snapshots, and broker guards.
- Trading: 25 tests and 15 subtests passed in the Nautilus image, including decoding
  custom field names through the actual config class; no exchange orders were sent.
- Frontend: all 11 configuration checks passed; TypeScript and Vite production build
  passed, including required-field visibility and nullable/multiple instrument cases.
- Backend, frontend, and trading images rebuilt successfully. The existing Vite
  bundle-size advisory remains.

Gemini Neon initially identified required-field submission and legacy validation
blockers plus schema edge cases. Commit `50cc8fd` addresses those findings with
regression coverage. The final Gemini Neon review (provider-reported model
`gemini-4-neon-high`) passed with no remaining blocking findings. Its three
non-blocking observations were fixed in `4c99f9b`: nullable collection/decimal
constraints, collapsed invalid deployment inputs, and constructor fallback.

Rollout: backed up the database privately, applied migration
`012_strategy_config_schema`, confirmed all five registered strategies have
schemas, and recreated backend/frontend only. Both are healthy; the existing
HTTPS link returns 200. Existing trading workers were left running. The updated
trading image is available for future workers. No manual production browser
session or live broker execution was performed. Work is pushed on
`fix/strategy-config-schema`; main has not been merged.
