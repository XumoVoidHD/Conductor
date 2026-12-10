"""Account-wide aggregation and equity curve construction with shared-broker deduplication."""
from __future__ import annotations

from datetime import datetime
from datetime import timezone
import math
from typing import Any

_STABLE_CURRENCIES = ("USDT", "USDC", "USD", "FDUSD", "BUSD")


def _finite(value: Any, default: float = 0.0) -> float:
    if value is None or isinstance(value, bool):
        return default
    try:
        num = float(value)
    except (TypeError, ValueError):
        return default
    return num if math.isfinite(num) else default


def _broker_account_key(node: Any, balances: list[dict[str, Any]]) -> tuple[str, str, str]:
    profile_id = getattr(node, "broker_profile_id", None)
    profile_part = str(profile_id) if profile_id is not None else f"env:{node.broker_adapter}"
    mode_part = str(getattr(node, "trading_mode", None) or "live").lower()
    account_id = ""
    for bal in balances:
        acc = bal.get("account_id")
        if acc:
            account_id = str(acc)
            break
    return (profile_part, mode_part, account_id or "default")


def _account_balance_summary(balances: list[dict[str, Any]]) -> tuple[float, str, list[dict[str, Any]]]:
    """Compute USD/primary account balance and non-zero/relevant currency rows."""
    by_currency: dict[str, dict[str, Any]] = {}
    for b in balances:
        cur = str(b.get("currency") or "").strip().upper()
        if not cur:
            continue
        total_num = _finite(b.get("total_num"))
        free_num = _finite(b.get("free"))
        locked_num = _finite(b.get("locked"))
        prev = by_currency.get(cur)
        if prev is None or total_num > prev["total"]:
            by_currency[cur] = {
                "currency": cur,
                "total": total_num,
                "free": free_num,
                "locked": locked_num,
            }

    stable_rows = [
        by_currency[c]
        for c in _STABLE_CURRENCIES
        if c in by_currency and by_currency[c]["total"] > 0
    ]
    if stable_rows:
        balance = sum(r["total"] for r in stable_rows)
        currency = "USD" if len(stable_rows) > 1 else stable_rows[0]["currency"]
    elif by_currency:
        non_zero = [r for r in by_currency.values() if r["total"] > 0]
        chosen = (
            max(non_zero, key=lambda r: r["total"])
            if non_zero
            else next(iter(by_currency.values()))
        )
        balance = chosen["total"]
        currency = chosen["currency"]
    else:
        balance = 0.0
        currency = "USD"

    visible_balances = sorted(
        [r for r in by_currency.values() if r["total"] > 0 or r["currency"] in _STABLE_CURRENCIES[:2]],
        key=lambda r: (-r["total"], r["currency"]),
    )
    return balance, currency, visible_balances


def _node_status_rank(status: str) -> int:
    low = (status or "").strip().lower()
    if low == "running":
        return 0
    if low in {"initializing", "ready"}:
        return 1
    if low == "stopped":
        return 2
    return 3


