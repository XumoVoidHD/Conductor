# Extending Conductor

Patterns for adding features without fighting the architecture.

---

## Where to put what

| Change | Primary place |
|--------|----------------|
| HTTP route | `backend/app/api/v1/` |
| Business rules / DB / Conductor enqueue | `backend/app/services/` |
| Orchestration (Docker, Redis jobs) | `conductor_node/` |
| Node runtime / TCP surface | `trading_node/` |
| UI | `frontend/` |
| Docs | `docs/` |

Keep **control** (lifecycle) on Conductor and **observe** (read state) on direct TCP unless you have a strong reason otherwise — see [Control vs observe](../concepts/control-vs-observe.md).

---

## Adding an API endpoint

1. Schema in `backend/app/schemas/` if needed
2. Service function (quota, ownership, Conductor client)
3. Router under `/api/v1/...` with JWT dependency (registered in `backend/app/api/v1/router.py`)
4. Bruno request under `backend/bruno/` (and add public contract expectations to `scripts/check_api_contract.py` when adding/modifying contracts)
5. Tests under `backend/tests/` and run `PYTHONPATH=backend:. python scripts/check_api_contract.py` (see [isolated tests](../phase-11-testing.md))
6. Docs under `docs/api/` or `docs/guides/`

---

## Adding a dashboard panel or page

1. Prefer existing poll + client-side filter for small lists
2. Call backend APIs only — never talk to Redis/Docker from the browser
3. Register React Router routes in `frontend/src/App.tsx` (`AppShell` `<Routes>`) and update `NAV_ITEMS` / `getDashboardSection()` / menu links in `frontend/src/components/layout/app-shell.tsx` when adding top-level or settings sections
4. Match toast / status conventions in `frontend/src/pages/DashboardPage.tsx`
5. For mode-specific behavior, use `useTradingMode()` from `frontend/src/lib/trading-mode-context.tsx` — see [Trading modes](../guides/trading-modes.md)

---

## Adding a Conductor command

1. Define Redis job shape consumed by `conductor_node`
2. Implement handler (idempotent where possible)
3. Persist outcomes the API needs (`trading_nodes`, status fields)
4. Document failure modes (gone node, port conflict, timeout)

---

## Adding observe data

1. Prefer a **small TCP command** (`summary`) over always shipping full snapshots (`snapshot`)
2. Version replies (`OK SUMMARY …`, `OK SNAPSHOT …`) so old nodes can fall back
3. Backend should tolerate offline nodes with stubs or cached payloads rather than 500s — for example, `GET /api/v1/nodes/{node_id}/results` (`backend/app/services/node_results.py`) computes metrics from the live node when reachable and falls back to the persisted `trading_nodes.last_snapshot` JSONB column (saved on `snapshot`/`results` calls and before `stop`/`restart` actions) or an offline stub when unreachable

---

## Secrets

Never log credentials or pass raw secrets into browser state or git. The **Broker Vault** (`/api/v1/brokers`, `backend/app/core/crypto.py`) encrypts per-user Binance, Bybit, and Interactive Brokers credentials at rest with Fernet (`BROKER_VAULT_KEY`, required explicitly outside `development`/`test`) and masks secrets on all read endpoints. Legacy deployments without a `broker_profile_id` fall back to server `.env` Bybit credentials.
