# Dashboard, Control & Vault API

Canonical RESTful routes live under `/api/v1`. All HTTP endpoints require `Authorization: Bearer <token>`; the API stamps Conductor `user_id` from the authenticated `username`.

> **Backward compatibility:** Deprecated `/api/v1/dashboard/*` aliases remain mounted for older clients (see each section below). New integrations should use the canonical `/api/v1/*` routes.

---

## Status

| Method | Canonical path | Legacy alias | Response |
|--------|----------------|--------------|----------|
| `GET` | `/api/v1/status` | `/api/v1/dashboard/status` | `{"redis_ok": true, "user_id": "<username>"}` |

---

## Strategies

| Method | Canonical path | Legacy alias | Purpose |
|--------|----------------|--------------|---------|
| `GET` | `/api/v1/strategies` | `/api/v1/dashboard/strategies` | Paginated list of accessible strategies (`SYSTEM`, owned, or shared) |
| `POST` | `/api/v1/strategies` | `/api/v1/dashboard/strategies/register` | Register strategy artifact (`201 Created`) |
| `POST` | `/api/v1/strategies/{slug}/access` | `/api/v1/dashboard/strategies/{slug}/access` | Grant another username access to an owned non-global strategy (`201 Created`) |

- **`GET /api/v1/strategies`**: query params `limit` (`1..200`, default `50`), `offset` (`>= 0`, default `0`). Returns `strategies`, `items`, `total`, `limit`, `offset`, `has_more`.
- **`POST /api/v1/strategies`**: provide either `filename` (shorthand for `local://strategies/<filename>`) or both `source_url` (`local://strategies`, `s3://...`, `gs://...`) and `source_path`. `ADMIN` creates global `SYSTEM` strategies; `USER` creates private owned strategies. Returns `409` (`conflict`) if `slug` already exists.
- **`POST /api/v1/strategies/{slug}/access`**: body `{"username": "alice"}`. Returns `{"slug", "granted_to", "granted_by"}`.

---

## Strategy presets

User-scoped reusable configuration presets validated against the target strategy's rules.

| Method | Path | Purpose | Status |
|--------|------|---------|--------|
| `GET` | `/api/v1/strategy-presets` | List user presets for accessible strategies (`limit` default `200`, `offset` default `0`) | `200` |
| `POST` | `/api/v1/strategy-presets` | Create a preset (`strategy_id`, `name`, `config`) | `201` |
| `PUT` | `/api/v1/strategy-presets/{preset_id}` | Update preset `strategy_id`, `name`, and `config` | `200` |
| `DELETE` | `/api/v1/strategy-presets/{preset_id}` | Delete an owned preset | `204` |

`POST` and `PUT` accept:

```json
{
  "strategy_id": "ema_cross",
  "name": "BTC 1h default",
  "config": { "instrument_id": "BTCUSDT-LINEAR.BYBIT" }
}
```

- Merges `strategy.default_config` with `config` and validates fields before saving.
- Returns `404` if preset or strategy is not found/accessible, `409` (`conflict`) if a preset with that name already exists for the same user and strategy.

---

## Brokers

Encrypted per-user broker credential vault (`BROKER_VAULT_KEY`). Secrets are always masked (`masked_credentials`) on read.

| Method | Path | Purpose | Status |
|--------|------|---------|--------|
| `GET` | `/api/v1/brokers` | List owned profiles (`limit` `1..200` default `50`, `offset` default `0`) | `200` |
| `POST` | `/api/v1/brokers` | Encrypt and store a broker profile | `201` |
| `GET` | `/api/v1/brokers/{profile_id}` | Fetch one owned profile (masked secrets) | `200` |
| `PUT` | `/api/v1/brokers/{profile_id}` | Atomically replace profile metadata and credentials | `200` |
| `DELETE` | `/api/v1/brokers/{profile_id}` | Permanently delete an owned profile | `200` |

Create / update body (`BrokerProfileCreateRequest`):

```json
{
  "label": "Bybit Testnet Main",
  "adapter": "bybit",
  "environment": "testnet",
  "credentials": { "api_key": "...", "api_secret": "..." },
  "metadata": { "product_types": ["linear"], "instrument_ids": ["BTCUSDT-LINEAR.BYBIT"] }
}
```

