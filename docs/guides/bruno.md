# Bruno API testing

Preferred way to exercise the FastAPI backend during development.

---

## Setup

1. Open the collection at `backend/bruno/` (**Open Collection**).
2. Select environment **Local** (`backend/bruno/environments/Local.bru`).
   - Default `baseUrl` is `http://127.0.0.1:8000` (for local `uvicorn` or when port `8000` is published directly).
   - When running the Docker Compose stack (`conductor-core/docker-compose.yml`), `backend` is internal on `conductor-net` and exposed via the frontend nginx reverse proxy at **`http://127.0.0.1:5500`** (`/api/v1/*`). Change `baseUrl` in **Local** to `http://127.0.0.1:5500` when testing against the Compose stack (note root `/health` is exposed through the proxy as `/api/v1/health` and `/api/v1/health/ready`).
3. Run **auth/Login** (or **auth/Register** once) — the post-response script saves `accessToken` and Bruno stores the `conductor_refresh` cookie.
4. Protected requests send `Authorization: Bearer {{accessToken}}` automatically.

Stack must be up: Postgres (migrated) + Redis + Conductor + backend (+ `trading-node` image for Docker worker deploys and `backtest-worker` for historical backtests).

---

## Collection folders

| Folder | Requests |
|--------|----------|
| `auth` | **Register**, **Login**, **Me**, **Refresh**, **Logout**, **WS Ticket** |
| `audit` | **List Audit Events** (`GET /api/v1/audit?limit=50&offset=0`) |
| `backtests` | **List Backtests**, **Create Backtest** (saves `backtestJobId`), **Get Backtest** |
| `brokers` | **List Broker Profiles**, **Create Broker Profile** (saves `brokerProfileId`), **Get Broker Profile**, **Delete Broker Profile** |
| `dashboard` | **Dashboard Status** (`/api/v1/status`), **List Strategies**, **Register Strategy**, **Grant Strategy Access**, **Deploy Strategy** (`POST /api/v1/nodes`), **List Nodes**, **Get Node**, **Status Node**, **Run Node**, **Halt Node**, **Stop Node**, **Restart Node**, **Reset Node**, **Delete Node**, **Node Snapshot**, **List Traders**, **List Trades** |
| `health` | **Health** (`/health`), **Health Ready** (`/health/ready`) |

---

## Auth & WebSocket tickets

- **auth/Login**: returns short-lived JWT `access_token` (saved to `accessToken`) and sets the `HttpOnly` `conductor_refresh` cookie.
- **auth/Refresh**: rotates the `conductor_refresh` cookie and saves a fresh `accessToken` (no body or Bearer header required).
- **auth/Logout**: revokes the active refresh token, clears the `conductor_refresh` cookie, and clears `accessToken`.
- **auth/WS Ticket**: `POST /api/v1/auth/ws-ticket` with `{"node_id": "{{nodeId}}"}` issues a single-use short-lived ticket (`wsTicket`) for connecting to `ws://<host>/api/v1/nodes/{{nodeId}}/logs/stream?ticket={{wsTicket}}`.

---

## Tips

- **`Idempotency-Key` on deploy:** `dashboard/Deploy Strategy` sends `Idempotency-Key: {{idempotencyKey}}` on `POST /api/v1/nodes`. Set `idempotencyKey` in the **Local** environment to a fresh unique value before each distinct deploy; reusing the same key + payload replays the cached response, while reusing the same key with a different payload returns `409`.
- **Environment variables populated by scripts:** `Login` / `Refresh` update `accessToken`, `Create Broker Profile` updates `brokerProfileId`, `Deploy Strategy` updates `nodeId`, `Create Backtest` updates `backtestJobId`, and `WS Ticket` updates `wsTicket`.
- **Backtest reports:** use `GET {{baseUrl}}/api/v1/backtests/{{backtestJobId}}/report` to retrieve the QuantStats tearsheet, metrics, equity curve, trades, and fills.
- **Observe endpoints:** `dashboard/List Traders` returns offline stubs for unreachable nodes (HTTP 200), and `dashboard/Node Snapshot` returns `reachable: false` with a DB-backed offline snapshot when a worker is stopped.

See also: [First deploy](../getting-started/first-deploy.md) · [Auth API](../api/auth.md) · [Dashboard API](../api/dashboard.md) · [Traders & snapshot API](../api/traders-and-snapshot.md)
