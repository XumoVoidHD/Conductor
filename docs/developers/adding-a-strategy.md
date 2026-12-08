# Adding a strategy

Strategies live in the **strategy vault** (`strategies` table + Python artifact on local disk, S3, or GCS), not hard-coded in the API. See [Strategy vault](../concepts/strategy-vault.md).

---

## Built-in strategies

Five global strategies are seeded in `backend/app/catalog/strategies.py` (migrations `002_create_strategies`, `008_strategy_presets`, `009_ping_bars`):

| Slug | Class | Market data | Purpose |
|------|-------|-------------|---------|
| `running_ping` | `RunningPing` | No | Heartbeat log every 10s; no orders |
| `hello_bars` | `HelloBars` | Yes | Subscribes to bars and places one BUY/close round-trip |
| `ema_cross` | `EmaCross` | Yes | Long-only fast/slow EMA crossover (`fast_ema_period < slow_ema_period`) |
| `rsi_cross` | `RsiCross` | Yes | Long-only fast/slow RSI crossover (`fast_rsi_period < slow_rsi_period`) |
| `ping_bars` | `PingBars` | Yes | Logs every received bar; never submits orders or takes `trade_size` |

---

## What a strategy needs

1. **Slug / id** — file stem (valid Python identifier, used as `strategy_id` on deploy)
2. **Source** — Python module under `strategies.*` (`trading_node/runtime.py` and `trading_node/backtest.py` require `strategies.<slug>`) containing a `Strategy` subclass and matching `<Name>Config(StrategyConfig, frozen=True)`
3. **Access** — `SYSTEM`/global (`ADMIN` registration) or user-owned + optional shared grants
4. **Runtime assumptions** — Nautilus Trader `Strategy` compatible with `trading_node/runtime.py` bootstrap and (if backtested) `trading_node/backtest.py`

On registration, `backend/app/services/strategy_discovery.py` inspects the artifact via AST/import to extract `class_name`, `config_class`, `default_config`, and `requires_market_data`.

---

## Register and share (API)

Register from local `strategies/` shorthand or explicit URI (`local://strategies`, `s3://...`, `gs://...`):

```json
POST /api/v1/strategies
{ "filename": "my_strategy.py" }
```

Or with explicit artifact parts:

```json
POST /api/v1/strategies
{ "source_url": "s3://my-bucket", "source_path": "users/alice/my_strategy.py" }
```

Share a user-owned strategy if needed:

```json
POST /api/v1/strategies/{slug}/access
{ "username": "bob" }
```

---

## Deploy (API)

```json
POST /api/v1/nodes
{
  "strategy_id": "<slug>",
  "broker_profile_id": "<uuid>",
  "mode": "paper",
  "config": {
    "instrument_id": "BTCUSDT-LINEAR.BYBIT",
    "bar_type": "BTCUSDT-LINEAR.BYBIT-1-MINUTE-LAST-EXTERNAL",
    "trade_size": "0.001"
  }
}
```

- `mode` is `"paper"` or `"live"` (`"backtest"` jobs run through `POST /api/v1/backtests`; see [Trading modes](../guides/trading-modes.md)).
- `broker_profile_id` selects a saved encrypted profile from `/api/v1/brokers` (omitting it falls back to server `.env` Bybit credentials when configured).
- Conductor launches a `trading-node` container with materialized strategy artifacts, injects resolved broker configuration, allocates a control port, and persists the row in `trading_nodes`.

---

## Config, UI editor, and composite bars

- `config` is strategy-specific JSON validated in `backend/app/services/strategy_config.py` and coerced in `trading_node/runtime.py` (`instrument_id` → `InstrumentId`, `bar_type` → `BarType`, `trade_size` → `Decimal`). Keep secrets out of `config` — use the Broker Vault (`/api/v1/brokers`).
- On the frontend, `StrategyConfigEditor` (`frontend/src/components/StrategyConfigEditor.tsx`) builds inputs from `strategy.default_config` and `requires_market_data`, using `requiresTradeSize()` in `frontend/src/lib/strategy-config.ts` to require `trade_size` for trading strategies while exempting `ping_bars`.
- **Composite bar types:** For on-the-fly timeframe aggregation from 1-minute data, Nautilus supports composite `BarType` strings such as `BTCUSDT-LINEAR.BYBIT-5-MINUTE-LAST-INTERNAL@1-MINUTE-EXTERNAL`. In `trading_node/backtest.py`, requesting a timeframe > `1m` when only `1-MINUTE-LAST-EXTERNAL` bars exist in `data/catalog` automatically injects this composite `...-INTERNAL@1-MINUTE-EXTERNAL` `bar_type` so Nautilus aggregates higher-timeframe bars internally.

---

## Testing

1. Register and deploy via [Bruno](../guides/bruno.md) (`POST /api/v1/strategies`, `POST /api/v1/nodes`)
2. Confirm `GET /api/v1/nodes` quota + `GET /api/v1/traders` summary / `GET /api/v1/nodes/{node_id}/results`
3. Verify `run` / `halt` / `reset` / `stop` / `delete` lifecycle
4. Add unit coverage under `trading_node/tests/` or `backend/tests/`

---

## Log-only bar example (`ping_bars`)

`ping_bars` (`PingBars`) subscribes to the configured `bar_type` and logs each complete bar received by `on_bar`. It never submits orders or closes positions. Its only strategy-specific settings are `instrument_id` and `bar_type`; there are no `trade_size`, `buy_after_bars`, or `sell_after_bars` settings. Unlike `running_ping`, it requires a working market-data connection. It is seeded in the global catalog via migration `009_ping_bars` and requires a compatible broker profile (or `.env` Bybit fallback) when deployed.
