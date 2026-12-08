# Ports & networking

How control ports are chosen, how Compose services connect, and how browser traffic reaches the API.

---

## Docker network & Compose routing

`conductor-core/docker-compose.yml` attaches all core services to **`conductor-net`** (bridge). Spawned live/paper trading nodes join `conductor-net` so Conductor and the backend reach them by **container name** (e.g. `conductor-tn-a1b2c3d4`).

| From | To | How |
|------|----|-----|
| Browser | Frontend (`nginx`) | Host-published `127.0.0.1:5500` → container `:5500` |
| Frontend (`nginx`) | Backend API | `location ^~ /api/` proxies HTTP & WebSockets (`Upgrade` / `Connection`) to `http://backend:8000` |
| Backend | Postgres / Redis | Internal `conductor-net` (`postgres:5432`, `redis:6379`); also host-bound on `127.0.0.1:5432` and `127.0.0.1:6379` |
| Conductor / Backend | Trading node | `control_host` = container name (`conductor-<node_id>`), `control_port` = allocated port (`9000+`) on `conductor-net` |
| `backtest-worker` | Backtest container | Spawns `conductor-trading-node:latest` with **`network_mode="none"`** (no network access; results written to shared `conductor-backtest-runs` volume) |

In Compose, **`backend` runs internally on `conductor-net:8000` and is not host-published**. All browser HTTP and WebSocket requests go to `frontend` on `:5500` and are reverse-proxied under `/api/` to `http://backend:8000` (configured in `frontend/nginx.conf`). During local Vite dev (`npm run dev`), `frontend/vite.config.ts` proxies `/api` to `http://127.0.0.1:8000`.

### HTTPS & `tailscale serve` (cookies and `wss://`)

`backend` defaults to `COOKIE_SECURE=true` (both in `backend/app/core/config.py` and `conductor-core/docker-compose.yml`) so the `HttpOnly` refresh cookie (`conductor_refresh`, path `/api/v1/auth`) and `wss://` log streams require HTTPS in non-local setups:

- **Optional `tailscale serve` proxy**: expose `https://<tailnet-host>:5500 -> http://127.0.0.1:5500` so TLS terminates at Tailscale, `nginx` forwards `X-Forwarded-Proto` to `backend:8000`, `COOKIE_SECURE=true` works, and the browser connects over `wss://`.
- **Plain HTTP local testing (`http://127.0.0.1:5500`)**: set `COOKIE_SECURE=false` in `.env` if your browser rejects `Secure` cookies over non-HTTPS loopback.

---

## Control port allocation

Implemented in `conductor_node/registry.py` → `allocate_control_port`.

1. Base from `CONDUCTOR_CONTROL_PORT_BASE` (default **9000**).
2. On deploy, take the next free port: 9000, 9001, 9002, …
3. Unique across **all users**.
4. Reserved until **delete** (stopped nodes keep their port; startup reconciliation calls `sync_port_allocator`).
5. Also skips ports already published by labeled trading-node containers (`host_ports_in_use`).
6. Failed deploy calls `release_control_port`.

Inside the container the process listens on that port (`CONTROL_BIND_HOST=0.0.0.0`). With `DOCKER_PUBLISH_CONTROL_PORT=true` (Compose default for Conductor), Docker also maps `host:port → container:port` for host-side debugging.

**Why not one shared 9000?** The second node would fail with “port already allocated”. Unique ports are required for multi-node / multi-user Docker publish.

---

## Important env vars

| Variable | Role |
|----------|------|
| `CONDUCTOR_CONTROL_PORT_BASE` | First candidate port (default `9000`) |
| `DOCKER_NETWORK` | Bridge network name (default `conductor-net`) |
| `DOCKER_PUBLISH_CONTROL_PORT` | Publish trading-node control ports to host when `true` |
| `DOCKER_NODES_VOLUME` | Shared volume (`conductor-nodes`) for bootstrap files when Conductor runs in Docker |
| `TRADING_NODE_IMAGE` | Image used for trading nodes and backtests (`conductor-trading-node:latest`) |
| `COOKIE_SECURE` | Require HTTPS for `HttpOnly` refresh cookie (default `true` in Compose) |
| `BACKTEST_OUTPUT_VOLUME` | Shared volume (`conductor-backtest-runs`) for isolated backtest results |
| `BACKTEST_TIMEOUT_SECONDS` | Per-job container execution timeout in `backtest-worker` (default `120`) |

See [Environment variables](../getting-started/environment.md).
