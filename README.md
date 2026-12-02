# Conductor

Control plane for running [Nautilus Trader](https://nautilus.trader/) strategies on long-lived workers — multi-tenant API, strategy vault, Docker orchestration, Vite + React dashboard, and observe paths for trades and logs.

**Documentation:** [`docs/`](docs/)

| Quick links | |
|-------------|--|
| Vision | [docs/vision.md](docs/vision.md) |
| Architecture | [docs/architecture/architecture.md](docs/architecture/architecture.md) |
| Quickstart | [docs/getting-started/quickstart.md](docs/getting-started/quickstart.md) |
| What’s done / todo | [docs/status-and-roadmap.md](docs/status-and-roadmap.md) |

Compose entrypoint: `conductor-core/docker-compose.yml`.

Repo-root `ARCHITECTURE.md` and `PROJECT_VISION.md` link to canonical documentation; prefer **`docs/`** when editing documentation.

Phase 10 request tracing, safe logging, and read-only audit history: [operations and limits](docs/phase-10-observability.md).

Phase 11 automated tests, OpenAPI/Bruno contracts and CI: [isolated test setup](docs/phase-11-testing.md).
