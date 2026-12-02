# Phase 5: Auth Hardening, WebSocket Tickets & Secret Hygiene

## What is happening in this phase
Tighten authentication, authorization, and secret handling across the API and container spawner.

---

## Why
1. **JWT in WebSocket URL query string:** [frontend/src/components/LogDialog.tsx](../frontend/src/components/LogDialog.tsx) sends `?token=<jwt>` to `/api/v1/dashboard/nodes/{node_id}/logs/stream` ([backend/app/api/v1/logs.py](../backend/app/api/v1/logs.py)). Query strings are routinely logged in plain text by Nginx, proxies, and browser history.
2. **Weak default `SECRET_KEY`:** [backend/app/core/config.py](../backend/app/core/config.py) defaults `SECRET_KEY` to `"change-me-in-production"`. If someone deploys with `ENVIRONMENT=production` and forgets `.env`, tokens are signed with a publicly known string.
3. **Ad-hoc role checks:** Admin checks currently live inline in service logic (`self._user.role == UserRole.ADMIN`) instead of reusable FastAPI dependencies (`require_admin`).
4. **Secrets in container env vars:** [conductor_node/docker_runtime.py](../conductor_node/docker_runtime.py) passes the entire `bootstrap.json` (including Bybit API keys/secrets) in `CONDUCTOR_BOOTSTRAP_JSON`, exposing credentials via `docker inspect`.

---

## Rough idea of how
1. **Short-lived WebSocket tickets:**
   - Add `POST /api/v1/auth/ws-ticket` (authenticated via normal `Authorization: Bearer` header).
   - It generates a random opaque `ticket` stored in Redis (`SET ws:ticket:<ticket> <user_id>:<node_id> EX 30`).
   - Update `logs.py` and `LogDialog.tsx` to exchange for a 30-second single-use ticket (`GETDEL` in Redis) instead of putting the long-lived JWT in the WebSocket URL.
2. **Enforce `SECRET_KEY` outside dev:**
   - In `config.py` / `main.py` lifespan, refuse startup if `environment != "development"` and `secret_key == "change-me-in-production"` (or `< 32` chars).
3. **Reusable `require_admin` dependency & auth routes:**
   - Add `require_admin` in [backend/app/core/deps.py](../backend/app/core/deps.py) returning `403 Forbidden` for non-admin users (for upcoming admin endpoints like quota updates or user management).
   - Add `POST /api/v1/auth/logout` or refresh-token / token revocation support if session invalidation is needed.
4. **Remove `CONDUCTOR_BOOTSTRAP_JSON` env var:**
   - Rely exclusively on the read-only mounted `/app/data/nodes/<node_id>/bootstrap.json` file (already mounted via `conductor-nodes` volume in [conductor_node/docker_runtime.py](../conductor_node/docker_runtime.py)).

---

## How to verify
- Test `POST /api/v1/auth/ws-ticket`, connect to the log WebSocket once (succeeds), and verify reusing the same ticket fails with `4401`.
- Confirm `docker inspect conductor-<node_id>` no longer contains API keys/secrets in `Env`.
- Confirm backend fails fast on startup if `ENVIRONMENT=production` with default `SECRET_KEY`.
