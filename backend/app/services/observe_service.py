"""Out-of-band observe business logic (snapshots, node results, traders, trades)."""
from __future__ import annotations

import asyncio
from datetime import datetime
from datetime import timedelta
from datetime import timezone
from types import SimpleNamespace
from typing import Any

from sqlalchemy.orm import Session

from app.core.database import run_db
from app.core.errors import BadGatewayError
from app.core.errors import NotFoundError
from app.repositories.broker_profile_repository import BrokerProfileRepository
from app.repositories.equity_snapshot_repository import EquitySnapshotRepository
from app.repositories.trading_node_repository import TradingNodeRepository
from app.services.node_snapshot_helpers import filter_node_items
from app.services.node_snapshot_helpers import node_control_endpoint
from app.services.node_snapshot_helpers import norm_lower
from app.services.node_snapshot_helpers import offline_snapshot
from app.services.node_snapshot_helpers import persist_last_snapshot
from app.services.node_snapshot_helpers import snapshot_node_row
from app.services.node_snapshot_helpers import timestamp_sort_key
from app.services.service_base import TenantServiceBase


class ObserveService(TenantServiceBase):
    """Tenant-scoped direct-TCP observe queries and cached snapshot fallbacks."""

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
            await self._persist_last_snapshot(snap.node_id, snapshot)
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

    async def get_node_results(self, node_ref: str) -> dict[str, Any]:
        """Compute live or last-cached trade/order/PnL results for one node."""
        from app.services.node_control_client import fetch_node_snapshot
        from app.services.node_results import compute_node_results

        def _load_ref_snap(db: Session) -> SimpleNamespace:
            row = TradingNodeRepository(db).get_by_ref(node_ref)
            if row is None or row.user_id != self._user_pk:
                raise NotFoundError(f"Node '{node_ref}' not found for your account.")
            return self._snapshot_node_row(row)

        snap = await run_db(self._session_factory, _load_ref_snap)
        host, port = self._node_control_endpoint(snap)
        now_iso = datetime.now(timezone.utc).isoformat()
        effective_status = snap.status

        try:
            live_snapshot = await fetch_node_snapshot(host, port)
            reachable = True
        except ConnectionError:
            reachable = False
            live_snapshot = None
        except RuntimeError as exc:
            raise BadGatewayError(str(exc)) from exc

        if reachable and live_snapshot is not None:
            await self._persist_last_snapshot(snap.node_id, live_snapshot)
            strategy_state = (live_snapshot.get("strategy") or {}).get("state")
            next_status: str | None = None
            if strategy_state == "running":
                next_status = "Running"
            elif strategy_state in {"stopped", "missing"}:
                if (live_snapshot.get("health") or {}).get("node_running"):
                    next_status = "Ready"
            if next_status is not None and next_status != snap.status:
                effective_status = next_status
                await run_db(
                    self._session_factory,
                    lambda db: TradingNodeRepository(db).update_status(
                        snap.node_id,
                        status=next_status,
                    ),
                )
            return compute_node_results(
                live_snapshot,
                node_id=snap.node_id,
                strategy_slug=snap.strategy_slug,
                strategy_name=snap.strategy_name,
                broker_adapter=snap.broker_adapter,
                trading_mode=snap.trading_mode,
                status=effective_status,
                reachable=True,
                snapshot_source="live",
                captured_at=str(live_snapshot.get("captured_at") or now_iso),
            )

        if snap.last_snapshot:
            cached_at = (
                snap.last_snapshot_at.isoformat()
                if snap.last_snapshot_at is not None
                else str(snap.last_snapshot.get("captured_at") or now_iso)
            )
            return compute_node_results(
                snap.last_snapshot,
                node_id=snap.node_id,
                strategy_slug=snap.strategy_slug,
                strategy_name=snap.strategy_name,
                broker_adapter=snap.broker_adapter,
                trading_mode=snap.trading_mode,
                status=effective_status,
                reachable=False,
                snapshot_source="cached",
                captured_at=cached_at,
                offline_reason=f"Worker is currently {effective_status}; showing last captured snapshot.",
            )

        offline_snap = self._offline_snapshot(snap, host=host, port=port)
        return compute_node_results(
            offline_snap,
            node_id=snap.node_id,
            strategy_slug=snap.strategy_slug,
            strategy_name=snap.strategy_name,
            broker_adapter=snap.broker_adapter,
            trading_mode=snap.trading_mode,
            status=effective_status,
            reachable=False,
            snapshot_source="offline",
            captured_at=now_iso,
            offline_reason=str(
                offline_snap.get("offline_reason") or "Worker is offline."
            ),
        )

    async def list_traders(
        self,
        *,
        limit: int = 50,
        offset: int = 0,
        node_id: str | None = None,
        broker: str | None = None,
    ) -> dict[str, Any]:
        """
        Phase-1 observe: batch lightweight trader summaries for the user's nodes.

        Pulls TCP ``summary`` (or snapshot fallback) per node with bounded
        concurrency. Offline nodes return a DB-backed stub.
        """
        from app.services.node_control_client import fetch_node_summary

        def _load_traders_snaps(db: Session) -> list[SimpleNamespace]:
            rows = TradingNodeRepository(db).list_active_for_user(self._user_pk)
            return [self._snapshot_node_row(row) for row in rows]

        items = await run_db(self._session_factory, _load_traders_snaps)
        items = filter_node_items(items, node_id=node_id, broker=broker)

        if not items:
            return {
                "status": "ok",
                "message": "0 trader(s)",
                "traders": [],
                "items": [],
                "trader_count": 0,
                "total": 0,
                "limit": limit,
                "offset": offset,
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
        total = len(traders)
        page = traders[offset : offset + limit]

        return {
            "status": "ok",
            "message": f"{total} trader(s)",
            "traders": page,
            "items": page,
            "trader_count": len(page),
            "total": total,
            "limit": limit,
            "offset": offset,
            "has_more": offset + len(page) < total,
            "captured_at": datetime.now(timezone.utc).isoformat(),
        }

    async def list_trades(
        self,
        *,
        limit: int = 50,
        offset: int = 0,
        node_id: str | None = None,
        broker: str | None = None,
        instrument: str | None = None,
        side: str | None = None,
        status_filter: str | None = None,
    ) -> dict[str, Any]:
        """
        Batch TCP snapshots and flatten open positions, orders, and fills
        across matching active nodes for the user.
        """
        from app.services.node_control_client import fetch_node_snapshot

        def _load_trades_snaps(db: Session) -> list[SimpleNamespace]:
            rows = TradingNodeRepository(db).list_active_for_user(self._user_pk)
            return [self._snapshot_node_row(row) for row in rows]

        items = await run_db(self._session_factory, _load_trades_snaps)
        items = filter_node_items(items, node_id=node_id, broker=broker)

        if not items:
            return {
                "status": "ok",
                "message": "0 node(s)",
                "positions": [],
                "closed_positions": [],
                "orders": [],
                "past_orders": [],
                "fills": [],
                "position_count": 0,
                "closed_position_count": 0,
                "order_count": 0,
                "past_order_count": 0,
                "fill_count": 0,
                "total_positions": 0,
                "total_closed_positions": 0,
                "total_orders": 0,
                "total_past_orders": 0,
                "total_fills": 0,
                "node_count": 0,
                "limit": limit,
                "offset": offset,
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
                    snapshot = await fetch_node_snapshot(
                        host,
                        port,
                        timeout_sec=15.0,
                    )
                except (ConnectionError, RuntimeError):
                    return {
                        "node_id": item.node_id,
                        "reachable": False,
                        "positions": [],
                        "closed_positions": [],
                        "orders": [],
                        "past_orders": [],
                        "fills": [],
                    }

            meta = _node_meta(item, snapshot, reachable=True)
            positions_block = snapshot.get("positions") or {}
            orders_block = snapshot.get("orders") or {}

            positions = [{**meta, **pos} for pos in (positions_block.get("open") or [])]
            closed_positions = [
                {**meta, **pos} for pos in (positions_block.get("closed") or [])
            ]
            orders: list[dict[str, Any]] = []
            for bucket in ("open", "inflight"):
                for order in orders_block.get(bucket) or []:
                    orders.append({**meta, **order, "order_bucket": bucket})
            past_orders = [
                {**meta, **order, "order_bucket": "closed"}
                for order in (orders_block.get("closed") or [])
            ]
            fills = [{**meta, **fill} for fill in (snapshot.get("fills") or [])]

            return {
                "node_id": item.node_id,
                "reachable": True,
                "positions": positions,
                "closed_positions": closed_positions,
                "orders": orders,
                "past_orders": past_orders,
                "fills": fills,
            }

        chunks = await asyncio.gather(*[_probe_with_sem(item) for item in items])

        positions: list[dict[str, Any]] = []
        closed_positions: list[dict[str, Any]] = []
        orders: list[dict[str, Any]] = []
        past_orders: list[dict[str, Any]] = []
        fills: list[dict[str, Any]] = []
        for chunk in chunks:
            positions.extend(chunk.get("positions") or [])
            closed_positions.extend(chunk.get("closed_positions") or [])
            orders.extend(chunk.get("orders") or [])
            past_orders.extend(chunk.get("past_orders") or [])
            fills.extend(chunk.get("fills") or [])

        positions.sort(key=timestamp_sort_key, reverse=True)
        closed_positions.sort(key=timestamp_sort_key, reverse=True)
        past_orders.sort(key=timestamp_sort_key, reverse=True)
        fills.sort(key=timestamp_sort_key, reverse=True)

        instrument_norm = norm_lower(instrument)
        side_norm = norm_lower(side)
        status_norm = norm_lower(status_filter)
        if instrument_norm is not None or side_norm is not None or status_norm is not None:

            def _matches_row(row: dict[str, Any]) -> bool:
                if (
                    instrument_norm is not None
                    and str(row.get("instrument_id") or "").lower() != instrument_norm
                ):
                    return False
                if (
                    side_norm is not None
                    and str(row.get("side") or "").lower() != side_norm
                ):
                    return False
                if status_norm is not None:
                    row_status = row.get("status") or row.get("order_bucket")
                    if str(row_status or "").lower() != status_norm:
                        return False
                return True

            positions = [row for row in positions if _matches_row(row)]
            closed_positions = [row for row in closed_positions if _matches_row(row)]
            orders = [row for row in orders if _matches_row(row)]
            past_orders = [row for row in past_orders if _matches_row(row)]
            fills = [row for row in fills if _matches_row(row)]

        total_positions = len(positions)
        total_closed_positions = len(closed_positions)
        total_orders = len(orders)
        total_past_orders = len(past_orders)
        total_fills = len(fills)

        pos_page = positions[offset : offset + limit]
        closed_pos_page = closed_positions[offset : offset + limit]
        ord_page = orders[offset : offset + limit]
        past_ord_page = past_orders[offset : offset + limit]
        fill_page = fills[offset : offset + limit]

        return {
            "status": "ok",
            "message": (
                f"{len(pos_page)} position(s), {len(ord_page)} order(s), "
                f"{len(past_ord_page)} past order(s), {len(fill_page)} fill(s) "
                f"across {len(items)} node(s)"
            ),
            "positions": pos_page,
            "closed_positions": closed_pos_page,
            "orders": ord_page,
            "past_orders": past_ord_page,
            "fills": fill_page,
            "position_count": len(pos_page),
            "closed_position_count": len(closed_pos_page),
            "order_count": len(ord_page),
            "past_order_count": len(past_ord_page),
            "fill_count": len(fill_page),
            "total_positions": total_positions,
            "total_closed_positions": total_closed_positions,
            "total_orders": total_orders,
            "total_past_orders": total_past_orders,
            "total_fills": total_fills,
            "node_count": len(items),
            "limit": limit,
            "offset": offset,
            "has_more": any(
                offset + limit < t
                for t in (
                    total_positions,
                    total_closed_positions,
                    total_orders,
                    total_past_orders,
                    total_fills,
                )
            ),
            "captured_at": datetime.now(timezone.utc).isoformat(),
        }

    async def list_nodes_metrics(self) -> dict[str, Any]:
        """Fetch live Docker CPU/memory/network metrics for this user's trading nodes."""
        from app.services.container_metrics import fetch_containers_metrics

        def _load_targets(db: Session) -> list[tuple[str, str]]:
            rows = TradingNodeRepository(db).list_active_for_user(self._user_pk)
            targets: list[tuple[str, str]] = []
            for row in rows:
                container_ref = row.container_id or row.container_name or f"conductor-{row.node_id}"
                targets.append((row.node_id, container_ref))
            return targets

        targets = await run_db(self._session_factory, _load_targets)
        metrics = await asyncio.to_thread(fetch_containers_metrics, targets)
        return {
            "metrics": metrics,
            "captured_at": datetime.now(timezone.utc).isoformat(),
        }

    async def get_account_overview(
        self,
        *,
        mode: str = "all",
        time_range: str = "24h",
    ) -> dict[str, Any]:
        """Return deduplicated account-wide KPIs, running nodes, and equity curve."""
        from app.services.account_overview import aggregate_account_state
        from app.services.account_overview import build_equity_curve
        from app.services.equity_sampler import _fetch_node_entry

        norm_mode = (mode or "all").strip().lower()
        if norm_mode not in {"all", "paper", "live"}:
            norm_mode = "all"

        norm_range = (time_range or "24h").strip().lower()
        range_deltas = {
            "1h": timedelta(hours=1),
            "24h": timedelta(hours=24),
            "7d": timedelta(days=7),
            "30d": timedelta(days=30),
        }
        now = datetime.now(timezone.utc)
        since = (now - range_deltas[norm_range]) if norm_range in range_deltas else None
        if norm_range not in range_deltas and norm_range != "all":
            norm_range = "24h"
            since = now - timedelta(hours=24)

        def _load_user_scope(db: Session) -> tuple[list[SimpleNamespace], dict[str, str]]:
            rows = TradingNodeRepository(db).list_active_for_user(self._user_pk)
            profiles = BrokerProfileRepository(db).list_for_user(self._user_pk)
            labels = {str(p.id): p.label for p in profiles}
            return [self._snapshot_node_row(r) for r in rows], labels

        all_snaps, broker_labels = await run_db(self._session_factory, _load_user_scope)
        filtered_snaps = [
            s
            for s in all_snaps
            if norm_mode == "all" or str(s.trading_mode or "live").lower() == norm_mode
        ]

        entries = await asyncio.gather(
            *[
                _fetch_node_entry(self._session_factory, snap, timeout_sec=4.0)
                for snap in filtered_snaps
            ],
        )
        agg = aggregate_account_state(entries, broker_labels=broker_labels)

        # Opportunistically record a snapshot per active mode if the latest point is stale.
        if entries:
            by_mode: dict[str, list[tuple[Any, dict[str, Any], bool]]] = {}
            for entry in entries:
                mk = str(entry[0].trading_mode or "live").lower()
                by_mode.setdefault(mk, []).append(entry)

            sample_interval = max(15, int(self._settings.equity_sample_interval_sec))

            def _maybe_record(db: Session) -> None:
                repo = EquitySnapshotRepository(db)
                for mk, mode_entries in by_mode.items():
                    latest = repo.get_latest(self._user_pk, mk)
                    if latest is not None:
                        latest_ts = latest.captured_at
                        if latest_ts.tzinfo is None:
                            latest_ts = latest_ts.replace(tzinfo=timezone.utc)
                        if (now - latest_ts).total_seconds() < sample_interval:
                            continue
                    mode_agg = (
                        agg
                        if len(by_mode) == 1 and norm_mode == mk
                        else aggregate_account_state(mode_entries, broker_labels=broker_labels)
                    )
                    repo.record(
                        user_id=self._user_pk,
                        trading_mode=mk,
                        currency=mode_agg["currency"],
                        equity=mode_agg["equity"],
                        balance=mode_agg["balance"],
                        realized_pnl=mode_agg["realized_pnl"],
                        unrealized_pnl=mode_agg["unrealized_pnl"],
                        open_positions=mode_agg["open_positions"],
                        running_nodes=mode_agg["running_nodes"],
                        total_nodes=mode_agg["total_nodes"],
                        breakdown={"accounts": mode_agg["accounts"]},
                        captured_at=now,
                    )

            await run_db(self._session_factory, _maybe_record)

        history_rows = await run_db(
            self._session_factory,
            lambda db: EquitySnapshotRepository(db).list_series(
                self._user_pk,
                trading_mode=norm_mode,
                since=since,
            ),
        )

        live_point = (
            {
                "timestamp": now.isoformat(),
                "equity": agg["equity"],
                "balance": agg["balance"],
                "realized_pnl": agg["realized_pnl"],
                "unrealized_pnl": agg["unrealized_pnl"],
                "open_positions": agg["open_positions"],
                "running_nodes": agg["running_nodes"],
            }
            if entries
            else None
        )
        curve_points, curve_metrics = build_equity_curve(
            history_rows,
            live_point=live_point,
            mode=norm_mode,
        )

        return {
            "mode": norm_mode,
            "range": norm_range,
            "summary": {
                "currency": agg["currency"],
                "equity": agg["equity"],
                "balance": agg["balance"],
                "realized_pnl": agg["realized_pnl"],
                "unrealized_pnl": agg["unrealized_pnl"],
                "total_pnl": agg["total_pnl"],
                "total_commissions": agg["total_commissions"],
                "equity_change": curve_metrics["equity_change"],
                "equity_change_pct": curve_metrics["equity_change_pct"],
                "max_drawdown_pct": curve_metrics["max_drawdown_pct"],
                "open_positions": agg["open_positions"],
                "open_orders": agg["open_orders"],
                "closed_trades": agg["closed_trades"],
                "winning_trades": agg["winning_trades"],
                "losing_trades": agg["losing_trades"],
                "win_rate_pct": agg["win_rate_pct"],
                "profit_factor": agg["profit_factor"],
                "total_fills": agg["total_fills"],
                "total_nodes": agg["total_nodes"],
                "running_nodes": agg["running_nodes"],
                "ready_nodes": agg["ready_nodes"],
                "stopped_nodes": agg["stopped_nodes"],
                "reachable_nodes": agg["reachable_nodes"],
                "max_trading_nodes": self._max_trading_nodes,
            },
            "equity_curve": curve_points,
            "accounts": agg["accounts"],
            "nodes": agg["nodes"],
            "captured_at": now.isoformat(),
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
    def _offline_snapshot(row: Any, *, host: str, port: int) -> dict[str, Any]:
        return offline_snapshot(row, host=host, port=port)
