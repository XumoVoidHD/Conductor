# Phase 5: Access + Refresh Token Auth & Tailscale Serve HTTPS

## What is happening in this phase
1. Replace the single 30-minute `localStorage` JWT with **short-lived in-memory Access JWTs (10–15 min)** paired with **long-lived Refresh Tokens (7–14 days)** stored in an `HttpOnly`, `Secure`, `SameSite=Lax` cookie and persisted (hashed) in Postgres/Redis.
2. Add `POST /api/v1/auth/refresh` (with token rotation + reuse detection) and `POST /api/v1/auth/logout` (server-side revocation + cookie deletion).
3. Put the app behind **`tailscale serve` HTTPS** (`https://monolith.tail934291.ts.net`) so `Secure` cookies and `wss://` WebSockets work natively on the private tailnet.

---

## Why
- **XSS & revocation exposure today:** [frontend/src/lib/auth-context.tsx](../frontend/src/lib/auth-context.tsx) stores the JWT in `localStorage`, and [backend/app/api/v1/auth.py](../backend/app/api/v1/auth.py) has no `/refresh` or `/logout` revocation. Any XSS script could steal the token, and logging out doesn't invalidate an existing JWT.
- **Why `tailscale serve` matters for `HttpOnly` + `Secure` cookies:** Browsers ignore `Secure` cookies over plain `http://100.65.166.61:5500` or `http://monolith:5500`. Serving `127.0.0.1:5500` through `tailscale serve --bg 5500` gives automatic Tailscale HTTPS on the same origin as the `/api/` Nginx proxy.

---

## Rough idea of how
1. **Enable Tailscale Serve HTTPS:**
   - Bind `frontend` in [conductor-core/docker-compose.yml](../conductor-core/docker-compose.yml) to `127.0.0.1:5500:5500`.
   - Run `tailscale serve --bg 5500` on `monolith` so `https://monolith.tail934291.ts.net` terminates TLS and proxies to Nginx on `127.0.0.1:5500` (which forwards `X-Forwarded-Proto` to `backend:8000`).
   - Update `CORS_ORIGINS` / config with a `cookie_secure: bool = True` toggle (overridable in local `http://localhost` dev if needed).
2. **Backend refresh token model & endpoints:**
   - Add a `refresh_tokens` table via Alembic (`id`, `user_id`, `token_hash` [SHA-256], `family_id`, `expires_at`, `revoked_at`, `created_at`, `replaced_by_id`) — or store active sessions in Postgres with Redis cache/blacklist.
   - Lower `ACCESS_TOKEN_EXPIRE_MINUTES` default in [backend/app/core/config.py](../backend/app/core/config.py) from `30` to `15`.
   - **`POST /api/v1/auth/login`:** Returns `{ access_token, token_type, user }` in JSON **and** sets `Set-Cookie: conductor_refresh=<raw_token>; HttpOnly; Secure; SameSite=Lax; Path=/api/v1/auth; Max-Age=...`.
   - **`POST /api/v1/auth/refresh`:** Reads `conductor_refresh` cookie, hashes it, verifies not expired/revoked (if an already-rotated token is reused, revokes the whole token family), rotates a new refresh token + cookie, and issues a fresh Access JWT.
   - **`POST /api/v1/auth/logout`:** Revokes the current refresh token in Postgres (`revoked_at = now()`) and clears the cookie.
3. **Frontend in-memory token + silent refresh:**
   - Remove `TOKEN_KEY` from `localStorage` in [frontend/src/lib/auth-context.tsx](../frontend/src/lib/auth-context.tsx) and [frontend/src/lib/api.ts](../frontend/src/lib/api.ts); keep `accessToken` in React memory/ref only.
   - On app startup (`AuthProvider` mount), call `POST /api/v1/auth/refresh` (`credentials: "include"`) to restore the session silently from the `HttpOnly` cookie, then fetch `/api/v1/auth/me`.
   - In `api()`, if a request returns `401`, trigger a single shared in-flight `/auth/refresh` call and retry the request once with the new Access JWT before falling back to logout.

---

## How to verify
- Open `https://monolith.tail934291.ts.net`, log in, check DevTools → Application → Local Storage (no JWT present) and Cookies (`conductor_refresh` has `HttpOnly`, `Secure`, `SameSite=Lax`).
- Reload the page and confirm the session stays signed in via `/api/v1/auth/refresh`.
- Call `POST /api/v1/auth/logout`, then try `POST /api/v1/auth/refresh` again and confirm `401 Unauthorized`.
- Replay an old rotated refresh cookie and verify the entire session family is revoked (`401`).
