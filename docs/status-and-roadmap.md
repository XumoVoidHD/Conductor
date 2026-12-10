# Status & roadmap

What works today, what is intentionally incomplete, and the remaining roadmap.

Status legend: **Done** · **Partial** · **Planned**

---

## Working end-to-end path

You can already:

1. Register / log in via API, Bruno, or the **Vite + React** workspace (short-lived in-memory access JWT + rotating `HttpOnly` `Secure` refresh cookies + single-use WebSocket log tickets)
2. Browse the 8 bundled SYSTEM strategies (`running_ping`, `hello_bars`, `ema_cross`, `rsi_cross`, `ping_bars`, `macd_cross`, `bollinger_reversion`, `donchian_breakout`), register strategies from `local://`, `s3://`, or `gs://` artifacts, share strategies via `strategy_access`, and save private **Strategy Presets** (`/api/v1/strategy-presets`)
3. Store Fernet-encrypted per-user **Broker Vault** profiles (`/api/v1/brokers`) for **Binance**, **Bybit**, and **Interactive Brokers** with masked reads and environment/safety checks (plus optional `.env` Bybit fallback)
4. Deploy a trading node in **Paper** or **Live** mode via `POST /api/v1/nodes` (with rate limiting, `Idempotency-Key`, and per-correlation Redis replies `conductor:reply:{correlation_id}`), or switch to **Backtest** mode to queue a `POST /api/v1/backtests` run
5. Run / halt / reset / status / stop / restart / delete trading nodes while enforcing per-user **quota** — stopped nodes keep their slot (and save a final `last_snapshot`), delete frees it, missing containers soft-delete (`410` / `node_gone`) and free quota, and Conductor reconciles existing Docker containers + control ports on startup (`conductor_node/reconcile.py`)
6. Inspect live or cached/offline performance metrics, positions, orders, fills, and balances via `GET /api/v1/nodes/{node_id}/results` (and the UI `NodeResultsDialog`), pull raw TCP `snapshot` / `summary` (`GET /api/v1/nodes/{node_id}/snapshot`, `GET /api/v1/traders`), view aggregated activity (`GET /api/v1/trades`), and stream Docker/Redis logs (`WS /api/v1/nodes/{node_id}/logs/stream`)
7. Execute isolated `network_mode="none"` Nautilus catalog backtests via `backtest-worker` (with on-the-fly `1m -> higher timeframe` bar aggregation) and inspect persisted **QuantStats** HTML tearsheets, metrics, equity curves, trades, and fills at `GET /api/v1/backtests/{job_id}/report` and `/backtests/:id`
8. Query immutable actor-scoped `audit_events` (`GET /api/v1/audit`) with `X-Request-ID` tracing and secret-safe JSON/text logging
9. Run the full Docker core stack (`postgres`, `redis`, `backend`, `backtest-worker`, `conductor`, `frontend`) via [`conductor-core/docker-compose.yml`](../conductor-core/docker-compose.yml)

---

## Capability matrix

### Platform core & API

| Capability | Status | Notes |
|------------|--------|-------|
| RESTful `/api/v1/*` routes & typed schemas | Done | `auth`, `audit`, `brokers`, `backtests`, `nodes`, `strategies`, `strategy-presets`, `observe`, `logs`, `health`; deprecated `/api/v1/dashboard/*` aliases retained |
| Auth & session lifecycle | Done | Argon2, in-memory access JWT, rotating `HttpOnly` `Secure` refresh cookies (`refresh_tokens` family revocation), single-use WS tickets |
| Rate limiting & deploy idempotency | Done | Redis fixed-window limits + `Idempotency-Key` with lease heartbeat and ambiguous-dispatch protection |
| Shared Conductor orchestrator | Done | One process for all users; `BRPOP conductor:commands`, per-correlation `conductor:reply:{correlation_id}` |
| Conductor startup reconciliation | Done | `conductor_node/reconcile.py` recovers running/stopped Docker containers and syncs port reservations on startup (and retries on command loop if needed) |
| Trading node (subprocess / Docker) | Done | Nautilus `TradingNode` + TCP control (`run`, `halt`, `reset`, `status`, `shutdown`, `kill`, `snapshot`, `summary`) |
| Unique control ports | Done | Allocated from `CONDUCTOR_CONTROL_PORT_BASE` (default `9000`) |
| Durable `trading_nodes` & quota | Done | Soft-delete; stopped nodes count until deleted; migrations `001`–`016` |
| Observability & immutable audit log | Done | `X-Request-ID`, secret-safe JSON/text logs, append-only `audit_events` (`GET /api/v1/audit`) |
| Automated tests, contracts & CI | Done | `backend/tests/`, `tests/`, `trading_node/tests/`, `scripts/check_api_contract.py`, `.github/workflows/ci.yml`, `backend/bruno/` |
| Self-service email/password & recovery | Planned | Account profile changes currently require an administrator |
| Multi-host / Kubernetes | Planned | Single-host Docker / subprocess today |

