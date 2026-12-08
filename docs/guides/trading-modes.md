# Trading modes (Live / Paper / Backtest)

The header **Paper / Live** switcher on the **Deploy** view controls worker deployment requests (`POST /api/v1/nodes`), while **Backtests** (`/backtests`) runs isolated historical simulations (`POST /api/v1/backtests`).

| Mode | Broker routing | Current behavior |
|------|----------------|------------------|
| **Live** | Binance mainnet/live, Bybit mainnet, or IBKR live account | Deploys a persistent trading node using the selected live broker profile |
| **Paper** | Binance testnet/demo/paper, Bybit testnet/demo/paper, or IBKR paper account | Deploys a persistent node against the broker's paper/testnet environment |
| **Backtest** | No broker credentials required | Queues a historical job for `backtest-worker` using `data/catalog` |

---

## Broker profiles (Broker Vault)

Manage profiles in **Settings → Broker Vault** (`/settings/brokers`) or via `/api/v1/brokers`. Credentials are encrypted at rest with `BROKER_VAULT_KEY` (Fernet) and masked in all API responses. Set a persistent valid Fernet key in production and retain it across restarts so saved profiles remain decryptable. Profiles and backtest jobs are strictly scoped to their owner.

Deploy requests to `POST /api/v1/nodes` carry `mode` (`live` or `paper`) and `broker_profile_id` (and support `Idempotency-Key` headers). The API rejects live profiles in Paper mode and testnet/paper/demo profiles in Live mode. Legacy deployments without `broker_profile_id` fall back to server `.env` Bybit credentials with the same mode checks.

### Supported adapters

- **Binance (`binance`):**
  - Environments: `testnet`, `paper`, `demo`, `mainnet`, `live` (Paper mode routes `demo` → `demo` and `testnet`/`paper` → `testnet`; Live routes `live`/`mainnet` → `mainnet`).
  - Credentials: `api_key`, `api_secret`.
  - Metadata: optional `account_type` (`usdt_futures` default, `spot`, `margin`, `isolated_margin`, `coin_futures`), `instrument_ids` (for example `BTCUSDT-PERP.BINANCE` or `BTCUSDT.BINANCE`), `load_all_instruments`, and `us` (Binance.US flag).
- **Bybit (`bybit`):**
  - Environments: `testnet`, `paper`, `demo`, `mainnet`.
  - Credentials: `api_key`, `api_secret`.
  - Metadata: `product_types` (`linear`, `spot`, `inverse`, `option`), `instrument_ids` (for example `BTCUSDT-LINEAR.BYBIT`), `load_all_instruments`.
- **Interactive Brokers (`interactive_brokers`):**
  - Environments: `paper`, `live`.
  - Credentials: `account_id`, `ibg_host`, `ibg_port`, `ibg_client_id`.
  - Metadata: `load_contracts` (`secType`, `symbol`, `exchange`, `currency`), optional `use_regular_trading_hours`, `instrument_id`.
  - Paper profiles require a `DU` or `DF` account prefix and reject standard live ports (`4001`, `7496`). Live profiles reject `DU`/`DF` accounts and paper ports (`4002`, `7497`). Both the API and `trading_node/brokers/interactive_brokers.py` enforce these checks. Automatic Gateway sidecar provisioning remains follow-on work.

For strategies with `requires_market_data=true` on Binance or Bybit, `instrument_id` must use the matching venue suffix (`.BINANCE` or `.BYBIT`) and appear in the profile's `instrument_ids` (unless `load_all_instruments` is enabled).

---

## Backtest jobs & QuantStats reports

Submit jobs from `/backtests` or `POST /api/v1/backtests` with `strategy_id`, `symbol`, `timeframe`, `start_date`, `end_date`, `initial_balance`, and `config`.

The `backtest-worker` Compose service consumes `queued` jobs (using a PostgreSQL advisory lock), marks them `running`, and starts an isolated `trading-node` container (`network_mode="none"`, read-only rootfs and `/catalog` mount) running `trading_node/backtest.py`. On completion, it persists `result_summary` and a full `BacktestReport` (`quantstats_html`, `metrics`, `equity_curve`, `trades`, `fills`). If `backtest-worker` restarts while a job is running, interrupted runs are marked `failed` so you can submit a fresh run.

### Catalog & on-the-fly `1m` aggregation

Import native Nautilus instrument definitions and close-timestamped bars into `data/catalog` before running backtests. In `trading_node/backtest.py`:

1. It first looks for direct catalog bars matching `{instrument_id}-{step}-{aggregation}-LAST-EXTERNAL`.
2. If direct bars are absent and the requested timeframe is larger than `1m` (`5m`, `15m`, `30m`, `1h`, `4h`, `1d`), it loads `1-MINUTE-LAST-EXTERNAL` bars from the catalog and aggregates them on the fly via Nautilus composite bar type `{instrument_id}-{step}-{aggregation}-LAST-INTERNAL@1-MINUTE-EXTERNAL`.
3. In both cases, the entire requested range (from the open of the first complete candle through the close of the last complete candle) must have continuous, gap-free coverage — missing candles fail explicitly rather than silently shortening the run.

Currently supported: bundled `local://strategies` strategies, unambiguous catalog instruments, and positive `<N>(m|h|d)` timeframes (for example `1m`, `5m`, `15m`, `30m`, `1h`, `4h`, `1d`).

### Reports & exports

- **API:** `GET /api/v1/backtests/{id}/report` returns the job metadata alongside `quantstats_html` (sanitized HTML with `<script>` tags stripped; requires at least 2 bars), `metrics`, `equity_curve` (mark-to-market bar ticks `balance + unrealized_pnl`), `trades`, and `fills`.
- **UI (`/backtests/:id`):** renders summary stat cards, embeds the QuantStats tearsheet in a sandboxed iframe, and provides **Download HTML** (`*_quantstats.html`) and **Export Trades CSV** (`*_trades.csv`) buttons.

Build the backend and trading image, then start the worker:

```bash
docker compose -f conductor-core/docker-compose.yml --profile build build backend trading-node
docker compose -f conductor-core/docker-compose.yml up -d backtest-worker
```

---

## See also

- [Dashboard UI](dashboard.md)
- [First deploy](../getting-started/first-deploy.md)
- [Broker credentials](../concepts/broker-credentials.md)
