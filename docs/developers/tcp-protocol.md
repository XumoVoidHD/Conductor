# TCP protocol (trading node)

Each trading node exposes a **control TCP** listener (`trading_node/runtime.py`, host port unique per node from base **9000**). The backend queries it directly for observe endpoints; Conductor uses it for `status`, `halt`, and `reset` after the container exists.

---

## Framing

- Newline-delimited text commands (trimmed and lowercased on receipt)
- Replies start with `OK` or `ERROR`
- `summary` and `snapshot` return compact single-line JSON after the marker token (`schema_version: 1`)

Examples:

```text
summary
OK SUMMARY {"schema_version":1,"kind":"summary","strategy":{"id":"…","state":"running"},…}

snapshot
OK SNAPSHOT {"schema_version":1,"positions":{"open":[…],"closed":[…]},…}

reset
OK strategy reset

status
OK strategy=running
```

---

## Commands

| Command | Reply / behavior | Used by |
|---------|------------------|---------|
| `summary` | `OK SUMMARY {json}` — lightweight node & strategy counts | `GET /api/v1/traders` (fast path) |
| `snapshot [fill_limit]` | `OK SNAPSHOT {json}` — full state; optional positive `fill_limit` caps `fills` while keeping `fills_total` | `GET /api/v1/nodes/{node_id}/snapshot`, `GET /api/v1/nodes/{node_id}/results`, `GET /api/v1/trades`, and `summary` fallback |
| `status` | `OK strategy=running\|stopped\|missing` or `OK worker=shutting_down` | Conductor probe & API status |
| `run` | Resets strategy if stopped, then calls `strategy.start()` | Conductor `run` |
| `halt` (alias `stop`) | Calls `node.trader.stop_strategy(...)` | `POST /api/v1/nodes/{node_id}/halt` via Conductor |
| `reset` | Calls `strategy.reset()` on the event loop; returns `ERROR strategy is running; halt first` if active | `POST /api/v1/nodes/{node_id}/reset` via Conductor |
| `shutdown` | Graceful strategy stop + `node.stop()` | Conductor `stop` / `restart` |
| `kill` | Immediate `node.stop()` | Emergency shutdown |

---

## Snapshot payload & `results` persistence

`trading_node/snapshot.py` (`build_node_snapshot`) emits `node`, `health`, `strategy`, `indicators`, `positions`, `orders`, `fills`, `fills_total`, `balances`, `portfolio`, `market_data_subscriptions`, `instruments`, `risk`, `logs`, and `errors`.

- **Positions** (`positions.open[]`, `positions.closed[]`): `id`, `instrument_id`, `entry` (`BUY`/`SELL`), `side` (`LONG`/`SHORT`/`FLAT`), `quantity`, `peak_qty`, `avg_px_open`, `avg_px_close`, `realized_pnl`, `unrealized_pnl` (for open positions: evaluated via `position.unrealized_pnl(mark_price)` from cache `LAST`/`MID`/`MARK`, trade tick, or latest bar close with portfolio fallback; `null` when closed), `realized_return`, `commissions` (`list[str]`), `duration_ns`, `opening_order_id`, `closing_order_id`, `ts_opened`, `ts_closed`, `is_open`, `is_closed`.
- **Orders** (`orders.open[]`, `orders.closed[]`, `orders.inflight[]`): `client_order_id`, `venue_order_id`, `position_id`, `instrument_id`, `side`, `order_type`, `status`, `quantity`, `filled_qty`, `leaves_qty`, `price`, `avg_px`, `ts_init`, `ts_last`, `commissions` (`list[str]`), `strategy_id`.

**Cached results (`last_snapshot`):** Live `snapshot` / `results` queries (as well as pre-`stop` and pre-`restart` captures) persist `trading_nodes.last_snapshot` and `last_snapshot_at` (migration `011_trading_node_last_snapshot`). `GET /api/v1/nodes/{node_id}/results` (`backend/app/services/node_results.py`) computes metrics from the live node when reachable (`snapshot_source: "live"`), falls back to the persisted `last_snapshot` when stopped/unreachable (`snapshot_source: "cached"`, `reachable: false`), or returns an empty offline stub (`snapshot_source: "offline"`) if no snapshot has been captured yet.

---

## Why TCP (not HTTP on the node)?

- Tiny attack surface and dependency footprint inside the worker image
- Fits “one control socket” mental model
- Easy for Conductor (`conductor_node/control_client.py`) and backend (`backend/app/services/node_control_client.py`) to share client patterns

Trade-off: clients must handle timeouts, partial reads, and version skew (`summary` vs `snapshot` fallback).

---

## Networking

- Containers join `conductor-net`
- Host port mapped uniquely so API or host debugging tools can reach the node
- See [Ports & networking](../architecture/ports-and-networking.md) and [Traders & snapshot API](../api/traders-and-snapshot.md)

---

## Compatibility

Older images without `summary` still work: backend falls back to `snapshot` and trims fields via `summary_from_full_snapshot`. Rebuild the `trading-node` image and redeploy nodes when adding new observe fields.
