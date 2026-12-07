# Strategy End-to-End Test Plan — Binance Demo / Bybit

## Active Test Target (2026-12-06)

Remaining execution and Phase 3 checks use **Binance Demo USDT futures**, in `mode: "paper"`. The Bybit examples below retain the earlier test procedure and evidence; apply these overrides for the current target:

- Create a Broker Vault profile with `adapter: "binance"`, `environment: "demo"`, credentials loaded privately from `BINANCE_DEMO_API_KEY` / `BINANCE_DEMO_API_SECRET` in the gitignored `.env`, and `metadata: {"account_type": "usdt_futures", "instrument_ids": ["BTCUSDT-PERP.BINANCE"]}`.
- Pass that `broker_profile_id` on every deploy. The server-default credential path documented below remains Bybit-specific; Binance `.env` values are not automatically injected by the backend.
- Override `instrument_id` to `BTCUSDT-PERP.BINANCE`, `bar_type` to `BTCUSDT-PERP.BINANCE-1-MINUTE-LAST-EXTERNAL`, and `trade_size` to `"0.002"` for these probes. Seeded UI defaults remain Bybit-specific.
- Use only Demo endpoints and paper mode. Phase 4 mainnet testing is outside this run.

### Recovered Binance Demo execution evidence

The prior run completed these checks before its provider quota interrupted reporting. Each strategy ran sequentially on the same Demo account:

| Check | Node | Result |
|---|---|---|
| `hello_bars`, buy at bar 1 / close at bar 3 | `tn-60d2634e` | BUY `0.0020` filled at `46383.3`; SELL filled at `46383.7`; snapshot progressed from 1 open position / 1 fill to 0 open / 1 closed / 2 fills; traders and trades reflected the position and fills. |
| `ema_cross`, EMA 2/5, historical warmup | `tn-29897000` | Historical 1m bars initialized indicators; BUY `0.0020` filled; halt with `close_positions_on_stop: true` returned snapshot to 0 open / 1 closed / 2 fills. |
| `rsi_cross`, RSI 2/5, historical warmup | `tn-858b7d6e` | BUY `0.0020` filled at `46459.8`; halt issued the closing SELL, filled at `46461.5`; `PositionClosed` reported flat. |

These are exchange Demo fills, supplementing the earlier Bybit public-data and Nautilus backtest checks. Dashboard browser rendering and the optional Spot / eight-bar UI-default round-trip were not exercised in this continuation.

## Goal

Validate that Conductor works end-to-end across all existing strategies — starting with **`running_ping`** and **`hello_bars`**, then **`ema_cross`** and **`rsi_cross`** — running against **Bybit** (in Paper / Testnet / Demo mode).

**Scope note:** The goal is **not** to evaluate trading alpha or profitability. Every test checks **basic functional correctness**:
- Does the strategy boot and connect to Bybit cleanly?
- Is it receiving live bars and (where applicable) historical warmup bars?
- Are indicators initializing and updating as expected?
- Do basic order entry, fill reporting, position tracking, and exit/close mechanics work?
- Do Conductor's lifecycle controls (`run`, `halt`, `reset`, `stop`, `restart`, `delete`), WebSocket logs, `snapshot`, `traders`, `trades`, and quota enforcement behave as expected?

---

## Current Codebase Notes & Setup Facts

### 1. Bybit Adapter & Credentials Setup

Conductor supports `bybit` end-to-end (`trading_node/brokers/bybit.py`, `conductor_node/schemas.py`, `backend/app/schemas/broker.py`, `backend/app/services/dashboard_service.py`, `frontend/src/lib/api.ts`, and `frontend/src/pages/DashboardPage.tsx`), wrapping `nautilus_trader.adapters.bybit` (`BybitDataClientConfig`, `BybitExecClientConfig`, `BybitLiveDataClientFactory`, `BybitLiveExecClientFactory`, `BybitEnvironment`, `BybitProductType`).

There are two ways to supply Bybit credentials when deploying in `mode: "paper"`:
1. **Server `.env` default (quickest):** Leave `broker_profile_id` unset (`Server default (.env)` in the UI). `DashboardService._resolve_deploy_broker_and_mode` injects `BYBIT_TESTNET_API_KEY` / `BYBIT_TESTNET_API_SECRET` (when `BYBIT_ENVIRONMENT=testnet`), `BYBIT_PRODUCT_TYPE` (default `linear`), and `BYBIT_INSTRUMENT_ID` (default `BTCUSDT-LINEAR.BYBIT`).
2. **Per-user Broker Vault profile:** Save a Bybit `testnet` or `demo` profile via `POST /api/v1/brokers` (or the UI **Broker vault**) and select it at deploy time.

### 2. Strategy Defaults & UI vs. API Config Overrides

- `backend/app/catalog/strategies.py` already seeds `hello_bars` and `ema_cross` with Bybit Linear defaults (`BTCUSDT-LINEAR.BYBIT`, `BTCUSDT-LINEAR.BYBIT-1-MINUTE-LAST-EXTERNAL`, `trade_size: "0.001"`).
  - As a result, **`running_ping`**, **`hello_bars`**, and **`ema_cross`** can all be deployed directly from the **Dashboard UI** using their default settings!
  - Use `POST /api/v1/nodes` (`curl` or Bruno) when you want faster test parameters (e.g. `buy_after_bars: 1`, `sell_after_bars: 3`, or shorter EMA periods) or to test Spot (`BTCUSDT-SPOT.BYBIT`).
