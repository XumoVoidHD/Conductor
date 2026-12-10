# Project vision

What we are building, why, and what we deliberately refuse to build.

**Runtime foundation:** [Nautilus Trader](https://nautilus.trader/). Conductor is a control layer **around** Nautilus — not a replacement and not a new trading framework.

---

## The product

**Conductor** is a hosted control platform for **running and backtesting your own Nautilus strategies** on isolated workers.

Each account gets:

- A **Strategy Vault** — Nautilus strategy entrypoints and default configs, shared SYSTEM strategies, plus private reusable **Strategy Presets** (`strategy_presets`)
- A **Broker Vault** — encrypted per-user connection profiles (`broker_profiles`) for supported exchanges
- **Trading nodes** — long-running Live or Paper workers connected to a broker, capped by a per-account quota
- **Historical backtests** — deterministic catalog runs executed in isolated containers with QuantStats tearsheets and trade/fill reports
- A **UI / API** to deploy, run, halt, reset, stop, restart, delete, and inspect workers

The goal is **simplicity**: run standard Nautilus strategies remotely without building infrastructure from scratch. We orchestrate workers; Nautilus does the trading and simulation.

---

## What Conductor offers

- Deploy and manage **Nautilus `TradingNode` workers** (subprocess for local dev, Docker for the default Compose stack)
- Connect workers to **Nautilus-supported brokers** we choose to operate and test (**Binance**, **Bybit**, **Interactive Brokers**)
- A **private Broker Vault** (`broker_profiles`) per user — Fernet-encrypted API keys / gateway connection secrets injected at deploy only and masked on read
- **Private Strategy Presets** (`strategy_presets`) per user and strategy for saving validated `StrategyConfig` overrides
- **Deterministic historical backtests** via `backtest-worker` against `ParquetDataCatalog` (`data/catalog`), generating **QuantStats** HTML reports, metrics, equity curves, trades, and fills
- **Start, stop, restart, delete, reset** workers; **run / halt** the strategy inside a running worker
- **Configuration** via Nautilus `StrategyConfig` (JSON-serializable) at deploy or backtest time
- **Per-user isolation** — vault strategies, presets, broker profiles, nodes, backtests, and audit history scoped to the account
- **Quota** — `users.trading_nodes` slots; a **stopped** node still occupies a slot until **deleted**

---

## What Conductor deliberately does not offer

| Non-goal | Why |
|----------|-----|
| Strategy builder / no-code designer | Users write normal Nautilus `Strategy` subclasses |
| Universal instrument catalog | Instruments come from the broker adapter Nautilus ships (or imported Nautilus `ParquetDataCatalog` data for backtests) |
| Custom order engine or data models | If Nautilus can do it inside a `TradingNode` or `BacktestEngine`, we expose it; we don’t invent a parallel stack |
| Broad broker support | Only adapters we are willing to operate and test |
| Full artifact registry (devpi/commit) | Vault is storage + metadata, not a packaging platform |
| Mandatory shared platform broker keys | Each user brings their own encrypted credentials in Broker Vault (an optional server `.env` Bybit fallback exists only for quick local dev) |

---

## Strategy vault & presets

The vault stores **runnable** strategy identity:

- Entrypoint — e.g. `strategies.ema_cross` + class / config class
- Default `StrategyConfig` values
- Artifact location — `source_url` + `source_path` (`local://`, `s3://`, `gs://`)

On deploy, the API resolves the vault row and builds a **complete** Conductor deploy payload (broker + strategy fully specified). Conductor does not invent broker fields.

**Today:** Postgres vault with 8 bundled `local://strategies` SYSTEM seeds (`running_ping`, `hello_bars`, `ema_cross`, `rsi_cross`, `ping_bars`, `macd_cross`, `bollinger_reversion`, `donchian_breakout`), user-owned register-from-file (`local://`, `s3://`, `gs://`), sharing via `strategy_access`, and private per-user reusable `strategy_presets` (`/api/v1/strategy-presets`).

**Still open:** zip/package strategy upload and strategy versioning.

---

## Brokers

Small, fixed set of mature Nautilus live adapters.

| Broker | Status | Credential & runtime model |
|--------|--------|----------------------------|
| **Binance** (`binance`) | Shipped | Encrypted Broker Vault profile (`api_key`, `api_secret`, `account_type`, `testnet`/`paper`/`demo`/`mainnet`/`live`), injected on deploy only |
| **Bybit** (`bybit`) | Shipped | Encrypted Broker Vault profile (`api_key`, `api_secret`, `product_types`, `testnet`/`paper`/`demo`/`mainnet`), plus optional server `.env` fallback for dev |
| **Interactive Brokers** (`interactive_brokers`) | Shipped (vault + adapter); Gateway sidecar remaining | Encrypted Broker Vault profile (`account_id`, `ibg_host`, `ibg_port`, `ibg_client_id`, `load_contracts` metadata) with paper/live port & `DU`/`DF` account-prefix safety guards against an existing reachable TWS / IB Gateway. **Target:** Conductor auto-provisioning a **dockerized IB Gateway** companion container (`DockerizedIBGateway` / `ghcr.io/gnzsnz/ib-gateway`) tied to the node lifecycle on `conductor-net` |

### Why IBKR is special

API-key brokers only need secrets in the worker process. IBKR requires a running **TWS / IB Gateway**. Today, vault profiles point to an existing reachable TWS/Gateway; the remaining target milestone is for Conductor to manage that Gateway as a **companion container** tied to the node lifecycle, matching how Nautilus supports dockerized Gateway for automation.

---

## Two layers of control

| Layer | Question |
|-------|----------|
| **Node orchestration** | Should this container/process exist? Bootstrap, credentials, control port? Stop vs delete? |
| **In-node control** | Inside a running worker, should this strategy start, stop, or reset? |

That split is intentional: Docker lifecycle and Nautilus strategy lifecycle are different problems. Mixing them into one “stop” button that sometimes deletes and sometimes halts is how operators lose money and slots.

---

## Success criterion

Conductor succeeds when a user can put Nautilus strategies in a vault (and save reusable presets), store their own broker credentials securely, validate strategies with deterministic catalog backtests and QuantStats reports, deploy a worker from the UI within their quota (spinning up a dockerized IB Gateway companion container when needed), start and stop it remotely, inspect live or cached state when they need it, and trust ownership because lifecycle is durable — without SSH, without a custom strategy framework, and without brokers Nautilus does not already support.

---

## Related

- [Architecture](architecture/architecture.md) — components and wire paths
- [Status & roadmap](status-and-roadmap.md) — done vs planned
- [Control vs observe](concepts/control-vs-observe.md) — why live positions don’t go through Conductor
- [Broker credentials](concepts/broker-credentials.md) — how secrets reach workers
