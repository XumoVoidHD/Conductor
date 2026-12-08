# Troubleshooting

---

## Stack won’t start

- Confirm compose file: `conductor-core/docker-compose.yml`
- Check health: `docker compose -f conductor-core/docker-compose.yml ps` — `postgres` and `redis` must become healthy before `backend` and `backtest-worker`
- Migrations: `backend/entrypoint.sh` runs `alembic upgrade head` automatically on startup; to run manually: `docker compose -f conductor-core/docker-compose.yml run --rm backend alembic upgrade head`
- If host port **5432** is busy, set `POSTGRES_PORT=5433` (or another free port) in `.env`
- Outside `ENVIRONMENT=development`, `backend` refuses to start unless `SECRET_KEY` (>= 32 chars) and `BROKER_VAULT_KEY` (valid Fernet key) are set in `.env`

---

## Login / Session / CORS / “failed to fetch”

| Context | Fix |
|---------|-----|
| **Docker frontend (`:5500`)** | `frontend/Dockerfile` builds with `VITE_API_BASE=""`; nginx (`frontend/nginx.conf`) proxies `/api/` to `backend:8000` same-origin — do not set `VITE_API_BASE=http://127.0.0.1:8000` for Compose |
| **Session drops on reload (`http://127.0.0.1:5500`)** | Compose defaults `COOKIE_SECURE=${COOKIE_SECURE:-true}`. Set `COOKIE_SECURE=false` in `.env` for plain HTTP localhost and recreate `backend` |
| **HTTPS / Tailscale (`COOKIE_SECURE=true`)** | Terminate TLS (for example `tailscale serve`) so the `HttpOnly` `conductor_refresh` cookie is sent; include the HTTPS origin in `CORS_ORIGINS` if cross-origin |
| **`npm run dev`** | Backend must listen on **8000**; `vite.config.ts` proxies `/api` — no `VITE_API_BASE` needed |
| **Stale assets** | Hard-refresh after a frontend Docker rebuild (`Ctrl+Shift+R`) |

See [Frontend (Vite + React)](../developers/frontend.md) and [Environment variables](../getting-started/environment.md).

---

## Deploy fails

| Message / Symptom | Fix |
|-------------------|-----|
| Trading node limit | **Delete** a worker (stopping keeps the quota slot) |
| Mode / broker profile mismatch | Use a `testnet`/`paper`/`demo` profile in Paper mode and a `mainnet`/`live` profile in Live mode |
| IBKR port / account rejected | Paper profiles require `DU`/`DF` account IDs and reject live ports (`4001`, `7496`); Live profiles reject `DU`/`DF` and paper ports (`4002`, `7497`) |
| Bybit credentials missing | Select a Broker Vault profile, or set `BYBIT_TESTNET_*` in `.env` and recreate `backend` |
| `Idempotency-Key` conflict (`409`) | Generate a new `Idempotency-Key` when changing deploy parameters |
| Rate limit (`429`) | Default `RATE_LIMIT_DEPLOY_PER_MIN=5` — wait or adjust in `.env` |
| Timed out waiting for Conductor | Start/recreate `conductor`; verify `REDIS_URL` |
| Missing `trading-node` image | Build it: `docker compose -f conductor-core/docker-compose.yml --profile build build trading-node` |

---

## Conductor restart / Node stuck / Ghost rows

- **Conductor restart (Docker runtime):** `conductor_node/reconcile.py` automatically scans labeled containers (`conductor.role=trading-node`) on startup (and retries in the command loop if Docker was temporarily unavailable), rebuilding `NodeRegistry`, probing control ports, and syncing the port allocator.
- **Missing container:** Any command against a container removed outside Conductor returns `410` (`node_gone`), soft-deletes the DB row, and frees the quota slot.
- Inspect live containers: `docker ps -a --filter label=conductor.role=trading-node`

---

## Activity / Trades empty or stale

- Workers stopped → no live positions/orders (check **Workers → Results** for cached last snapshots)
- Old `trading-node` image → rebuild with `--profile build build trading-node` and redeploy workers
- Backend must share `conductor-net` with trading nodes
- Activity polls every ~15s — click **Refresh** or wait for the next cycle

---

## Log stream won’t connect

- `backend` needs `/var/run/docker.sock` mounted (configured in `conductor-core/docker-compose.yml`) to stream `docker logs -f`
- WebSocket stream requires a single-use ticket from `POST /api/v1/auth/ws-ticket` (requires Redis; 30s TTL via `WS_TICKET_TTL_SEC`), then connects to:
  `ws://<host>/api/v1/nodes/{node_id}/logs/stream?ticket=<ws_ticket>` (or `wss://` over TLS)
- In local Vite dev, open the app via Vite so `/api` WebSocket upgrades proxy to `:8000`

---

## Backtest failures

| Symptom | Fix |
|---------|-----|
| `Historical data catalog is missing` | Ensure repo-root `data/catalog` exists and contains Nautilus `ParquetDataCatalog` data (mounted read-only at `/catalog` in `backtest-worker`) |
| `Historical data does not cover the selected range without gaps` / `No historical ... bars` | `trading_node/backtest.py` requires continuous, gap-free coverage over `[start_date, end_date]` — either direct `{instrument_id}-{step}-{aggregation}-LAST-EXTERNAL` bars or continuous `1-MINUTE-LAST-EXTERNAL` bars for on-the-fly higher-timeframe aggregation. Adjust dates to the reported coverage window or import missing candles |
| `Expected one catalog instrument for ...` | Symbol matched 0 or multiple instruments in `data/catalog` — pass the full Nautilus instrument ID (for example `BTCUSDT-LINEAR.BYBIT`) |
| `Trading image is missing` | Build it with `docker compose -f conductor-core/docker-compose.yml --profile build build trading-node` |
| Backtest interrupted / worker restart | `backtest-worker` marks `running` jobs `failed` on startup recovery — re-submit the job; increase `BACKTEST_TIMEOUT_SECONDS` (default `120`) if large ranges time out |
| Missing QuantStats HTML (`report_error`) | At least 2 bars are required to generate the QuantStats HTML tearsheet |

See [Trading modes](trading-modes.md).

---

## Logs (CLI)

```bash
docker logs conductor-backend
docker logs conductor-backtest-worker
docker logs conductor-orchestrator
docker logs conductor-tn-........
```
