# Strategy & Binance End-to-End Test Plan

## Goal

Validate that Conductor works end-to-end across all existing strategies — starting with **`running_ping`** and **`hello_bars`**, then **`ema_cross`** and **`rsi_cross`** — running against **Binance** (in Paper / Testnet / Demo mode).

**Scope note:** The goal is **not** to evaluate trading alpha or profitability. Every test checks **basic functional correctness**:
- Does the strategy boot and connect to Binance cleanly?
- Is it receiving live bars and (where applicable) historical warmup bars?
- Are indicators initializing and updating as expected?
- Do basic order entry, fill reporting, position tracking, and exit/close mechanics work?
- Do Conductor's lifecycle controls (`run`, `halt`, `reset`, `stop`, `restart`, `delete`), WebSocket logs, `snapshot`, `traders`, `trades`, and quota enforcement behave as expected?

---

## Current Codebase Notes & Setup Facts

### 1. Binance Adapter Support

Conductor supports `binance` across all layers (`trading_node/brokers/binance.py`, `conductor_node/schemas.py`, `backend/app/schemas/broker.py`, `backend/app/services/dashboard_service.py`, `frontend/src/lib/api.ts`, and `frontend/src/pages/DashboardPage.tsx`), wrapping `nautilus_trader.adapters.binance` (`BinanceDataClientConfig`, `BinanceExecClientConfig`, `BinanceLiveDataClientFactory`, `BinanceLiveExecClientFactory`, `BinanceAccountType`, `BinanceEnvironment`).

### 2. Gap: Market-Data Strategies Must Be Deployed via API (`POST /api/v1/nodes`) with `config` Overrides

- `backend/app/catalog/strategies.py` seeds `hello_bars` and `ema_cross` with **Bybit** defaults (`BTCUSDT-LINEAR.BYBIT` and `BTCUSDT-LINEAR.BYBIT-1-MINUTE-LAST-EXTERNAL`).
- `strategies/rsi_cross.py` is **not** in `GLOBAL_STRATEGY_SEEDS` and defines no defaults for `instrument_id`, `bar_type`, or `trade_size`.
- `frontend/src/pages/DashboardPage.tsx` currently calls `POST /api/v1/nodes` with `{ strategy_id, mode, broker_profile_id }` and **no per-deploy `config` override form** (tracked in `plans/plan-01-settings-and-deploy-flow.md`).

**Testing implication:** `running_ping` can be deployed from either the UI or API, while **`hello_bars`**, **`ema_cross`**, and **`rsi_cross`** must be deployed via `POST /api/v1/nodes` (`curl` or Bruno) with explicit Binance `config` overrides so they do not attempt to subscribe to `BTCUSDT-LINEAR.BYBIT`.

### 3. Expected Lifecycle Behavior

- **Nodes deploy in `Ready` (`STOPPED`) state:** Newly deployed containers initialize Nautilus and wait on the TCP control socket; you must call `POST /api/v1/nodes/{node_id}/run` (or click **Run** in the UI) to call `strategy.on_start()`.
- **Backtest mode is queued-only:** `POST /api/v1/backtests` creates a persisted `queued` record with no execution worker yet (`docs/guides/trading-modes.md`). Use `mode: "paper"` (Binance Testnet/Demo) to verify strategy execution.
- **Quota is 2 nodes per user by default:** `users.trading_nodes = 2`. Stopping a node keeps its quota slot occupied; `DELETE /api/v1/nodes/{node_id}` is required to free a slot between tests.

---

## Strategy Inventory & Test Matrix

