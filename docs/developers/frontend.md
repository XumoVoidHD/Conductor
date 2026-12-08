# Frontend (Vite + React)

The dashboard lives in `frontend/`.

---

## Stack

| Layer | Choice |
|-------|--------|
| Build | Vite 7 (`base: "/"`) |
| UI | React 19 + TypeScript |
| Routing | `react-router-dom` v7 (`BrowserRouter` in `src/main.tsx`, routes in `src/App.tsx`) |
| Styling | Tailwind CSS 3 (glassmorphism panels, black + green theme) |
| Data | TanStack Query (polling) |
| Components | Radix UI primitives, Lucide icons, Sonner toasts |
| Auth | React context + in-memory JWT + `HttpOnly` refresh cookie + `BroadcastChannel` sync + single-use WS tickets |

---

## Commands

```bash
cd frontend
npm ci
npm run dev             # dev server (default port 5500)
npm run build           # tsc --noEmit && vite build → dist/ for nginx image
```

---

## API URL, proxy, and CORS

### Local dev (`npm run dev`)

`frontend/vite.config.ts` sets `base: "/"` and proxies `/api` (`ws: true`) to `http://127.0.0.1:8000` (including WebSocket log streams). In dev (`import.meta.env.DEV`), `API_BASE` in `src/lib/api.ts` resolves to `""` (relative URLs) — no CORS setup is required as long as a backend is listening on port `8000`.

If port `5500` is taken, Vite picks the next free port (`strictPort: false`, e.g. `5501`) and the proxy still works.

### Docker / production build

`frontend/Dockerfile` sets `ARG VITE_API_BASE=""` by default so production builds use same-origin relative `/api` URLs. `frontend/nginx.conf` listens on `:5500` and handles both API routing and client-side SPA routes:

- `location ^~ /api/` proxies HTTP and WebSocket (`Upgrade` / `Connection`) requests to `http://backend:8000` with `X-Real-IP`, `X-Forwarded-For`, and `X-Forwarded-Proto` headers.
- `location /` serves `try_files $uri $uri/ /index.html;` so `BrowserRouter` paths (`/nodes`, `/backtests/:id`, `/settings/:section`) reload cleanly.

Only set `VITE_API_BASE` at **build time** (see `frontend/.env.example`) when hosting the static bundle on a separate origin from the API:

```env
VITE_API_BASE=http://127.0.0.1:8000
```

When using a cross-origin `VITE_API_BASE`, backend `CORS_ORIGINS` must include the origin users open in the browser (e.g. `http://127.0.0.1:5500`).

---

## Auth and WebSocket streams

- **In-memory JWT:** `src/lib/api.ts` holds `accessToken` in module memory only (never `localStorage` or `sessionStorage`).
- **HttpOnly refresh cookie:** `/api/v1/auth/login` and `/api/v1/auth/refresh` rotate an `HttpOnly` refresh cookie (`credentials: "include"`). `refreshSession()` serializes refreshes across tabs using `navigator.locks.request("conductor_auth_refresh", ...)`.
- **Cross-tab sync:** `BroadcastChannel("conductor_auth")` broadcasts `{ type: "refreshed", access_token, user, ts }` and `{ type: "logout" }` so all open tabs share session state and sign out together.
- **Single-use WS tickets:** `LogDialog.tsx` requests a short-lived ticket via `POST /api/v1/auth/ws-ticket` (`{ node_id }`) before opening `/api/v1/nodes/{node_id}/logs/stream?ticket=...` via `wsBaseUrl(API_BASE)` (`src/lib/utils.ts`), avoiding JWTs in WebSocket query strings.

---

## Project layout

```text
frontend/
├── src/
│   ├── pages/
│   │   ├── AuthPage.tsx             # Login / register
│   │   ├── DashboardPage.tsx        # Deploy, Workers, Backtests, Activity
│   │   ├── BacktestResultsPage.tsx  # Tearsheet, metrics, equity curve, trades, fills
│   │   ├── SettingsPage.tsx         # User settings, strategy presets, Broker Vault
│   │   └── NotFoundPage.tsx         # Catch-all 404 route
│   ├── components/
│   │   ├── layout/                  # app-shell.tsx, trading-mode-switcher.tsx, metrics.tsx, ambient-background.tsx
│   │   ├── ui/                      # badge, button, card, dialog, input, table, tabs
│   │   ├── BrokerVault.tsx          # Encrypted broker profile CRUD
│   │   ├── DeploymentConfig.tsx     # Preset selector + collapsible StrategyConfigEditor
│   │   ├── LogDialog.tsx            # WebSocket log stream
│   │   ├── NodeResultsDialog.tsx    # Live / cached / offline worker results
│   │   ├── StrategyConfigEditor.tsx # Dynamic strategy parameter form
│   │   └── WorkerActionsMenu.tsx    # Stop / restart / delete dropdown
│   ├── lib/
│   │   ├── api.ts                   # Fetch wrapper, in-memory JWT, refresh lock, BroadcastChannel, types
│   │   ├── auth-context.tsx         # AuthProvider + useAuth()
│   │   ├── settings-data.ts         # Paginated fetchers (strategies, brokers, presets)
│   │   ├── strategy-config.ts       # requiresTradeSize() helper
│   │   ├── trading-mode-context.tsx # Live / Paper / Backtest mode state
│   │   └── utils.ts                 # cn(), wsBaseUrl(), sideTone(), statusTone()
│   ├── App.tsx                      # AppShell routes + legacy #/... hash redirects
│   ├── main.tsx                     # QueryClientProvider, BrowserRouter, AuthProvider, Toaster
│   └── index.css                    # Design tokens + glass utilities
├── Dockerfile                       # npm run build (VITE_API_BASE="") → nginx :5500
├── nginx.conf                       # /api/ proxy + SPA fallback
└── vite.config.ts                   # base: "/", dev server :5500, /api proxy → :8000
```

---

## Conventions

- **Polling:** nodes ~10s, strategies / trades ~15s, status / brokers ~30s, backtests ~3s while active (`queued`/`pending`/`running`/`starting`) or ~15s when idle, open `NodeResultsDialog` ~5s while reachable.
- **Toasts:** use `sonner`; match success/error patterns already in node actions and deploy.
- **Filters:** node selection filters cached nodes client-side and passes `node_id` to `/api/v1/trades`.
- **Trading mode:** `useTradingMode()` selects Live/Paper deployment or queued Backtest jobs; see [Trading modes](../guides/trading-modes.md).

---

## Docker rebuild

```bash
docker compose -f conductor-core/docker-compose.yml up -d --build --no-deps frontend
```

---

## See also

- [Dashboard UI](../guides/dashboard.md)
- [Local development](local-dev.md)
- [Troubleshooting](../guides/troubleshooting.md)
