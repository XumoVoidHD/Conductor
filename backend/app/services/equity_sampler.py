"""Periodic multi-tenant equity sampler service for all active Conductor accounts."""
from __future__ import annotations

import asyncio
from datetime import datetime
from datetime import timedelta
from datetime import timezone
import signal
from typing import Any
import uuid

from sqlalchemy.orm import Session
from sqlalchemy.orm import sessionmaker

from app.core.config import get_settings
from app.core.database import SessionLocal
from app.core.database import run_db
from app.core.logging import get_logger
from app.core.logging import setup_logging
from app.repositories.broker_profile_repository import BrokerProfileRepository
from app.repositories.equity_snapshot_repository import EquitySnapshotRepository
from app.repositories.trading_node_repository import TradingNodeRepository
from app.services.account_overview import aggregate_account_state
from app.services.node_control_client import fetch_node_snapshot
from app.services.node_results import compute_node_results
from app.services.node_snapshot_helpers import node_control_endpoint
from app.services.node_snapshot_helpers import offline_snapshot
from app.services.node_snapshot_helpers import persist_last_snapshot
from app.services.node_snapshot_helpers import snapshot_node_row

logger = get_logger(__name__)


async def _fetch_node_entry(
    session_factory: sessionmaker[Session],
    snap: Any,
    *,
    timeout_sec: float,
    persist_live: bool = True,
) -> tuple[Any, dict[str, Any], bool]:
    host, port = node_control_endpoint(snap)
    now_iso = datetime.now(timezone.utc).isoformat()
    effective_status = snap.status
    live_snapshot: dict[str, Any] | None = None
    reachable = False

    if str(snap.status or "").lower() != "stopped":
        try:
            live_snapshot = await fetch_node_snapshot(host, port, timeout_sec=timeout_sec)
            reachable = True
        except (ConnectionError, RuntimeError, TimeoutError):
            reachable = False

    if reachable and live_snapshot is not None:
        if persist_live:
            await persist_last_snapshot(session_factory, snap.node_id, live_snapshot)
        strategy_state = (live_snapshot.get("strategy") or {}).get("state")
        if strategy_state == "running":
            effective_status = "Running"
        elif strategy_state in {"stopped", "missing"}:
            if (live_snapshot.get("health") or {}).get("node_running"):
                effective_status = "Ready"
        raw_snapshot = live_snapshot
        snapshot_source = "live"
    elif isinstance(snap.last_snapshot, dict) and snap.last_snapshot:
        raw_snapshot = snap.last_snapshot
        snapshot_source = "cached"
    else:
        raw_snapshot = offline_snapshot(snap, host=host, port=port)
        snapshot_source = "offline"

    results = compute_node_results(
        raw_snapshot,
        node_id=snap.node_id,
        strategy_slug=snap.strategy_slug,
        strategy_name=snap.strategy_name,
        broker_adapter=snap.broker_adapter,
        trading_mode=snap.trading_mode,
        status=effective_status,
        reachable=reachable,
        snapshot_source=snapshot_source,  # type: ignore[arg-type]
        captured_at=str(raw_snapshot.get("captured_at") or now_iso),
        offline_reason=raw_snapshot.get("offline_reason"),
    )
    return snap, results, reachable


