# Phase 9: Per-User Broker Vault & Trading Mode Routing

## What is happening in this phase
Replace the single shared `.env` Bybit API keys and hardcoded `"adapter": "bybit"` with a per-user encrypted **Broker Vault API**, and wire the frontend's `Live / Paper / Backtest` mode switcher into backend deploy/run endpoints.

---

## Why
- **Not truly multi-tenant today:** [backend/app/services/dashboard_service.py](../backend/app/services/dashboard_service.py) pulls one global `bybit_api_key` / `bybit_api_secret` from [backend/app/core/config.py](../backend/app/core/config.py) and hardcodes `"adapter": "bybit"`, even though [trading_node/brokers/interactive_brokers.py](../trading_node/brokers/interactive_brokers.py) already exists and users are isolated per account.
- **UI mode switcher is cosmetic only:** The header `Live / Paper / Backtest` selector (`TradingModeProvider` in [frontend/src/App.tsx](../frontend/src/App.tsx)) currently doesn't change what `deploy` sends to the API.

---

## Rough idea of how
1. **Encrypted Broker Vault (`broker_profiles` table + `/api/v1/brokers` endpoints):**
   - Add a `BrokerProfile` SQLAlchemy model + Alembic migration (`id`, `user_id`, `label`, `adapter` [`bybit` | `interactive_brokers`], `environment` [`testnet` | `mainnet` | `paper` | `live`], `encrypted_credentials`, `metadata` JSONB, `created_at`).
   - Encrypt credentials at rest using `cryptography.fernet` (keyed from an env var `BROKER_VAULT_KEY`, separate from JWT `SECRET_KEY`).
   - Add CRUD routes (`GET /api/v1/brokers`, `POST /api/v1/brokers`, `DELETE /api/v1/brokers/{id}`) that **always mask** secrets on read (e.g., `"api_key": "****abcd"`).
2. **Deploy using a chosen broker profile + mode:**
   - Update deploy request schema to accept `broker_profile_id: UUID` and `mode: Literal["live", "paper", "backtest"]`.
   - Enforce ownership of `broker_profile_id`, decrypt credentials only inside `DashboardService.deploy_strategy`, and pass the selected adapter/config into `bootstrap.json`.
   - Enforce mode safety (e.g., disallow deploying a `mainnet`/`live` broker profile when `mode="paper"`, and route `mode="paper"` to Nautilus sandbox/testnet config).
3. **Wire IBKR & Backtest endpoints (follow-on within/after this phase):**
   - Support IBKR Gateway sidecar parameters in `conductor_node` and add a `POST /api/v1/backtests` job resource for historical runs.

---

## How to verify
- Create two user accounts, add a different Broker Profile to each, verify User B gets `404`/`403` when attempting to deploy with User A's `broker_profile_id`, and verify `GET /api/v1/brokers` never returns plaintext secrets.
- Deploy with `mode="paper"` and verify `bootstrap.json` receives the paper/testnet configuration.


## Completion — 2026-12-02

Implemented encrypted per-user broker profiles, masked CRUD responses, ownership
checks, Live/Paper deploy routing, IBKR connection parameters and runtime guards,
and the Backtest job API and dashboard list. Review findings are tracked in
GitHub issues #7, #8, #9, and #10 and addressed by the Phase 9 follow-up commit.

Backtest jobs persist as queued without fabricated results. Historical data loading
and execution workers, and automatic IB Gateway sidecar lifecycle, remain follow-on
work as allowed above. IBKR currently connects to an existing reachable gateway.

Validation includes PostgreSQL integration coverage in `backend/tests/test_phase9.py`
(using a temporary schema), vault masking and mode-safety regressions, direct
trading adapter validation, and a production frontend build.
