# Control vs observe

Why Conductor is not on the path for live positions — and how that shapes the code.

---

## Two planes

| Plane | Purpose | Path today |
|-------|---------|------------|
| **Control** | Deploy, stop, restart, delete, run, halt, reset, status | API → Redis `conductor:commands` → Conductor → (Docker) → TCP (`conductor:reply:{correlation_id}`) |
| **Observe (point-in-time)** | Snapshot, node results, trader summaries, trades overview | API → TCP → trading node (bypasses Conductor), with `trading_nodes.last_snapshot` DB cache |
| **Observe (logs)** | Live worker output in UI | `POST /api/v1/auth/ws-ticket` → `WS /api/v1/nodes/{id}/logs/stream?ticket=...` → Docker `logs -f` (or `observe:events` Redis Stream) |
| **Observe (continuous)** | Heartbeats, streaming position deltas | Planned: node → Redis Streams → API → WebSocket |

---

## Why not “everything through Conductor”?

Conductor’s job is **orchestration**: create/destroy workers, allocate ports, proxy infrequent strategy commands. If every UI refresh for positions also went through Conductor:

1. **Wrong responsibility** — the orchestrator becomes a fan-in bottleneck for market state.
2. **Restart fragility** — restarting Conductor would interrupt observe even when workers are healthy.
3. **Coupling** — scaling read traffic would force you to scale the orchestrator.

So: **control lists for rare, authoritative actions; observe out-of-band.**

---

## Phase 1 observe (shipped)

- **Snapshot** (`GET /api/v1/nodes/{id}/snapshot`) — TCP `snapshot`: full JSON (positions, orders, fills, balances, portfolio stats, subscriptions, instruments, strategy, indicators, risk, logs, errors, health); returns DB offline snapshot (`reachable=false`) when down.
- **Node results** (`GET /api/v1/nodes/{id}/results`, rendered in `NodeResultsDialog`) — computes normalized PnL, win/loss counts, win rate, profit factor, streaks, commissions, positions, placed orders, fills, and balances (`snapshot_source`: `"live"` | `"cached"` | `"offline"`).
- **Stopped/offline snapshot caching (`trading_nodes.last_snapshot`)** — live `/snapshot` and `/results` queries, as well as graceful `stop` and `restart` actions, persist `last_snapshot` and `last_snapshot_at` in Postgres. When a worker is stopped or unreachable, `/api/v1/nodes/{id}/results` serves full historical metrics and trade breakdowns from `last_snapshot` (`snapshot_source="cached"`, `reachable=false`) rather than blanking out results.
- **Traders** (`GET /api/v1/traders`) — batch TCP `summary` (bounded concurrency of 5, with `snapshot` fallback and offline stub on `ConnectionError`).
- **Trades** (`GET /api/v1/trades`) — batch TCP `snapshot` flattening open positions, open/inflight orders, and fills across reachable nodes.
- **Ticket-authenticated WS logs** — `POST /api/v1/auth/ws-ticket` issues a single-use 30s Redis ticket (`ws:ticket:{ticket}`) bound to `(user_id, node_id)` so `WS /api/v1/nodes/{id}/logs/stream?ticket=...` never puts a JWT in the query string.

Frontend filters (node / broker) are **client-side** on cached queries — quotas are small, so re-fetching on every filter change would only burn TCP.

---

## Phase 2 observe (planned)

- Trading nodes publish heartbeats and position deltas to Redis Streams (`observe:events` currently carries log-stream fallback events only)
- API consumes Streams and maintains live read views
- Frontend WebSocket (or SSE) for live position/trade updates
- Heartbeat miss → mark dead / soft-delete without waiting for a user click

Conductor must **not** fan-in that traffic.

---

## Practical rule for contributors

| Change | Where it belongs |
|--------|------------------|
| New lifecycle action (e.g. pause container) | Conductor + Redis command |
| New “what is Nautilus doing?” field | Trading node TCP `summary`/`snapshot` (and `node_results.py` if computed) |
| New dashboard list column for live PnL | Observe path, not Conductor `list` |

See also [Traders & snapshot API](../api/traders-and-snapshot.md) and [TCP protocol](../developers/tcp-protocol.md).