async def sample_user_equity(
    session_factory: sessionmaker[Session],
    user_id: uuid.UUID,
    *,
    timeout_sec: float = 4.0,
) -> list[Any]:
    """Capture and persist per-mode equity snapshots for one user's active nodes."""

    def _load(db: Session) -> tuple[list[Any], dict[str, str]]:
        rows = TradingNodeRepository(db).list_active_for_user(user_id)
        profiles = BrokerProfileRepository(db).list_for_user(user_id)
        labels = {str(p.id): p.label for p in profiles}
        return [snapshot_node_row(r) for r in rows], labels

    snaps, broker_labels = await run_db(session_factory, _load)
    if not snaps:
        return []

    entries = await asyncio.gather(
        *[
            _fetch_node_entry(session_factory, snap, timeout_sec=timeout_sec)
            for snap in snaps
        ],
    )

    by_mode: dict[str, list[tuple[Any, dict[str, Any], bool]]] = {}
    for entry in entries:
        mode_key = str(entry[0].trading_mode or "live").lower()
        by_mode.setdefault(mode_key, []).append(entry)

    now = datetime.now(timezone.utc)
    aggregates: list[tuple[str, dict[str, Any]]] = []
    for mode_key, mode_entries in by_mode.items():
        agg = aggregate_account_state(mode_entries, broker_labels=broker_labels)
        aggregates.append((mode_key, agg))

    def _save(db: Session) -> list[Any]:
        repo = EquitySnapshotRepository(db)
        saved: list[Any] = []
        for mode_key, agg in aggregates:
            saved.append(
                repo.record(
                    user_id=user_id,
                    trading_mode=mode_key,
                    currency=agg["currency"],
                    equity=agg["equity"],
                    balance=agg["balance"],
                    realized_pnl=agg["realized_pnl"],
                    unrealized_pnl=agg["unrealized_pnl"],
                    open_positions=agg["open_positions"],
                    running_nodes=agg["running_nodes"],
                    total_nodes=agg["total_nodes"],
                    breakdown={"accounts": agg["accounts"]},
                    captured_at=now,
                )
            )
        return saved

    return await run_db(session_factory, _save)


async def sample_all_users_once(
    session_factory: sessionmaker[Session] = SessionLocal,
) -> int:
    """Sample every user with at least one active trading node."""
    user_ids = await run_db(
        session_factory,
        lambda db: TradingNodeRepository(db).list_users_with_active_nodes(),
    )
    if not user_ids:
        return 0

    sem = asyncio.Semaphore(4)
    recorded = 0

    async def _run_one(uid: uuid.UUID) -> int:
        async with sem:
            try:
                rows = await sample_user_equity(session_factory, uid)
                return len(rows)
            except Exception:  # noqa: BLE001
                logger.exception("Equity sampling failed for user_id=%s", uid)
                return 0

    counts = await asyncio.gather(*(_run_one(uid) for uid in user_ids))
    recorded = sum(counts)
    return recorded


async def _run_loop() -> None:
    settings = get_settings()
    interval = max(15, int(settings.equity_sample_interval_sec))
    retention_days = max(1, int(settings.equity_snapshot_retention_days))
    stop_event = asyncio.Event()

    loop = asyncio.get_running_loop()
    for sig in (signal.SIGINT, signal.SIGTERM):
        try:
            loop.add_signal_handler(sig, stop_event.set)
        except NotImplementedError:
            pass

    logger.info(
        "Equity sampler started (interval=%ss, retention=%sd)",
        interval,
        retention_days,
    )
    last_prune = datetime.now(timezone.utc) - timedelta(hours=2)

    while not stop_event.is_set():
        try:
            count = await sample_all_users_once(SessionLocal)
            logger.debug("Sampled %d equity snapshot(s)", count)
        except Exception:  # noqa: BLE001
            logger.exception("Unexpected error during equity sampling cycle")

        now = datetime.now(timezone.utc)
        if (now - last_prune).total_seconds() >= 3600:
            cutoff = now - timedelta(days=retention_days)
            try:
                deleted = await run_db(
                    SessionLocal,
                    lambda db: EquitySnapshotRepository(db).prune_older_than(cutoff),
                )
                if deleted:
                    logger.info("Pruned %d expired equity snapshot(s)", deleted)
            except Exception:  # noqa: BLE001
                logger.exception("Failed pruning old equity snapshots")
            last_prune = now

        try:
            await asyncio.wait_for(stop_event.wait(), timeout=interval)
        except asyncio.TimeoutError:
            continue

    logger.info("Equity sampler shutting down")


def main() -> None:
    setup_logging()
    asyncio.run(_run_loop())


if __name__ == "__main__":
    main()
