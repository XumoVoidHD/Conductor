# Multi-tenancy

How Conductor isolates users without running one orchestrator per account.

---

## Model

| Question | Answer |
|----------|--------|
| One Conductor per user? | **No** — one shared Conductor for the platform |
| Isolation key | `user_id` on every Conductor command = authenticated **username** |
| Who stamps `user_id`? | API only — never trust the client body |
| What scales horizontally? | Trading nodes, isolated backtest runs, and observe traffic — not Conductor count |

---

## Enforcement points

1. **JWT, refresh rotation & WS tickets** — every protected route requires a valid access JWT; `refresh_tokens` enforces per-user rotation and reuse revocation; WebSocket log tickets (`ws:ticket:{ticket}`) bind `user_id` + `node_id` in Redis.
2. **Postgres ownership** — `trading_nodes.user_id`, `broker_profiles.user_id` (Fernet-encrypted Broker Vault), `strategy_presets.user_id`, `backtest_jobs.user_id` (and 1-to-1 `backtest_reports`), `strategies.created_by_user_id` / `strategy_access`, and actor-scoped `audit_events`.
3. **Conductor** — `list`/`run`/`halt`/`stop`/`restart`/`reset`/`status`/`delete` reject nodes that don’t belong to `cmd.user_id`.
4. **Quota** — per-user `trading_nodes` limit enforced in both API and Conductor on deploy.
5. **Ports** — unique control ports across **all** users (`NodeRegistry`) so Docker host binds never collide.
6. **Isolated backtest containers** — `backtest-worker` executes each user's backtest job inside an ephemeral `conductor-backtest-<job_id>` container with `network_mode="none"`, `read_only=True`, `cap_drop=["ALL"]`, `no-new-privileges`, and non-root UID `65534`.

---

## Why username as Conductor `user_id`?

The control plane historically keyed messages by a string user id. The API maps JWT subject (UUID) → `username` for Conductor. Ownership and quota still use UUID FKs in Postgres. Keep both consistent when adding features: **DB for durable ownership, username for Redis/Conductor message scope**.

---

## What is isolated vs shared today

Per-user **Broker Vault** profiles (`/api/v1/brokers`), private **Strategy Presets** (`/api/v1/strategy-presets`), and owner-scoped **Backtests** (`/api/v1/backtests`) are all implemented and isolated per user. Remaining shared surfaces:

- **Legacy profile-less Bybit fallback**: when `broker_profile_id` is omitted on `POST /api/v1/nodes`, the API falls back to shared server `.env` Bybit credentials (disabled in the dashboard UI, which requires a saved Broker Vault profile).
- **Conductor process crash domain**: one shared orchestrator process handles all users' control commands (keep handlers defensive; startup reconciliation in `conductor_node/reconcile.py` recovers the `NodeRegistry` from Docker on restart).
- **Shared `data/catalog`**: backtest containers mount the host Nautilus `data/catalog` market-data directory read-only.
- **External IBKR Gateway**: IBKR profiles connect to a user-configured `ibg_host:ibg_port` until automated per-node dockerized IB Gateway sidecars are implemented.

See [Broker credentials](broker-credentials.md) and [Design decisions](../architecture/design-decisions.md).
