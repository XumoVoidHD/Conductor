# Trading modes (Live / Paper / Backtest)

The header mode switcher controls deployment requests. Select a compatible profile
in **Broker Vault** before deploying a worker.

| Mode | Broker routing | Current behavior |
|------|----------------|------------------|
| **Live** | Bybit mainnet or IBKR live account | Deploys a persistent trading node using the selected profile |
| **Paper** | Bybit testnet/demo or IBKR paper account | Deploys a persistent node using the broker's test environment |
| **Backtest** | No broker credentials required | Creates a persisted queued job; historical execution is not yet implemented |

## Broker profiles

Create profiles with `/api/v1/brokers` or the dashboard. Credentials are encrypted
at rest with `BROKER_VAULT_KEY` and masked in API responses. Set a separate valid
Fernet key in production and retain it across restarts to decrypt existing profiles.
Profiles and backtest jobs are accessible only to their owner.

Deploy requests to `/api/v1/dashboard/deploy` carry `mode` and `broker_profile_id`.
The API rejects live profiles in Paper mode and paper/testnet profiles in Live mode.
Legacy deployments without a profile use server Bybit credentials with the same
mode compatibility checks.

IBKR profiles connect to an existing reachable TWS/Gateway using `account_id`,
`ibg_host`, `ibg_port`, and `ibg_client_id`; instrument contracts belong in profile
metadata. Paper profiles require a paper account prefix (`DU` or `DF`) and reject
standard live ports (`4001`, `7496`). Live profiles reject paper accounts and paper
ports (`4002`, `7497`). The API and trading adapter both enforce these checks.
Automatic Gateway sidecar provisioning remains follow-on work.

## Backtest jobs

The dashboard submits `/api/v1/backtests` with the strategy, symbol, timeframe,
date range, initial balance, and configuration. Jobs persist as `queued` with no
performance metrics or completion timestamp. The dashboard lists their status.
A historical data source and execution worker are follow-on work; queued jobs do
not currently execute, and the API does not synthesize results.

## See also

- [Dashboard UI](dashboard.md)
- [First deploy](../getting-started/first-deploy.md)
- [Phase 9 implementation (archived)](../../plans/archive/api-improvement-plan/phase-09-broker-vault-and-modes.md)