- `strategies/rsi_cross.py` is **not** in `GLOBAL_STRATEGY_SEEDS` and defines no defaults for `instrument_id`, `bar_type`, or `trade_size`.
- `frontend/src/pages/DashboardPage.tsx` currently calls `POST /api/v1/nodes` with `{ strategy_id, mode, broker_profile_id }` and **no per-deploy `config` override form** (tracked in `plans/plan-01-settings-and-deploy-flow.md`). Therefore, **`rsi_cross`** must be registered first and deployed via `POST /api/v1/nodes` with explicit `config` (`instrument_id`, `bar_type`, `trade_size`).

### 3. Expected Lifecycle Behavior

- **Nodes deploy in `Ready` (`STOPPED`) state:** Newly deployed containers initialize Nautilus and wait on the TCP control socket; you must call `POST /api/v1/nodes/{node_id}/run` (or click **Run** in the UI) to call `strategy.on_start()`.
- **Backtest mode is queued-only:** `POST /api/v1/backtests` creates a persisted `queued` record with no execution worker yet (`docs/guides/trading-modes.md`). Use `mode: "paper"` (Bybit Testnet/Demo) to verify strategy execution.
- **Quota is 2 nodes per user by default:** `users.trading_nodes = 2`. Stopping a node keeps its quota slot occupied; `DELETE /api/v1/nodes/{node_id}` is required to free a slot between tests.

---

## Strategy Inventory & Test Matrix

| Order | Slug | Source | Seeded Globally | Market Data | Orders / Behavior | Primary Verification Target |
|---|---|---|---|---|---|---|
| **1A** | `running_ping` | `strategies/running_ping.py` | Yes | No | Prints `"running"` every `10s` in a daemon thread; no orders | Control plane, Bybit client boot, WebSocket logs, TCP lifecycle, quota |
| **1B** | `hello_bars` | `strategies/hello_bars.py` | Yes | Yes (1m bars) | Subscribes to bars; market BUY at `buy_after_bars` (3); `close_all_positions` at `sell_after_bars` (8) | Live bar ingestion, order submit, fill & position observe (`Trades` / `snapshot`), close round-trip |
| **2A** | `ema_cross` | `strategies/ema_cross.py` | Yes | Yes (1d history + 1m bars) | `request_bars` warmup + `ExponentialMovingAverage` (10/20); long-only cross + `close_positions_on_stop` | Historical kline backfill, `snapshot.indicators`, signal entries/exits, stop-close behavior |
| **2B** | `rsi_cross` | `strategies/rsi_cross.py` | **No** (register first) | Yes (1d history + 1m bars) | `request_bars` warmup + `RelativeStrengthIndex` (7/14); long-only cross + `close_positions_on_stop` | Vault registration (`POST /api/v1/strategies`), access sharing, required-field validation, RSI execution |

---

## Bybit Environment & Instrument Reference

In `trading_node/brokers/bybit.py`, `environment` maps `testnet`/`paper` → `BybitEnvironment.TESTNET`, `demo` → `BybitEnvironment.DEMO`, and `mainnet` → `BybitEnvironment.MAINNET`. Supported `product_types` are `linear`, `spot`, `inverse`, and `option`.

> **Safety rule:** Run **Phases 1–3 strictly in `mode: "paper"`** using Bybit **Testnet / Demo** API keys (never Mainnet keys) until every check passes cleanly.

| Bybit Product Type | Nautilus `instrument_id` | Nautilus 1m `bar_type` | Notes |
|---|---|---|---|
| `linear` (default) | `BTCUSDT-LINEAR.BYBIT` | `BTCUSDT-LINEAR.BYBIT-1-MINUTE-LAST-EXTERNAL` | Default in `.env` and `GLOBAL_STRATEGY_SEEDS` |
| `spot` | `BTCUSDT-SPOT.BYBIT` | `BTCUSDT-SPOT.BYBIT-1-MINUTE-LAST-EXTERNAL` | `bybit.py` enables `use_spot_position_reports=True` by default for spot-only profiles |

### Bybit-Specific Pitfalls to Watch During Testing

1. **Testnet balance & minimum order size:** Ensure your Bybit Testnet/Demo account holds enough USDT (for `linear` / `spot`) to satisfy Bybit's minimum order quantity/notional (`0.001` BTC on `BTCUSDT-LINEAR.BYBIT`). Note that `HelloBarsConfig` in Python has a fallback default `Decimal("100_000")` if `default_config` is bypassed.
2. **Testnet vs. Demo endpoints:** Ensure your API key matches the configured environment (`testnet` vs `demo` — Bybit Testnet and Bybit Demo Trading use separate API keys).
3. **Spot vs. Linear position tracking (`HelloBars`, `EmaCross`, `RsiCross`):** Test **`linear`** first (`BTCUSDT-LINEAR.BYBIT`), as perpetual positions track cleanly with `self.portfolio.is_flat(...)` and `self.close_all_positions(...)`. If also testing `spot`, verify `use_spot_position_reports` behavior explicitly.
4. **Compose HTTP/API entrypoint:** `conductor-core/docker-compose.yml` exposes `frontend` on `http://127.0.0.1:5500`, and `frontend/nginx.conf` proxies `/api/` (HTTP + WebSocket) to `backend:8000`. Use `http://127.0.0.1:5500` when hitting the Docker Compose stack, or `http://127.0.0.1:8000` when running `uvicorn` directly on the host.

