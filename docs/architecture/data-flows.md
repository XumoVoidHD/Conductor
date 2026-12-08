# Data flows

End-to-end sequences for the main operations.

---

## Deploy

```text
POST /api/v1/nodes { strategy_id, config?, broker_profile_id?, mode? } (+ optional Idempotency-Key)
  → API: auth, rate limit, idempotency check, quota check
  → API: Strategy Vault resolve + Broker Vault decrypt (or .env Bybit fallback if no profile)
  → Redis: LPUSH conductor:commands (correlation_id, request_id, user_id=username,
           max_trading_nodes, trading_mode, broker, strategy)
  → Conductor: BRPOP conductor:commands → allocate unique control port
  → Conductor: write bootstrap.json (+ materialize non-local artifact) → spawn Docker/subprocess
  → Redis: publish ok event to conductor:reply:{correlation_id} (+ conductor:events tail)
  → API: BRPOP conductor:reply:{correlation_id} → INSERT trading_nodes + audit_events
  → Node: Nautilus up, strategy STOPPED (Initializing → Ready)
```

---

## Run / halt / stop / restart / reset / delete

```text
POST /api/v1/nodes/{node_id}/{run|halt|stop|restart|reset}
DELETE /api/v1/nodes/{node_id}
  → API: ownership check
  → If stop or restart: best-effort TCP snapshot → save trading_nodes.last_snapshot
  → Redis: LPUSH conductor:commands → Conductor → Docker lifecycle and/or TCP to node
  → Redis: publish reply to conductor:reply:{correlation_id} (+ conductor:events tail)
  → API: BRPOP conductor:reply:{correlation_id} → update trading_nodes (soft-delete on delete) + audit_events
```

On “node/container not found”: Conductor drops the registry entry; API soft-deletes `trading_nodes` + returns `410 node_gone` + frontend removes the row and updates displayed quota.

---

## List nodes

```text
GET /api/v1/nodes
  → API: SELECT active trading_nodes for user
  → Best-effort Conductor list via conductor:commands / conductor:reply:{correlation_id} (merge live status)
  → Return nodes + node_count + max_trading_nodes (+ pagination)
```

---

## Traders & trades (batch observe)

```text
GET /api/v1/traders
  → API: for each active node (bounded concurrency = 5 over TCP):
        summary command (fallback: snapshot → trim)
        or offline stub if ConnectionError
  → Return trader summaries; UI/clients filter by node or broker

GET /api/v1/trades
  → API: for each active node (bounded concurrency = 5 over TCP):
        snapshot command → flatten open positions, open/inflight orders, and fills
        (unreachable nodes contribute no rows)
```

---

## Snapshot (single node)

```text
GET /api/v1/nodes/{node_id}/snapshot
  → API: ownership check (resolves node_id, container_name, or container_id)
  → Direct TCP snapshot to trading node (bypasses Conductor)
  → If reachable: persist last_snapshot + last_snapshot_at in trading_nodes; return reachable=true
  → If down (ConnectionError): return DB-backed offline snapshot (reachable=false)
```

---

## Node results

```text
GET /api/v1/nodes/{node_id}/results
  → API: ownership check
  → Direct TCP snapshot to trading node
  → If reachable:
        persist trading_nodes.last_snapshot + last_snapshot_at
        compute metrics, open/closed positions, orders, fills, balances (snapshot_source="live")
  → If stopped/offline and last_snapshot exists:
        compute results from trading_nodes.last_snapshot (snapshot_source="cached", reachable=false)
  → If unreachable and no last_snapshot:
        return empty offline stub (snapshot_source="offline", reachable=false)
```

---

## Log stream (WebSocket)

```text
POST /api/v1/auth/ws-ticket { node_id }
  → API: ownership check → store single-use ticket in Redis (ws:ticket:{ticket}, 30s TTL)
WS /api/v1/nodes/{node_id}/logs/stream?ticket=<ticket>
  → API: consume ticket atomically (GETDEL) + verify node ownership
  → Stream Docker container logs (runtime=docker) or Redis Stream observe:events fallback
```

---

## Backtest execution

```text
POST /api/v1/backtests { strategy_id, symbol, timeframe, start_date, end_date, initial_balance, config? }
  → API: validate strategy access + date window → INSERT backtest_jobs (status="queued")
  → backtest-worker (advisory lock 804025001):
        claim queued job (FOR UPDATE SKIP LOCKED) → mark status="running"
        spawn isolated conductor-trading-node container (network_mode="none", read_only=True,
          /catalog:ro, /backtest-runs rw) running `python -m trading_node.backtest`
  → trading_node/backtest.py:
        load ParquetDataCatalog (aggregate 1m → higher timeframe if direct bars absent)
        run Nautilus BacktestEngine + EquityRecorder → generate QuantStats HTML + metrics
        write result JSON to BACKTEST_OUTPUT_PATH
  → backtest-worker:
        remove container → UPDATE backtest_jobs (completed/failed, result_summary)
        INSERT backtest_reports (quantstats_html, metrics, equity_curve, trades, fills)
  → GET /api/v1/backtests/{id} & GET /api/v1/backtests/{id}/report
        UI polls status and renders BacktestResultsPage (/backtests/:id)
```

---

## Direct CLI (bypass API)

```bash
python scripts/send_conductor_command.py deploy --user-id alice --wait
python scripts/send_conductor_command.py run --user-id alice --node-id tn-... --wait
python scripts/send_conductor_command.py events
```

Useful for Conductor debugging without JWT (`--wait` blocks on `conductor:reply:{correlation_id}`). Still respects Conductor’s `user_id` scoping.
