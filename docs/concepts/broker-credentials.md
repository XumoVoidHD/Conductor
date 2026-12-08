# Broker credentials

How per-user broker secrets are stored, validated, and passed to trading nodes.

---

## Private Broker Vault (`/api/v1/brokers`)

Separate from the **strategy vault**, each user stores encrypted connection profiles in Postgres (`broker_profiles`), managed via `/api/v1/brokers` (`GET`, `POST`, `GET /{profile_id}`, `PUT /{profile_id}`, `DELETE /{profile_id}`) or **Settings → Broker Vault** (`/settings/brokers`):

- **Encryption at rest**: credentials are encrypted using Fernet (`backend/app/core/crypto.py`) with `BROKER_VAULT_KEY`. Outside `development`/`dev`/`test`/`testing`, `BROKER_VAULT_KEY` is mandatory at startup.
- **Masked reads**: `GET` and `POST`/`PUT` responses return `masked_credentials` (only trailing 4 characters shown, e.g. `****1234`, or `****` for short values). Full secrets are never returned after save and never shared across users.
- **Opaque deploy payload**: On `POST /api/v1/nodes` with `broker_profile_id`, the API loads the owned profile, decrypts credentials, validates mode/metadata compatibility, and builds `broker.config` → Conductor forwards it opaquely → `trading_node/brokers/` instantiates Nautilus data/execution clients. Conductor allowlists adapter names only and never touches Postgres or `BROKER_VAULT_KEY`.

### Supported adapters & validation

| Adapter | Environments | Vault credentials | Key metadata & validation |
|---------|--------------|-------------------|---------------------------|
| **`binance`** | `testnet`, `paper`, `demo`, `mainnet`, `live` | `api_key`, `api_secret` | `account_type` (`spot`, `margin`, `isolated_margin`, `usdt_futures`, `coin_futures`), `instrument_ids`, `load_all_instruments`, `us` |
| **`bybit`** | `testnet`, `paper`, `demo`, `mainnet` | `api_key`, `api_secret` | `product_types` (`spot`, `linear`, `inverse`, `option`), `instrument_ids`, `load_all_instruments` |
| **`interactive_brokers`** | `paper`, `live` | `account_id`, `ibg_host`, `ibg_port`, `ibg_client_id` | Non-empty `load_contracts` (`secType`, `symbol`, `exchange`, `currency`), `use_regular_trading_hours`, `instrument_id` |

Safety checks enforced in the API (`BrokerProfileCreateRequest` & `DashboardService`) and trading node (`trading_node/brokers/interactive_brokers.py`):

- **Mode vs profile environment**: `paper` deploys reject `mainnet`/`live` profiles; `live` deploys reject `testnet`/`paper`/`demo` profiles.
- **IBKR port & account guards**: `paper` requires an account ID prefixed with `DU` or `DF` and rejects live Gateway/TWS ports (`4001`, `7496`, defaulting to `4002`); `live` rejects `DU`/`DF` accounts and paper ports (`4002`, `7497`, defaulting to `4001`).
- **Venue/instrument match**: market-data strategies deployed on `binance` or `bybit` require `instrument_id` to end with `.BINANCE` or `.BYBIT` and belong to the profile's `instrument_ids` (unless `load_all_instruments` is enabled).

---

## Legacy Bybit `.env` fallback

For backwards compatibility when `broker_profile_id` is **omitted** on `POST /api/v1/nodes` (such as API/Bruno quick tests), the API falls back to server `.env` Bybit credentials (`BYBIT_ENVIRONMENT`, `BYBIT_TESTNET_API_KEY`/`SECRET` or `BYBIT_API_KEY`/`SECRET`, `BYBIT_PRODUCT_TYPE`, `BYBIT_INSTRUMENT_ID`) with the same paper/live mode check. The dashboard UI requires selecting a saved Broker Vault profile to deploy.

---

## API-key brokers vs IBKR Gateway

| Kind | Runtime today | Planned |
|------|---------------|---------|
| **Binance / Bybit** | Trading node connects to exchange APIs directly using decrypted vault credentials | — |
| **IBKR** | Trading node connects to a reachable TWS or IB Gateway (`ibg_host`:`ibg_port`) | Conductor spawns and tears down a **dockerized IB Gateway** sidecar (`ghcr.io/gnzsnz/ib-gateway`) on `conductor-net` aligned with the node lifecycle |

---

## Security rules for implementers

1. Never log raw broker secrets, command payloads, or bootstrap JSON, and never leak secrets into Conductor events.
2. Encrypt at rest with a dedicated, persistent `BROKER_VAULT_KEY` in production; always mask on read endpoints (`PUT` requires re-entering full credentials rather than trusting masked strings).
3. Inject secrets only into bootstrap / container configuration for the owning user's node.
4. Prefer short-lived container environment injection over long-lived disk artifacts when refining node startup further.

Roadmap: [Status & roadmap](../status-and-roadmap.md).
