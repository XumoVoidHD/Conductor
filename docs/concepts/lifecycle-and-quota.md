# Node lifecycle & quota

How deploy / run / halt / stop / restart / reset / delete relate — and why quota works the way it does.

---

## Actions

| Action | API | What happens | Quota slot |
|--------|-----|--------------|------------|
| **Deploy** | `POST /api/v1/nodes` | Bootstrap + spawn node; strategy starts **STOPPED** (`Initializing` → `Ready`) | Consumes a slot (blocked if at limit) |
| **Run** | `POST /api/v1/nodes/{id}/run` | Start container if stopped, then TCP `run` | Unchanged |
| **Halt** | `POST /api/v1/nodes/{id}/halt` | Strategy stop only (TCP `halt`); worker stays up | Unchanged |
| **Reset** | `POST /api/v1/nodes/{id}/reset` | Reset halted strategy on running worker (TCP `reset`) | Unchanged |
| **Status** | `GET /api/v1/nodes/{id}` | Probe live state (`Stopped` / `Initializing` / `Ready` / `Running`) | Unchanged |
| **Stop** | `POST /api/v1/nodes/{id}/stop` | Capture `last_snapshot` (best-effort), then stop process/container; keep registry/DB row | **Kept** |
| **Restart** | `POST /api/v1/nodes/{id}/restart` | Capture `last_snapshot` (best-effort), then restart worker; strategy comes back `Ready` (stopped) | **Kept** |
| **Delete** | `DELETE /api/v1/nodes/{id}` | Destroy worker + soft-delete DB row + drop registry & free port | **Freed** |

In the **Workers** table (`DashboardPage.tsx`), **Run** (when not Running) or **Halt** (when Running), **Results** (`NodeResultsDialog`), and **Logs** (`LogDialog`) appear directly as row buttons, while **Stop**, **Restart**, and **Delete** are grouped in the **More** dropdown (`WorkerActionsMenu`). `reset` is exposed via the API and CLI (`send_conductor_command.py`).

Because `stop` and `restart` perform a best-effort TCP `snapshot` and persist `trading_nodes.last_snapshot` before shutting down the container, `GET /api/v1/nodes/{id}/results` continues to serve your positions, orders, fills, balances, and PnL metrics (`snapshot_source: "cached"`) while the worker is stopped.

---

## Quota model

- Limit: `users.trading_nodes` (default **2**).
- Count: rows in `trading_nodes` with `deleted_at IS NULL`.
- **Stopped nodes still count.** Only soft-delete frees a slot.
- Enforced in the API before deploy and again in Conductor via `max_trading_nodes` in the deploy payload.

### Why stop doesn’t free a slot

If stop freed quota, a user could stop all workers, deploy new ones, and leave orphaned stopped containers or confuse “parked” vs “gone”. Delete is the explicit “I release this slot” action.

---

## Gone / crashed containers

When a command fails because Conductor doesn’t know the node or Docker has no container:

1. Conductor drops the registry entry (when applicable).
2. API soft-deletes the DB row → **quota decrements**.
3. Frontend shows an error toast and removes the row (`410` / `node_gone`).

Heartbeats (auto-detect without a command) are Phase 2 — see [Status & roadmap](../status-and-roadmap.md).

---

## Happy path

```text
Deploy → Initializing → Ready
Run    → Running
Halt   → Ready (worker still up)
Stop   → Stopped (slot kept; last_snapshot cached)
Delete → gone (slot freed)
```

Or: Stop → Restart → Ready → Run → Running.
