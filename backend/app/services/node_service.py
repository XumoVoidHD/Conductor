"""Trading node deployment, lifecycle control, and quota business logic."""
from __future__ import annotations

from collections.abc import Awaitable
from collections.abc import Callable
from types import SimpleNamespace
from typing import Any
import uuid

import redis
import redis.asyncio as aioredis
from sqlalchemy.orm import Session

from app.core.database import run_db
from app.core.errors import BadGatewayError
from app.core.errors import BadRequestError
from app.core.errors import NodeGoneError
from app.core.errors import NotFoundError
from app.core.errors import QuotaExceededError
from app.core.errors import ServiceUnavailableError
from app.core.logging import get_logger
from app.core.rate_limit import check_rate_limit
from app.db.models.strategy import DB_STRATEGY_SOURCE_URL
from app.repositories.broker_profile_repository import BrokerProfileRepository
from app.repositories.strategy_repository import StrategyRepository
from app.repositories.trading_node_repository import TradingNodeRepository
from app.schemas.node import NodeDeployResponse
from app.services.audit import audited
from app.services.deploy_broker import resolve_deploy_broker_and_mode
from app.services.idempotency import IdempotencyService
from app.services.node_snapshot_helpers import live_differs_from_row
from app.services.node_snapshot_helpers import node_control_endpoint
from app.services.node_snapshot_helpers import norm_lower
from app.services.node_snapshot_helpers import persist_last_snapshot
from app.services.node_snapshot_helpers import snapshot_node_row
from app.services.service_base import TenantServiceBase
from app.services.strategy_config import resolve_strategy_config

logger = get_logger(__name__)


