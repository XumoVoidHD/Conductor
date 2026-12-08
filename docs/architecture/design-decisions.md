# Design decisions

Why the system looks the way it does — useful when you’re tempted to “simplify” something that was deliberate.

---

## 1. One Conductor, many trading nodes

**Decision:** Shared orchestrator; scale out workers.

**Why:** Per-user orchestrators multiply Redis consumers, deploy logic, and ops surface. Tenancy is a `user_id` field and DB ownership, not a process per customer.

---

## 2. Complete deploy commands

**Decision:** The API resolves the Strategy Vault row and encrypted Broker Vault profile (`broker_profile_id` decrypted in `DashboardService`, with an optional server `.env` Bybit fallback only when no profile is passed) and sends full `broker` + `strategy` payloads. Conductor never loads vault rows, `BROKER_VAULT_KEY`, or `.env` Bybit secrets itself.

**Why:** Keeps Conductor free of Postgres, encryption keys, and auth policy. The same deploy envelope works from the API, CLI, or future services.

---

## 3. Opaque `broker.config`

**Decision:** Conductor allowlists adapter names (`binance`, `bybit`, `interactive_brokers`); config is a dict passed opaquely to the trading node.

**Why:** Exchange-specific validation and Nautilus client instantiation belong next to Nautilus adapters in `trading_node/brokers/`.

---

## 4. Control lists & per-correlation replies ≠ observe path

**Decision:** Redis list `conductor:commands` with per-correlation reply keys (`conductor:reply:{correlation_id}`, plus `conductor:events` audit tail) for rare control; direct TCP (plus `trading_nodes.last_snapshot` caching in Postgres and `observe:events` Streams for log fallback/future continuous observe) for observe.

**Why:** Per-correlation replies prevent concurrent callers from stealing each other's responses on a shared list, while keeping Conductor out of high-volume observe traffic and preserving results when a worker stops. See [Control vs observe](../concepts/control-vs-observe.md).

---

## 5. Stop keeps quota; delete frees it

**Decision:** Soft reservation until delete.

**Why:** Prevents slot thrashing and makes “parked” workers explicit. See [Lifecycle & quota](../concepts/lifecycle-and-quota.md).

---

## 6. Durable nodes in API DB; reconciled live registry in Conductor

**Decision:** Postgres (`trading_nodes`) is the durable source of truth for listing, quota, ownership, and cached `last_snapshot`; Conductor keeps an in-memory `NodeRegistry` for fast spawn/TCP targets and **reconciles it from labeled Docker containers on startup** via `conductor_node/reconcile.py` (with deferred retry in `conductor_node/service.py` and port allocator synchronization).

**Why:** Fast orchestration without coupling Conductor to SQLAlchemy or Alembic migrations, while surviving Conductor container restarts without losing live worker control or port reservations.

---

## 7. Username as Conductor `user_id`

**Decision:** API stamps Conductor messages with username; DB uses UUID FKs.

**Why:** Historical control-plane string key; human-readable in Redis events. Don’t mix UUID into Conductor commands without a coordinated migration.

---

## 8. Frontend filters client-side on batch observe

**Decision:** Fetch all summaries/nodes/trades for the user; filter by node or broker in the browser.

**Why:** Quotas are small; TCP is the expensive part. Re-fetching on every filter change wastes work. See [Traders & snapshot API](../api/traders-and-snapshot.md).

---

## 9. IBKR via dockerized Gateway (planned)

**Decision:** Companion container per Nautilus’s Gateway pattern — not shared host TWS. Vault profiles (`ibg_host`/`ibg_port`) and safety checks already work against a reachable Gateway; automated per-node Gateway lifecycle remains planned.

**Why:** Automation and multi-tenant isolation. Host TWS doesn’t scale to N users on one machine cleanly.

---

## 10. Nautilus boundary

**Decision:** No custom order engine; strategies are normal Nautilus classes (both for live/paper workers and isolated catalog backtests).

**Why:** Product promise is “run my Nautilus strategies,” not “learn Conductor’s DSL.” See [Vision](../vision.md).