### Strategy vault & presets

| Capability | Status | Notes |
|------------|--------|-------|
| 8 bundled SYSTEM strategies | Done | `running_ping`, `hello_bars`, `ema_cross`, `rsi_cross`, `ping_bars`, `macd_cross`, `bollinger_reversion`, `donchian_breakout` |
| Artifact URIs & discovery | Done | `local://`, `s3://`, `gs://` materialization + `POST /api/v1/strategies` + `strategy_access` sharing |
| Private Strategy Presets | Done | `strategy_presets` table + `/api/v1/strategy-presets` CRUD validated against strategy config rules |
| Zip/package upload & versioning | Planned | Register-from-file only today |

### Credentials, brokers & modes

| Capability | Status | Notes |
|------------|--------|-------|
| Encrypted Broker Vault | Done | Fernet (`BROKER_VAULT_KEY`) per-user `broker_profiles`; masked reads; CRUD `/api/v1/brokers` (including `PUT` replace) |
| Binance adapter & vault | Done | `spot`, `margin`, `isolated_margin`, `usdt_futures`, `coin_futures`; `testnet`, `paper`, `demo`, `mainnet`, `live` |
| Bybit adapter & vault | Done | Vault profiles + optional `.env` Bybit fallback; `spot`, `linear`, `inverse`, `option` |
| Interactive Brokers adapter & vault | Done | Vault profiles (`account_id`, `ibg_host`, `ibg_port`, `ibg_client_id`, `load_contracts`) with paper/live port & `DU`/`DF` safety guards against reachable TWS/Gateway |
| IBKR dockerized Gateway sidecar | Planned | Auto-spawning/reconciling `DockerizedIBGateway` companion containers on `conductor-net` |
| Live & Paper trading modes | Done | Mode compatibility checked against broker profile / env on deploy |
| Backtest mode (`backtest-worker`) | Done | Isolated `network_mode="none"` Nautilus `ParquetDataCatalog` replay, on-the-fly `1m` aggregation, QuantStats HTML reports (`backtest_reports`) |
| One-click auto-run on deploy | Planned | Deploy starts container with strategy `STOPPED` (`Ready`); user calls `/run` |
| Attach / detach / `apply_config` at runtime | Planned | Requires redeploy today |

### Observe & UI

| Capability | Status | Notes |
|------------|--------|-------|
| Enriched TCP `snapshot` & `summary` | Done | Positions, orders, fills, commissions, mark-price `unrealized_pnl`, timestamps, balances, portfolio, indicators, risk |
| Persisted `last_snapshot` & `/results` | Done | `trading_nodes.last_snapshot` (`011`) + `GET /api/v1/nodes/{id}/results` (live, cached, offline) + `NodeResultsDialog` |
| Aggregated trades & trader summaries | Done | `GET /api/v1/trades`, `GET /api/v1/traders` |
| Node log WebSocket | Done | `WS /api/v1/nodes/{id}/logs/stream` (Docker `logs -f` + Redis Streams `observe:events` fallback) |
| Consolidated path-based workspace UI | Done | `react-router-dom` (`/`, `/overview`, `/strategies`, `/nodes`, `/backtests`, `/backtests/:id`, `/trades`, `/settings/:section`, `*`) |
| `Halt` button & `WorkerActionsMenu` | Done | Run / Halt, Results, Logs, plus Stop / Restart / Delete menu in UI |
| Backtest QuantStats results page | Done | `/backtests/:id` renders tearsheet HTML, metrics, equity curve, trades, and fills |
| Worker heartbeats | Planned | Auto-detect dead containers without a user command |
| Redis Streams continuous observe | Partial | `observe:events` publishes logs; full trade/event streaming pipeline not wired |
| WebSocket live trades feed | Planned | Activity view polls today; push updates planned |

---

## Detailed checklist

### API, Auth & Vault