- Supported `adapter` values: `binance`, `bybit`, `interactive_brokers`.
- Compatible `environment` values:
  - `binance`: `testnet`, `mainnet`, `demo`, `paper`, `live`
  - `bybit`: `testnet`, `mainnet`, `demo`, `paper`
  - `interactive_brokers`: `paper`, `live` (requires `account_id`, `ibg_host`, `ibg_port`, `ibg_client_id`, and non-empty `metadata.load_contracts`; `paper` enforces `DU`/`DF` accounts and rejects live ports `4001`/`7496`, while `live` rejects `DU`/`DF` accounts and paper ports `4002`/`7497`).
- List response (`BrokerProfileListResponse`): `status`, `message`, `profiles`, `items`, `total`, `limit`, `offset`, `has_more`.
- Delete response (`BrokerProfileDeleteResponse`): `{"status": "ok", "message": "...", "id": "<uuid>"}`.

---

## Nodes

| Method | Canonical path | Legacy alias | Purpose |
|--------|----------------|--------------|---------|
| `GET` | `/api/v1/nodes` | `GET /api/v1/dashboard/nodes` | Paginated list of owned nodes (DB + live Conductor merge) |
| `POST` | `/api/v1/nodes` | `POST /api/v1/dashboard/deploy` | Deploy a trading node (`201 Created`) |
| `GET` | `/api/v1/nodes/{node_id}` | `POST /api/v1/dashboard/nodes/status` | Probe live node status and return `NodeResponse` |
| `DELETE` | `/api/v1/nodes/{node_id}` | `POST /api/v1/dashboard/nodes/delete` | Destroy node + soft-delete DB row (**frees quota slot**) |
| `POST` | `/api/v1/nodes/{node_id}/run` | `POST /api/v1/dashboard/nodes/run` | Start container if stopped, then start strategy |
| `POST` | `/api/v1/nodes/{node_id}/halt` | `POST /api/v1/dashboard/nodes/halt` | Halt strategy only (worker stays running) |
| `POST` | `/api/v1/nodes/{node_id}/stop` | `POST /api/v1/dashboard/nodes/stop` | Gracefully stop worker (**keeps quota slot**) |
| `POST` | `/api/v1/nodes/{node_id}/restart` | `POST /api/v1/dashboard/nodes/restart` | Restart worker (strategy comes back stopped) |
| `POST` | `/api/v1/nodes/{node_id}/reset` | — | Reset strategy on a running trading node |

Legacy `POST /api/v1/dashboard/nodes/{run|halt|stop|restart|status|delete}` routes accept JSON body `{"node_id": "tn-abc123"}`. For observe routes (`GET /api/v1/nodes/{node_id}/snapshot`, `GET /api/v1/nodes/{node_id}/results`), see [Traders & snapshot](traders-and-snapshot.md).

### List nodes (`GET /api/v1/nodes`)

Query params: `limit` (`1..200`, default `50`), `offset` (`>= 0`, default `0`), optional `broker`, optional `status`.

Returns `NodeListResponse`: `status`, `message`, `nodes`, `items`, `node_count`, `max_trading_nodes`, `total`, `limit`, `offset`, `has_more`. Stopped nodes remain listed and continue counting toward `max_trading_nodes`.

### Deploy node (`POST /api/v1/nodes`)

```json
{
  "strategy_id": "running_ping",
  "mode": "paper",
  "broker_profile_id": "550e8400-e29b-41d4-a716-446655440000",
  "config": {}
}
```

- `mode`: optional `"live" | "paper" | "backtest"` (`"backtest"` is rejected with `400`; submit backtests via `POST /api/v1/backtests`).
- `broker_profile_id`: optional UUID; when omitted, deploys fall back to server `.env` Bybit credentials.
- Strategy starts **STOPPED** (`Initializing` / `Ready`); call `POST /api/v1/nodes/{node_id}/run` next.
- **Idempotency**: optional `Idempotency-Key` header (1–128 chars) caches completed deploys for `IDEMPOTENCY_TTL_SEC` (default `300s`). Reusing a key with a different payload returns `409` (`idempotency_key_conflict`), concurrent execution returns `409` (`idempotency_in_flight`), and post-dispatch failure returns `409` (`idempotency_outcome_unknown`).
- **Rate limit**: limited per user by `RATE_LIMIT_DEPLOY_PER_MIN` (default `5` requests/min), returning `429` (`rate_limited`, `Retry-After` header).
- **Quota**: returns `409` (`quota_exceeded`) if `node_count >= trading_nodes`.

