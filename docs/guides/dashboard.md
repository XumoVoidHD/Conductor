# Dashboard UI

Modern React dashboard at **http://127.0.0.1:5500** (`frontend/` — Vite + React + `react-router-dom` + Tailwind).

Visual style: **minimal dark theme** (black + green accent) with **glassmorphism** panels on authenticated views.

---

## Routes

`frontend/src/App.tsx` uses path-based routing via `react-router-dom`:

| Path | View | Purpose |
|------|------|---------|
| `/`, `/overview`, `/strategies` | **Deploy** | Strategy cards, Paper/Live mode switcher, Broker/preset deploy modal |
| `/nodes` | **Workers** | Worker lifecycle table, quota readout, Results, Logs, More actions |
| `/backtests` | **Backtests** | Historical backtest launcher and job list with summary metric pills |
| `/backtests/:id` | **Backtest Results** | Full QuantStats HTML tearsheet, summary cards, CSV/HTML exports, trades & fills |
| `/trades` | **Activity** | Paginated Positions / Orders / Fills across workers with worker filter |
| `/settings/:section` | **Settings** | `user`, `strategies` (presets), and `brokers` (Broker Vault); `/settings` redirects to `/settings/user` |
| `*` | **Not Found** | 404 recovery page (`NotFoundPage`) |

Legacy hash URLs on `/` (such as `/#/nodes`, `/#/backtests`, `/#/backtests/:id`, `/#/trades`, `/#/settings/:section`, `/#/strategies`, `/#/overview`) automatically redirect to their path-based equivalents.

---

## Header & Navigation

Defined in `frontend/src/components/layout/app-shell.tsx`:

| Element | Purpose |
|---------|---------|
| **Brand mark** | `<Link to="/">` returning to Deploy |
| **Mode switcher** | Oval **Live** · **Paper** toggle (`TradingModeSwitcher`), displayed on the **Deploy** view only |
| **Status badge** | Redis **Online** / **Offline** badge (from `GET /api/v1/status`) |
| **Avatar menu** | Links to **User settings** (`/settings/user`), **Strategies** (`/settings/strategies`), **Broker Vault** (`/settings/brokers`), and **Sign out** |
| **Workspace nav tabs** | **Deploy** (`/`), **Workers** (`/nodes`), **Backtests** (`/backtests`), **Activity** (`/trades`) — hidden on `/settings/*`, `/backtests/:id`, and 404 pages |

---

## Workspaces

### Deploy (`/`, `/overview`, `/strategies`)

- Displays active slot quota (`used / max worker slots used`) and available strategy cards.
- Clicking **Configure & deploy** opens the deploy modal:
  - **Broker profile** selector filtered to match the active header mode (`Paper` shows `testnet`/`paper`/`demo`; `Live` shows `mainnet`/`live`).
  - **Preset** selector loading saved configurations from `/api/v1/strategy-presets`.
  - Collapsible **Adjust parameters** editor (`StrategyConfigEditor`) with inline validation (including `.BYBIT` / `.BINANCE` instrument suffix checks when market data is required).
  - Submits `POST /api/v1/nodes` with a stable `Idempotency-Key` header per deployment intent.

### Workers (`/nodes`)

- Worker filter dropdown and slot quota readout (`used / max`).
- Each worker row shows **Worker** (`node_id`), **Strategy**, **Mode** badge, **Status** badge, and actions:
  - **Run** (`POST /api/v1/nodes/{id}/run`) when not running, or **Halt** (`POST /api/v1/nodes/{id}/halt`) when running.
  - **Results** modal (`NodeResultsDialog`, backed by `GET /api/v1/nodes/{id}/results`): live/cached/offline indicator, PnL/win-rate/profit-factor/streak cards, and tabs for **Open Trades**, **Closed Trades**, **Placed Orders**, **Fills**, and **Balances**.
  - **Logs** modal (`LogDialog`): requests a single-use ticket via `POST /api/v1/auth/ws-ticket` and streams container logs over WebSocket (`/api/v1/nodes/{id}/logs/stream?ticket=...`) with Redis fallback.
  - **More** dropdown (`WorkerActionsMenu`): **Stop**, **Restart**, and **Delete** (soft-deletes and frees the quota slot).

