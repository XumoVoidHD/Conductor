# Adding a strategy

Strategies live in the **strategy vault** (`strategies` table + Python artifact on local disk, S3, or GCS), not hard-coded in the API. See [Strategy vault](../concepts/strategy-vault.md).

---

## Built-in strategies

Eight global strategies are seeded in `backend/app/catalog/strategies.py` (migrations `002_create_strategies`, `008_strategy_presets`, `009_ping_bars`, `016_standard_strategies`):

| Slug | Class | Market data | Purpose |
|------|-------|-------------|---------|
| `running_ping` | `RunningPing` | No | Heartbeat log every 10s; no orders |
| `hello_bars` | `HelloBars` | Yes | Subscribes to bars and places one BUY/close round-trip |
| `ema_cross` | `EmaCross` | Yes | Long-only fast/slow EMA crossover (`fast_ema_period < slow_ema_period`) |
| `rsi_cross` | `RsiCross` | Yes | Long-only fast/slow RSI crossover (`fast_rsi_period < slow_rsi_period`) |
| `ping_bars` | `PingBars` | Yes | Logs every received bar; never submits orders or takes `trade_size` |
| `macd_cross` | `MacdCross` | Yes | Long-only MACD / signal-line EMA crossover (`fast_period < slow_period`) |
| `bollinger_reversion` | `BollingerReversion` | Yes | Long-only Bollinger Bands mean reversion (`bb_period`, `bb_std`, `exit_at_upper`) |
| `donchian_breakout` | `DonchianBreakout` | Yes | Long-only Donchian Channel breakout (`exit_period <= entry_period`) |

---

## What a strategy needs

1. **Slug / id** — file stem (valid Python identifier, used as `strategy_id` on deploy)
2. **Source** — Python module under `strategies.*` (`trading_node/runtime.py` and `trading_node/backtest.py` require `strategies.<slug>`) containing a `Strategy` subclass and matching `<Name>Config(StrategyConfig, frozen=True)`
3. **Access** — `SYSTEM`/global (`ADMIN` registration) or user-owned + optional shared grants
4. **Runtime assumptions** — Nautilus Trader `Strategy` compatible with `trading_node/runtime.py` bootstrap and (if backtested) `trading_node/backtest.py`

On registration, `backend/app/services/strategy_discovery.py` reads the artifact using AST only to extract `class_name`, `config_class`, `default_config`, `config_schema`, and `requires_market_data`. Discovery never imports or executes the strategy module.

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

- `config` is strategy-specific JSON validated in `backend/app/services/strategy_config.py` and decoded in `trading_node/runtime.py` by the actual config class (`NautilusConfig.parse`). Custom field names and typed nested values use the same decoder as built-ins; there are no name-based casts. Keep secrets out of `config` — use the Broker Vault (`/api/v1/brokers`).
- `StrategyConfigEditor` builds fields from the persisted `config_schema` returned by the strategy API. Field names, types, required status, choices, constraints, and defaults come from the strategy config class. There is no strategy-name exception or inference from `requires_market_data`.
- Schema defaults are merged first, registered application defaults second, and preset/run overrides last. `false`, `0`, `""`, and explicit nullable `null` values are preserved. Preset saves, live/paper deployments, and backtest submissions use the same backend merge and validation path. Existing period-order rules and broker compatibility checks remain enforced.
- Supported source declarations include strings, booleans, integers, floats, `Decimal`, `InstrumentId`, `BarType`, common positive numeric aliases, optional/union types, scalar `Literal` choices, typed lists/mappings, and `Annotated[..., Meta(...)]` numeric/length/pattern constraints. Same-file config inheritance follows Python C3 order. Config-class selection follows the strategy constructor annotation when supplied, then the matching class convention. Common import aliases and local type aliases are resolved statically. Framework-managed `StrategyConfig` options are not automatically exposed; explicitly describe additional user-configurable inherited options if needed.
- Required fields without defaults are retained in the schema. Optional fields whose default expression cannot safely be evaluated are marked `runtimeDefault`; omit them to let the trading runtime supply their default.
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


## Configuration schemas and existing registrations

For example, any custom read-only subscriber can declare:

```python
class ObserverConfig(StrategyConfig, frozen=True):
    instrument_id: InstrumentId
    bar_type: BarType
    label: str = ""
```

Its form has exactly those fields, with the first two required. A trader declaring `quantity: Decimal` gets a required `quantity` field; Conductor never invents `trade_size`.

Migration `012_strategy_config_schema` backfills source-derived schemas for the built-in local artifacts. Refresh other registrations explicitly after migration, or whenever their config class changes:

```sh
# Inside the backend container/environment:
python -m app.services.refresh_strategy_schemas
python -m app.services.refresh_strategy_schemas --slug my_strategy
```

The first command refreshes registrations lacking schemas. The second refreshes one selected strategy. This reads local/S3/GCS artifacts without executing them. It preserves declared application defaults, removes registration defaults for fields no longer declared, and never rewrites saved presets or deployed configuration snapshots. Legacy presets containing removed fields must be edited explicitly; the UI offers removal of obsolete fields. A missing schema blocks new saves/runs with `config_schema_unavailable` until refresh succeeds. Existing running workers continue unchanged.

If a base config or field type cannot be resolved statically, discovery fails with an actionable message. Supply a literal descriptor in the artifact rather than relying on guessed fields:

```python
CONDUCTOR_CONFIG_SCHEMA = {
    "version": 1,
    "type": "object",
    "properties": {
        "quantity": {"type": "string", "format": "decimal"},
        "enabled": {"type": "boolean", "default": False},
    },
    "required": ["quantity"],
    "additionalProperties": False,
}
```

The descriptor must cover the actual user-configurable fields, including inherited fields. It is checked for supported types, constraints, and valid defaults before registration. Arbitrary runtime constructor invariants still belong in the strategy itself; Conductor does not execute a strategy constructor during metadata discovery.

Regression commands: `python -m pytest backend/tests` against a disposable test database, and `cd frontend && npm run test:config && npm run build`.