### Gone node (`410` / `node_gone`)

If Conductor or Docker no longer has the node (container removed or unknown to Conductor), the API soft-deletes the `trading_nodes` row, frees the quota slot, and responds with **HTTP 410 Gone**:

```json
{
  "detail": "Node 'tn-abc123' is gone (container missing or unknown to Conductor) and was removed from your list. Active nodes: 0/2.",
  "code": "node_gone",
  "meta": {
    "node_id": "tn-abc123",
    "node_count": 0,
    "max_trading_nodes": 2
  }
}
```

---

## Backtests

Historical Nautilus backtest jobs executed asynchronously by `backtest-worker`.

| Method | Path | Purpose | Status |
|--------|------|---------|--------|
| `GET` | `/api/v1/backtests` | List owned backtest jobs (`limit` `1..200` default `50`, `cursor` or `offset`, mutually exclusive) | `200` |
| `POST` | `/api/v1/backtests` | Queue a new backtest job | `201` |
| `GET` | `/api/v1/backtests/{job_id}` | Get one backtest job (`BacktestJobResponse`) | `200` |
| `GET` | `/api/v1/backtests/{job_id}/report` | Get QuantStats tearsheet, metrics, equity curve, trades, and fills | `200` |

Create body (`BacktestCreateRequest`):

```json
{
  "strategy_id": "ema_cross",
  "symbol": "BTCUSDT-LINEAR.BYBIT",
  "timeframe": "1h",
  "start_date": "2026-01-01T00:00:00Z",
  "end_date": "2026-01-10T00:00:00Z",
  "initial_balance": 10000.0,
  "config": {}
}
```

- `end_date` must be after `start_date` (`422` otherwise). `strategy_id` accepts a slug or UUID accessible to the user (`404` if not found).
- List response (`BacktestListResponse`): `status`, `message`, `backtests`, `items`, `total`, `limit`, `offset`, `has_more`, `next_cursor`.
- Report response (`BacktestReportResponse`): `job`, `has_report`, `quantstats_html`, `metrics`, `equity_curve`, `trades`, `fills`, `report_error`, `created_at`.

---

## Audit

`GET /api/v1/audit` — **200 OK**

- Query params: `limit` (`1..200`, default `50`), optional `cursor` (opaque keyset cursor from `next_cursor`) or `offset` (`>= 0`, mutually exclusive with `cursor`).
- Actor-scoped: `USER` sees only their own events; `ADMIN` sees all events, ordered by `(created_at, id)`.
- Response: `{"items": [{"id", "user_id", "action", "resource_type", "resource_id", "outcome", "request_id", "created_at"}], "total", "limit", "offset", "has_more", "next_cursor"}`.
- Audited actions: `auth.login`, `strategy.register`, `strategy.grant_access`, `node.deploy`, `node.run`, `node.halt`, `node.stop`, `node.delete`.

---

## Log stream (WebSocket)

- Canonical: `WS /api/v1/nodes/{node_id}/logs/stream?ticket=<ws_ticket>`
- Legacy alias: `WS /api/v1/dashboard/nodes/{node_id}/logs/stream?ticket=<ws_ticket>`

Authenticates via a single-use 30s `ticket` issued by `POST /api/v1/auth/ws-ticket` (replacing deprecated `?token=<JWT>` query authentication). On connect, the API atomically consumes the ticket from Redis (`GETDEL`) and verifies `node_id` and ownership (closing with `4401` on invalid/expired ticket or inactive user, `4404` if node not found, `1011` if Redis is unavailable).

Once accepted, sends `{"type": "connected", "node_id": "<node_id>"}` and streams log frames:
- **Docker runtime**: live stdout/stderr (`docker logs -f --tail all`) as `{"type": "log", "line": "...", "level": "INFO", "source": "docker"}`.
- **Non-Docker runtime**: Redis Streams (`OBSERVE_EVENTS_STREAM`, default `observe:events`) events filtered by `user_id`, `node_id`, and `type=log` as `{"type": "log", "id": "...", "ts": "...", "level": "...", "line": "...", "source": "redis"}`.

---

## See also

- [Auth & Health API](auth.md)
- [Traders & snapshot](traders-and-snapshot.md)
- [Lifecycle & quota](../concepts/lifecycle-and-quota.md)
- [Trading modes](../guides/trading-modes.md)
- [Bruno](../guides/bruno.md)