class NodeService(TenantServiceBase):
    """Tenant-scoped trading node orchestration, quota, and lifecycle actions."""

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

    async def list_nodes(
        self,
        *,
        limit: int = 50,
        offset: int = 0,
        broker: str | None = None,
        status_filter: str | None = None,
    ) -> dict[str, Any]:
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

        broker_norm = norm_lower(broker)
        status_norm = norm_lower(status_filter)
        filtered = [
            node
            for node in nodes
            if (
                broker_norm is None
                or str(node.get("broker_adapter") or "").lower() == broker_norm
            )
            and (
                status_norm is None
                or str(node.get("status") or "").lower() == status_norm
            )
        ]
        total = len(filtered)
        page = filtered[offset : offset + limit]

        return {
            "status": "ok",
            "message": f"{total} node(s)",
            "nodes": page,
            "items": page,
            "node_count": len(snaps),
            "max_trading_nodes": self._max_trading_nodes,
            "total": total,
            "limit": limit,
            "offset": offset,
            "has_more": offset + len(page) < total,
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

    def _resolve_deploy_broker_and_mode(
        self,
        *,
        profile: SimpleNamespace | None,
        mode: str | None,
        strategy_config: dict[str, Any],
        requires_market_data: bool,
    ) -> tuple[dict[str, Any], str]:
        return resolve_deploy_broker_and_mode(
            settings=self._settings,
            profile=profile,
            mode=mode,
            strategy_config=strategy_config,
            requires_market_data=requires_market_data,
        )

    @audited("node.deploy", "node")
    async def deploy_strategy(
        self,
        strategy_id: str,
        *,
        config_overrides: dict[str, Any] | None = None,
        broker_profile_id: uuid.UUID | None = None,
        mode: str | None = None,
        on_dispatch: Callable[[], Awaitable[None]] | None = None,
    ) -> dict[str, Any]:
        if mode == "backtest":
            raise BadRequestError(
                "Backtests must be launched via POST /api/v1/backtests."
            )

        parsed_profile_id: uuid.UUID | None = None
        if broker_profile_id is not None:
            if isinstance(broker_profile_id, uuid.UUID):
                parsed_profile_id = broker_profile_id
            else:
                try:
                    parsed_profile_id = uuid.UUID(str(broker_profile_id))
                except ValueError as exc:
                    raise BadRequestError("Invalid broker_profile_id.") from exc

        def _load_deploy_spec(db: Session) -> SimpleNamespace:
            self._assert_node_quota(db)

            strategy = StrategyRepository(db).get_accessible_by_slug(
                self._user_pk,
                strategy_id,
            )
            if strategy is None:
                raise NotFoundError(f"Unknown or inaccessible strategy '{strategy_id}'")

            profile_snap: SimpleNamespace | None = None
            if parsed_profile_id is not None:
                profile = BrokerProfileRepository(db).get_owned(
                    self._user_pk,
                    parsed_profile_id,
                )
                if profile is None:
                    raise NotFoundError(
                        f"Broker profile '{parsed_profile_id}' not found.",
                    )
                profile_snap = SimpleNamespace(
                    id=profile.id,
                    label=profile.label,
                    adapter=profile.adapter,
                    environment=profile.environment,
                    encrypted_credentials=profile.encrypted_credentials,
                    metadata=dict(profile.profile_metadata or {}),
                )

            return SimpleNamespace(
                strategy_pk=strategy.id,
                slug=strategy.slug,
                name=strategy.name,
                module=strategy.module,
                class_name=strategy.class_name,
                config_class=strategy.config_class,
                default_config=dict(strategy.default_config or {}),
                config_schema=strategy.config_schema,
                requires_market_data=bool(strategy.requires_market_data),
                source_url=strategy.source_url,
                source_path=strategy.source_path,
                source_uri=strategy.source_uri,
                source_code=strategy.source_code,
                creator_label=strategy.creator_label,
                profile=profile_snap,
            )

        spec = await run_db(self._session_factory, _load_deploy_spec)

        if spec.source_url == DB_STRATEGY_SOURCE_URL:
            if not spec.source_code:
                raise BadRequestError(
                    f"Database strategy '{spec.slug}' is missing source code."
                )
            from app.services.strategy_validator import ensure_valid_strategy_source

            ensure_valid_strategy_source(spec.source_code, spec.slug)

        strategy_config = resolve_strategy_config(spec, config_overrides)

        broker_block, effective_mode = self._resolve_deploy_broker_and_mode(
            profile=spec.profile,
            mode=mode,
            strategy_config=strategy_config,
            # Required fields were resolved from the schema; never inject fields
            # that the config class does not declare.
            requires_market_data=False,
        )

        from app.services.schema_validation import config_instruments

        instruments = config_instruments(strategy_config, spec.config_schema)
        if instruments and broker_block["adapter"] in {"binance", "bybit"}:
            venue = {"binance": "BINANCE", "bybit": "BYBIT"}[broker_block["adapter"]]
            if any(not instrument.endswith("." + venue) for instrument in instruments):
                raise BadRequestError(
                    f"Every instrument/bar field must use the selected broker venue .{venue}."
                )
            metadata = spec.profile.metadata if spec.profile else {}
            restricted = metadata.get("instrument_ids")
            if (
                restricted
                and not metadata.get("load_all_instruments")
                and any(instrument not in restricted for instrument in instruments)
            ):
                raise BadRequestError(
                    "Every instrument/bar field must be included in the broker profile instrument_ids."
                )
            if not restricted:
                broker_block["config"]["instrument_ids"] = instruments

        command = {
            "command": "deploy",
            "user_id": self._user_id,
            "payload": {
                "max_trading_nodes": self._max_trading_nodes,
                "trading_mode": effective_mode,
                "broker": broker_block,
                "strategy": {
                    "module": spec.module,
                    "class_name": spec.class_name,
                    "config_class": spec.config_class,
                    "config": strategy_config,
                    "source_url": spec.source_url,
                    "source_path": spec.source_path,
                    **({"source_code": spec.source_code} if spec.source_url == DB_STRATEGY_SOURCE_URL else {}),
                },
            },
        }
        logger.info(
            "Deploying strategy_id=%s uri=%s user_id=%s adapter=%s mode=%s broker_profile_id=%s created_by=%s quota=%s",
            strategy_id,
            spec.source_uri,
            self._user_id,
            broker_block["adapter"],
            effective_mode,
            parsed_profile_id,
            spec.creator_label,
            self._max_trading_nodes,
        )
        if on_dispatch is not None:
            await on_dispatch()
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
                    broker_adapter=str(
                        data.get("broker_adapter") or broker_block["adapter"]
                    ),
                    trading_mode=effective_mode,
                    broker_profile_id=parsed_profile_id,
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

    async def deploy_with_idempotency(
        self,
        strategy_id: str,
        *,
        config_overrides: dict[str, Any] | None = None,
        broker_profile_id: uuid.UUID | None = None,
        mode: str | None = None,
        request_payload: dict[str, Any],
        idempotency_key: str | None = None,
        redis_client: aioredis.Redis,
    ) -> NodeDeployResponse:
        """Deploy a strategy with optional Idempotency-Key caching and per-user rate limiting."""
        user_key = str(self._user_pk)
        idempotency: IdempotencyService | None = None
        acquired = False
        request_hash = ""
        owner_token: str | None = None

        if idempotency_key is not None:
            idempotency = IdempotencyService(
                redis_client,
                ttl_sec=self._settings.idempotency_ttl_sec,
                in_flight_ttl_sec=self._settings.idempotency_in_flight_ttl_sec,
            )
            request_hash = idempotency.request_fingerprint(request_payload)
            acquired, cached_body, owner_token = await idempotency.acquire(
                user_key,
                "deploy",
                idempotency_key,
                request_hash=request_hash,
            )
            if not acquired:
                return NodeDeployResponse(**(cached_body or {}))

        dispatched = False

        async def _mark_dispatched() -> None:
            nonlocal dispatched
            dispatched = True

        async def _run_deploy() -> NodeDeployResponse:
            await check_rate_limit(
                redis_client,
                scope="deploy",
                identifier=user_key,
                max_requests=self._settings.rate_limit_deploy_per_min,
            )
            event = await self.deploy_strategy(
                strategy_id,
                config_overrides=config_overrides,
                broker_profile_id=broker_profile_id,
                mode=mode,
                on_dispatch=_mark_dispatched,
            )
            return NodeDeployResponse.from_event(event)

        try:
            if (
                acquired
                and idempotency is not None
                and idempotency_key is not None
                and owner_token is not None
            ):
                async with idempotency.lease_heartbeat(
                    user_key,
                    "deploy",
                    idempotency_key,
                    owner_token=owner_token,
                ):
                    resp = await _run_deploy()
            else:
                resp = await _run_deploy()
        except BaseException:
            if (
                acquired
                and idempotency is not None
                and idempotency_key is not None
                and owner_token is not None
            ):
                try:
                    if dispatched:
                        await idempotency.mark_ambiguous(
                            user_key,
                            "deploy",
                            idempotency_key,
                            request_hash=request_hash,
                            owner_token=owner_token,
                        )
                    else:
                        await idempotency.release(
                            user_key,
                            "deploy",
                            idempotency_key,
                            owner_token=owner_token,
                        )
                except Exception:  # noqa: BLE001
                    logger.warning(
                        "Failed to finalize idempotency lock (dispatched=%s) for user=%s",
                        dispatched,
                        user_key,
                        exc_info=True,
                    )
            raise

        if (
            acquired
            and idempotency is not None
            and idempotency_key is not None
            and owner_token is not None
        ):
            try:
                stored = await idempotency.store(
                    user_key,
                    "deploy",
                    idempotency_key,
                    request_hash=request_hash,
                    body=resp.model_dump(mode="json"),
                    owner_token=owner_token,
                )
                if not stored:
                    logger.warning(
                        "Lost idempotency ownership before storing response for user=%s",
                        user_key,
                    )
            except (redis.RedisError, ServiceUnavailableError) as exc:
                logger.warning("Failed to store idempotency response: %s", exc)
                try:
                    await idempotency.mark_ambiguous(
                        user_key,
                        "deploy",
                        idempotency_key,
                        request_hash=request_hash,
                        owner_token=owner_token,
                    )
                except Exception:  # noqa: BLE001
                    logger.warning(
                        "Failed fallback mark_ambiguous for user=%s",
                        user_key,
                        exc_info=True,
                    )

        return resp

    def _require_owned_node(self, db: Session, node_id: str) -> Any:
        owned = TradingNodeRepository(db).get_by_node_id(node_id)
        if owned is None or owned.user_id != self._user_pk:
            raise NotFoundError(f"Node '{node_id}' not found for your account.")
        return owned

    async def _dispatch_node_command(
        self,
        action: str,
        node_id: str,
        *,
        payload: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        command: dict[str, Any] = {
            "command": action,
            "user_id": self._user_id,
            "node_id": node_id,
            "payload": (
                payload
                if payload is not None
                else ({"graceful": True} if action in {"stop", "delete"} else {})
            ),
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

    @audited("node.action", "node")
    async def node_action(self, action: str, node_id: str) -> dict[str, Any]:
        allowed = {"run", "stop", "status", "restart", "delete", "halt", "reset"}
        if action not in allowed:
            raise BadRequestError(f"Unsupported action '{action}'")

        def _load_owned(db: Session) -> SimpleNamespace:
            row = self._require_owned_node(db, node_id)
            return self._snapshot_node_row(row)

        snap = await run_db(self._session_factory, _load_owned)

        if action in {"stop", "restart"}:
            from app.services.node_control_client import fetch_node_snapshot

            host, port = self._node_control_endpoint(snap)
            try:
                live_snap = await fetch_node_snapshot(host, port, timeout_sec=5.0)
                await self._persist_last_snapshot(node_id, live_snap)
            except (ConnectionError, RuntimeError, TimeoutError):
                pass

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

    def _resource_limits_dict(self) -> dict[str, Any]:
        return {
            "min_cpu_cores": self._settings.trading_node_min_cpu_cores,
            "max_cpu_cores": self._settings.trading_node_max_cpu_cores,
            "step_cpu_cores": 0.25,
            "min_memory_mb": self._settings.trading_node_min_memory_mb,
            "max_memory_mb": self._settings.trading_node_max_memory_mb,
            "step_memory_mb": 128,
            "min_pids_limit": self._settings.trading_node_min_pids_limit,
            "max_pids_limit": self._settings.trading_node_max_pids_limit,
            "step_pids_limit": 32,
        }

    async def get_node_resources(self, node_id: str) -> dict[str, Any]:
        """Return current container resource limits and allowed resize bounds."""
        import asyncio

        from app.services.container_metrics import fetch_container_resource_config

        def _load_owned(db: Session) -> SimpleNamespace:
            row = self._require_owned_node(db, node_id)
            return self._snapshot_node_row(row)

        snap = await run_db(self._session_factory, _load_owned)
        container_ref = snap.container_id or snap.container_name or f"conductor-{snap.node_id}"
        current = await asyncio.to_thread(fetch_container_resource_config, container_ref)
        limits = self._resource_limits_dict()
        return {
            "node_id": snap.node_id,
            "cpu_cores": (current or {}).get("cpu_cores", 1.0),
            "memory_mb": (current or {}).get("memory_mb", 1024),
            "pids_limit": (current or {}).get("pids_limit", 256),
            "limits": limits,
        }

    @audited("node.resize", "node")
    async def resize_node(
        self,
        node_id: str,
        *,
        cpu_cores: float,
        memory_mb: int,
        pids_limit: int,
    ) -> dict[str, Any]:
        """Resize CPU, memory, and PIDs limits of an owned trading node container."""
        limits = self._resource_limits_dict()
        if not (limits["min_cpu_cores"] <= cpu_cores <= limits["max_cpu_cores"]):
            raise BadRequestError(
                f"cpu_cores must be between {limits['min_cpu_cores']} and {limits['max_cpu_cores']}.",
            )
        if not (limits["min_memory_mb"] <= memory_mb <= limits["max_memory_mb"]):
            raise BadRequestError(
                f"memory_mb must be between {limits['min_memory_mb']} and {limits['max_memory_mb']} MB.",
            )
        if not (limits["min_pids_limit"] <= pids_limit <= limits["max_pids_limit"]):
            raise BadRequestError(
                f"pids_limit must be between {limits['min_pids_limit']} and {limits['max_pids_limit']}.",
            )

        def _load_owned(db: Session) -> SimpleNamespace:
            row = self._require_owned_node(db, node_id)
            return self._snapshot_node_row(row)

        await run_db(self._session_factory, _load_owned)
        event = await self._dispatch_node_command(
            "resize",
            node_id,
            payload={
                "cpu_cores": cpu_cores,
                "memory_mb": memory_mb,
                "pids_limit": pids_limit,
            },
        )
        applied = (event.get("data") or {}).get("resources") or {
            "cpu_cores": cpu_cores,
            "memory_mb": memory_mb,
            "pids_limit": pids_limit,
        }
        return {
            "node_id": node_id,
            "cpu_cores": float(applied.get("cpu_cores", cpu_cores)),
            "memory_mb": int(applied.get("memory_mb", memory_mb)),
            "pids_limit": int(applied.get("pids_limit", pids_limit)),
            "limits": limits,
        }

    @audited("node.kill_switch", "account")
    async def kill_switch(
        self,
        *,
        mode: str = "all",
        close_positions: bool = True,
        stop_containers: bool = False,
    ) -> dict[str, Any]:
        """Immediately halt all matching strategies (and optionally flatten/stop nodes)."""
        import asyncio
        from datetime import datetime
        from datetime import timezone

        norm_mode = (mode or "all").strip().lower()

        def _load_targets(db: Session) -> list[SimpleNamespace]:
            rows = TradingNodeRepository(db).list_active_for_user(self._user_pk)
            return [
                self._snapshot_node_row(r)
                for r in rows
                if norm_mode == "all"
                or str(getattr(r, "trading_mode", None) or "live").lower() == norm_mode
            ]

        candidates = await run_db(self._session_factory, _load_targets)
        targets = [
            s
            for s in candidates
            if str(s.status or "").lower() != "stopped"
        ]

        async def _halt_one(snap: SimpleNamespace) -> dict[str, Any]:
            prev_status = str(snap.status or "Unknown")
            try:
                event = await self._dispatch_node_command(
                    "kill_switch",
                    snap.node_id,
                    payload={
                        "close_positions": close_positions,
                        "stop_container": stop_containers,
                    },
                )
            except NodeGoneError as exc:
                return {
                    "node_id": snap.node_id,
                    "strategy_name": snap.strategy_name,
                    "trading_mode": snap.trading_mode,
                    "previous_status": prev_status,
                    "new_status": "Deleted",
                    "ok": True,
                    "message": str(exc),
                }
            except Exception as exc:  # noqa: BLE001
                return {
                    "node_id": snap.node_id,
                    "strategy_name": snap.strategy_name,
                    "trading_mode": snap.trading_mode,
                    "previous_status": prev_status,
                    "new_status": prev_status,
                    "ok": False,
                    "message": str(exc),
                }

            data = event.get("data") or {}
            new_status = str(
                data.get("status") or ("Stopped" if stop_containers else "Ready")
            )

            if not stop_containers:
                from app.services.node_control_client import fetch_node_snapshot

                host, port = self._node_control_endpoint(snap)
                try:
                    live_snap = await fetch_node_snapshot(host, port, timeout_sec=3.0)
                    await self._persist_last_snapshot(snap.node_id, live_snap)
                except (ConnectionError, RuntimeError, TimeoutError):
                    pass

            await run_db(
                self._session_factory,
                lambda db: TradingNodeRepository(db).update_status(
                    snap.node_id,
                    status=new_status,
                    control_host=data.get("control_host"),
                    control_port=data.get("control_port"),
                    container_id=data.get("container_id"),
                ),
            )
            return {
                "node_id": snap.node_id,
                "strategy_name": snap.strategy_name,
                "trading_mode": snap.trading_mode,
                "previous_status": prev_status,
                "new_status": new_status,
                "ok": True,
                "message": str(event.get("message") or "kill switch executed"),
            }

        results = list(await asyncio.gather(*(_halt_one(s) for s in targets)))
        succeeded = sum(1 for r in results if r["ok"])
        failed = len(results) - succeeded

        if targets:
            try:
                from app.services.equity_sampler import sample_user_equity

                await sample_user_equity(self._session_factory, self._user_pk, timeout_sec=3.0)
            except Exception:  # noqa: BLE001
                logger.warning("Post-kill-switch equity sample failed", exc_info=True)

        if not results:
            msg = f"No active strategies matched mode '{norm_mode}'."
        elif failed == 0:
            msg = f"Kill switch executed across {succeeded} node(s)."
        else:
            msg = f"Kill switch finished: {succeeded} succeeded, {failed} failed."

        return {
            "status": "ok" if failed == 0 else "partial_error",
            "message": msg,
            "mode": norm_mode,
            "close_positions": close_positions,
            "stop_containers": stop_containers,
            "targeted_count": len(results),
            "succeeded_count": succeeded,
            "failed_count": failed,
            "results": results,
            "executed_at": datetime.now(timezone.utc).isoformat(),
        }

    @staticmethod
    def _snapshot_node_row(row: Any) -> SimpleNamespace:
        return snapshot_node_row(row)

    async def _persist_last_snapshot(
        self, node_id: str, snapshot: dict[str, Any]
    ) -> None:
        await persist_last_snapshot(self._session_factory, node_id, snapshot)

    @staticmethod
    def _node_control_endpoint(snap: Any) -> tuple[str, int]:
        return node_control_endpoint(snap)

    @staticmethod
    def _live_differs_from_row(snap: Any, live: dict[str, Any] | None) -> bool:
        return live_differs_from_row(snap, live)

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
