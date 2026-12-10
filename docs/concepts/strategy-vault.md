# Strategy vault & presets

Where strategies live, who can see them, how private presets work, and how deploys resolve them.

---

## What is stored (`strategies` & `strategy_access`)

Each vault row is metadata for a runnable Nautilus strategy:

- Slug / name / description
- `module`, `class_name`, `config_class`, `default_config`, `requires_market_data`
- `source_url` + `source_path` → artifact URI (`local://strategies`, `s3://`, `gs://`)
- Ownership: SYSTEM (global) vs user-owned

Access:

| Kind | Visibility |
|------|------------|
| SYSTEM / global (`is_global=true`) | Everyone |
| Owned (`created_by_user_id`) | Owner |
| Shared (`strategy_access`) | Granted users |

Global (`SYSTEM`) seeds include all 8 built-in strategies:

- `running_ping` (`RunningPing`) — smoke test, prints `"running"` every 10s; no market data or orders
- `hello_bars` (`HelloBars`) — logs bars and places one small buy/sell round-trip
- `ema_cross` (`EmaCross`) — long-only fast/slow EMA crossover on bars
- `rsi_cross` (`RsiCross`) — long-only fast/slow RSI crossover on bars
- `ping_bars` (`PingBars`) — logs every received bar; no orders
- `macd_cross` (`MacdCross`) — long-only MACD / signal-line EMA crossover on bars
- `bollinger_reversion` (`BollingerReversion`) — long-only Bollinger Bands mean reversion on bars
- `donchian_breakout` (`DonchianBreakout`) — long-only Donchian Channel (Turtle-style) breakout on bars

---

## Why a vault (not hardcoded catalog)

Early dashboards often hardcode strategy IDs in the API. A vault lets you:

- Register new strategies without shipping a backend release for every file
- Share strategies between users
- Point at remote artifacts (`s3://`, `gs://`) without changing Conductor’s deploy envelope

Conductor still receives a **complete** strategy block on deploy. The vault is resolved **in the API**, not inside Conductor. That keeps the orchestrator free of DB access and auth policy.

---

## Register, share & deploy

1. `GET /api/v1/strategies` — accessible set for the current user (`SYSTEM` + owned + shared via `strategy_access`).
2. `POST /api/v1/strategies` — register from `filename` under `strategies/` or explicit `source_url` + `source_path`. `ADMIN` → `SYSTEM` (global); `USER` → owned.
3. `POST /api/v1/strategies/{slug}/access` `{ "username": "..." }` — owner shares a non-global strategy with another user.
4. `POST /api/v1/nodes { strategy_id, config?, broker_profile_id?, mode? }` — API loads the vault row, merges config overrides, validates parameters (`app/services/strategy_config.py`), decrypts broker credentials (or uses `.env` Bybit fallback), and enqueues Conductor `deploy`.

Artifact materialization for non-local sources happens on the Conductor side into `data/nodes/{node_id}/artifacts` when needed (`shared/artifacts/`). Backtests (`POST /api/v1/backtests`) resolve the same Strategy Vault, currently supporting strategies under `local://strategies`.

---

## Private Strategy Presets (`/api/v1/strategy-presets`)

Users can save reusable parameter configurations per accessible strategy in `strategy_presets` (unique on `(user_id, strategy_id, name)`):

| Method | Path | Purpose |
|--------|------|---------|
| `GET` | `/api/v1/strategy-presets` | List current user's presets for accessible strategies |
| `POST` | `/api/v1/strategy-presets` | Merge with strategy defaults, validate via `validate_strategy_config`, and create preset |
| `PUT` | `/api/v1/strategy-presets/{preset_id}` | Update owned preset name/config |
| `DELETE` | `/api/v1/strategy-presets/{preset_id}` | Delete owned preset |

Presets are **private to the owning account** (managed in **Settings → Strategies** at `/settings/strategies` and selectable in the Deploy/Backtest `DeploymentConfig` picker). Launching a worker or backtest copies the resolved configuration into `trading_nodes.strategy_config` / `bootstrap.json` (or `backtest_jobs.config`) — **editing or deleting a preset never affects existing or running deployments**.

---

## Not in scope (yet)

- Zip/folder upload UI
- Immutable version tags per revision
- Marketplace / discovery beyond share grants

See [Vision](../vision.md) and [Status & roadmap](../status-and-roadmap.md).