---

## Phased Test Plan

### Phase 0 — Baseline & Stack Health Checks

#### 0.1 Automated Baseline

Run the existing automated suites documented in `docs/phase-11-testing.md`:

- Backend & orchestrator suite: `python -m pytest backend/tests tests -q` (with disposable Postgres/Redis + `PHASE9_TEST_DATABASE=1`, `PHASE10_TEST_DATABASE=1`)
- OpenAPI / Bruno contract check: `python scripts/check_api_contract.py /tmp/openapi.json`
- Trading node protocol & adapter tests: `PYTHONPATH=. python -m pytest -c /dev/null trading_node/tests -q`
- Frontend type-check & production build: `cd frontend && npm ci && npm run build`

**Expected:** All suites pass with zero failures or skipped assertions.

#### 0.2 Live Compose Stack Health

1. Verify containers are healthy: `docker compose -f conductor-core/docker-compose.yml ps` (`postgres`, `redis`, `backend`, `conductor`, `frontend`).
2. `GET /api/v1/health/ready` → `200` with `{"status": "ok", "checks": {"postgres": "ok", "redis": "ok"}}`.
3. Register & log in a test account (`POST /api/v1/auth/register`, `POST /api/v1/auth/login`) and verify `GET /api/v1/status` returns `{"redis_ok": true, "user_id": "<username>"}`.
4. `GET /api/v1/strategies` returns `running_ping`, `hello_bars`, `ema_cross` (and does **not** yet include `rsi_cross`).

#### 0.3 Bybit Credentials & Mode-Guard Check

1. Confirm either server `.env` has valid `BYBIT_TESTNET_API_KEY` / `BYBIT_TESTNET_API_SECRET` (with `BYBIT_ENVIRONMENT=testnet`) or you have a valid Bybit Testnet/Demo key pair ready for **Broker Vault**.
2. Verify `build_bybit(...)` in `trading_node/brokers/bybit.py` builds a `TradingNode` cleanly and `DashboardService` enforces mode compatibility (blocking `mainnet` profiles in `mode="paper"` and blocking `testnet`/`paper`/`demo` profiles in `mode="live"`).

---

### Phase 1A — Initial Smoke Test: `running_ping` on Bybit

**Objective:** Prove that a Bybit-backed `TradingNode` boots, connects to Bybit, runs `RunningPing`, streams logs, and supports every control/observe command without placing any trades.

#### Test 1A.1 — Broker Vault Setup & Secret Safety

1. Create a Bybit Testnet (or Demo) profile via UI (**Broker vault**) or `POST /api/v1/brokers`:
   - `adapter: "bybit"`, `environment: "testnet"` (or `"demo"`), valid Testnet/Demo `api_key` and `api_secret`, `metadata: {"product_types": ["linear"], "instrument_ids": ["BTCUSDT-LINEAR.BYBIT"]}` *(or test `.env` default directly)*.
2. Inspect `POST /api/v1/brokers` and `GET /api/v1/brokers`:
   - **Expected:** `201 Created` / `200 OK`; `masked_credentials` shows only `****<last4>`; plaintext keys are never returned.
3. Negative mode-safety check:
   - Create a dummy `"mainnet"` Bybit profile and attempt `POST /api/v1/nodes` with `strategy_id: "running_ping"`, `mode: "paper"`, and that mainnet `broker_profile_id`.
   - **Expected:** `400 Bad Request` rejecting mainnet profile in paper mode; no container spawned. Delete the dummy mainnet profile afterward.

#### Test 1A.2 — Deploy & Start `running_ping`

1. Deploy `running_ping` in `mode: "paper"` using your Bybit Testnet profile (or `Server default (.env)` via UI **Deploy paper worker** / `POST /api/v1/nodes`).
   - **Expected:** `201 Created` with `node_id` (e.g. `tn-xxxxxxxx`).
2. Poll `GET /api/v1/nodes/{node_id}` (or watch UI **Trading nodes**):
   - **Expected:** Transitions `Initializing` → `Ready` (`strategy: "stopped"`, `trading_mode: "paper"`, `broker_adapter: "bybit"`).
   - **Expected:** `docker ps --filter label=conductor.role=trading-node` shows `conductor-<node_id>` running on `conductor-net`.
3. Verify `GET /api/v1/nodes/{node_id}/snapshot` before running:
   - **Expected:** `reachable: true`, `snapshot.health.node_running: true`, `snapshot.health.data_engine_running: true`, `snapshot.health.exec_engine_running: true`, `snapshot.health.risk_engine_running: true`, `snapshot.strategy.state: "stopped"`, and `snapshot.balances` populated from Bybit Testnet (proving authenticated Bybit connection!).
