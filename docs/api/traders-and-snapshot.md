# Traders, Trades, Snapshot & Results API

Observe path: FastAPI → trading node TCP control socket (`control_host:control_port`, default port `9000`) directly — not via Conductor. All routes require `Authorization: Bearer <token>`.

> **Legacy aliases:** Deprecated `/api/v1/dashboard/traders`, `/api/v1/dashboard/trades`, and `POST /api/v1/dashboard/nodes/snapshot` routes remain available for backward compatibility.

---

## List traders

`GET /api/v1/traders` (legacy alias: `GET /api/v1/dashboard/traders`)

Query parameters:

| Parameter | Type | Default | Constraints / notes |
|-----------|------|---------|---------------------|
| `limit` | int | `50` | `1..200` |
| `offset` | int | `0` | `>= 0` |
| `node_id` | string | — | Optional exact `node_id` filter |
| `broker` | string | — | Optional case-insensitive `broker_adapter` filter |

Queries matching active `trading_nodes` rows concurrently (bounded semaphore of 5) via TCP `summary` (with fallback to full `snapshot` + trim for older node images).

- **When reachable:** returns live `trader_id`, `strategy_state`, `positions_open`, `orders_open`, `health`, and `captured_at`.
- **When unreachable / error:** returns HTTP `200` with an offline stub (`reachable: false`, `strategy_state: "offline"` or `"error"`, `offline_reason`).

Response (`TraderListResponse`): `status`, `message`, `traders`, `items` (both arrays of `TraderSummaryItem`), `trader_count`, `total`, `limit`, `offset`, `has_more`, `captured_at`.

---

## List trades

`GET /api/v1/trades` (legacy alias: `GET /api/v1/dashboard/trades`)

Query parameters:

| Parameter | Type | Default | Constraints / notes |
|-----------|------|---------|---------------------|
| `limit` | int | `50` | `1..200` |
| `offset` | int | `0` | `>= 0` |
| `node_id` | string | — | Optional exact `node_id` filter |
| `broker` | string | — | Optional case-insensitive `broker_adapter` filter |
| `side` | string | — | Optional case-insensitive row `side` filter |
| `status` | string | — | Optional case-insensitive filter on `status` (or `order_bucket`) |

Queries matching active nodes concurrently (semaphore of 5) via TCP `snapshot` and flattens open positions (`positions.open`), open/inflight orders (`orders.open`, `orders.inflight` tagged with `order_bucket`), and `fills` with node/strategy context. Unreachable nodes contribute no rows; positions and fills are sorted newest-first by timestamp.

Response (`TradeOverviewResponse`):

- `status`, `message`, `captured_at`, `node_count`
- `positions`, `orders`, `fills`: current page slices (`[offset : offset + limit]`)
- `position_count`, `order_count`, `fill_count`: item counts in the returned page
- `total_positions`, `total_orders`, `total_fills`: pre-pagination totals across all matching rows
- `limit`, `offset`
- `has_more`: `true` if `offset + limit` is less than any of `total_positions`, `total_orders`, or `total_fills`

---

## Node snapshot

`GET /api/v1/nodes/{node_id}/snapshot`

(Legacy alias: `POST /api/v1/dashboard/nodes/snapshot` with JSON body `{"node_id": "tn-abc123"}`, also accepting `container_name` or `node`.)

Returns `NodeSnapshotResponse` (`node_id`, `container_name`, `strategy_slug`, `strategy_name`, `reachable`, `queried_via`, `snapshot`, `captured_at`):

- **When reachable:** requests TCP `snapshot`, persists `last_snapshot` and `last_snapshot_at` on the `trading_nodes` DB row, syncs DB `status` (`Running` / `Ready`) if changed, and returns `reachable: true` with the full Nautilus snapshot (positions, orders, fills, balances, portfolio, market_data_subscriptions, instruments, strategy, indicators, risk, logs, errors, health).
- **When unreachable (`ConnectionError`):** returns HTTP `200` with `reachable: false` and a DB-backed offline snapshot (`source: "database"`, `offline: true`, `offline_reason`, strategy identity, last DB `status`, empty trading collections).
- **Errors:** `404` (`not_found`) if the node does not exist for the user; `502` (`bad_gateway`) on node protocol/JSON errors.

---

## Node results

`GET /api/v1/nodes/{node_id}/results`

Computes normalized performance metrics and trade breakdowns for one trading node (`NodeResultsResponse`).

Snapshot resolution order (`snapshot_source`):

| `snapshot_source` | `reachable` | Source used |
|-------------------|-------------|-------------|
| `"live"` | `true` | Live TCP `snapshot` (also persists `last_snapshot` and `last_snapshot_at` to DB) |
| `"cached"` | `false` | Last captured `trading_nodes.last_snapshot` when the worker is offline/unreachable (also populated proactively before `stop` / `restart`) |
| `"offline"` | `false` | DB-backed offline stub when unreachable and no `last_snapshot` exists |

Response (`NodeResultsResponse`):

- Identity & status: `node_id`, `strategy_slug`, `strategy_name`, `broker_adapter`, `trading_mode`, `status`, `reachable`, `snapshot_source`, `captured_at`, `offline_reason`
- `metrics` (`NodeResultsMetrics`): `currency`, `total_trades`, `open_trades`, `closed_trades`, `placed_orders`, `open_orders`, `filled_orders`, `canceled_orders`, `rejected_orders`, `buy_orders`, `sell_orders`, `total_fills`, `winning_trades`, `losing_trades`, `breakeven_trades`, `win_rate_pct`, `loss_rate_pct`, `realized_pnl`, `unrealized_pnl`, `total_pnl`, `gross_profit`, `gross_loss`, `profit_factor`, `avg_trade_pnl`, `avg_win`, `avg_loss`, `largest_win`, `largest_loss`, `payoff_ratio`, `max_win_streak`, `max_loss_streak`, `total_commissions`, `avg_duration_seconds`
- `open_positions` & `closed_positions`: normalized `NodeResultPosition` records (closed sorted newest-first with `outcome`: `"WIN" | "LOSS" | "BREAKEVEN" | "UNKNOWN"`)
- `placed_orders`: deduplicated `NodeResultOrder` records across `open`, `inflight`, and `closed` (`bucket`), sorted newest-first
- `fills`: `NodeResultFill` records sorted newest-first
- `balances`: `NodeResultBalance` records (non-zero balances sorted first)

Errors: `404` (`not_found`) if node not found for the user; `502` (`bad_gateway`) on node protocol/JSON errors.

---

## TCP commands (node side)

| Command | Reply prefix |
|---------|--------------|
| `summary` | `OK SUMMARY {json}` |
| `snapshot` | `OK SNAPSHOT {json}` |

Protocol details: [TCP protocol](../developers/tcp-protocol.md).

---

## See also

- [Dashboard & control API](dashboard.md)
- [TCP protocol](../developers/tcp-protocol.md)
