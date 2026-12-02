# Phase 11 tests and CI

The Phase 9 and 10 regression suites are retained. Phase 11 adds HTTP tests through
the complete API with real JWT authentication and isolated PostgreSQL schemas;
only external node/broker and cloud SDK boundaries are mocked. Coverage includes
register/duplicate username and email/login/me/ws tickets, single-use ticket
consumption, tenant denial before command dispatch, strategy grants, pagination,
stopped-node quota, delete/node-gone quota recovery, discovery/registration from
local/S3/GCS artifacts, and idempotency replay/conflict/user scoping. The latter
uses real Redis. Existing Phase 10 covers successful deploy/action persistence
and audit history through real Redis queues with a stub conductor handler.

Orchestrator tests cover concurrent port allocation, stopped reservations,
release/exhaustion, stopped-container reconciliation and command validation and
ownership. Trading tests import the real Nautilus runtime, use a fake node and
loop, and test bootstrap file/environment loading, command state guards,
scheduling, JSON framing and an ephemeral loopback TCP server. They never build
a live trading node, connect to a broker, submit orders, or access the Docker
socket. Snapshot/summary serialization uses stub payload builders; these are
protocol tests, not a full Nautilus portfolio simulation.

## Local execution

Use Python 3.13 for backend/conductor and Python 3.12 for trading, matching their
Dockerfiles. Install backend and conductor requirements plus
`backend/requirements-dev.txt` in one isolated environment. Install
`requirements-trading.txt` and pytest in a separate trading environment.

Start disposable services (unique names/network, no published ports required for
container test runners). Never point migration opt-ins at the application DB:

```sh
docker network create conductor-test-net
docker run -d --name conductor-test-postgres --network conductor-test-net \
  -e POSTGRES_USER=postgres -e POSTGRES_PASSWORD=testing \
  -e POSTGRES_DB=conductor_test postgres:16-alpine
docker run -d --name conductor-test-redis --network conductor-test-net redis:7-alpine
```

Wait for `docker exec conductor-test-postgres pg_isready -U postgres` to succeed.
In a test runner connected to that network, mount the repo and set:

```sh
export PYTHONPATH=backend:.
export DATABASE_URL=postgresql+psycopg://postgres:testing@conductor-test-postgres/conductor_test
export TEST_DATABASE_URL="$DATABASE_URL"
export REDIS_URL=redis://conductor-test-redis:6379/0
export PHASE9_TEST_DATABASE=1 PHASE10_TEST_DATABASE=1
python -m pytest backend/tests tests -q
python scripts/check_api_contract.py /tmp/openapi.json
```

`TEST_DATABASE_URL` is mandatory for the new database fixtures: absent configuration
fails tests instead of silently skipping. Each fixture creates/drops a random
schema, with a private search path. Phase 9 likewise uses a private schema.
Phase 10 intentionally migrates and downgrades the **whole configured disposable
DB**; its opt-in is required in CI. Do not run multiple full suites concurrently
against the same database, and do not use pytest-xdist for migration tests.
API clients override both database dependencies (`get_session_factory` and
`get_db`) plus Redis dependencies and do not run application
startup. API tests use fake Redis except idempotency; existing Phase 10 tests
exercise real Redis. Test service containers must be discarded after the run.

Trading (in its separate environment), from the repository root:

```sh
PYTHONPATH=. python -m pytest -c /dev/null trading_node/tests -q
```

This avoids loading the backend pytest plugin configuration in the trading job.
The real Nautilus/IB dependencies must be installed; missing imports fail.
Frontend: `cd frontend && npm ci && npm run build` (TypeScript check + Vite).
Build checks, from repo root:

```sh
docker build -f backend/Dockerfile -t conductor-test-backend .
docker build -f docker/Dockerfile.conductor -t conductor-test-orchestrator .
docker build -f docker/Dockerfile.trading-node -t conductor-test-trading .
docker build -f frontend/Dockerfile -t conductor-test-frontend frontend
```

Cleanup after stopping the test runner:

```sh
docker rm -f conductor-test-postgres conductor-test-redis
docker network rm conductor-test-net
```

## Contracts and CI

`scripts/check_api_contract.py` imports the actual FastAPI application without
startup, builds OpenAPI, asserts selected REST route/tag/status/response models,
validates every Bruno request method/path, and requires Bruno coverage of the
listed auth/node/strategy contracts. This is deliberately a reviewed set of
contracts, not a full schema snapshot comparison. The CI artifact exports the
complete OpenAPI document. Bruno adds reset, strategy access and audit requests;
deploy uses explicit paper mode and an environment idempotency key. Set a new
`idempotencyKey` before each new deploy; reuse it only for the same request.

`.github/workflows/ci.yml` runs on PRs and pushes to main with separate backend,
trading, frontend and four Docker build matrix jobs. Backend uses health-checked
PostgreSQL16/Redis7 services with both existing migration test opt-ins enabled.
No deployment or registry push occurs. Runtime requirements remain unpinned as
in the existing project; fresh CI installation checks current resolution.

## Verification record

Final local runs: 35 backend/orchestrator tests plus 10 unittest subtests; 5 trading
tests plus 9 subtests; OpenAPI/Bruno check passed with 45 paths; clean temporary
`npm ci` and frontend TypeScript/Vite build passed. Docker build results and
independent review outcomes are recorded below after completion. Issue #16 fixes
the existing Phase 10 migration test's hardcoded `/workspace/backend` directory.
GitHub Actions awaits its first remote run: no push or deployment was authorized.

All four local Docker builds passed using the repository Dockerfiles (backend,
conductor, trading node, frontend). The backend image resolved current runtime
dependencies afresh; a second test run installs the declared development
requirements on that new image, matching CI's dependency resolution.


Independent read-only Codex 6.1 Sol/high review traced the Phase 11 diff and ran
the suites and contract check. It found one P2 fixture isolation bug: refresh and
logout use `get_db`, which the initial fixture did not override (issue #17).
The fixture now supplies a yielding session from the isolated schema for that
dependency too. A login → refresh rotation → logout → revoked-token replay test
asserts the lifecycle and makes global `SessionLocal` access fail immediately.
The full backend/orchestrator suite and OpenAPI/Bruno check were rerun after the
fix. No further review delegate was needed for this focused fixture correction.

Disposable Phase 11 PostgreSQL/Redis containers and their network were removed
after validation. No production services, nodes, database rows, broker orders,
pushes or deployments were used.
