# Phase 3: Conductor `NodeRegistry` Reconciliation on Startup

## What is happening in this phase
Make `conductor_node` reconstruct its in-memory `NodeRegistry` from existing Docker containers (and/or Postgres `trading_nodes`) when `conductor-orchestrator` starts up, instead of starting blank.

---

## Why
- Right now, [conductor_node/service.py](../conductor_node/service.py) creates an empty `NodeRegistry()` on startup.
- If `conductor-orchestrator` restarts or gets rebuilt while trading nodes are running or stopped, `conductor` forgets every existing node and returns `"node <id> not found"`.
- Even worse: [backend/app/services/dashboard_service.py](../backend/app/services/dashboard_service.py) (`_is_node_gone_message`) interprets `"node <id> not found"` as `node_gone` and **soft-deletes active `trading_nodes` rows in Postgres**, desynchronizing the database and quota from actual running containers.
- Port allocation in [conductor_node/registry.py](../conductor_node/registry.py) also needs to know which ports are already claimed by stopped or running containers so new deploys don't collide.

---

## Rough idea of how
1. **Store enough metadata on containers / node directories:**
   - Every trading-node container spawned by [conductor_node/docker_runtime.py](../conductor_node/docker_runtime.py) already has labels (`conductor.role=trading-node`, `conductor.node_id`, `conductor.user_id`) and a `bootstrap.json` under `/app/data/nodes/<node_id>/bootstrap.json`.
2. **Startup reconciliation in `conductor_node`:**
   - Add a `reconcile_registry(registry)` step in [conductor_node/service.py](../conductor_node/service.py) before entering the Redis `while True:` loop.
   - Query Docker for all containers (`all=True`) with label `conductor.role=trading-node`.
   - For each container, load `/app/data/nodes/<node_id>/bootstrap.json` (giving `control_host`, `control_port`, `broker.adapter`, `user_id`), reconstruct a `RunningNode`, add it to `NodeRegistry` (reserving its `control_port`), and set `deploy_status` based on container state (`INITIALIZING`/`READY`/`RUNNING` if running, `STOPPED` if exited).
3. **Sync port allocator:**
   - Advance `_next_control_port` past the highest recovered `control_port` (or rely on `_reserved_ports` populated during reconciliation).

---

## How to verify
- Deploy a trading node, restart `conductor-orchestrator` (`docker compose restart conductor`), then call `GET /api/v1/dashboard/nodes`, `POST /api/v1/dashboard/nodes/status`, and `POST /api/v1/dashboard/nodes/stop`.
- Confirm the node is still recognized, not soft-deleted, and a subsequent deploy gets a fresh non-colliding control port.
