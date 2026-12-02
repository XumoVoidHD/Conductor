# Conductor API Improvement Plan

This folder breaks down upgrading Conductor's API from a working prototype into a clean, reliable, production-grade REST + WebSocket API.

Instead of doing one huge refactor, the work is split into **10 small, digestible phases**. Each phase focuses on **one clear theme** — either fixing a real bug we found in the codebase or leveling up an API design practice (RESTful routes, typed schemas, async I/O, security, pagination, multi-broker support, observability, and automated tests).

---

## Overall Goals

1. **Fix runtime & reliability bugs first** so the containerized API (`conductor-backend`) and orchestrator (`conductor-orchestrator`) don't break on strategy registration, fresh DB boots, or orchestrator restarts.
2. **Clean up the API contract** so routes, HTTP methods, status codes, Pydantic schemas, and error payloads follow consistent REST best practices.
3. **Harden security & concurrency** so JWTs aren't leaked in URLs, broker secrets aren't shared globally or dumped in container env vars, and slow I/O doesn't block FastAPI worker threads.
4. **Prepare for multi-user scale & testability** with pagination, idempotency, rate limits, per-user broker profiles, audit trails, and an automated `pytest` suite in CI.

---

## Phase Map

| Phase | File | Focus | Type |
|---|---|---|---|
| **Phase 1** | [phase-01-container-packaging-and-migrations.md](phase-01-container-packaging-and-migrations.md) | Fix `shared/` in backend Docker image, auto-run Alembic migrations, improve `/health` | Bug Fix (**Done**) |
| **Phase 2** | [phase-02-redis-request-reply.md](phase-02-redis-request-reply.md) | Replace unbounded `conductor:events` polling with per-correlation Redis reply keys | Reliability |
| **Phase 3** | [phase-03-conductor-registry-reconciliation.md](phase-03-conductor-registry-reconciliation.md) | Reconcile `conductor_node` `NodeRegistry` from Docker/Postgres on startup | Bug Fix |
| **Phase 4** | [phase-04-restful-routes-and-schemas.md](phase-04-restful-routes-and-schemas.md) | Standardize RESTful URLs, HTTP verbs, typed `response_model`s, and error shapes | API Design |
| **Phase 5** | [phase-05-auth-security-and-ws-tickets.md](phase-05-auth-security-and-ws-tickets.md) | Enforce JWT secret config, admin dependency, WS tickets, and secret-free container envs | Security |
| **Phase 6** | [phase-06-async-nonblocking-backend.md](phase-06-async-nonblocking-backend.md) | Make FastAPI routes async, replace thread-pool hacks, and release DB sessions before slow I/O | Performance |
| **Phase 7** | [phase-07-pagination-filtering-and-rate-limits.md](phase-07-pagination-filtering-and-rate-limits.md) | Add pagination/filtering on list endpoints, deploy idempotency keys, and rate limiting | Scalability |
| **Phase 8** | [phase-08-broker-vault-and-modes.md](phase-08-broker-vault-and-modes.md) | Per-user encrypted Broker Vault API and `live` / `paper` / `backtest` mode routing | Feature |
| **Phase 9** | [phase-09-observability-and-audit-logs.md](phase-09-observability-and-audit-logs.md) | Request correlation IDs (`X-Request-ID`), structured JSON logs, and user/node audit trail | Observability |
| **Phase 10** | [phase-10-api-test-suite-and-ci.md](phase-10-api-test-suite-and-ci.md) | Automated `pytest` API test suite, OpenAPI contract checks, Bruno sync, and GitHub CI | Quality |

---

## Recommended Order

- **Phases 1–3** fix real bugs in the current system and can be shipped with **zero breaking API changes** to the frontend.
- **Phases 4–5** refine the HTTP/WebSocket contract and security model (updating [frontend/src/lib/api.ts](../frontend/src/lib/api.ts), [frontend/src/pages/DashboardPage.tsx](../frontend/src/pages/DashboardPage.tsx), [frontend/src/components/LogDialog.tsx](../frontend/src/components/LogDialog.tsx), and [backend/bruno/](../backend/bruno/) alongside the backend).
- **Phases 6–10** harden performance, multi-tenancy, observability, and test automation.
