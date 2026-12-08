# First deploy

From a running stack ([Quickstart](quickstart.md)), configure credentials, deploy a worker, run a strategy, and check backtests and activity.

---

## Option A — UI

1. Open http://127.0.0.1:5500 (or the Vite dev server port from `npm run dev`).
2. **Register** an account, then **Sign in**.
3. Open the top-right avatar menu → **Broker Vault** (`/settings/brokers`) and click **Add profile** to save encrypted **Binance**, **Bybit**, or **Interactive Brokers** credentials for `paper`/`testnet`/`demo` or `live`/`mainnet`.
4. *(Optional)* Open the avatar menu → **Strategies** (`/settings/strategies`) to create reusable **Strategy Presets** with custom parameters.
5. Navigate to **Deploy** (`/`):
   - Use the header **Paper / Live** switcher to match the broker environment you want to trade.
   - Click **Configure & deploy** on a strategy card (for example `running_ping`).
   - Pick a compatible **Broker profile** (and optionally a saved **Preset** or expand **Adjust parameters**), then click **Deploy paper worker** (or **Deploy live worker**).
6. Navigate to **Workers** (`/nodes`):
   - Wait until the worker status transitions from **Initializing** to **Ready**.
   - Click **Run** to start the strategy (`Running`).
   - Use **Halt** (on running workers) to pause the strategy while keeping the container alive, **Results** for live/cached PnL, trades, orders, fills, and balances, **Logs** for live WebSocket container output, or the **More** menu for **Stop**, **Restart**, and **Delete** (only **Delete** frees the quota slot).
7. *(Optional)* Navigate to **Backtests** (`/backtests`) to queue a historical simulation using `data/catalog`, then click **Results** on a completed job to open its QuantStats tearsheet and trade export at `/backtests/:id`.
8. Navigate to **Activity** (`/trades`) to inspect flattened **Positions**, **Orders**, and **Fills** across workers (use the worker dropdown to filter without re-fetching).

See [Dashboard UI](../guides/dashboard.md) and [Trading modes](../guides/trading-modes.md).

---

## Option B — Bruno

Collection: `backend/bruno/` · Environment: **Local** (`baseUrl=http://127.0.0.1:8000` for direct backend access, or set `baseUrl=http://127.0.0.1:5500` when calling through the Docker nginx `/api/` proxy).

1. **auth/Register** (once).
2. **auth/Login** — saves `accessToken` into the environment and sets the `conductor_refresh` cookie.
3. **brokers/Create Broker Profile** — encrypts a Binance/Bybit/IBKR profile and saves `brokerProfileId` *(optional if testing with `.env` Bybit fallback)*.
4. **dashboard/Deploy Strategy** (`POST /api/v1/nodes`) — requires a unique `Idempotency-Key` header (`{{idempotencyKey}}`), `strategy_id` (`running_ping`), `mode` (`"paper"` or `"live"`), and optional `broker_profile_id`; saves `nodeId` into the environment.
5. **dashboard/Run Node** (`POST /api/v1/nodes/{{nodeId}}/run`).
6. Optional observe/control requests: **dashboard/Get Node**, **dashboard/Halt Node**, **dashboard/Node Snapshot**, **dashboard/List Traders**, **dashboard/List Trades**, **backtests/Create Backtest**, and **audit/List Audit Events**.

See [Bruno API testing](../guides/bruno.md).

---

## What “success” looks like

```bash
docker ps --filter label=conductor.role=trading-node
docker logs conductor-tn-........
```

The trading node listens on its allocated control port; Conductor and the backend reach it as `conductor-{node_id}:{port}` on `conductor-net`. You can also tail container output live in the UI via **Logs** (WebSocket via `/api/v1/auth/ws-ticket`).

---

## Common failures

| Symptom | Likely cause |
|---------|----------------|
| Deploy quota error | At `trading_nodes` limit — **Delete** a worker (stopping keeps the slot) |
| Mode / profile mismatch error | Paper mode requires a `testnet`/`paper`/`demo` profile; Live mode requires `mainnet`/`live` |
| Bybit credentials missing | No `broker_profile_id` selected and `BYBIT_TESTNET_*` empty in `.env` |
| `BROKER_VAULT_KEY` startup error | Required outside `ENVIRONMENT=development` — set a valid Fernet key in `.env` |
| Redis / timeout on deploy | `conductor` container not running or wrong `REDIS_URL` |
| Session drops on page reload over HTTP | `COOKIE_SECURE=true` in Compose — set `COOKIE_SECURE=false` in `.env` for local `http://127.0.0.1:5500` |
| Activity empty / worker unreachable | Worker stopped, or backend not on `conductor-net` — click **Run** and check **Logs** |

More: [Troubleshooting](../guides/troubleshooting.md).
