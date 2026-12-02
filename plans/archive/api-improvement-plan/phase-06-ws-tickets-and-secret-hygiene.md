# Phase 6: WebSocket Tickets, Role Guards & Secret Hygiene

## What is happening in this phase
1. Replace `?token=<jwt>` on WebSocket log URLs with short-lived, single-use Redis-backed tickets (`POST /api/v1/auth/ws-ticket`).
2. Enforce a strong `SECRET_KEY` outside local development and add a reusable `require_admin` dependency.
3. Stop passing broker API secrets via container environment variables (`CONDUCTOR_BOOTSTRAP_JSON`).

---

## Why
- **JWT in WebSocket query string:** [frontend/src/components/LogDialog.tsx](../frontend/src/components/LogDialog.tsx) connects to `/api/v1/dashboard/nodes/{node_id}/logs/stream?token=<jwt>` ([backend/app/api/v1/logs.py](../backend/app/api/v1/logs.py)). Query strings can appear in proxy/Nginx logs and browser tooling.
- **Weak default `SECRET_KEY`:** [backend/app/core/config.py](../backend/app/core/config.py) defaults `SECRET_KEY` to `"change-me-in-production"`. Production boots should fail fast if left unchanged.
- **Inline role checks:** Admin checks currently live inline in service methods instead of reusable route dependencies.
- **Secrets in container env vars:** [conductor_node/docker_runtime.py](../conductor_node/docker_runtime.py) passes the entire `bootstrap.json` (including Bybit API keys/secrets) in `CONDUCTOR_BOOTSTRAP_JSON`, exposing credentials to `docker inspect`.

---

## Rough idea of how
1. **Single-use WebSocket tickets:**
   - Add `POST /api/v1/auth/ws-ticket` (protected by `get_current_user` Bearer JWT, accepting `{ "node_id": "tn-..." }`).
   - Verify the user owns `node_id`, generate `secrets.token_urlsafe(32)`, store `SET ws:ticket:<ticket> <user_id>:<node_id> EX 30` in Redis, and return `{ "ticket": "...", "expires_in": 30 }`.
   - Update [backend/app/api/v1/logs.py](../backend/app/api/v1/logs.py) and [frontend/src/components/LogDialog.tsx](../frontend/src/components/LogDialog.tsx) to request a ticket first and connect with `?ticket=...`, consuming it atomically with `GETDEL` in Redis.
2. **Startup `SECRET_KEY` guard:**
   - In `main.py` lifespan (or `Settings` validator), abort startup if `environment != "development"` and `secret_key == "change-me-in-production"` (or `< 32` characters).
3. **`require_admin` dependency:**
   - Add `require_admin` in [backend/app/core/deps.py](../backend/app/core/deps.py) returning `403 Forbidden` when `current_user.role != UserRole.ADMIN`.
4. **Remove `CONDUCTOR_BOOTSTRAP_JSON` env var:**
   - Drop `CONDUCTOR_BOOTSTRAP_JSON` from [conductor_node/docker_runtime.py](../conductor_node/docker_runtime.py) so trading-node containers read `/app/data/nodes/<node_id>/bootstrap.json` exclusively from the read-only `conductor-nodes` volume mount.

---

## How to verify
- Request a WS ticket via `POST /api/v1/auth/ws-ticket`, open the WebSocket log stream once (succeeds), and verify replaying the same `?ticket=...` fails with close code `4401`.
- Inspect a deployed trading-node container with `docker inspect` and verify no API keys/secrets appear in `Config.Env`.
- Boot backend with `ENVIRONMENT=production` and default `SECRET_KEY` and confirm it refuses to start.
