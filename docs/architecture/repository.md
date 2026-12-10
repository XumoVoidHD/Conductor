# Repository layout

Where code lives and what to open when you need to change behavior.

```text
Conductor/
├── docs/                           # Project documentation (source of truth)
├── .env                            # Secrets (not committed)
├── conductor-core/
│   └── docker-compose.yml          # Canonical Compose (postgres, redis, backend, backtest-worker, conductor, frontend, trading-node)
├── backend/                        # FastAPI + Alembic + Bruno
│   ├── app/
│   │   ├── api/v1/                 # auth, audit, backtests, brokers, nodes, strategies, strategy_presets, observe, logs, health, dashboard
│   │   ├── catalog/                # strategies.py (built-in strategy seeds)
│   │   ├── core/                   # config, crypto (Fernet), database, deps, errors, logging, rate_limit, security, ws_auth
│   │   ├── db/models/              # user, strategy, strategy_preset, broker_profile, trading_node, backtest_job, backtest_report, refresh_token, audit_event
│   │   ├── repositories/           # user, strategy, broker_profile, trading_node, backtest, refresh_token
│   │   ├── schemas/                # auth, backtest, broker, common, node, observe, strategy
│   │   └── services/               # auth_service, audit, backtest_service, backtest_worker, broker_service, conductor_client, dashboard_service (facade), deploy_broker, docker_log_stream, idempotency, node_control_client, node_results, node_service, node_snapshot_helpers, observe_log_stream, observe_service, service_base, strategy_config, strategy_discovery, strategy_service
│   ├── alembic/versions/           # Migrations 001–016
│   ├── bruno/                      # Bruno API collection (auth, audit, backtests, brokers, dashboard, health)
│   ├── entrypoint.sh               # Auto-runs `alembic upgrade head` (with DB retry) before exec
│   └── tests/
├── frontend/                       # Vite + React 19 + React Router v7 dashboard
│   ├── src/
│   │   ├── pages/                  # AuthPage.tsx, DashboardPage.tsx, SettingsPage.tsx, BacktestResultsPage.tsx, NotFoundPage.tsx
│   │   ├── components/             # BrokerVault.tsx, DeploymentConfig.tsx, LogDialog.tsx, NodeResultsDialog.tsx, StrategyConfigEditor.tsx, WorkerActionsMenu.tsx, dashboard/ (StrategiesSection, NodesSection, BacktestsSection, TradesSection, shared), layout/, ui/
│   │   └── lib/                    # api.ts, auth-context.tsx, settings-data.ts, strategy-config.ts, trading-mode-context.tsx, utils.ts
│   ├── Dockerfile                  # npm build → nginx :5500
│   ├── nginx.conf                  # Serves SPA + proxies ^~ /api/ (HTTP & WS) to backend:8000
│   └── vite.config.ts              # Dev proxy /api → 127.0.0.1:8000
├── conductor_node/                 # Shared orchestrator
│   ├── service.py                  # Command loop + startup reconciliation retry
│   ├── reconcile.py                # Rebuilds NodeRegistry from labeled Docker containers on startup
│   ├── handlers.py                 # Command dispatch
│   ├── deploy.py                   # Spawn/stop/restart/delete
│   ├── registry.py                 # Port allocator + RunningNode
│   ├── docker_runtime.py           # Docker container lifecycle
│   ├── redis_bus.py                # Command list + conductor:reply:{correlation_id} + events tail
│   └── control_client.py           # TCP to nodes
├── trading_node/                   # Nautilus worker & backtest runner
│   ├── runtime.py                  # Live TradingNode + TCP server + commands
│   ├── snapshot.py                 # Enriched snapshot + summary builders
│   ├── backtest.py                 # Isolated BacktestEngine + 1m→HTF aggregation + QuantStats report
│   ├── observe.py                  # Redis Streams log publisher
│   ├── bootstrap.py
│   ├── brokers/                    # binance.py, bybit.py, interactive_brokers.py, types.py
│   └── tests/
├── strategies/                     # Built-in strategy modules
│   ├── running_ping.py
│   ├── hello_bars.py
│   ├── ema_cross.py
│   ├── rsi_cross.py
│   ├── ping_bars.py
│   ├── macd_cross.py
│   ├── bollinger_reversion.py
│   └── donchian_breakout.py
├── data/
│   └── catalog/                    # Native Nautilus ParquetDataCatalog (mounted :ro by backtest-worker)
├── scripts/                        # send_conductor_command.py, check_api_contract.py
├── shared/                         # env loader, artifacts store/URI, node_control, observability
└── docker/                         # Dockerfile.conductor, Dockerfile.trading-node
```

## Migrations

| Rev | Revision ID | Purpose |
|-----|-------------|---------|
| 001 | `001_create_users` | `users` table (`user_role` enum, `trading_nodes` quota column) |
| 002 | `002_create_strategies` | `strategies`, `strategy_access`, and initial global strategy seeds |
| 003 | `003_strategy_source` | `strategies.source_url` and `source_path` columns |
| 004 | `004_trading_nodes` | Durable `trading_nodes` table |
| 005 | `005_refresh_tokens` | `refresh_tokens` table for `HttpOnly` refresh cookie rotation & reuse detection |
| 006 | `006_broker_profiles_and_modes` | `broker_profiles`, `backtest_jobs`, and `trading_nodes` `trading_mode` / `broker_profile_id` |
| 007 | `007_audit_events` | Append-only `audit_events` table with PostgreSQL mutation-rejection trigger |
| 008 | `008_strategy_presets` | `strategy_presets` table and `rsi_cross` global strategy seed |
| 009 | `009_ping_bars` | `ping_bars` global strategy seed |
| 010 | `010_backtest_reports` | `backtest_reports` table (QuantStats HTML, metrics, equity curve, trades, fills) |
| 011 | `011_trading_node_last_snapshot` | `trading_nodes.last_snapshot` and `last_snapshot_at` columns |
| 012 | `012_strategy_config_schema` | `strategies.config_schema` JSONB column and backfill for bundled strategies |
| 013 | `013_db_strategies_and_drafts` | `strategies.source_code`/`version`/`allow_source_view`, `backtest_jobs.strategy_source_code`, and `strategy_drafts` table |
| 014 | `014_admin_trading_nodes_5` | Set `ADMIN` users' `trading_nodes` quota to at least `5` |
| 015 | `015_strategy_is_readonly` | `strategies.is_readonly` flag and mark `local://strategies` seeds read-only with viewable source |
| 016 | `016_standard_strategies` | Seed `macd_cross`, `bollinger_reversion`, and `donchian_breakout` global strategies |

`backend/entrypoint.sh` automatically runs `alembic upgrade head` (retrying while the database initializes) whenever the `backend` container starts. To run migrations manually:

```bash
docker compose -f conductor-core/docker-compose.yml run --rm backend alembic upgrade head
```