### Backtests (`/backtests` and `/backtests/:id`)

- **Launcher (`/backtests`):** select strategy, symbol, timeframe (`1m`, `5m`, `15m`, `30m`, `1h`, `4h`, `1d`), start/end dates, initial balance, and optional strategy preset/parameters (`POST /api/v1/backtests`).
- **Jobs table:** shows status badges and inline summary metric pills (`PnL`, `Ending`, `Trades`, `Sharpe`, `Max DD`, `Bars`) for completed jobs.
- **Results tearsheet (`/backtests/:id`, `BacktestResultsPage`):** fetches `GET /api/v1/backtests/{id}/report` and displays:
  - Six summary stat cards (Net PnL & Return, Ending Equity, Sharpe/Sortino, Max Drawdown & Bars, Trades & Win Rate, Profit Factor & Fees).
  - Sandboxed QuantStats HTML report (`<iframe>` via `srcDoc`) with **Download HTML** (`*_quantstats.html`).
  - **Trades** and **Order Fills** tables with **Export Trades CSV** (`*_trades.csv`).

### Activity (`/trades`)

- Worker filter dropdown (filters client-side and resets pagination offset).
- Paginated **Positions**, **Orders**, and **Fills** tabs (`50` rows per page via `GET /api/v1/trades?limit=50&offset=...`).
- Lightweight per-worker trader summaries remain available on the API (`GET /api/v1/traders`); see [Traders & snapshot API](../api/traders-and-snapshot.md).

### Settings (`/settings/user`, `/settings/strategies`, `/settings/brokers`)

- **User settings (`/settings/user`):** displays username, email, role, account status, and current `node_count / max_trading_nodes` quota.
- **Strategies (`/settings/strategies`):** create, edit, duplicate, and delete private reusable strategy configuration presets (`/api/v1/strategy-presets`).
- **Broker Vault (`/settings/brokers`):** create, edit, and delete encrypted per-user profiles for **Binance**, **Bybit**, and **Interactive Brokers** (`/api/v1/brokers`). Secrets are cleared from UI state on submit and masked on read.

---

## Behavior & Polling

| Behavior | Detail |
|----------|--------|
| Auth session | Short-lived JWT kept in memory; silent refresh via `HttpOnly` `conductor_refresh` cookie (`POST /api/v1/auth/refresh`) and cross-tab `BroadcastChannel` sync |
| Toasts | Sonner, top-right; auto-dismiss |
| Poll intervals | Workers ~10s; Strategies & Activity ~15s; Status ~30s; Backtests ~3s while `queued`/`running` (~15s idle); Results dialog ~5s while open & reachable |
| Gone node | `410` / `node_gone` → toast + worker removed + quota updates |
| Logs | Streams Docker logs (`docker logs -f` parity) via WebSocket ticket; Redis Streams fallback if non-Docker |

---

## Configuration

| Setting | Where |
|---------|-------|
| **Docker frontend** | Built with `VITE_API_BASE=""` (`frontend/Dockerfile`); browser calls same-origin `/api/...` proxied by nginx (`frontend/nginx.conf`) to `backend:8000` |
| **Local dev (`npm run dev`)** | `vite.config.ts` proxies `/api` (HTTP + WebSocket) to `http://127.0.0.1:8000` |
| **Cookies & CORS** | Set `COOKIE_SECURE=false` in `.env` for plain HTTP localhost; add any non-proxied origin to `CORS_ORIGINS` |

Full frontend notes: [Frontend (Vite + React)](../developers/frontend.md) and [Environment variables](../getting-started/environment.md).
