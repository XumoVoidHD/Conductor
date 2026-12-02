"""Dashboard / Conductor control business logic."""
from __future__ import annotations

import asyncio
from datetime import datetime
from datetime import timezone
from types import SimpleNamespace
from typing import Any

import redis.asyncio as aioredis
from sqlalchemy.orm import Session
from sqlalchemy.orm import sessionmaker

from app.core.config import get_settings
from app.core.database import SessionLocal
from app.core.database import run_db
from app.core.errors import BadGatewayError
from app.core.errors import BadRequestError
from app.core.errors import ConflictError
from app.core.errors import ForbiddenError
from app.core.errors import NodeGoneError
from app.core.errors import NotFoundError
from app.core.errors import QuotaExceededError
from app.core.logging import get_logger
from app.db.models.user import User
from app.repositories.strategy_repository import StrategyRepository
from app.repositories.trading_node_repository import TradingNodeRepository
from app.repositories.user_repository import UserRepository
from app.services.conductor_client import ConductorClient

logger = get_logger(__name__)


class DashboardService:
    def __init__(
        self,
        user: User,
        *,
        session_factory: sessionmaker[Session] = SessionLocal,
        redis_client: aioredis.Redis | None = None,
    ) -> None:
        self._settings = get_settings()
        self._session_factory = session_factory
        self._conductor = ConductorClient(redis_client=redis_client)
        # Conductor multi-tenancy key = authenticated username (never trust client body).
        self._user = user
        self._user_pk = user.id
        self._user_id = user.username
        self._user_role = user.role
        self._max_trading_nodes = user.trading_nodes

    async def aclose(self) -> None:
        await self._conductor.aclose()

    def list_strategies(self) -> dict[str, Any]:
        with self._session_factory() as db:
            rows = StrategyRepository(db).list_accessible_for_user(self._user_pk)
            items = [StrategyRepository.to_api_dict(row) for row in rows]
        return {
            "strategies": items,
            "items": items,
            "total": len(items),
            "limit": len(items) or 50,
            "offset": 0,
            "has_more": False,
        }

    async def register_strategy(
        self,
        *,
        filename: str | None = None,
        source_url: str | None = None,
        source_path: str | None = None,
    ) -> dict[str, Any]:
        from shared.artifacts import ArtifactLocation

        try:
            if filename:
                location = ArtifactLocation.local_strategies(filename)
            elif source_url and source_path:
                location = ArtifactLocation.from_parts(source_url, source_path)
            else:
                raise BadRequestError(
                    "Provide either filename or both source_url and source_path.",
                )
        except ValueError as exc:
            raise BadRequestError(str(exc)) from exc
        return await self.register_strategy_from_location(location)

    async def register_strategy_from_file(self, filename: str) -> dict[str, Any]:
        from shared.artifacts import ArtifactLocation

        try:
            location = ArtifactLocation.local_strategies(filename)
        except ValueError as exc:
            raise BadRequestError(str(exc)) from exc
        return await self.register_strategy_from_location(location)

    async def register_strategy_from_location(self, location) -> dict[str, Any]:
        """
        Register a strategy from ``source_url`` + ``source_path``.

        - ADMIN → global SYSTEM strategy (created_by_user_id=NULL, is_global=True)
        - USER  → owned by this user (is_global=False)

        Artifact is materialized (local open / S3 / GCS download) for discovery.
        """
        from app.db.models.user import UserRole
        from app.services.strategy_discovery import discover_strategy_from_location
        from shared.artifacts import ArtifactLocation

        if not isinstance(location, ArtifactLocation):
            location = ArtifactLocation.from_parts(
                location.source_url,
                location.source_path,
            )

        try:
            discovered = await asyncio.to_thread(discover_strategy_from_location, location)
        except FileNotFoundError as exc:
            raise NotFoundError(str(exc)) from exc
        except ValueError as exc:
            raise BadRequestError(str(exc)) from exc

        as_system = self._user_role == UserRole.ADMIN

        def _persist_strategy(db: Session) -> dict[str, Any]:
            strategies = StrategyRepository(db)
            if strategies.get_by_slug(discovered.slug) is not None:
                raise ConflictError(
                    f"Strategy slug '{discovered.slug}' already registered.",
                )

            strategy = strategies.create(
                slug=discovered.slug,
                name=discovered.name,
                description=discovered.description,
                module=discovered.module,
                class_name=discovered.class_name,
                config_class=discovered.config_class,
                default_config=discovered.default_config,
                requires_market_data=discovered.requires_market_data,
                created_by_user_id=None if as_system else self._user_pk,
                is_global=as_system,
                source_url=discovered.source_url,
                source_path=discovered.source_path,
            )
            return StrategyRepository.to_api_dict(strategy)

        result = await run_db(self._session_factory, _persist_strategy)

        logger.info(
            "Registered strategy slug=%s uri=%s as %s by user=%s",
            discovered.slug,
            discovered.source_uri,
            "SYSTEM" if as_system else self._user_id,
            self._user_id,
        )
        return result

    def grant_strategy_access(self, slug: str, username: str) -> dict[str, Any]:
        with self._session_factory() as db:
            strategies = StrategyRepository(db)
            strategy = strategies.get_by_slug(slug)
            if strategy is None:
                raise NotFoundError(f"Unknown strategy '{slug}'.")
            if strategy.is_global:
                raise BadRequestError("Global strategies are already available to all users.")
            if strategy.created_by_user_id != self._user_pk:
                raise ForbiddenError("Only the strategy owner can grant access.")

            target = UserRepository(db).get_by_username(username)
            if target is None:
                raise NotFoundError(f"User '{username}' not found.")
            if target.id == self._user_pk:
                raise BadRequestError("Owner already has access.")

            strategies.grant_access(
                strategy=strategy,
                user_id=target.id,
                granted_by_user_id=self._user_pk,
            )
            return {
                "slug": strategy.slug,
                "granted_to": target.username,
                "granted_by": self._user_id,
            }

    async def conductor_status(self) -> dict[str, Any]:
        return {
            "redis_ok": await self._conductor.ping(),
            "user_id": self._user_id,
        }

    async def _live_nodes_by_id(self) -> dict[str, dict[str, Any]]:
        """Best-effort live probe from Conductor; empty if Conductor is down."""
        try:
            event = await self._conductor.enqueue_and_wait(
                {
                    "command": "list",
                    "user_id": self._user_id,
                    "payload": {},
                },
            )
        except Exception as exc:  # noqa: BLE001 — list should still work from DB
            logger.warning("Conductor list failed during node merge: %s", exc)
            return {}
        if event.get("status") == "error":
            logger.warning("Conductor list error: %s", event.get("message"))
            return {}
        nodes = (event.get("data") or {}).get("nodes", [])
        return {str(n["node_id"]): n for n in nodes if n.get("node_id")}

    async def list_nodes(self) -> dict[str, Any]:
        def _load_snaps(db: Session) -> list[SimpleNamespace]:
            rows = TradingNodeRepository(db).list_active_for_user(self._user_pk)
            return [self._snapshot_node_row(row) for row in rows]

        snaps = await run_db(self._session_factory, _load_snaps)
        live_by_id = await self._live_nodes_by_id()

        pending_updates = [
            (snap, live_by_id.get(snap.node_id))
            for snap in snaps
            if self._live_differs_from_row(snap, live_by_id.get(snap.node_id))
        ]
        updated_by_id: dict[str, dict[str, Any]] = {}
        if pending_updates:
            def _apply_updates(db: Session) -> dict[str, dict[str, Any]]:
                repo = TradingNodeRepository(db)
                updated_map: dict[str, dict[str, Any]] = {}
                for snap, live in pending_updates:
                    assert live is not None
                    updated = repo.update_status(
                        snap.node_id,
                        status=str(live.get("status") or snap.status),
                        control_host=live.get("control_host"),
                        control_port=live.get("control_port"),
                        container_id=live.get("container_id"),
                    )
                    if updated is not None:
                        updated_map[snap.node_id] = TradingNodeRepository.to_api_dict(
                            updated,
                            live=live,
                        )
                return updated_map

            updated_by_id = await run_db(self._session_factory, _apply_updates)

        nodes: list[dict[str, Any]] = [
            updated_by_id[snap.node_id]
            if snap.node_id in updated_by_id
            else TradingNodeRepository.to_api_dict(
                snap,
                live=live_by_id.get(snap.node_id),
            )
            for snap in snaps
        ]

        return {
            "status": "ok",
            "message": f"{len(nodes)} node(s)",
            "nodes": nodes,
            "items": nodes,
            "node_count": len(nodes),
            "max_trading_nodes": self._max_trading_nodes,
            "total": len(nodes),
            "limit": len(nodes) or 50,
            "offset": 0,
            "has_more": False,
        }

    def _assert_node_quota(self, db: Session) -> None:
        """Stopped nodes still count — only delete frees a slot."""
        used = TradingNodeRepository(db).count_active_for_user(self._user_pk)
        limit = int(self._max_trading_nodes)
        if used >= limit:
            raise QuotaExceededError(
                (
                    f"Trading node limit reached ({used}/{limit}). "
                    "Delete a node before deploying another. "
                    "Stopping a node does not free a slot."
                ),
                meta={"node_count": used, "max_trading_nodes": limit},
            )

    async def deploy_strategy(
        self,
        strategy_id: str,
        *,
        config_overrides: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        def _load_deploy_spec(db: Session) -> SimpleNamespace:
            self._assert_node_quota(db)

            strategy = StrategyRepository(db).get_accessible_by_slug(
                self._user_pk,
                strategy_id,
            )
            if strategy is None:
                raise NotFoundError(f"Unknown or inaccessible strategy '{strategy_id}'")

            return SimpleNamespace(
                strategy_pk=strategy.id,
                slug=strategy.slug,
                name=strategy.name,
                module=strategy.module,
                class_name=strategy.class_name,
                config_class=strategy.config_class,
                default_config=dict(strategy.default_config or {}),
                requires_market_data=bool(strategy.requires_market_data),
                source_url=strategy.source_url,
                source_path=strategy.source_path,
                source_uri=strategy.source_uri,
                creator_label=strategy.creator_label,
            )

        spec = await run_db(self._session_factory, _load_deploy_spec)

        api_key, api_secret = self._settings.bybit_credentials()
        if not api_key or not api_secret:
            raise BadRequestError(
                "Bybit credentials missing in .env "
                "(BYBIT_TESTNET_API_KEY / BYBIT_TESTNET_API_SECRET).",
            )

        strategy_config = dict(spec.default_config)
        if config_overrides:
            strategy_config.update(config_overrides)

        instrument_id = self._settings.bybit_instrument_id
        if "instrument_id" not in strategy_config and spec.requires_market_data:
            strategy_config["instrument_id"] = instrument_id

        command = {
            "command": "deploy",
            "user_id": self._user_id,
            "payload": {
                "max_trading_nodes": self._max_trading_nodes,
                "broker": {
                    "adapter": "bybit",
                    "config": {
                        "api_key": api_key,
                        "api_secret": api_secret,
                        "environment": self._settings.bybit_environment,
                        "product_types": [self._settings.bybit_product_type],
                        "instrument_ids": [instrument_id],
                    },
                },
                "strategy": {
                    "module": spec.module,
                    "class_name": spec.class_name,
                    "config_class": spec.config_class,
                    "config": strategy_config,
                    "source_url": spec.source_url,
                    "source_path": spec.source_path,
                },
            },
        }
        logger.info(
            "Deploying strategy_id=%s uri=%s user_id=%s created_by=%s quota=%s",
            strategy_id,
            spec.source_uri,
            self._user_id,
            spec.creator_label,
            self._max_trading_nodes,
        )
        event = await self._conductor.enqueue_and_wait(command)
        self._raise_if_error(event)

        data = event.get("data") or {}
        node_id = str(event.get("node_id") or "")
        if node_id:
            container_name = (
                f"conductor-{node_id}" if data.get("runtime") == "docker" else None
            )

            def _record_node(db: Session) -> None:
                TradingNodeRepository(db).create(
                    node_id=node_id,
                    user_id=self._user_pk,
                    strategy_id=spec.strategy_pk,
                    strategy_slug=spec.slug,
                    strategy_name=spec.name,
                    strategy_module=spec.module,
                    strategy_class_name=spec.class_name,
                    strategy_config=strategy_config,
                    broker_adapter=str(data.get("broker_adapter") or "bybit"),
                    runtime=str(data.get("runtime") or "docker"),
                    status=str(data.get("status") or "Initializing"),
                    control_host=data.get("control_host"),
                    control_port=data.get("control_port"),
                    container_id=data.get("container_id"),
                    container_name=container_name,
                    bootstrap_path=data.get("bootstrap_path"),
                )

            await run_db(self._session_factory, _record_node)
        return event

    def _require_owned_node(self, db: Session, node_id: str) -> Any:
        owned = TradingNodeRepository(db).get_by_node_id(node_id)
        if owned is None or owned.user_id != self._user_pk:
            raise NotFoundError(f"Node '{node_id}' not found for your account.")
        return owned

    async def _dispatch_node_command(self, action: str, node_id: str) -> dict[str, Any]:
        command: dict[str, Any] = {
            "command": action,
            "user_id": self._user_id,
            "node_id": node_id,
            "payload": {"graceful": True} if action in {"stop", "delete"} else {},
        }
        event = await self._conductor.enqueue_and_wait(command)
        if event.get("status") == "error":
            message = str(event.get("message") or "Conductor returned an error")
            if self._is_node_gone_message(message, node_id):
                def _mark_gone(db: Session) -> int:
                    nodes = TradingNodeRepository(db)
                    nodes.soft_delete(node_id)
                    return nodes.count_active_for_user(self._user_pk)

                used = await run_db(self._session_factory, _mark_gone)
                raise NodeGoneError(
                    (
                        f"Node '{node_id}' is gone "
                        "(container missing or unknown to Conductor) "
                        "and was removed from your list. "
                        f"Active nodes: {used}/{self._max_trading_nodes}."
                    ),
                    meta={
                        "node_id": node_id,
                        "node_count": used,
                        "max_trading_nodes": self._max_trading_nodes,
                    },
                )
            raise BadGatewayError(message)
        return event

    async def get_node(self, node_id: str) -> dict[str, Any]:
        def _load_snap(db: Session) -> SimpleNamespace:
            row = self._require_owned_node(db, node_id)
            return self._snapshot_node_row(row)

        snap = await run_db(self._session_factory, _load_snap)

        event = await self._dispatch_node_command("status", node_id)
        live_data = event.get("data") or {}
        if self._live_differs_from_row(snap, live_data):
            def _persist_live(db: Session) -> dict[str, Any] | None:
                updated = TradingNodeRepository(db).update_status(
                    snap.node_id,
                    status=str(live_data.get("status") or snap.status),
                    control_host=live_data.get("control_host"),
                    control_port=live_data.get("control_port"),
                    container_id=live_data.get("container_id"),
                )
                if updated is not None:
                    return TradingNodeRepository.to_api_dict(updated, live=live_data)
                return None

            updated_dict = await run_db(self._session_factory, _persist_live)
            if updated_dict is not None:
                return updated_dict
        return TradingNodeRepository.to_api_dict(snap, live=live_data)

    async def node_action(self, action: str, node_id: str) -> dict[str, Any]:
        allowed = {"run", "stop", "status", "restart", "delete", "halt", "reset"}
        if action not in allowed:
            raise BadRequestError(f"Unsupported action '{action}'")

        await run_db(self._session_factory, lambda db: self._require_owned_node(db, node_id))

        event = await self._dispatch_node_command(action, node_id)

        data = event.get("data") or {}
        if action == "delete":
            await run_db(
                self._session_factory,
                lambda db: TradingNodeRepository(db).soft_delete(node_id),
            )
        else:
            status_value = data.get("status")
            if not status_value and action == "stop":
                status_value = "Stopped"
            if not status_value and action == "run":
                status_value = "Running"
            if not status_value and action == "restart":
                status_value = "Initializing"
            if status_value:
                def _update_node_status(db: Session) -> None:
                    TradingNodeRepository(db).update_status(
                        node_id,
                        status=str(status_value),
                        control_host=data.get("control_host"),
                        control_port=data.get("control_port"),
                        container_id=data.get("container_id"),
                    )

                await run_db(self._session_factory, _update_node_status)
        return event

    async def get_node_snapshot(self, node_ref: str) -> dict[str, Any]:
        """
        Pull a full Nautilus snapshot from a live trading node.

        Resolves ``node_ref`` as node_id or Docker container name, checks
        ownership, then talks to the node control TCP socket directly
        (observe path — not via Conductor).

        If the node process/container is stopped (TCP unreachable), returns an
        offline snapshot built from the DB record so callers can still inspect
        strategy identity and last known status.
        """
        from app.services.node_control_client import fetch_node_snapshot

        def _load_ref_snap(db: Session) -> SimpleNamespace:
            row = TradingNodeRepository(db).get_by_ref(node_ref)
            if row is None or row.user_id != self._user_pk:
                raise NotFoundError(f"Node '{node_ref}' not found for your account.")
            return self._snapshot_node_row(row)

        snap = await run_db(self._session_factory, _load_ref_snap)

        host, port = self._node_control_endpoint(snap)
        container_name = snap.container_name or f"conductor-{snap.node_id}"

        try:
            snapshot = await fetch_node_snapshot(host, port)
            reachable = True
        except ConnectionError:
            reachable = False
            snapshot = self._offline_snapshot(snap, host=host, port=port)
        except RuntimeError as exc:
            raise BadGatewayError(str(exc)) from exc

        if reachable:
            strategy_state = (snapshot.get("strategy") or {}).get("state")
            next_status: str | None = None
            if strategy_state == "running":
                next_status = "Running"
            elif strategy_state in {"stopped", "missing"}:
                health = snapshot.get("health") or {}
                if health.get("node_running"):
                    next_status = "Ready"
            if next_status is not None and next_status != snap.status:
                await run_db(
                    self._session_factory,
                    lambda db: TradingNodeRepository(db).update_status(
                        snap.node_id,
                        status=next_status,
                    ),
                )

        return {
            "node_id": snap.node_id,
            "container_name": container_name,
            "strategy_slug": snap.strategy_slug,
            "strategy_name": snap.strategy_name,
            "reachable": reachable,
            "queried_via": {"host": host, "port": port},
            "snapshot": snapshot,
            "captured_at": datetime.now(timezone.utc).isoformat(),
        }

    async def list_traders(self) -> dict[str, Any]:
        """
        Phase-1 observe: batch lightweight trader summaries for the user's nodes.

        Pulls TCP ``summary`` (or snapshot fallback) per node with bounded
        concurrency. Offline nodes return a DB-backed stub. Frontend filters
        locally — this always returns the full set for the user.
        """
        from app.services.node_control_client import fetch_node_summary

        def _load_traders_snaps(db: Session) -> list[SimpleNamespace]:
            rows = TradingNodeRepository(db).list_active_for_user(self._user_pk)
            return [self._snapshot_node_row(row) for row in rows]

        items = await run_db(self._session_factory, _load_traders_snaps)

        if not items:
            return {
                "status": "ok",
                "message": "0 trader(s)",
                "traders": [],
                "items": [],
                "trader_count": 0,
                "total": 0,
                "limit": 50,
                "offset": 0,
                "has_more": False,
                "captured_at": datetime.now(timezone.utc).isoformat(),
            }

        sem = asyncio.Semaphore(5)

        async def _probe_with_sem(item: SimpleNamespace) -> dict[str, Any]:
            host, port = self._node_control_endpoint(item)
            base = {
                "node_id": item.node_id,
                "trader_id": None,
                "strategy_slug": item.strategy_slug,
                "strategy_name": item.strategy_name,
                "broker_adapter": item.broker_adapter,
                "db_status": item.status,
                "reachable": False,
                "strategy_state": None,
                "positions_open": 0,
                "orders_open": 0,
                "queried_via": {"host": host, "port": port},
            }
            async with sem:
                try:
                    summary = await fetch_node_summary(host, port, timeout_sec=8.0)
                except ConnectionError:
                    return {
                        **base,
                        "trader_id": f"CONDUCTOR-{item.node_id.upper()}",
                        "strategy_state": "offline",
                        "offline_reason": f"unreachable at {host}:{port}",
                        "captured_at": datetime.now(timezone.utc).isoformat(),
                    }
                except RuntimeError as exc:
                    return {
                        **base,
                        "trader_id": f"CONDUCTOR-{item.node_id.upper()}",
                        "strategy_state": "error",
                        "offline_reason": str(exc),
                        "captured_at": datetime.now(timezone.utc).isoformat(),
                    }

            strategy = summary.get("strategy") or {}
            health = summary.get("health") or {}
            return {
                **base,
                "trader_id": summary.get("trader_id"),
                "reachable": True,
                "strategy_state": strategy.get("state") or health.get("strategy_state"),
                "positions_open": int(summary.get("positions_open") or 0),
                "orders_open": int(summary.get("orders_open") or 0),
                "health": health,
                "captured_at": summary.get("captured_at"),
            }

        traders = list(await asyncio.gather(*[_probe_with_sem(item) for item in items]))

        return {
            "status": "ok",
            "message": f"{len(traders)} trader(s)",
            "traders": traders,
            "items": traders,
            "trader_count": len(traders),
            "total": len(traders),
            "limit": len(traders) or 50,
            "offset": 0,
            "has_more": False,
            "captured_at": datetime.now(timezone.utc).isoformat(),
        }

    async def list_trades(self) -> dict[str, Any]:
        """
        Batch TCP snapshots and flatten open positions, orders, and fills
        across all active nodes for the user.
        """
        from app.services.node_control_client import fetch_node_snapshot

        def _load_trades_snaps(db: Session) -> list[SimpleNamespace]:
            rows = TradingNodeRepository(db).list_active_for_user(self._user_pk)
            return [self._snapshot_node_row(row) for row in rows]

        items = await run_db(self._session_factory, _load_trades_snaps)

        if not items:
            return {
                "status": "ok",
                "message": "0 node(s)",
                "positions": [],
                "orders": [],
                "fills": [],
                "position_count": 0,
                "order_count": 0,
                "fill_count": 0,
                "total_positions": 0,
                "total_orders": 0,
                "total_fills": 0,
                "node_count": 0,
                "limit": 50,
                "offset": 0,
                "has_more": False,
                "captured_at": datetime.now(timezone.utc).isoformat(),
            }

        def _node_meta(
            item: SimpleNamespace,
            snapshot: dict[str, Any] | None,
            *,
            reachable: bool,
        ) -> dict[str, Any]:
            node = (snapshot or {}).get("node") or {}
            strategy = (snapshot or {}).get("strategy") or {}
            return {
                "node_id": item.node_id,
                "strategy_slug": item.strategy_slug,
                "strategy_name": item.strategy_name,
                "broker_adapter": item.broker_adapter,
                "trader_id": node.get("trader_id"),
                "strategy_state": strategy.get("state"),
                "reachable": reachable,
            }

        sem = asyncio.Semaphore(5)

        async def _probe_with_sem(item: SimpleNamespace) -> dict[str, Any]:
            host, port = self._node_control_endpoint(item)
            async with sem:
                try:
                    snapshot = await fetch_node_snapshot(host, port, timeout_sec=15.0)
                except (ConnectionError, RuntimeError):
                    return {
                        "node_id": item.node_id,
                        "reachable": False,
                        "positions": [],
                        "orders": [],
                        "fills": [],
                    }

            meta = _node_meta(item, snapshot, reachable=True)
            positions_block = snapshot.get("positions") or {}
            orders_block = snapshot.get("orders") or {}

            positions = [{**meta, **pos} for pos in (positions_block.get("open") or [])]
            orders: list[dict[str, Any]] = []
            for bucket in ("open", "inflight"):
                for order in orders_block.get(bucket) or []:
                    orders.append({**meta, **order, "order_bucket": bucket})
            fills = [{**meta, **fill} for fill in (snapshot.get("fills") or [])]

            return {
                "node_id": item.node_id,
                "reachable": True,
                "positions": positions,
                "orders": orders,
                "fills": fills,
            }

        chunks = await asyncio.gather(*[_probe_with_sem(item) for item in items])

        positions: list[dict[str, Any]] = []
        orders: list[dict[str, Any]] = []
        fills: list[dict[str, Any]] = []
        for chunk in chunks:
            positions.extend(chunk.get("positions") or [])
            orders.extend(chunk.get("orders") or [])
            fills.extend(chunk.get("fills") or [])

        max_count = max(len(positions), len(orders), len(fills))
        return {
            "status": "ok",
            "message": (
                f"{len(positions)} position(s), {len(orders)} order(s), "
                f"{len(fills)} fill(s) across {len(items)} node(s)"
            ),
            "positions": positions,
            "orders": orders,
            "fills": fills,
            "position_count": len(positions),
            "order_count": len(orders),
            "fill_count": len(fills),
            "total_positions": len(positions),
            "total_orders": len(orders),
            "total_fills": len(fills),
            "node_count": len(items),
            "limit": max_count or 50,
            "offset": 0,
            "has_more": False,
            "captured_at": datetime.now(timezone.utc).isoformat(),
        }

    @staticmethod
    def _snapshot_node_row(row: Any) -> SimpleNamespace:
        return SimpleNamespace(
            node_id=row.node_id,
            user_id=getattr(row, "user_id", None),
            strategy_id=getattr(row, "strategy_id", None),
            strategy_slug=row.strategy_slug,
            strategy_name=row.strategy_name,
            strategy_module=getattr(row, "strategy_module", ""),
            strategy_class_name=getattr(row, "strategy_class_name", ""),
            strategy_config=dict(getattr(row, "strategy_config", None) or {}),
            broker_adapter=row.broker_adapter,
            runtime=getattr(row, "runtime", "docker"),
            status=row.status,
            control_host=getattr(row, "control_host", None),
            control_port=getattr(row, "control_port", None),
            container_id=getattr(row, "container_id", None),
            container_name=getattr(row, "container_name", None),
            bootstrap_path=getattr(row, "bootstrap_path", None),
            created_at=getattr(row, "created_at", None),
            stopped_at=getattr(row, "stopped_at", None),
        )

    @staticmethod
    def _node_control_endpoint(snap: Any) -> tuple[str, int]:
        host = snap.control_host or snap.container_name or f"conductor-{snap.node_id}"
        port = int(snap.control_port or 9000)
        return host, port

    @staticmethod
    def _live_differs_from_row(snap: Any, live: dict[str, Any] | None) -> bool:
        if not live:
            return False
        live_status = live.get("status")
        if live_status and str(live_status) != snap.status:
            return True
        if live.get("control_host") is not None and live.get("control_host") != snap.control_host:
            return True
        if live.get("control_port") is not None and live.get("control_port") != snap.control_port:
            return True
        if live.get("container_id") is not None and live.get("container_id") != snap.container_id:
            return True
        return False

    @staticmethod
    def _offline_snapshot(row: Any, *, host: str, port: int) -> dict[str, Any]:
        """DB-backed snapshot when the trading node control socket is down."""
        status_label = row.status or "Stopped"
        return {
            "schema_version": 1,
            "captured_at": datetime.now(timezone.utc).isoformat(),
            "source": "database",
            "offline": True,
            "offline_reason": (
                f"Trading node not reachable at {host}:{port} "
                f"(last known status: {status_label}). "
                "Start/restart the node for a live Nautilus snapshot."
            ),
            "node": {
                "node_id": row.node_id,
                "user_id": None,
                "trader_id": None,
                "is_running": False,
                "shutting_down": False,
            },
            "health": {
                "node_running": False,
                "reachable": False,
                "shutting_down": False,
                "strategy_state": "unknown",
                "db_status": status_label,
                "stopped_at": row.stopped_at.isoformat() if row.stopped_at else None,
                "kernel_loop_alive": False,
                "data_engine_running": False,
                "exec_engine_running": False,
                "risk_engine_running": False,
            },
            "strategy": {
                "id": None,
                "state": "offline",
                "is_running": False,
                "is_stopped": True,
                "slug": row.strategy_slug,
                "name": row.strategy_name,
                "module": row.strategy_module,
                "class_name": row.strategy_class_name,
                "config": row.strategy_config or {},
            },
            "indicators": [],
            "positions": {"open": [], "closed": [], "open_count": 0, "closed_count": 0},
            "orders": {
                "open": [],
                "closed": [],
                "inflight": [],
                "open_count": 0,
                "closed_count": 0,
            },
            "fills": [],
            "balances": [],
            "portfolio": {},
            "market_data_subscriptions": {
                "bars": [],
                "quotes": [],
                "trades": [],
                "instruments": [],
                "other": [],
            },
            "instruments": [],
            "risk": {},
            "logs": [],
            "errors": [
                f"offline: control socket {host}:{port} unreachable",
            ],
            "broker_adapter": row.broker_adapter,
        }

    @staticmethod
    def _is_node_gone_message(message: str, node_id: str) -> bool:
        """Conductor/registry or Docker no longer knows this node."""
        m = message.lower()
        nid = node_id.lower()
        if f"node {nid} not found" in m:
            return True
        if "container" in m and "not found" in m:
            return True
        if "redeploy the node" in m:
            return True
        return False

    @staticmethod
    def _raise_if_error(event: dict[str, Any]) -> None:
        if event.get("status") == "error":
            raise BadGatewayError(
                str(event.get("message") or "Conductor returned an error"),
            )
