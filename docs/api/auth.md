# Auth & Health API

Auth routes live under `/api/v1/auth`. Health probes are mounted at both root (`/health*`) and `/api/v1/health*`.

All JSON errors follow the standard error envelope:

```json
{
  "detail": "Error message.",
  "code": "error_code",
  "meta": {}
}
```

---

## Register

`POST /api/v1/auth/register` — **201 Created** (no auth; rate-limited by client IP).

```json
{
  "username": "vedansh",
  "email": "vedansh@example.com",
  "password": "Password@123"
}
```

- Hashes `password` with Argon2 (`pwd_context` supporting `argon2` and `bcrypt`).
- Trims `username` and lowercases/trims `email`.
- Defaults: `role` = `"USER"`, `trading_nodes` quota = `2`, `is_active` = `true`.

Returns `UserResponse`:

```json
{
  "id": "550e8400-e29b-41d4-a716-446655440000",
  "username": "vedansh",
  "email": "vedansh@example.com",
  "role": "USER",
  "trading_nodes": 2,
  "is_active": true,
  "created_at": "2026-01-01T00:00:00Z",
  "updated_at": "2026-01-01T00:00:00Z"
}
```

| Status | Code | Condition |
|--------|------|-----------|
| `409` | `conflict` | Username or email already exists |
| `422` | `validation_error` | Missing/invalid request field |
| `429` | `rate_limited` | Auth rate limit exceeded (`Retry-After` header set) |

---

## Login

`POST /api/v1/auth/login` — **200 OK** (no auth; rate-limited per IP + username).

```json
{
  "username": "vedansh",
  "password": "Password@123"
}
```

Returns `TokenResponse` (short-lived JWT held in memory by the client) and sets a rotating refresh cookie:

```json
{
  "access_token": "<jwt>",
  "token_type": "bearer",
  "user": {
    "id": "550e8400-e29b-41d4-a716-446655440000",
    "username": "vedansh",
    "email": "vedansh@example.com",
    "role": "USER",
    "trading_nodes": 2,
    "is_active": true,
    "created_at": "2026-01-01T00:00:00Z",
    "updated_at": "2026-01-01T00:00:00Z"
  }
}
```

- **Access token**: signed with `JWT_ALGORITHM` (`HS256`), expiring in `ACCESS_TOKEN_EXPIRE_MINUTES` (default **15** minutes). Claims include `sub` (user UUID), `exp`, `username`, and `role`. Send on protected routes as `Authorization: Bearer <token>`. Conductor commands stamp `user_id` from the authenticated `username`.
- **Refresh cookie**: sets `conductor_refresh` (`REFRESH_COOKIE_NAME`) with `HttpOnly`, `Secure` (`COOKIE_SECURE`, default `true`), `SameSite=Lax` (`COOKIE_SAMESITE`, default `"lax"`), `Path=/api/v1/auth`, and `Max-Age` = `REFRESH_TOKEN_EXPIRE_DAYS * 86400` (default **14** days). Stored in Postgres (`refresh_tokens`) as a SHA-256 hex digest with a rotation `family_id`.
- **Audit**: records `auth.login` (`success` or `failure`).

| Status | Code | Condition |
|--------|------|-----------|
| `401` | `unauthorized` | Invalid username/password or inactive user |
| `429` | `rate_limited` | Auth rate limit exceeded (`Retry-After` header set) |

---

## Refresh access token

`POST /api/v1/auth/refresh` — **200 OK** (no Bearer header; reads the `conductor_refresh` cookie).

Validates and rotates the refresh cookie under a family lock:

- Returns a fresh `TokenResponse` (new short-lived access JWT + `user`) and sets a newly rotated `conductor_refresh` cookie in the same `family_id`.
- **Reuse detection**: if a previously rotated or revoked refresh token is presented, the entire token `family_id` is revoked immediately.
- Any `401` response clears the `conductor_refresh` cookie.

| Status | Code | Condition |
|--------|------|-----------|
| `401` | `invalid_refresh_token` | Missing, unknown, expired, or inactive-user refresh token |
| `401` | `refresh_token_reused` | Previously rotated/revoked token reused; token family revoked |

---

## Logout

`POST /api/v1/auth/logout` — **200 OK** (reads `conductor_refresh` cookie if present).

Idempotently revokes the refresh token's `family_id` in Postgres and clears the `conductor_refresh` cookie (`Path=/api/v1/auth`).

```json
{
  "detail": "Logged out."
}
```

---

## Current user

`GET /api/v1/auth/me` — **200 OK** (requires `Authorization: Bearer <token>`).

Returns `UserResponse` for the authenticated active user. Returns `401` (`code: "unauthorized"`, `WWW-Authenticate: Bearer`) if the Bearer token is missing, invalid, expired, or belongs to an inactive user.

---

## WebSocket ticket

`POST /api/v1/auth/ws-ticket` — **201 Created** (requires `Authorization: Bearer <token>`).

Issues a single-use, short-lived Redis ticket scoped to one trading node so browsers can open `WS /api/v1/nodes/{node_id}/logs/stream?ticket=<ws_ticket>` without exposing a JWT in query strings.

```json
{
  "node_id": "tn-abc123"
}
```

Returns `WsTicketResponse` (`WS_TICKET_TTL_SEC`, default **30** seconds):

```json
{
  "ticket": "<ws_ticket>",
  "expires_in": 30
}
```

Tickets are bound to `(user_id, node_id)` in Redis (`ws:ticket:<ticket>`) and atomically consumed via `GETDEL` on WebSocket connect.

| Status | Code | Condition |
|--------|------|-----------|
| `401` | `unauthorized` | Missing or invalid Bearer token |
| `404` | `not_found` | Node not found for the authenticated user |
| `503` | `service_unavailable` | Redis unavailable |

---

## Auth rate limiting

Fixed-window Redis rate limiting applies when `RATE_LIMIT_ENABLED=true` (default):

| Variable | Default | Scope |
|----------|---------|-------|
| `RATE_LIMIT_AUTH_PER_MIN` | `10` | Requests per 60s window for register (`<client_ip>`) and login (`<client_ip>:<username_lower>`) |
| `TRUSTED_PROXY_IPS` | `127.0.0.1,::1,172.16.0.0/12,10.0.0.0/8` | Trusted proxies allowed to supply `X-Forwarded-For` |

- Exceeding the limit returns `429` with `code: "rate_limited"` and a `Retry-After` header.
- Rate-limit checks fail open if Redis returns an error.

---

## Health

Health routes require no authentication and are served both at root and under `/api/v1`:

| Method | Paths | Purpose | Responses |
|--------|-------|---------|-----------|
| `GET` | `/health`, `/api/v1/health` | Liveness check (legacy path) | `200`: `{"status": "ok"}` |
| `GET` | `/health/live`, `/api/v1/health/live` | Process liveness check | `200`: `{"status": "ok"}` |
| `GET` | `/health/ready`, `/api/v1/health/ready` | Postgres (`SELECT 1`) + Redis (`PING`) readiness | `200`: `{"status": "ok", "checks": {"postgres": "ok", "redis": "ok"}}`<br>`503`: `{"status": "degraded", "checks": {...}}` |

---

## See also

- [Dashboard & control API](dashboard.md)
- [Environment variables](../getting-started/environment.md)