4. Start the strategy via UI **Run** or `POST /api/v1/nodes/{node_id}/run`:
   - **Expected:** `200 OK`, status becomes `Running`.

#### Test 1A.3 — Log Streaming & Full Lifecycle Controls

1. Open **Logs** in the Dashboard UI (or connect to `WS /api/v1/nodes/{node_id}/logs/stream?ticket=<ws_ticket>` from `POST /api/v1/auth/ws-ticket`):
   - **Expected:** `RunningPing started (every 10s)` followed by `"running"` printed roughly every 10 seconds.
   - **Expected:** `docker logs conductor-<node_id>` shows the same output and **zero** plaintext API keys/secrets.
2. Execute `POST /api/v1/nodes/{node_id}/halt`:
   - **Expected:** `200 OK`, status returns to `Ready` (`strategy: "stopped"`), log shows `RunningPing stopped`, `"running"` heartbeat stops, container stays alive.
3. Execute `POST /api/v1/nodes/{node_id}/reset`, then `POST /api/v1/nodes/{node_id}/run`:
   - **Expected:** Reset returns `200 OK` (`OK strategy reset`); `run` restarts the ping loop cleanly.
4. Execute `POST /api/v1/nodes/{node_id}/stop`:
   - **Expected:** `200 OK`, status becomes `Stopped`, container exits gracefully.
   - **Expected:** `GET /api/v1/nodes` shows `node_count: 1` (stopped node still holds its quota slot!).
   - **Expected:** `GET /api/v1/nodes/{node_id}/snapshot` returns `reachable: false` with offline DB stub (`source: "database"`).
5. Execute `POST /api/v1/nodes/{node_id}/restart`:
   - **Expected:** `200 OK`, container starts back up in `Ready` (`strategy: "stopped"` — does **not** auto-start strategy).
6. Execute `DELETE /api/v1/nodes/{node_id}`:
   - **Expected:** `200 OK`, container removed (`docker ps -a` shows nothing for `conductor-<node_id>`), `node_count` returns to `0`.

---

### Phase 1B — Initial Trading Execution Test: `hello_bars` on Bybit

**Objective:** Verify real-time Bybit bar delivery, strategy order generation, order fills, position opening/closing, and Conductor observe accuracy (`Trades`, `Traders`, `Snapshot`).

#### Test 1B.1 — Fast Round-Trip (`buy_after_bars: 1`, `sell_after_bars: 3`)

1. Deploy `hello_bars` via `POST /api/v1/nodes` in `mode: "paper"` (omit `broker_profile_id` for `.env` default or pass your Bybit Testnet `broker_profile_id`) with fast bar counts:
   ```json
   {
     "strategy_id": "hello_bars",
     "mode": "paper",
     "config": {
       "instrument_id": "BTCUSDT-LINEAR.BYBIT",
       "bar_type": "BTCUSDT-LINEAR.BYBIT-1-MINUTE-LAST-EXTERNAL",
       "trade_size": "0.001",
       "buy_after_bars": 1,
       "sell_after_bars": 3
     }
   }
   ```
   *(Optionally repeat as Test 1B.2 for Spot using `BTCUSDT-SPOT.BYBIT` and `BTCUSDT-SPOT.BYBIT-1-MINUTE-LAST-EXTERNAL` with a Spot Bybit profile to verify `use_spot_position_reports`.)*
2. Wait for `Ready`, then call `POST /api/v1/nodes/{node_id}/run`.
3. Verify startup in logs and snapshot:
   - **Expected:** Logs contain `HelloBars started on BTCUSDT-LINEAR.BYBIT` (must **not** log `Instrument not in cache`).
   - **Expected:** `GET /api/v1/nodes/{node_id}/snapshot` lists `BTCUSDT-LINEAR.BYBIT-1-MINUTE-LAST-EXTERNAL` under `market_data_subscriptions.bars` and `BTCUSDT-LINEAR.BYBIT` under `instruments`.
