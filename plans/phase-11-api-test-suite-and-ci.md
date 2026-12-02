# Phase 11: Automated API Test Suite, Contract Sync & CI

## What is happening in this phase
Build an automated `pytest` suite covering the API, orchestrator, and trading-node TCP contract, keep Bruno/OpenAPI in sync, and run tests automatically in GitHub Actions on every push and pull request.

---

## Why
- At the start of Phase 11, Phase 9 and 10 backend regressions and the IBKR trading safety test already exist. Reuse them and expand missing API/worker contracts; automate migration and image checks so regressions are caught in CI.
- Manually checking 15+ Bruno endpoints after every change doesn't scale as the API grows.

---

## Rough idea of how
1. **Backend test suite (`backend/tests/`):**
   - Use `pytest` + FastAPI `TestClient` (or `httpx.AsyncClient`) against a test Postgres/SQLite or ephemeral Postgres container in CI, with mocked `ConductorClient` / `node_control_client` for unit tests and optional integration tests against Redis.
   - Cover:
     - Auth (`register`, duplicate `409`, `login`, invalid `401`, `/me`, `ws-ticket`).
     - Authorization & multi-tenancy (User B cannot `run`/`stop`/`delete`/`snapshot` User A's nodes or unshared strategies).
     - Quota math (stopped nodes count toward quota; `delete` and `node_gone` free quota).
     - Strategy discovery & registration (`local://` + mocked `s3://`/`gs://`).
     - Error shapes, pagination, and idempotency keys.
2. **Orchestrator & worker unit tests (`tests/`):**
   - Test `NodeRegistry` port allocation/reconciliation, `CommandHandler` command validation, and `trading_node` `bootstrap.json` + `_handle_command` protocol (`run`, `halt`, `status`, `summary`, `snapshot`).
3. **OpenAPI & Bruno verification:**
   - Add a small CI check that exports FastAPI's OpenAPI schema (`app.openapi()`) to verify routes, tags, and `response_model`s build cleanly without import errors.
   - Keep [backend/bruno/](../backend/bruno/) aligned with the REST endpoints updated in Phase 4+.
4. **GitHub Actions workflow (`.github/workflows/ci.yml`):**
   - Run `pytest` (backend + conductor/trading unit tests), `ruff` / `mypy` (optional lint/typecheck), `npm run build` (which runs `tsc --noEmit` + `vite build`), and `docker build` checks on PRs and pushes to `main`.

---

## How to verify
- Run `pytest` locally and confirm all tests pass cleanly.
- Open a PR or push to `main` and confirm the GitHub Actions CI workflow passes green across backend tests, frontend typecheck/build, and Docker image builds.

## Implementation status

Implemented in Phase 11; see [test setup and verification](../docs/phase-11-testing.md). Local automated suites, OpenAPI/Bruno export, frontend typecheck/build and all four Docker builds passed. GitHub Actions is configured and awaits its first remote run; no push or deploy was performed.