- [x] RESTful `/api/v1/*` routes (`auth`, `audit`, `brokers`, `backtests`, `nodes`, `strategies`, `strategy-presets`, `observe`, `logs`, `health`) + deprecated `/api/v1/dashboard/*` aliases
- [x] In-memory access JWT + rotating `HttpOnly` `Secure` refresh cookies + single-use WS log tickets
- [x] Redis rate limiting (`auth`, `deploy`) + `Idempotency-Key` deploy lock & replay
- [x] Encrypted per-user Broker Vault (`binance`, `bybit`, `interactive_brokers`) with masked reads & safety guards
- [x] Private per-user Strategy Presets (`strategy_presets`) with config validation
- [ ] Self-service email/password change & password recovery

### Strategy vault

- [x] DB model, `strategy_access` grants, and 8 bundled SYSTEM seeds (`running_ping`, `hello_bars`, `ema_cross`, `rsi_cross`, `ping_bars`, `macd_cross`, `bollinger_reversion`, `donchian_breakout`)
- [x] Artifact URIs (`local://` / `s3://` / `gs://`) + materialization + register-from-file
- [ ] Zip/package upload & strategy versioning

### Conductor & Trading Node

- [x] Deploy / stop / restart / delete / list / run / halt / status / reset
- [x] Per-correlation Redis replies (`conductor:reply:{correlation_id}`) & unique ports
- [x] Docker startup registry reconciliation (`conductor_node/reconcile.py`)
- [x] Enriched snapshots (`commissions`, mark-price `unrealized_pnl`, timestamps) + Redis log publishing
- [x] Live & Paper broker adapters (`binance`, `bybit`, `interactive_brokers`)
- [ ] Dockerized IBKR Gateway companion container lifecycle
- [ ] One-click auto-run on deploy
- [ ] Runtime attach / detach / `apply_config`

### Backtesting

- [x] Durable `backtest_jobs` + `backtest-worker` Compose service (isolated `network_mode="none"`, read-only container)
- [x] Nautilus `ParquetDataCatalog` replay + on-the-fly `1m -> higher timeframe` bar aggregation (`trading_node/backtest.py`)
- [x] QuantStats HTML report, metrics, equity curve, trades, and fills persisted in `backtest_reports` (`GET /api/v1/backtests/{id}/report`)

### Observe & Frontend

- [x] Consolidated `react-router-dom` workspace (`/`, `/overview`, `/strategies`, `/nodes`, `/backtests`, `/backtests/:id`, `/trades`, `/settings/:section`, `*` Not Found)
- [x] Persisted `trading_nodes.last_snapshot` + `GET /api/v1/nodes/{id}/results` + `NodeResultsDialog`
- [x] `Halt` button + `WorkerActionsMenu` (Stop, Restart, Delete) + `LogDialog`
- [x] `X-Request-ID` tracing, secret-safe JSON/text logs, immutable `audit_events` + `GET /api/v1/audit`
- [ ] Redis Streams continuous observe + WebSocket live trades feed + worker heartbeats
- [ ] Multi-host / K8s

---

## Remaining roadmap

1. **Dockerized IBKR Gateway companion container lifecycle** — auto-provision, network-isolate, and reconcile `DockerizedIBGateway` sidecars on `conductor-net`
2. **Self-service account security** — email/password change and password recovery flows
3. **One-click auto-run on deploy** — optional flag to start strategy immediately after worker readiness
4. **Zip strategy upload & versioning** — packaged multi-file strategies with immutable revision labels
5. **Runtime attach / detach / `apply_config`** — update or swap strategy config on live workers without container recreation
6. **Observe Phase 2** — worker heartbeats, Redis Streams event pipeline, and WebSocket live trades push feed
7. **Multi-host / Kubernetes** — schedule workers beyond a single Docker socket

---

## Why some gaps exist on purpose

| Gap | Reason |
|-----|--------|
| Stop keeps quota | Prevents “stop to free slots then spam deploy”; delete is the explicit slot release |
| Two-step deploy + run | Keeps container bootstrap/broker connection failure distinct from strategy execution until explicit auto-run is added |
| IBKR external TWS/Gateway first | Validates vault encryption, port/account-prefix safety guards, and Nautilus IB adapters before managing Gateway containers |
| On-demand TCP + cached `last_snapshot` before Streams | Guarantees consistent state and post-stop results inspection without requiring a full event-streaming pipeline first |

See [Project vision](vision.md), [Design decisions](architecture/design-decisions.md), [Observability & audit history](phase-10-observability.md), and [Tests & CI](phase-11-testing.md) for more detail.