| Order | Slug | Source | Seeded Globally | Market Data | Orders / Behavior | Primary Verification Target |
|---|---|---|---|---|---|---|
| **1A** | `running_ping` | `strategies/running_ping.py` | Yes | No | Prints `"running"` every `10s` in a daemon thread; no orders | Control plane, Binance client boot, WebSocket logs, TCP lifecycle, quota |
| **1B** | `hello_bars` | `strategies/hello_bars.py` | Yes | Yes (1m bars) | Subscribes to bars; market BUY at `buy_after_bars` (3); `close_all_positions` at `sell_after_bars` (8) | Live bar ingestion, order submit, fill & position observe (`Trades` / `snapshot`), close round-trip |
| **2A** | `ema_cross` | `strategies/ema_cross.py` | Yes | Yes (1d history + 1m bars) | `request_bars` warmup + `ExponentialMovingAverage` (10/20); long-only cross + `close_positions_on_stop` | Historical kline backfill, `snapshot.indicators`, signal entries/exits, stop-close behavior |
| **2B** | `rsi_cross` | `strategies/rsi_cross.py` | **No** (register first) | Yes (1d history + 1m bars) | `request_bars` warmup + `RelativeStrengthIndex` (7/14); long-only cross + `close_positions_on_stop` | Vault registration (`POST /api/v1/strategies`), access sharing, required-field validation, RSI execution |

---

## Binance Environment & Instrument Reference

In `nautilus_trader` (`1.231.0`), `BinanceEnvironment` supports `TESTNET`, `DEMO`, and `LIVE`, and `BinanceAccountType` supports `SPOT`, `MARGIN`, `ISOLATED_MARGIN`, `USDT_FUTURES`, and `COIN_FUTURES`.

> **Safety rule:** Run **Phases 1–3 strictly in `mode: "paper"`** using Binance **Testnet / Demo** API keys (never Mainnet keys) until every check passes cleanly.

Verified Nautilus instrument ID and bar type formats (from `nautilus_trader.adapters.binance.common.symbol.BinanceSymbol.parse_as_nautilus`):

| Binance Account Type | Nautilus `instrument_id` | Nautilus 1m `bar_type` | Notes |
|---|---|---|---|
| `SPOT` | `BTCUSDT.BINANCE` | `BTCUSDT.BINANCE-1-MINUTE-LAST-EXTERNAL` | Testnet REST: `https://testnet.binance.vision`; Demo REST: `https://demo-api.binance.com` |
| `USDT_FUTURES` | `BTCUSDT-PERP.BINANCE` | `BTCUSDT-PERP.BINANCE-1-MINUTE-LAST-EXTERNAL` | Testnet/Demo REST: `https://demo-fapi.binance.com` |

### Binance-Specific Pitfalls to Watch During Testing