4. Wait ~1 minute (Bar #1 close):
   - **Expected:** Logs show `Bar #1 close=<price>` and `Submitted BUY 0.001`.
   - **Expected:** `GET /api/v1/nodes/{node_id}/snapshot` shows `fills_total >= 1`, `positions.open_count == 1`, `orders.closed_count >= 1`.
   - **Expected:** `GET /api/v1/traders` shows `positions_open: 1`, `reachable: true`.
   - **Expected:** `GET /api/v1/trades` and UI **Trades** panel show the open position and buy fill under `positions` and `fills`.
   - **Expected:** Bybit Testnet/Demo account reflects the matching filled BUY order / open position.
5. Wait ~2 more minutes (Bar #2 and Bar #3 close):
   - **Expected:** Logs show `Bar #2 close=...`, `Bar #3 close=...`, and `Requested close all positions`.
   - **Expected:** Closing SELL market order executes on Bybit; `snapshot.positions.open_count == 0`, `snapshot.positions.closed_count >= 1`, and `fills_total >= 2`.
   - **Expected:** Bybit Testnet/Demo position returns to flat (`0`).
6. Halt (`POST /api/v1/nodes/{node_id}/halt`) and delete (`DELETE /api/v1/nodes/{node_id}`).

#### Test 1B.3 — UI Default Config Round-Trip (`buy_after_bars: 3`, `sell_after_bars: 8`)

Deploy `hello_bars` directly from the **Dashboard UI** (**Deploy paper worker** → **Run**) using seeded `default_config` (`BTCUSDT-LINEAR.BYBIT`, `trade_size: "0.001"`, `buy_after_bars: 3`, `sell_after_bars: 8`, ~8–9 minutes total):
- Bars 1–2: log closes only, flat (`positions.open_count == 0`).
- Bar 3: BUY submitted and filled.
- Bars 4–7: position held open across multiple bar ticks.
- Bar 8: `close_all_positions` returns account to flat.
- Halt and delete node.

---

### Phase 2A — Indicator & Historical Warmup Test: `ema_cross` on Bybit

**Objective:** Verify historical bar backfill (`self.request_bars` over Bybit REST), Nautilus indicator initialization, indicator snapshots, crossover orders, and `close_positions_on_stop`.

#### Test 2A.1 — Historical Warmup + Fast Crossover (`request_historical_bars: true`)

1. Deploy `ema_cross` via `POST /api/v1/nodes` (`mode: "paper"`) with fast test periods (or deploy directly from UI with default `10`/`20`):
   ```json
   {
     "strategy_id": "ema_cross",
     "mode": "paper",
     "config": {
       "instrument_id": "BTCUSDT-LINEAR.BYBIT",
       "bar_type": "BTCUSDT-LINEAR.BYBIT-1-MINUTE-LAST-EXTERNAL",
       "trade_size": "0.001",
       "fast_ema_period": 3,
       "slow_ema_period": 6,
       "request_historical_bars": true,
       "close_positions_on_stop": true
     }
   }
   ```
2. Call `POST /api/v1/nodes/{node_id}/run`.
3. Check logs and `GET /api/v1/nodes/{node_id}/snapshot` within the first 1–2 minutes:
   - **Expected:** Historical 1-day bar request succeeds without Bybit API errors.
   - **Expected:** `snapshot.indicators` shows both `ExponentialMovingAverage` indicators with `initialized: true` and numeric `value`.
   - **Expected:** On each new 1m bar, logs `Bar close=... fast_ema=... slow_ema=...`.
   - **Expected:** If `fast >= slow` while flat, submits BUY; if `fast < slow` while long, logs `Fast EMA below slow — closed long` and closes position.

#### Test 2A.2 — Live-Only Warmup (`request_historical_bars: false`)

1. Deploy `ema_cross` with `fast_ema_period: 2`, `slow_ema_period: 3`, `request_historical_bars: false`.
2. Run for 4 minutes:
   - **Expected:** Bars 1–2 log `Warming up EMAs [N bars received]` without placing orders.
   - **Expected:** Bar 3 initializes indicators (`snapshot.strategy.indicators_initialized: true`) and begins evaluating crossover logic.

#### Test 2A.3 — `close_positions_on_stop: true` Check

1. While `ema_cross` holds an open long position, call `POST /api/v1/nodes/{node_id}/halt` (or `DELETE /api/v1/nodes/{node_id}` with graceful shutdown).
   - **Expected:** `on_stop()` calls `close_all_positions`, logs `EmaCross stopped`, and closes the open position on Bybit before/during shutdown.

#### Test 2A.4 — Invalid Parameter Guard (`fast >= slow`)

1. Deploy `ema_cross` with `fast_ema_period: 10`, `slow_ema_period: 5`.
   - **Expected:** Worker fails during strategy construction in `_load_strategy` (`PyCondition.is_true` raises `ValueError: config.fast_ema_period=10 must be less than config.slow_ema_period=5`) without crashing `conductor-orchestrator` or `conductor-backend`; clean up the node record afterward.

---

### Phase 2B — Strategy Vault Registration & Execution: `rsi_cross` on Bybit

**Objective:** Verify registering an unseeded strategy from `strategies/rsi_cross.py`, multi-user strategy access control, required-field error handling, and RSI strategy execution on Bybit.

#### Test 2B.1 — Strategy Registration & Access Control

1. Confirm `rsi_cross` does not appear in `GET /api/v1/strategies` initially.
2. As **User A** (standard `USER` role), register it:
   - `POST /api/v1/strategies` with `{"filename": "rsi_cross.py"}` → `201 Created`, `slug: "rsi_cross"`, `is_global: false`, `requires_market_data: true`, `source_uri: "local://strategies/rsi_cross.py"`.
   - Duplicate registration attempt → `409 Conflict`.
3. As **User B** (second account):
   - `GET /api/v1/strategies` does **not** include `rsi_cross`.
   - `POST /api/v1/nodes` with `strategy_id: "rsi_cross"` → `404 Not Found` (before Redis command dispatch).
4. As **User A**, grant access:
   - `POST /api/v1/strategies/rsi_cross/access` with `{"username": "<user_b>"}` → `201 Created`.
   - Confirm **User B** now sees `rsi_cross` in `GET /api/v1/strategies`.

*(Optionally repeat registration with an `ADMIN` account to verify `is_global: true`, `created_by: "SYSTEM"`.)*

#### Test 2B.2 — Required Config Validation (`RsiCrossConfig`)

Because `RsiCrossConfig` has no defaults for `instrument_id`, `bar_type`, or `trade_size`:
1. Deploy `rsi_cross` with `"config": {}` and verify the worker fails cleanly during startup (does not silently place orders with bad defaults). Delete the failed node.

#### Test 2B.3 — Paper Execution on Bybit

1. Deploy `rsi_cross` via `POST /api/v1/nodes` (`mode: "paper"`):
   ```json
   {
     "strategy_id": "rsi_cross",
     "mode": "paper",
     "config": {
       "instrument_id": "BTCUSDT-LINEAR.BYBIT",
       "bar_type": "BTCUSDT-LINEAR.BYBIT-1-MINUTE-LAST-EXTERNAL",
       "trade_size": "0.001",
       "fast_rsi_period": 3,
       "slow_rsi_period": 6,
       "request_historical_bars": true,
       "close_positions_on_stop": true
     }
   }
   ```
2. Call `POST /api/v1/nodes/{node_id}/run`.
3. Verify:
   - Historical bars warm up both `RelativeStrengthIndex` indicators.
   - `snapshot.indicators` shows both RSI indicators initialized.
   - Bar logs show `Bar close=... fast_rsi=... slow_rsi=...`.
   - Entry/exit orders and `close_positions_on_stop` on `halt` settle on Bybit Testnet/Demo and appear in `GET /api/v1/trades`.
4. Delete node to free quota.

---

### Phase 3 — Cross-Cutting Platform & Resilience Checks

Run these checks with active paper-mode nodes (currently Binance Demo) to prove platform guarantees hold under real workloads:

1. **Concurrent multi-strategy execution & unique ports:**
   - Deploy `running_ping` and `hello_bars` simultaneously (2/2 quota).
   - Verify each container gets a unique control port (`9000`, `9001`, …) and both run concurrently in **Trading nodes** and **Trades** (test Dashboard node & broker filters).
   - Attempt a 3rd deploy → `409 Conflict` (`quota_exceeded`).
   - Stop 1 node → quota stays `2/2`; 3rd deploy still returns `409`.
   - Delete 1 node → quota drops to `1/2`; new deploy succeeds.
2. **Idempotency & Rate Limits:**
   - Send `POST /api/v1/nodes` with header `Idempotency-Key: test-key-1` → `201 Created`.
   - Replay exact same request + `test-key-1` → returns identical `node_id` without spawning a second container.
   - Send different payload with `test-key-1` → `409 Conflict`.
   - With rate limiting enabled, inspect the configured `RATE_LIMIT_DEPLOY_PER_MIN` (default 5). On a fresh user, send seven rapid deploy requests for a nonexistent strategy with no idempotency key; at the default limit expect five `404` responses followed by two `429 Too Many Requests` responses. Confirm elapsed time is below the 60-second window. Failed strategy lookups also consume the deploy limit. Avoid sequential full deploy/delete cycles: their cleanup time can span several windows and invalidate this assertion.
3. **Cross-Tenant Isolation:**
   - User B attempts `GET /api/v1/brokers/{user_a_profile_id}`, `DELETE /api/v1/brokers/{id}`, `POST /api/v1/nodes` using User A's `broker_profile_id`, or `POST /api/v1/nodes/{user_a_node_id}/run` → all return `404 Not Found`.
4. **Gone-Node Recovery:**
   - With a node active in Postgres, manually run `docker rm -f conductor-<node_id>`.
   - Call `POST /api/v1/nodes/{node_id}/run` → `410 Gone` (`node_gone`), DB row soft-deleted, quota freed.
5. **Orchestrator Restart Reconciliation:**
   - With one Bybit node `Running`, restart Conductor (`docker compose -f conductor-core/docker-compose.yml restart conductor`).
   - Call `GET /api/v1/nodes`, `POST /api/v1/nodes/{node_id}/halt`, and `DELETE /api/v1/nodes/{node_id}` → `reconcile_registry` recovers ownership and control port, and commands succeed.
6. **Audit Trail & Log Secret Hygiene:**
   - Call `GET /api/v1/audit` → verify `auth.login`, `strategy.register`, `strategy.grant_access`, `node.deploy`, and action-specific lifecycle entries (`node.run`, `node.halt`, `node.stop`, `node.delete`) with matching `X-Request-ID`.
   - Inspect `docker logs conductor-backend`, `docker logs conductor-orchestrator`, and `docker logs conductor-<node_id>` → verify zero plaintext Bybit `api_key` or `api_secret` strings appear anywhere in logs.

---

### Phase 3 Results — 2026-12-06

- **Concurrency / quota:** `running_ping` (`tn-d40cadae`, port `9021`) and `hello_bars` (`tn-b7b700e1`, port `9022`) ran concurrently; REST broker/node filtering returned the selected node. Third deployment returned `409 quota_exceeded` both at 2 running nodes and at 1 running + 1 stopped. Deleting the stopped node allowed another deployment.
- **Idempotency:** Initial deploy and replay returned `201` with the same `tn-7ac46961`; changed payload returned `409 idempotency_key_conflict`.
- **Tenant isolation:** Foreign broker read/delete, deploy using the foreign profile, and foreign node run all returned `404`.
- **Gone-node recovery:** Removing the test container then running it returned `410 node_gone`; the active node count fell from 2 to 1.
- **Restart reconciliation:** Restarting the orchestrator with the ping node running preserved ownership/control; list, halt, and delete each returned `200`.
- **Rate limiting:** Enabled with limit 5/minute. Seven rapid nonexistent-strategy deploy attempts returned `[404, 404, 404, 404, 404, 429, 429]` in `0.12s`. The earlier seven-success probe used slow full deployment/deletion cycles and did not establish a single-window violation.
- **Audit / secret hygiene:** The new Phase 3 user's audit contained `auth.login`, `node.deploy`, `node.run`, `node.halt`, `node.stop`, and `node.delete`, all with request IDs. A separate owner-account probe confirmed `strategy.register` history and exact supplied `X-Request-ID` correlation for a fresh login and `strategy.grant_access`. Full backend, orchestrator, and both active test-worker logs contained neither Binance credential.
- **Test-plan correction:** [Issue #24](https://github.com/XumoVoidHD/Conductor/issues/24) tracks the rate-limit timing and audit-name corrections. No runtime code change was needed. All test worker containers and temporary Phase 3 broker profiles (including the interrupted run) were removed. A final signed Binance Demo check confirmed BTCUSDT flat with no open orders; stack readiness returned `200` with Postgres/Redis healthy. Browser UI behavior was not assessed by these API probes.

### Phase 4 — Optional Live / Mainnet Verification (Strict Final Gate)

**Precondition:** Phases 0–3 passed 100% with zero unexplained errors.

1. Create a Bybit `mainnet` profile in Broker Vault using an API key restricted to trading only (**withdrawals disabled**) and minimal account balance.
2. Confirm `mode: "paper"` rejects this mainnet profile (`400 Bad Request`).
3. Deploy and run **`running_ping`** in `mode: "live"` first (verifies Mainnet authentication + balances + logs with **zero order risk**), then halt and delete.
4. Optionally run one minimal-size **`hello_bars`** round-trip (`buy_after_bars: 1`, `sell_after_bars: 2`, `trade_size: "0.001"`), verify fill + position close back to flat on Bybit Mainnet, then halt and delete.

---

## Exit Criteria

Testing is considered successful ("everything runs as expected") when all of the following are true:

- [x] Phase 0 automated suites, OpenAPI/Bruno contract check, and frontend build pass
- [x] `running_ping` deploys, starts, streams `"running"` logs every 10s, and passes `halt` / `reset` / `stop` / `restart` / `delete` on Bybit Testnet/Demo *(verified in Phase 1A)*
- [x] `hello_bars` subscribes to Bybit 1m bars, submits BUY at `buy_after_bars`, exposes open position & fill in `snapshot` / `trades` / `traders`, and closes flat at `sell_after_bars` *(Bybit live data/submission verified earlier; full Binance Demo fill/close round-trip verified above)*
- [x] `ema_cross` warms up from Bybit historical bars (and live-only when `request_historical_bars: false`), reports initialized EMAs in `snapshot.indicators` and `snapshot.strategy.indicators_initialized`, enforces invalid period guard (`#23`), and closes open positions on stop *(historical/live Bybit bar warmup + snapshot verified live; order fills + `close_positions_on_stop` verified in Nautilus `BacktestEngine`, live Binance Demo fills and halt-close verified above; Bybit execution still requires a fresh key)*
- [x] `rsi_cross` registers via `POST /api/v1/strategies`, enforces ownership/sharing via `/access`, enforces empty-config guard, warms up RSI indicators on Bybit historical bars, and executes entry/stop-close cleanly *(live Bybit bar warmup + registration/access verified; order fills + `close_positions_on_stop` verified in Nautilus `BacktestEngine`, live Binance Demo fills and halt-close verified above; Bybit execution still requires a fresh key)*
- [ ] Dashboard browser rendering of nodes, fills, positions, and filters is verified *(separate UI check; API results do not establish this)*
- [x] Concurrent nodes, quota limits, idempotency, cross-tenant denial, gone-node recovery, orchestrator restart reconciliation, and secret-free logs all pass *(Phase 3 API/Docker checks above; dashboard browser checks remain unverified)*

## Settings and deployment UI validation — 2026-12-06

Implemented the avatar menu and hash routes for User settings, Strategies, and Broker Vault following `plan-01-settings-and-deploy-flow.md`. Broker management is now in Settings; the dashboard uses saved profiles and sends the selected preset plus deployment edits as `config`, with `broker_profile_id` and an idempotency key. Presets are private, persisted in `strategy_presets`, validated against the available strategy defaults, and support create/edit/duplicate/delete. Existing workers retain their launch configuration. Migration `008_strategy_presets` also registers global `rsi_cross` when that slug is absent; it never replaces an existing registration, and downgrade retains that strategy to preserve deployment references.

Validation used disposable PostgreSQL/Redis and a separate local preview on port 5501. The existing application stack and Binance credentials were not used for this UI verification. No trading worker was launched and no orders were submitted.

- Backend regression suite: 39 tests and 10 subtests pass with Phase 9/10 database opt-ins. Tests cover preset CRUD, tenant denial, default merging, invalid parameters and JSON types, broker encryption/replacement/masking, and immutable deployment config snapshots through a mocked conductor boundary.
- OpenAPI/Bruno contract checker passed. Fresh Alembic upgrade through `008_strategy_presets` passed on the disposable database; the existing migration regression checks also passed.
- Frontend `npm ci`, TypeScript checking, and `npm run build` passed. The initial copied `node_modules` lacked the host ARM64 Rollup binary; reinstalling from the existing lockfile resolved this without a dependency change.
- T3 browser checks: desktop and iPhone 12 Pro layout; avatar menu and settings navigation; account details; creating and persisting ping and EMA presets; ping has no instrument/bar inputs; saved broker creation with fake credentials and masked reads; edit form clears secrets and preserves multiple Bybit product types; Binance account-type and IB gateway/contract fields; dashboard uses saved presets/profiles with no vault form.
- Browser deployment submission was intercepted locally before reaching the API. Its body contained the selected EMA preset, ETH instrument/bar IDs, a deployment-only fast-period edit, paper mode, saved `broker_profile_id`, and an idempotency header. Actual backend dispatch/persistence was covered separately by mocked-conductor integration tests.
- Codex gpt-6.1-sol medium review identified instrument-loading, multi-product metadata, and structured-config editing edge cases (GitHub #26). These were fixed; GitHub #25 tracks the original dashboard flow defects.

Account settings intentionally use the current `/auth/me` and logout capabilities: email/password changes remain administrator-managed because no self-service endpoints currently exist. Backtests retain the existing queued-job workflow and require a backtest worker for execution. These checks do not replace the previously pending browser checks of actual Binance Demo fills/positions, and do not claim new exchange execution evidence. Applying the feature to a running stack requires the new migration and rebuilt backend/frontend; that deployment is not part of this change.

### Deployment follow-up — 2026-12-06

At the user's request, rebuilt and recreated the existing `conductor-backend` and `conductor-frontend` containers. A private database backup was taken before rollout. Backend startup applied Alembic `008_strategy_presets` successfully. Verified the HTTPS frontend and current settings JavaScript asset return HTTP 200, and `/api/v1/health/ready` reports PostgreSQL and Redis healthy. The app is available at `https://monolith.tail934291.ts.net:5500/` to devices on the tailnet. Database/Redis/orchestrator/trading-worker containers were not recreated, and no trades were placed.

### Dashboard cleanup — 2026-12-07

Removed broker-profile counts, the broker filter, and broker details from the main dashboard's node table. Strategy cards now open a deployment dialog containing saved-profile selection and strategy configuration, keeping the dashboard focused on strategies and monitoring. Broker Vault remains in Settings. Existing mode/venue checks, explicit saved-profile deployment, idempotency, and configuration overrides remain in place. Frontend TypeScript and production build checks passed; the frontend container was rebuilt for the existing HTTPS endpoint. No backend/schema changes or trading actions were required.

### UI consolidation — 2026-12-07

Replaced the stacked overview with separate Deploy, Workers, Backtests, and Activity workspaces using the existing hash links. Removed the repeated overview counters, module paths, per-card/section mode badges, and per-section refresh buttons. Paper/Live selection appears only on Deploy; historical runs have a single Backtests launcher with presets and overrides. Worker maintenance actions use a More disclosure. The worker filter remains visible on Workers and Activity. Settings has its own navigation without workspace links or trading-mode controls, and preset/profile forms open only when creating or editing. Sign-out remains in the avatar menu. Mobile navigation fits all four destinations without horizontal clipping.

Validated desktop and iPhone layouts in the T3 browser using browser/local-preview fixtures because the shared browser was signed out. Verified one visible workspace, one backtest form, selected navigation state, deployment dialog, ping's absence of market fields, preset create/cancel, vault form disclosure and password masking, Settings navigation, and the Activity worker filter. Fixtures rejected worker/trading mutations and were removed before the production container build. Frontend TypeScript and Vite builds passed. This was a frontend-only change; no account records, credentials, backend schemas, workers, or trades were changed.

### Log-only PingBars strategy — 2026-12-07

Checked all local and registered strategies before adding `ping_bars`: the existing heartbeat does not subscribe to bars, and HelloBars/EMA/RSI all place orders. PingBars subscribes/unsubscribes to its configured bar type and logs the full received Bar representation in `on_bar`. It has only instrument/bar-type parameters and never submits orders or closes positions. Migration `009_ping_bars` registers it globally without replacing an existing slug. The frontend omits sizing inputs for this strategy while preserving the legacy requirements for custom trading strategies (review finding fixed; issue #27).

Validation: 41 backend tests and 10 subtests passed on isolated PostgreSQL/Redis; a real-Nautilus unittest exercised full Bar logging and subscription lifecycle without order capabilities or network access. Strategy-discovery, two-field preset/deploy payloads, missing-instrument/mismatched-bar validation, and existing-install migration were checked. Frontend typecheck/build and explicit sizing-rule checks passed. Codex gpt-6.1-sol medium review completed. Backend, frontend, and trading-node images were built; backend/frontend were refreshed to register the strategy. No trading worker was launched and no trades were placed.