def aggregate_account_state(
    node_entries: list[tuple[Any, dict[str, Any], bool]],
    *,
    broker_labels: dict[str, str] | None = None,
) -> dict[str, Any]:
    """
    Aggregate metrics, balances, and node summaries across a list of
    ``(node_snap, node_results_dict, is_live)`` tuples.

    Deduplicates balances, positions, and orders when multiple trading nodes
    share the same broker account so totals are never double-counted.
    """
    labels = broker_labels or {}
    accounts_by_key: dict[tuple[str, str, str], dict[str, Any]] = {}
    open_pos_by_key: dict[tuple[Any, ...], tuple[bool, dict[str, Any]]] = {}
    closed_pos_by_key: dict[tuple[Any, ...], tuple[bool, dict[str, Any]]] = {}
    orders_by_key: dict[tuple[Any, ...], tuple[bool, dict[str, Any]]] = {}
    fill_counts_by_account: dict[tuple[str, str, str], int] = {}

    node_summaries: list[dict[str, Any]] = []
    running_nodes = 0
    ready_nodes = 0
    stopped_nodes = 0
    reachable_nodes = 0

    for node, res, is_live in node_entries:
        balances = list(res.get("balances") or [])
        acc_key = _broker_account_key(node, balances)
        profile_id = getattr(node, "broker_profile_id", None)
        profile_str = str(profile_id) if profile_id is not None else None
        acc_label = (
            labels.get(profile_str)
            if profile_str and profile_str in labels
            else f"{str(node.broker_adapter).replace('_', ' ').title()} ({acc_key[1]})"
        )

        # Keep freshest live balances for each unique broker account key.
        existing_acc = accounts_by_key.get(acc_key)
        has_balances = len(balances) > 0
        should_replace_acc = (
            existing_acc is None
            or (is_live and has_balances and not existing_acc["_is_live_balances"])
            or (has_balances and not existing_acc["_has_balances"])
        )
        if should_replace_acc:
            bal_val, bal_cur, bal_rows = _account_balance_summary(balances)
            accounts_by_key[acc_key] = {
                "account_key": ":".join(acc_key),
                "label": acc_label,
                "broker_adapter": str(node.broker_adapter),
                "trading_mode": acc_key[1],
                "account_id": acc_key[2] if acc_key[2] != "default" else None,
                "currency": bal_cur,
                "balance": bal_val,
                "unrealized_pnl": 0.0,
                "equity": bal_val,
                "open_positions": 0,
                "node_count": (existing_acc["node_count"] + 1) if existing_acc else 1,
                "balances": bal_rows,
                "_is_live_balances": is_live and has_balances,
                "_has_balances": has_balances,
            }
        else:
            existing_acc["node_count"] += 1

        # Deduplicate open positions per broker account.
        for pos in res.get("open_positions") or []:
            pos_id = pos.get("id") or f"{pos.get('instrument_id')}:{pos.get('opened_at')}"
            dedup_key = (acc_key, str(pos.get("instrument_id") or ""), str(pos_id))
            prev = open_pos_by_key.get(dedup_key)
            if prev is None or (is_live and not prev[0]):
                open_pos_by_key[dedup_key] = (is_live, {**pos, "_acc_key": acc_key})

        # Deduplicate closed positions per broker account.
        for pos in res.get("closed_positions") or []:
            pos_id = pos.get("id") or ""
            closed_ts = pos.get("closed_at") or pos.get("opened_at") or ""
            dedup_key = (
                acc_key,
                str(pos.get("instrument_id") or ""),
                str(pos_id),
                str(closed_ts),
                str(pos.get("realized_pnl_num") or ""),
            )
            prev = closed_pos_by_key.get(dedup_key)
            if prev is None or (is_live and not prev[0]):
                closed_pos_by_key[dedup_key] = (is_live, {**pos, "_acc_key": acc_key})

        # Deduplicate orders per broker account.
        for order in res.get("placed_orders") or []:
            oid = order.get("venue_order_id") or order.get("client_order_id")
            if not oid:
                oid = f"{order.get('instrument_id')}:{order.get('timestamp')}:{order.get('side')}"
            dedup_key = (acc_key, str(oid))
            prev = orders_by_key.get(dedup_key)
            if prev is None or (is_live and not prev[0]):
                orders_by_key[dedup_key] = (is_live, order)

        node_metrics = res.get("metrics") or {}
        node_fills = int(node_metrics.get("total_fills") or 0)
        fill_counts_by_account[acc_key] = max(
            fill_counts_by_account.get(acc_key, 0),
            node_fills,
        )

        eff_status = str(res.get("status") or getattr(node, "status", "") or "Stopped")
        eff_low = eff_status.strip().lower()
        if eff_low == "running":
            running_nodes += 1
        elif eff_low in {"ready", "initializing"}:
            ready_nodes += 1
        else:
            stopped_nodes += 1
        if bool(res.get("reachable")):
            reachable_nodes += 1

        cfg = getattr(node, "strategy_config", None) or {}
        instrument_id = cfg.get("instrument_id")
        if not instrument_id:
            for item in (res.get("open_positions") or []) + (res.get("placed_orders") or []):
                if item.get("instrument_id"):
                    instrument_id = str(item["instrument_id"])
                    break

        node_summaries.append(
            {
                "node_id": node.node_id,
                "strategy_slug": node.strategy_slug,
                "strategy_name": node.strategy_name,
                "broker_adapter": str(node.broker_adapter),
                "trading_mode": str(getattr(node, "trading_mode", None) or "live"),
                "status": eff_status,
                "reachable": bool(res.get("reachable")),
                "snapshot_source": str(res.get("snapshot_source") or "offline"),
                "instrument_id": str(instrument_id) if instrument_id else None,
                "currency": str(node_metrics.get("currency") or "USD"),
                "open_positions": int(node_metrics.get("open_trades") or 0),
                "open_orders": int(node_metrics.get("open_orders") or 0),
                "total_fills": node_fills,
                "realized_pnl": round(_finite(node_metrics.get("realized_pnl")), 6),
                "unrealized_pnl": round(_finite(node_metrics.get("unrealized_pnl")), 6),
                "total_pnl": round(_finite(node_metrics.get("total_pnl")), 6),
                "win_rate_pct": (
                    round(float(node_metrics["win_rate_pct"]), 2)
                    if node_metrics.get("win_rate_pct") is not None
                    else None
                ),
                "created_at": (
                    node.created_at.isoformat()
                    if getattr(node, "created_at", None) is not None
                    else None
                ),
            }
        )

    # Accumulate deduplicated unrealized PnL and open positions onto each account.
    dedup_open = [entry[1] for entry in open_pos_by_key.values()]
    dedup_closed = [entry[1] for entry in closed_pos_by_key.values()]
    dedup_orders = [entry[1] for entry in orders_by_key.values()]

    for pos in dedup_open:
        acc_key = pos["_acc_key"]
        acc = accounts_by_key.get(acc_key)
        if acc is not None:
            acc["open_positions"] += 1
            acc["unrealized_pnl"] += _finite(pos.get("unrealized_pnl_num"))

    for acc in accounts_by_key.values():
        acc["unrealized_pnl"] = round(acc["unrealized_pnl"], 6)
        acc["balance"] = round(acc["balance"], 6)
        acc["equity"] = round(acc["balance"] + acc["unrealized_pnl"], 6)
        acc.pop("_is_live_balances", None)
        acc.pop("_has_balances", None)

    total_balance = sum(a["balance"] for a in accounts_by_key.values())
    total_unrealized = sum(_finite(p.get("unrealized_pnl_num")) for p in dedup_open)
    total_equity = total_balance + total_unrealized

    closed_pnls = [
        _finite(p.get("realized_pnl_num"))
        for p in dedup_closed
        if p.get("realized_pnl_num") is not None
    ]
    total_realized = sum(closed_pnls)
    total_pnl = total_realized + total_unrealized
    winning_trades = sum(1 for x in closed_pnls if x > 0)
    losing_trades = sum(1 for x in closed_pnls if x < 0)
    gross_profit = sum(x for x in closed_pnls if x > 0)
    gross_loss = sum(x for x in closed_pnls if x < 0)
    win_rate_pct = (
        round((winning_trades / len(closed_pnls)) * 100.0, 2)
        if closed_pnls
        else None
    )
    profit_factor = (
        round(gross_profit / abs(gross_loss), 4)
        if gross_loss < 0 and math.isfinite(gross_profit / abs(gross_loss))
        else None
    )

    total_commissions = sum(
        _finite(p.get("commissions")) for p in (dedup_closed + dedup_open)
    )
    if total_commissions == 0.0:
        total_commissions = sum(_finite(o.get("commissions")) for o in dedup_orders)

    open_orders = sum(
        1 for o in dedup_orders if o.get("bucket") in {"open", "inflight"}
    )
    total_fills = sum(fill_counts_by_account.values())

    account_currencies = {a["currency"] for a in accounts_by_key.values() if a["currency"]}
    if len(account_currencies) == 1:
        summary_currency = next(iter(account_currencies))
    else:
        summary_currency = "USD"

    node_summaries.sort(
        key=lambda item: (_node_status_rank(item["status"]), item["node_id"]),
    )

    accounts_list = sorted(
        accounts_by_key.values(),
        key=lambda a: (-a["equity"], a["label"]),
    )

    return {
        "currency": summary_currency,
        "equity": round(total_equity, 6),
        "balance": round(total_balance, 6),
        "realized_pnl": round(total_realized, 6),
        "unrealized_pnl": round(total_unrealized, 6),
        "total_pnl": round(total_pnl, 6),
        "total_commissions": round(total_commissions, 6),
        "open_positions": len(dedup_open),
        "open_orders": open_orders,
        "closed_trades": len(closed_pnls),
        "winning_trades": winning_trades,
        "losing_trades": losing_trades,
        "win_rate_pct": win_rate_pct,
        "profit_factor": profit_factor,
        "total_fills": total_fills,
        "total_nodes": len(node_entries),
        "running_nodes": running_nodes,
        "ready_nodes": ready_nodes,
        "stopped_nodes": stopped_nodes,
        "reachable_nodes": reachable_nodes,
        "accounts": accounts_list,
        "nodes": node_summaries,
    }