1. **Lot size & minimum notional:** Set `trade_size` explicitly (e.g. `"0.001"` or `"0.002"` BTC, whatever satisfies the testnet symbol's `MIN_NOTIONAL` and `LOT_SIZE` filters). Note that `HelloBarsConfig` in Python has a fallback default `Decimal("100_000")` if `default_config` is bypassed.
2. **Spot vs. Futures position tracking (`HelloBars`, `EmaCross`, `RsiCross`):** All three strategies check `self.portfolio.is_flat(self.config.instrument_id)` and exit via `self.close_all_positions(self.config.instrument_id)`. Verify this explicitly on both `USDT_FUTURES` and `SPOT` (if testing Spot), because cash-account Spot fills vs. netted Futures positions can behave differently for `is_flat` and `close_all_positions`.
3. **API key permissions & IP rules:** Ensure testnet/demo API keys allow Spot/Futures trading as applicable, use HMAC or Ed25519 keys (Nautilus `BinanceLiveExecClientFactory` rejects `RSA` keys), and are reachable from the Docker host network.
4. **Compose HTTP/API entrypoint:** `conductor-core/docker-compose.yml` exposes `frontend` on `http://127.0.0.1:5500`, and `frontend/nginx.conf` proxies `/api/` (HTTP + WebSocket) to `backend:8000`. Use `http://127.0.0.1:5500` when hitting the Docker Compose stack, or `http://127.0.0.1:8000` when running `uvicorn` directly on the host.

---

## Phased Test Plan

### Phase 0 — Baseline & Binance Wiring Gate

#### 0.1 Automated Baseline (Runnable Before Any Binance Changes)

Run the existing automated suites documented in `docs/phase-11-testing.md`:

- Backend & orchestrator suite: `python -m pytest backend/tests tests -q` (with disposable Postgres/Redis + `PHASE9_TEST_DATABASE=1`, `PHASE10_TEST_DATABASE=1`)
- OpenAPI / Bruno contract check: `python scripts/check_api_contract.py /tmp/openapi.json`
- Trading node protocol & adapter tests: `PYTHONPATH=. python -m pytest -c /dev/null trading_node/tests -q`
- Frontend type-check & production build: `cd frontend && npm ci && npm run build`

**Expected:** All suites pass with zero failures or skipped assertions.

#### 0.2 Live Compose Stack Health (Runnable Today)

1. Verify containers are healthy: `docker compose -f conductor-core/docker-compose.yml ps` (`postgres`, `redis`, `backend`, `conductor`, `frontend`).
2. `GET /api/v1/health/ready` → `200` with `{"status": "ok", "checks": {"postgres": "ok", "redis": "ok"}}`.
3. Register & log in a test account (`POST /api/v1/auth/register`, `POST /api/v1/auth/login`) and verify `GET /api/v1/status` returns `{"redis_ok": true, "user_id": "<username>"}`.
4. `GET /api/v1/strategies` returns `running_ping`, `hello_bars`, `ema_cross` (and does **not** yet include `rsi_cross`).

#### 0.3 Binance Adapter Prerequisite Verification

Once the Binance adapter is implemented in `trading_node/brokers/binance.py` and allowed in `conductor_node`, `backend`, and `frontend`:

1. Add unit tests mirroring `trading_node/tests/test_interactive_brokers.py` for `build_binance(...)` covering:
   - Missing `api_key` / `api_secret` validation
   - Environment mapping (`testnet`, `demo`, `paper`, `mainnet`/`live`)
   - Account type mapping (`spot`, `usdt_futures`, `coin_futures`, `margin`)
   - Instrument loading (`instrument_ids` vs `load_all_instruments`)
   - Mode-safety guards (blocking `mainnet`/`live` profiles in `mode="paper"` and blocking `testnet`/`demo`/`paper` profiles in `mode="live"`)
2. Rebuild all four images (`trading-node`, `conductor`, `backend`, `frontend`) and recreate the stack.

---

### Phase 1A — Initial Smoke Test: `running_ping` on Binance

**Objective:** Prove that a Binance-backed `TradingNode` boots, connects to Binance, runs `RunningPing`, streams logs, and supports every control/observe command without placing any trades.

#### Test 1A.1 — Broker Vault Setup & Secret Safety

1. Create a Binance Paper/Testnet profile via UI (**Broker vault**) or `POST /api/v1/brokers`:
   - `adapter: "binance"`, `environment: "testnet"` (or `"demo"`), valid Testnet/Demo `api_key` and `api_secret`, metadata targeting your test account type and instrument (e.g. `BTCUSDT.BINANCE` or `BTCUSDT-PERP.BINANCE`).
2. Inspect `POST /api/v1/brokers` and `GET /api/v1/brokers`:
   - **Expected:** `201 Created` / `200 OK`; `masked_credentials` shows only `****<last4>`; plaintext keys are never returned.
3. Negative mode-safety check:
   - Create a dummy `"mainnet"` Binance profile and attempt `POST /api/v1/nodes` with `strategy_id: "running_ping"`, `mode: "paper"`, and that mainnet `broker_profile_id`.
   - **Expected:** `400 Bad Request` rejecting mainnet profile in paper mode; no container spawned. Delete the dummy mainnet profile afterward.

#### Test 1A.2 — Deploy & Start `running_ping`

1. Deploy `running_ping` in `mode: "paper"` with the Binance Testnet profile (UI **Deploy paper worker** or `POST /api/v1/nodes`).
   - **Expected:** `201 Created` with `node_id` (e.g. `tn-xxxxxxxx`).
2. Poll `GET /api/v1/nodes/{node_id}` (or watch UI **Trading nodes**):
   - **Expected:** Transitions `Initializing` → `Ready` (`strategy: "stopped"`, `trading_mode: "paper"`, `broker_adapter: "binance"`).
   - **Expected:** `docker ps --filter label=conductor.role=trading-node` shows `conductor-<node_id>` running on `conductor-net`.
3. Verify `GET /api/v1/nodes/{node_id}/snapshot` before running:
   - **Expected:** `reachable: true`, `snapshot.health.node_running: true`, `snapshot.health.data_engine_running: true`, `snapshot.health.exec_engine_running: true`, `snapshot.health.risk_engine_running: true`, `snapshot.strategy.state: "stopped"`, and `snapshot.balances` populated from Binance Testnet (proving authenticated Binance connection!).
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

### Phase 1B — Initial Trading Execution Test: `hello_bars` on Binance

**Objective:** Verify real-time Binance bar delivery, strategy order generation, order fills, position opening/closing, and Conductor observe accuracy (`Trades`, `Traders`, `Snapshot`).

#### Test 1B.1 — Fast Round-Trip (`buy_after_bars: 1`, `sell_after_bars: 3`)

1. Deploy `hello_bars` via `POST /api/v1/nodes` in `mode: "paper"` with your Binance Testnet/Demo `broker_profile_id` and explicit `config` overrides:
   - For **USDT-M Futures** (recommended first if testing `close_all_positions` / netted position lifecycle):
     ```json
     {
       "strategy_id": "hello_bars",
       "mode": "paper",
       "broker_profile_id": "<binance-profile-uuid>",
       "config": {
         "instrument_id": "BTCUSDT-PERP.BINANCE",
         "bar_type": "BTCUSDT-PERP.BINANCE-1-MINUTE-LAST-EXTERNAL",
         "trade_size": "0.002",
         "buy_after_bars": 1,
         "sell_after_bars": 3
       }
     }
     ```
   - *(Repeat as Test 1B.2 for **Spot** using `BTCUSDT.BINANCE` and `BTCUSDT.BINANCE-1-MINUTE-LAST-EXTERNAL` if Spot support is also in scope; confirm specifically whether Spot `portfolio.is_flat` and `close_all_positions` trigger and settle as expected.)*
2. Wait for `Ready`, then call `POST /api/v1/nodes/{node_id}/run`.
3. Verify startup in logs and snapshot:
   - **Expected:** Logs contain `HelloBars started on ...` (must **not** log `Instrument not in cache`).
   - **Expected:** `GET /api/v1/nodes/{node_id}/snapshot` lists the Binance `bar_type` under `market_data_subscriptions.bars` and the instrument under `instruments`.
4. Wait ~1 minute (Bar #1 close):
   - **Expected:** Logs show `Bar #1 close=<price>` and `Submitted BUY <qty>`.
   - **Expected:** `GET /api/v1/nodes/{node_id}/snapshot` shows `fills_total >= 1`, `positions.open_count == 1`, `orders.closed_count >= 1`.
   - **Expected:** `GET /api/v1/traders` shows `positions_open: 1`, `reachable: true`.
   - **Expected:** `GET /api/v1/trades` and UI **Trades** panel show the open position and buy fill under `positions` and `fills`.
   - **Expected:** Binance Testnet/Demo account reflects the matching filled BUY order / open position.
5. Wait ~2 more minutes (Bar #2 and Bar #3 close):
   - **Expected:** Logs show `Bar #2 close=...`, `Bar #3 close=...`, and `Requested close all positions`.
   - **Expected:** Closing SELL market order executes on Binance; `snapshot.positions.open_count == 0`, `snapshot.positions.closed_count >= 1`, and `fills_total >= 2`.
   - **Expected:** Binance Testnet/Demo position returns to flat (`0`).
6. Halt (`POST /api/v1/nodes/{node_id}/halt`) and delete (`DELETE /api/v1/nodes/{node_id}`).

#### Test 1B.3 — Default Config Round-Trip (`buy_after_bars: 3`, `sell_after_bars: 8`)

Repeat Test 1B.1 omitting `buy_after_bars` and `sell_after_bars` (still overriding `instrument_id`, `bar_type`, `trade_size` for Binance) to verify default `HelloBarsConfig` timing (~8–9 minutes total):
- Bars 1–2: log closes only, flat (`positions.open_count == 0`).
- Bar 3: BUY submitted and filled.
- Bars 4–7: position held open across multiple bar ticks.
- Bar 8: `close_all_positions` returns account to flat.
- Halt and delete node.

---

### Phase 2A — Indicator & Historical Warmup Test: `ema_cross` on Binance

**Objective:** Verify historical bar backfill (`self.request_bars` over Binance REST), Nautilus indicator initialization, indicator snapshots, crossover orders, and `close_positions_on_stop`.

#### Test 2A.1 — Historical Warmup + Fast Crossover (`request_historical_bars: true`)

1. Deploy `ema_cross` via `POST /api/v1/nodes` (`mode: "paper"`, Binance `broker_profile_id`) with fast test periods:
   ```json
   {
     "strategy_id": "ema_cross",
     "mode": "paper",
     "broker_profile_id": "<binance-profile-uuid>",
     "config": {
       "instrument_id": "BTCUSDT-PERP.BINANCE",
       "bar_type": "BTCUSDT-PERP.BINANCE-1-MINUTE-LAST-EXTERNAL",
       "trade_size": "0.002",
       "fast_ema_period": 3,
       "slow_ema_period": 6,
       "request_historical_bars": true,
       "close_positions_on_stop": true
     }
   }
   ```
2. Call `POST /api/v1/nodes/{node_id}/run`.
3. Check logs and `GET /api/v1/nodes/{node_id}/snapshot` within the first 1–2 minutes:
   - **Expected:** Historical 1-day bar request succeeds without Binance API errors.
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
   - **Expected:** `on_stop()` calls `close_all_positions`, logs `EmaCross stopped`, and closes the open position on Binance before/during shutdown.

#### Test 2A.4 — Invalid Parameter Guard (`fast >= slow`)

1. Deploy `ema_cross` with `fast_ema_period: 10`, `slow_ema_period: 5`.
   - **Expected:** Worker fails during strategy construction in `_load_strategy` (`PyCondition.is_true` raises `ValueError`) without crashing `conductor-orchestrator` or `conductor-backend`; clean up the node record afterward. *(Note: `strategies/ema_cross.py` currently has a missing `f` prefix on its assertion message string.)*

---

### Phase 2B — Strategy Vault Registration & Execution: `rsi_cross` on Binance

**Objective:** Verify registering an unseeded strategy from `strategies/rsi_cross.py`, multi-user strategy access control, required-field error handling, and RSI strategy execution on Binance.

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

#### Test 2B.3 — Live/Paper Execution on Binance

1. Deploy `rsi_cross` via `POST /api/v1/nodes` (`mode: "paper"`, Binance `broker_profile_id`):
   ```json
   {
     "strategy_id": "rsi_cross",
     "mode": "paper",
     "broker_profile_id": "<binance-profile-uuid>",
     "config": {
       "instrument_id": "BTCUSDT-PERP.BINANCE",
       "bar_type": "BTCUSDT-PERP.BINANCE-1-MINUTE-LAST-EXTERNAL",
       "trade_size": "0.002",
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
   - `snapshot.indicators` shows both RSI indicators initialized with values in `[0, 100]` (or Nautilus's normalized range).
   - Bar logs show `Bar close=... fast_rsi=... slow_rsi=...`.
   - Entry/exit orders and `close_positions_on_stop` on `halt` settle on Binance Testnet/Demo and appear in `GET /api/v1/trades`.
4. Delete node to free quota.

---

### Phase 3 — Cross-Cutting Platform & Resilience Checks

Run these checks with active Binance nodes to prove platform guarantees hold under real workloads:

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
   - Send >5 deploy requests in 1 minute → `429 Too Many Requests`.
3. **Cross-Tenant Isolation:**
   - User B attempts `GET /api/v1/brokers/{user_a_profile_id}`, `DELETE /api/v1/brokers/{id}`, `POST /api/v1/nodes` using User A's `broker_profile_id`, or `POST /api/v1/nodes/{user_a_node_id}/run` → all return `404 Not Found`.
4. **Gone-Node Recovery:**
   - With a node active in Postgres, manually run `docker rm -f conductor-<node_id>`.
   - Call `POST /api/v1/nodes/{node_id}/run` → `410 Gone` (`node_gone`), DB row soft-deleted, quota freed.
5. **Orchestrator Restart Reconciliation:**
   - With one Binance node `Running`, restart Conductor (`docker compose -f conductor-core/docker-compose.yml restart conductor`).
   - Call `GET /api/v1/nodes`, `POST /api/v1/nodes/{node_id}/halt`, and `DELETE /api/v1/nodes/{node_id}` → `reconcile_registry` recovers ownership and control port, and commands succeed.
6. **Audit Trail & Log Secret Hygiene:**
   - Call `GET /api/v1/audit` → verify `auth.login`, `strategy.register`, `strategy.grant_access`, `node.deploy`, and `node.action` entries with matching `X-Request-ID`.
   - Inspect `docker logs conductor-backend`, `docker logs conductor-orchestrator`, and `docker logs conductor-<node_id>` → verify zero plaintext Binance `api_key` or `api_secret` strings appear anywhere in logs.

---

### Phase 4 — Optional Live / Mainnet Verification (Strict Final Gate)

**Precondition:** Phases 0–3 passed 100% with zero unexplained errors.

1. Create a Binance `mainnet` profile in Broker Vault using an API key restricted to trading only (**withdrawals disabled**) and minimal account balance.
2. Confirm `mode: "paper"` rejects this mainnet profile (`400 Bad Request`).
3. Deploy and run **`running_ping`** in `mode: "live"` first (verifies Mainnet authentication + balances + logs with **zero order risk**), then halt and delete.
4. Optionally run one minimal-size **`hello_bars`** round-trip (`buy_after_bars: 1`, `sell_after_bars: 2`, minimum exchange notional), verify fill + position close back to flat on Binance Mainnet, then halt and delete.

---

## Exit Criteria

Testing is considered successful ("everything runs as expected") when all of the following are true:

- [ ] Phase 0 automated suites, OpenAPI/Bruno contract check, and frontend build pass
- [x] Binance adapter is wired across `trading_node`, `conductor_node`, `backend`, and `frontend` with unit tests
- [ ] `running_ping` deploys, starts, streams `"running"` logs every 10s, and passes `halt` / `reset` / `stop` / `restart` / `delete` on Binance Testnet/Demo
- [ ] `hello_bars` subscribes to Binance 1m bars, submits BUY at `buy_after_bars`, exposes open position & fill in `snapshot` / `trades` / `traders` / UI, and closes flat at `sell_after_bars`
- [ ] `ema_cross` warms up from Binance historical bars (and live-only when `request_historical_bars: false`), reports initialized EMAs in `snapshot.indicators`, and closes open positions on stop
- [ ] `rsi_cross` registers via `POST /api/v1/strategies`, enforces ownership/sharing via `/access`, warms up RSI indicators, and trades cleanly on Binance Testnet/Demo
- [ ] Concurrent nodes, quota limits, idempotency, cross-tenant denial, gone-node recovery, orchestrator restart reconciliation, and secret-free logs all pass
