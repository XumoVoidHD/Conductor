"""Shared trading-node row snapshot, endpoint, and offline-stub helpers."""
from __future__ import annotations

from datetime import datetime
from datetime import timezone
import math
from types import SimpleNamespace
from typing import Any

from sqlalchemy.orm import Session
from sqlalchemy.orm import sessionmaker

from app.core.database import run_db
from app.core.logging import get_logger
from app.repositories.trading_node_repository import TradingNodeRepository

logger = get_logger(__name__)


def timestamp_sort_key(row: dict[str, Any]) -> tuple[int, float, str]:
    """Return a comparable sort key across nanosecond, epoch, or ISO timestamps."""
    for field in (
        "ts_last",
        "ts_event",
        "ts_init",
        "timestamp",
        "ts_closed",
        "ts_opened",
    ):
        raw = row.get(field)
        if raw is None or raw == "":
            continue
        if isinstance(raw, (int, float)):
            return (1, float(raw), str(raw))
        text = str(raw).strip()
        if not text:
            continue
        try:
            return (1, float(text), text)
        except ValueError:
            pass
        try:
            iso = f"{text[:-1]}+00:00" if text.endswith("Z") else text
            dt = datetime.fromisoformat(iso)
            if dt.tzinfo is None:
                dt = dt.replace(tzinfo=timezone.utc)
            return (1, dt.timestamp(), text)
        except ValueError:
            return (1, 0.0, text)
    return (0, 0.0, "")


def norm_lower(value: str | None) -> str | None:
    if value is None:
        return None
    stripped = value.strip()
    return stripped.lower() if stripped else None


def norm_exact(value: str | None) -> str | None:
    if value is None:
        return None
    stripped = value.strip()
    return stripped if stripped else None


def filter_node_items(
    items: list[SimpleNamespace],
    *,
    node_id: str | None = None,
    broker: str | None = None,
) -> list[SimpleNamespace]:
    node_id_norm = norm_exact(node_id)
    broker_norm = norm_lower(broker)
    if node_id_norm is None and broker_norm is None:
        return items
    return [
        item
        for item in items
        if (node_id_norm is None or item.node_id == node_id_norm)
        and (
            broker_norm is None or str(item.broker_adapter or "").lower() == broker_norm
        )
    ]


def snapshot_node_row(row: Any) -> SimpleNamespace:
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
        trading_mode=getattr(row, "trading_mode", None) or "live",
        broker_profile_id=getattr(row, "broker_profile_id", None),
        runtime=getattr(row, "runtime", "docker"),
        status=row.status,
        control_host=getattr(row, "control_host", None),
        control_port=getattr(row, "control_port", None),
        container_id=getattr(row, "container_id", None),
        container_name=getattr(row, "container_name", None),
        bootstrap_path=getattr(row, "bootstrap_path", None),
        created_at=getattr(row, "created_at", None),
        stopped_at=getattr(row, "stopped_at", None),
        last_snapshot=getattr(row, "last_snapshot", None),
        last_snapshot_at=getattr(row, "last_snapshot_at", None),
    )


def sanitize_json_value(value: Any) -> Any:
    """Recursively replace non-finite floats (NaN/Inf) with None for Postgres JSONB."""
    if isinstance(value, float):
        return value if math.isfinite(value) else None
    if isinstance(value, dict):
        return {k: sanitize_json_value(v) for k, v in value.items()}
    if isinstance(value, list):
        return [sanitize_json_value(item) for item in value]
    if isinstance(value, tuple):
        return [sanitize_json_value(item) for item in value]
    return value


async def persist_last_snapshot(
    session_factory: sessionmaker[Session],
    node_id: str,
    snapshot: dict[str, Any],
) -> None:
    clean_snapshot = sanitize_json_value(snapshot)
    raw_ts = clean_snapshot.get("captured_at") if isinstance(clean_snapshot, dict) else None
    captured_at: datetime | None = None
    if isinstance(raw_ts, str) and raw_ts.strip():
        try:
            iso = f"{raw_ts[:-1]}+00:00" if raw_ts.endswith("Z") else raw_ts
            parsed = datetime.fromisoformat(iso)
            captured_at = (
                parsed if parsed.tzinfo else parsed.replace(tzinfo=timezone.utc)
            )
        except ValueError:
            captured_at = None
    try:
        await run_db(
            session_factory,
            lambda db: TradingNodeRepository(db).save_last_snapshot(
                node_id,
                clean_snapshot,
                captured_at=captured_at,
            ),
        )
    except Exception:  # noqa: BLE001
        logger.warning(
            "Failed to persist last_snapshot for node=%s", node_id, exc_info=True
        )


def node_control_endpoint(snap: Any) -> tuple[str, int]:
    host = snap.control_host or snap.container_name or f"conductor-{snap.node_id}"
    port = int(snap.control_port or 9000)
    return host, port


def live_differs_from_row(snap: Any, live: dict[str, Any] | None) -> bool:
    if not live:
        return False
    live_status = live.get("status")
    if live_status and str(live_status) != snap.status:
        return True
    if (
        live.get("control_host") is not None
        and live.get("control_host") != snap.control_host
    ):
        return True
    if (
        live.get("control_port") is not None
        and live.get("control_port") != snap.control_port
    ):
        return True
    if (
        live.get("container_id") is not None
        and live.get("container_id") != snap.container_id
    ):
        return True
    return False


def offline_snapshot(row: Any, *, host: str, port: int) -> dict[str, Any]:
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