def _downsample_points(points: list[dict[str, Any]], max_points: int) -> list[dict[str, Any]]:
    if len(points) <= max_points or max_points < 4:
        return points
    # Bucket downsampling preserving local min/max equity extrema per bucket + endpoints.
    inner = points[1:-1]
    buckets = max(1, (max_points - 2) // 2)
    step = len(inner) / buckets
    sampled: list[dict[str, Any]] = [points[0]]
    for i in range(buckets):
        start = int(i * step)
        end = min(len(inner), int((i + 1) * step))
        if start >= end:
            continue
        chunk = inner[start:end]
        lo = min(chunk, key=lambda p: p["equity"])
        hi = max(chunk, key=lambda p: p["equity"])
        if lo is hi:
            sampled.append(lo)
        elif lo["timestamp"] <= hi["timestamp"]:
            sampled.extend([lo, hi])
        else:
            sampled.extend([hi, lo])
    sampled.append(points[-1])
    return sampled


def _row_to_point(row: Any) -> dict[str, Any]:
    ts = row.captured_at
    if ts.tzinfo is None:
        ts = ts.replace(tzinfo=timezone.utc)
    return {
        "timestamp": ts.astimezone(timezone.utc).isoformat(),
        "equity": _finite(row.equity),
        "balance": _finite(row.balance),
        "realized_pnl": _finite(row.realized_pnl),
        "unrealized_pnl": _finite(row.unrealized_pnl),
        "open_positions": int(getattr(row, "open_positions", 0) or 0),
        "running_nodes": int(getattr(row, "running_nodes", 0) or 0),
    }


def _merge_all_modes_series(history_rows: list[Any]) -> list[dict[str, Any]]:
    """Combine per-mode series into a unified account curve using carry-forward per mode."""
    by_bucket: dict[datetime, dict[str, Any]] = {}
    for row in history_rows:
        ts = row.captured_at
        if ts.tzinfo is None:
            ts = ts.replace(tzinfo=timezone.utc)
        bucket = ts.astimezone(timezone.utc).replace(second=0, microsecond=0)
        mode_map = by_bucket.setdefault(bucket, {})
        mode_map[str(row.trading_mode or "paper")] = row

    latest_by_mode: dict[str, Any] = {}
    merged: list[dict[str, Any]] = []
    for bucket in sorted(by_bucket):
        latest_by_mode.update(by_bucket[bucket])
        merged.append(
            {
                "timestamp": bucket.isoformat(),
                "equity": sum(_finite(r.equity) for r in latest_by_mode.values()),
                "balance": sum(_finite(r.balance) for r in latest_by_mode.values()),
                "realized_pnl": sum(_finite(r.realized_pnl) for r in latest_by_mode.values()),
                "unrealized_pnl": sum(_finite(r.unrealized_pnl) for r in latest_by_mode.values()),
                "open_positions": sum(int(getattr(r, "open_positions", 0) or 0) for r in latest_by_mode.values()),
                "running_nodes": sum(int(getattr(r, "running_nodes", 0) or 0) for r in latest_by_mode.values()),
            }
        )
    return merged


def build_equity_curve(
    history_rows: list[Any],
    *,
    live_point: dict[str, Any] | None = None,
    mode: str = "all",
    max_points: int = 400,
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """Build normalized equity curve points (with drawdown/return %) and range metrics."""
    if mode == "all":
        raw_points = _merge_all_modes_series(history_rows)
    else:
        raw_points = [_row_to_point(row) for row in history_rows]

    if live_point is not None and math.isfinite(_finite(live_point.get("equity"), math.nan)):
        live_ts = str(live_point.get("timestamp") or datetime.now(timezone.utc).isoformat())
        should_append = True
        if raw_points:
            try:
                last_dt = datetime.fromisoformat(raw_points[-1]["timestamp"])
                live_dt = datetime.fromisoformat(live_ts)
                if (live_dt - last_dt).total_seconds() < 5.0:
                    should_append = False
            except ValueError:
                pass
        if should_append:
            raw_points.append(
                {
                    "timestamp": live_ts,
                    "equity": _finite(live_point.get("equity")),
                    "balance": _finite(live_point.get("balance")),
                    "realized_pnl": _finite(live_point.get("realized_pnl")),
                    "unrealized_pnl": _finite(live_point.get("unrealized_pnl")),
                    "open_positions": int(live_point.get("open_positions") or 0),
                    "running_nodes": int(live_point.get("running_nodes") or 0),
                }
            )

    if not raw_points:
        return [], {
            "max_drawdown_pct": 0.0,
            "equity_change": 0.0,
            "equity_change_pct": 0.0,
        }

    base_equity = raw_points[0]["equity"]
    peak = raw_points[0]["equity"]
    max_dd = 0.0
    enriched: list[dict[str, Any]] = []
    for pt in raw_points:
        eq = pt["equity"]
        if eq > peak:
            peak = eq
        dd_pct = ((eq - peak) / peak * 100.0) if peak > 0 else 0.0
        if dd_pct < max_dd:
            max_dd = dd_pct
        ret_pct = ((eq - base_equity) / base_equity * 100.0) if base_equity > 0 else 0.0
        enriched.append(
            {
                **pt,
                "equity": round(eq, 6),
                "balance": round(pt["balance"], 6),
                "realized_pnl": round(pt["realized_pnl"], 6),
                "unrealized_pnl": round(pt["unrealized_pnl"], 6),
                "return_pct": round(ret_pct, 4),
                "drawdown_pct": round(dd_pct, 4),
            }
        )

    first_eq = enriched[0]["equity"]
    last_eq = enriched[-1]["equity"]
    eq_change = round(last_eq - first_eq, 6)
    eq_change_pct = round(((last_eq - first_eq) / first_eq * 100.0), 4) if first_eq > 0 else 0.0

    return _downsample_points(enriched, max_points), {
        "max_drawdown_pct": round(max_dd, 4),
        "equity_change": eq_change,
        "equity_change_pct": eq_change_pct,
    }
