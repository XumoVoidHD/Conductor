"""Compute normalized trading performance & trade metrics from a node snapshot."""
from __future__ import annotations

from datetime import datetime
from datetime import timezone
from decimal import Decimal
import math
from typing import Any
from typing import Literal


_STABLE_CURRENCIES = ("USDT", "USDC", "USD", "FDUSD", "BUSD")


def parse_float(value: Any) -> float | None:
    """Parse an int/float/Decimal or underscore-formatted numeric string."""
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, (int, float, Decimal)):
        num = float(value)
        return num if math.isfinite(num) else None
    text = str(value).strip()
    if not text:
        return None
    low = text.lower()
    if low.startswith("<") or low in {"none", "nan", "nat", "inf", "-inf", "+inf"}:
        return None
    cleaned = text.replace("_", "")
    try:
        num = float(cleaned)
    except ValueError:
        return None
    return num if math.isfinite(num) else None


def parse_money_amount(value: Any) -> tuple[float | None, str | None]:
    """Parse a Nautilus Money string (e.g. '4_999.776 USDT') or numeric value."""
    if value is None or isinstance(value, bool):
        return None, None
    if isinstance(value, (int, float, Decimal)):
        num = float(value)
        return (num, None) if math.isfinite(num) else (None, None)
    text = str(value).strip()
    if not text or text.startswith("<"):
        return None, None
    parts = text.split()
    amount = parse_float(parts[0])
    if amount is None:
        return None, None
    currency = parts[1].strip() if len(parts) > 1 and parts[1].strip() else None
    return amount, currency


def format_timestamp(value: Any) -> str | None:
    """Convert Nautilus ns/ms/sec timestamps or ISO strings into UTC ISO-8601."""
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, datetime):
        dt = value if value.tzinfo else value.replace(tzinfo=timezone.utc)
        return dt.astimezone(timezone.utc).isoformat()

    raw_num: float | None = None
    if isinstance(value, (int, float)):
        raw_num = float(value)
    else:
        text = str(value).strip()
        if not text or text.lower() in {"none", "nan", "nat"}:
            return None
        if text.lstrip("-").isdigit():
            raw_num = float(text)
        else:
            try:
                iso = f"{text[:-1]}+00:00" if text.endswith("Z") else text
                dt = datetime.fromisoformat(iso)
                if dt.tzinfo is None:
                    dt = dt.replace(tzinfo=timezone.utc)
                return dt.astimezone(timezone.utc).isoformat()
            except ValueError:
                raw_num = parse_float(text)

    if raw_num is None or not math.isfinite(raw_num) or raw_num <= 0:
        return None

    if raw_num >= 1e16:
        seconds = raw_num / 1_000_000_000.0
    elif raw_num >= 1e12:
        seconds = raw_num / 1_000.0
    else:
        seconds = raw_num

    try:
        return datetime.fromtimestamp(seconds, timezone.utc).isoformat()
    except (OverflowError, OSError, ValueError):
        return None


def _timestamp_ns(value: Any) -> int:
    if value is None or isinstance(value, bool):
        return 0
    num = parse_float(value)
    if num is not None and num > 0:
        if num >= 1e16:
            return int(num)
        if num >= 1e12:
            return int(num * 1_000_000)
        return int(num * 1_000_000_000)
    iso = format_timestamp(value)
    if iso:
        try:
            dt = datetime.fromisoformat(iso)
            return int(dt.timestamp() * 1_000_000_000)
        except ValueError:
            return 0
    return 0


def sum_commissions(raw: Any) -> tuple[float, str | None]:
    """Sum Nautilus commission lists or scalar money strings."""
    if raw is None:
        return 0.0, None
    items = raw if isinstance(raw, (list, tuple, set)) else [raw]
    total = 0.0
    currency: str | None = None
    for item in items:
        amt, cur = parse_money_amount(item)
        if amt is not None:
            total += amt
        if cur and currency is None:
            currency = cur
    return total, currency


def _resolve_position_side(raw_side: Any, raw_entry: Any) -> str:
    side = str(raw_side or "").strip().upper()
    entry = str(raw_entry or "").strip().upper()
    if side in {"LONG", "SHORT"}:
        return side
    if entry == "BUY":
        return "LONG"
    if entry == "SELL":
        return "SHORT"
    return side or "UNKNOWN"


def _resolve_position_qty(pos: dict[str, Any]) -> str | None:
    qty_raw = pos.get("quantity")
    qty_num = parse_float(qty_raw)
    if qty_num is not None and qty_num > 0:
        return str(qty_raw)
    peak_raw = pos.get("peak_qty")
    peak_num = parse_float(peak_raw)
    if peak_num is not None and peak_num > 0:
        return str(peak_raw)
    return str(qty_raw) if qty_raw is not None else None


def _portfolio_currency_map(raw: Any) -> dict[str, float]:
    if not isinstance(raw, dict):
        return {}
    out: dict[str, float] = {}
    for k, v in raw.items():
        amt, cur = parse_money_amount(v)
        key = str(cur or k).strip()
        if amt is not None and key:
            out[key] = out.get(key, 0.0) + amt
    return out


def _infer_currency(
    closed_positions: list[dict[str, Any]],
    open_positions: list[dict[str, Any]],
    portfolio: dict[str, Any],
    balances: list[dict[str, Any]],
) -> str:
    for item in closed_positions + open_positions:
        if item.get("_currency"):
            return str(item["_currency"])
    for key in ("realized_pnls", "unrealized_pnls", "total_pnls"):
        cmap = _portfolio_currency_map(portfolio.get(key))
        if cmap:
            for stable in _STABLE_CURRENCIES:
                if stable in cmap:
                    return stable
            return next(iter(cmap))
    non_zero = [b for b in balances if (b.get("total_num") or 0.0) > 0 and b.get("currency")]
    for stable in _STABLE_CURRENCIES:
        if any(b["currency"] == stable for b in non_zero):
            return stable
    if non_zero:
        return str(non_zero[0]["currency"])
    for b in balances:
        if b.get("currency"):
            return str(b["currency"])
    return "USD"


def _reconstruct_closed_positions_from_orders(
    placed_orders: list[dict[str, Any]],
    currency: str,
) -> list[dict[str, Any]]:
    """Reconstruct closed netting position cycles from filled orders when ``positions.closed`` is empty.

    In Nautilus NETTING mode without ``position_snapshots`` in older node snapshots,
    reusing a ``PositionId`` overwrites the closed position when the next trade opens.
    """
    filled = [
        o
        for o in placed_orders
        if str(o.get("status") or "").upper() in {"FILLED", "PARTIALLY_FILLED"}
        and (parse_float(o.get("filled_qty")) or 0.0) > 0.0
        and o.get("avg_px") is not None
    ]
    if len(filled) < 2:
        return []

    filled_chrono = sorted(
        filled,
        key=lambda o: (int(o.get("_ts_ns") or 0), str(o.get("client_order_id") or "")),
    )

    state: dict[tuple[str, str], dict[str, Any]] = {}
    reconstructed: list[tuple[int, dict[str, Any]]] = []
    eps = 1e-12

    for order in filled_chrono:
        instr = str(order.get("instrument_id") or "")
        pos_key = str(order.get("position_id") or instr)
        group_key = (pos_key, instr)
        side_str = str(order.get("side") or "").upper()
        if side_str not in {"BUY", "SELL"}:
            continue

        qty = float(parse_float(order.get("filled_qty")) or 0.0)
        px = float(order["avg_px"])
        comm = float(order.get("commissions") or 0.0)
        ts_ns = int(order.get("_ts_ns") or 0)
        ts_iso = order.get("timestamp")
        delta = qty if side_str == "BUY" else -qty

        st = state.setdefault(
            group_key,
            {
                "net_qty": 0.0,
                "avg_entry": 0.0,
                "entry_comm": 0.0,
                "opened_ns": 0,
                "opened_at": None,
                "cycle": 0,
            },
        )
        net_qty = st["net_qty"]

        if abs(net_qty) <= eps:
            st["net_qty"] = delta
            st["avg_entry"] = px
            st["entry_comm"] = comm
            st["opened_ns"] = ts_ns
            st["opened_at"] = ts_iso
            continue

        if (net_qty > 0 and delta > 0) or (net_qty < 0 and delta < 0):
            new_abs = abs(net_qty) + abs(delta)
            st["avg_entry"] = (abs(net_qty) * st["avg_entry"] + abs(delta) * px) / new_abs
            st["net_qty"] = net_qty + delta
            st["entry_comm"] += comm
            continue

        # Reducing, closing, or flipping across zero.
        close_qty = min(abs(net_qty), abs(delta))
        frac_pos = close_qty / abs(net_qty)
        frac_fill = close_qty / abs(delta)
        used_entry_comm = st["entry_comm"] * frac_pos
        used_exit_comm = comm * frac_fill
        st["entry_comm"] -= used_entry_comm
        remaining_comm = comm - used_exit_comm

        if net_qty > 0:
            pos_side = "LONG"
            entry_side = "BUY"
            gross_pnl = (px - st["avg_entry"]) * close_qty
        else:
            pos_side = "SHORT"
            entry_side = "SELL"
            gross_pnl = (st["avg_entry"] - px) * close_qty

        total_comm = used_entry_comm + used_exit_comm
        rpnl = gross_pnl - total_comm
        outcome = "WIN" if rpnl > 0 else ("LOSS" if rpnl < 0 else "BREAKEVEN")
        opened_ns = int(st["opened_ns"] or 0)
        duration_seconds = (
            round((ts_ns - opened_ns) / 1_000_000_000.0, 3)
            if opened_ns > 0 and ts_ns >= opened_ns
            else None
        )
        notional = st["avg_entry"] * close_qty
        realized_return = (rpnl / notional) if notional > 0 else 0.0
        st["cycle"] += 1

        reconstructed.append(
            (
                ts_ns,
                {
                    "id": f"{pos_key}#{st['cycle']}",
                    "instrument_id": instr or None,
                    "side": pos_side,
                    "entry": entry_side,
                    "status": "CLOSED",
                    "outcome": outcome,
                    "quantity": f"{close_qty:.4f}".rstrip("0").rstrip(".") or "0",
                    "avg_px_open": st["avg_entry"],
                    "avg_px_close": px,
                    "realized_pnl": f"{rpnl:.8f} {currency}".strip(),
                    "realized_pnl_num": rpnl,
                    "unrealized_pnl": None,
                    "unrealized_pnl_num": None,
                    "realized_return": realized_return,
                    "commissions": total_comm,
                    "duration_seconds": duration_seconds,
                    "opened_at": st["opened_at"],
                    "closed_at": ts_iso,
                    "_currency": currency,
                },
            ),
        )

        new_net = net_qty + delta
        if abs(new_net) <= eps:
            st["net_qty"] = 0.0
            st["avg_entry"] = 0.0
            st["entry_comm"] = 0.0
            st["opened_ns"] = 0
            st["opened_at"] = None
        elif (new_net > 0 and delta > 0) or (new_net < 0 and delta < 0):
            st["net_qty"] = new_net
            st["avg_entry"] = px
            st["entry_comm"] = remaining_comm
            st["opened_ns"] = ts_ns
            st["opened_at"] = ts_iso
        else:
            st["net_qty"] = new_net

    reconstructed.sort(key=lambda pair: pair[0])
    return [item for _, item in reconstructed]


def compute_node_results(
    snapshot: dict[str, Any],
    *,
    node_id: str,
    strategy_slug: str,
    strategy_name: str,
    broker_adapter: str,
    trading_mode: str,
    status: str,
    reachable: bool,
    snapshot_source: Literal["live", "cached", "offline"],
    captured_at: str,
    offline_reason: str | None = None,
) -> dict[str, Any]:
    """Compute normalized trading performance & breakdown from a node snapshot."""
    positions_block = snapshot.get("positions") or {}
    orders_block = snapshot.get("orders") or {}
    portfolio = snapshot.get("portfolio") or {}

    open_positions: list[dict[str, Any]] = []
    for raw in positions_block.get("open") or []:
        upnl_num, upnl_cur = parse_money_amount(raw.get("unrealized_pnl"))
        rpnl_num, rpnl_cur = parse_money_amount(raw.get("realized_pnl"))
        comm_num, comm_cur = sum_commissions(raw.get("commissions"))
        open_positions.append(
            {
                "id": raw.get("id"),
                "instrument_id": raw.get("instrument_id"),
                "side": _resolve_position_side(raw.get("side"), raw.get("entry")),
                "entry": raw.get("entry"),
                "status": "OPEN",
                "outcome": None,
                "quantity": _resolve_position_qty(raw),
                "avg_px_open": parse_float(raw.get("avg_px_open")),
                "avg_px_close": parse_float(raw.get("avg_px_close")),
                "realized_pnl": raw.get("realized_pnl"),
                "realized_pnl_num": rpnl_num,
                "unrealized_pnl": raw.get("unrealized_pnl")
                if not str(raw.get("unrealized_pnl") or "").startswith("<")
                else None,
                "unrealized_pnl_num": upnl_num,
                "realized_return": parse_float(raw.get("realized_return")),
                "commissions": comm_num,
                "duration_seconds": None,
                "opened_at": format_timestamp(raw.get("ts_opened")),
                "closed_at": None,
                "_currency": upnl_cur or rpnl_cur or comm_cur,
            },
        )

    closed_raw: list[tuple[int, dict[str, Any]]] = []
    for idx, raw in enumerate(positions_block.get("closed") or []):
        rpnl_num, rpnl_cur = parse_money_amount(raw.get("realized_pnl"))
        comm_num, comm_cur = sum_commissions(raw.get("commissions"))
        if rpnl_num is None:
            outcome = "UNKNOWN"
        elif rpnl_num > 0:
            outcome = "WIN"
        elif rpnl_num < 0:
            outcome = "LOSS"
        else:
            outcome = "BREAKEVEN"

        dur_ns = parse_float(raw.get("duration_ns"))
        ts_open_ns = _timestamp_ns(raw.get("ts_opened"))
        ts_close_ns = _timestamp_ns(raw.get("ts_closed"))
        if dur_ns is not None and dur_ns >= 0:
            duration_seconds = round(dur_ns / 1_000_000_000.0, 3)
        elif ts_open_ns > 0 and ts_close_ns >= ts_open_ns:
            duration_seconds = round((ts_close_ns - ts_open_ns) / 1_000_000_000.0, 3)
        else:
            duration_seconds = None

        closed_raw.append(
            (
                ts_close_ns or ts_open_ns or idx,
                {
                    "id": raw.get("id"),
                    "instrument_id": raw.get("instrument_id"),
                    "side": _resolve_position_side(raw.get("side"), raw.get("entry")),
                    "entry": raw.get("entry"),
                    "status": "CLOSED",
                    "outcome": outcome,
                    "quantity": _resolve_position_qty(raw),
                    "avg_px_open": parse_float(raw.get("avg_px_open")),
                    "avg_px_close": parse_float(raw.get("avg_px_close")),
                    "realized_pnl": raw.get("realized_pnl"),
                    "realized_pnl_num": rpnl_num,
                    "unrealized_pnl": None,
                    "unrealized_pnl_num": None,
                    "realized_return": parse_float(raw.get("realized_return")),
                    "commissions": comm_num,
                    "duration_seconds": duration_seconds,
                    "opened_at": format_timestamp(raw.get("ts_opened")),
                    "closed_at": format_timestamp(raw.get("ts_closed")),
                    "_currency": rpnl_cur or comm_cur,
                },
            ),
        )

    # Sort chronologically for streak calculation, then reverse for display.
    closed_chrono = [item for _, item in sorted(closed_raw, key=lambda pair: pair[0])]
    closed_positions = list(reversed(closed_chrono))

    # Balances
    balances: list[dict[str, Any]] = []
    for acct in snapshot.get("balances") or []:
        acct_id = acct.get("id")
        acct_type = acct.get("account_type")
        for bal in acct.get("balances") or []:
            total_num, _ = parse_money_amount(bal.get("total"))
            balances.append(
                {
                    "account_id": acct_id,
                    "account_type": acct_type,
                    "currency": bal.get("currency"),
                    "total": bal.get("total"),
                    "free": bal.get("free"),
                    "locked": bal.get("locked"),
                    "total_num": total_num,
                },
            )
    balances.sort(
        key=lambda b: (
            0 if (b.get("total_num") or 0.0) > 0 else 1,
            -(b.get("total_num") or 0.0),
            str(b.get("currency") or ""),
        ),
    )

    currency = _infer_currency(closed_positions, open_positions, portfolio, balances)

    # Deduplicate placed orders across open, inflight, closed (open/inflight win priority).
    placed_orders: list[dict[str, Any]] = []
    seen_order_ids: set[str] = set()
    for bucket in ("open", "inflight", "closed"):
        for raw in orders_block.get(bucket) or []:
            coid = raw.get("client_order_id")
            if coid:
                key = str(coid)
                if key in seen_order_ids:
                    continue
                seen_order_ids.add(key)
            comm_num, _ = sum_commissions(raw.get("commissions"))
            ts_val = raw.get("ts_last") or raw.get("ts_init")
            placed_orders.append(
                {
                    "client_order_id": coid,
                    "venue_order_id": raw.get("venue_order_id"),
                    "position_id": raw.get("position_id"),
                    "instrument_id": raw.get("instrument_id"),
                    "side": raw.get("side"),
                    "order_type": raw.get("order_type"),
                    "status": raw.get("status"),
                    "bucket": bucket,
                    "quantity": raw.get("quantity"),
                    "filled_qty": raw.get("filled_qty"),
                    "leaves_qty": raw.get("leaves_qty"),
                    "price": raw.get("price"),
                    "avg_px": parse_float(raw.get("avg_px")),
                    "commissions": comm_num,
                    "timestamp": format_timestamp(ts_val),
                    "_ts_ns": _timestamp_ns(ts_val),
                },
            )
    placed_orders.sort(key=lambda o: o.get("_ts_ns", 0), reverse=True)
    if not closed_chrono and placed_orders:
        reconstructed = _reconstruct_closed_positions_from_orders(placed_orders, currency)
        if reconstructed:
            closed_chrono = reconstructed
            closed_positions = list(reversed(closed_chrono))
    for o in placed_orders:
        o.pop("_ts_ns", None)

    fills: list[dict[str, Any]] = []
    for raw in snapshot.get("fills") or []:
        ts_val = raw.get("ts_last") or raw.get("timestamp")
        fills.append(
            {
                "client_order_id": raw.get("client_order_id"),
                "instrument_id": raw.get("instrument_id"),
                "side": raw.get("side"),
                "filled_qty": raw.get("filled_qty"),
                "avg_px": parse_float(raw.get("avg_px")),
                "status": raw.get("status"),
                "timestamp": format_timestamp(ts_val),
                "_ts_ns": _timestamp_ns(ts_val),
            },
        )
    fills.sort(key=lambda f: f.pop("_ts_ns", 0), reverse=True)

    # Aggregate PnL metrics
    pos_realized_vals = [
        p["realized_pnl_num"]
        for p in (closed_positions + open_positions)
        if p.get("realized_pnl_num") is not None
    ]
    if pos_realized_vals:
        realized_pnl = sum(pos_realized_vals)
    else:
        port_realized = _portfolio_currency_map(portfolio.get("realized_pnls"))
        realized_pnl = port_realized.get(currency, sum(port_realized.values()) if port_realized else 0.0)

    pos_unrealized_vals = [
        p["unrealized_pnl_num"]
        for p in open_positions
        if p.get("unrealized_pnl_num") is not None
    ]
    if pos_unrealized_vals:
        unrealized_pnl = sum(pos_unrealized_vals)
    else:
        port_unrealized = _portfolio_currency_map(portfolio.get("unrealized_pnls"))
        unrealized_pnl = port_unrealized.get(
            currency,
            sum(port_unrealized.values()) if port_unrealized else 0.0,
        )

    total_pnl = realized_pnl + unrealized_pnl

    closed_pnls = [
        p["realized_pnl_num"]
        for p in closed_chrono
        if p.get("realized_pnl_num") is not None
    ]
    winning_pnls = [x for x in closed_pnls if x > 0]
    losing_pnls = [x for x in closed_pnls if x < 0]
    breakeven_trades = sum(1 for x in closed_pnls if x == 0)
    winning_trades = len(winning_pnls)
    losing_trades = len(losing_pnls)

    gross_profit = sum(winning_pnls)
    gross_loss = sum(losing_pnls)
    win_rate_pct = (winning_trades / len(closed_pnls)) * 100.0 if closed_pnls else None
    loss_rate_pct = (losing_trades / len(closed_pnls)) * 100.0 if closed_pnls else None
    profit_factor = (
        gross_profit / abs(gross_loss)
        if gross_loss < 0 and math.isfinite(gross_profit / abs(gross_loss))
        else None
    )
    avg_trade_pnl = sum(closed_pnls) / len(closed_pnls) if closed_pnls else None
    avg_win = gross_profit / winning_trades if winning_trades > 0 else None
    avg_loss = gross_loss / losing_trades if losing_trades > 0 else None
    largest_win = max(winning_pnls) if winning_pnls else None
    largest_loss = min(losing_pnls) if losing_pnls else None
    payoff_ratio = (
        avg_win / abs(avg_loss)
        if avg_win is not None and avg_loss is not None and avg_loss < 0
        else None
    )

    max_win_streak = 0
    max_loss_streak = 0
    cur_win = 0
    cur_loss = 0
    for pnl in closed_pnls:
        if pnl > 0:
            cur_win += 1
            cur_loss = 0
            max_win_streak = max(max_win_streak, cur_win)
        elif pnl < 0:
            cur_loss += 1
            cur_win = 0
            max_loss_streak = max(max_loss_streak, cur_loss)
        else:
            cur_win = 0
            cur_loss = 0

    durations = [
        p["duration_seconds"]
        for p in closed_positions
        if p.get("duration_seconds") is not None
    ]
    avg_duration_seconds = sum(durations) / len(durations) if durations else None

    total_commissions = sum(
        float(p.get("commissions") or 0.0) for p in (closed_positions + open_positions)
    )
    if total_commissions == 0.0:
        total_commissions = sum(float(o.get("commissions") or 0.0) for o in placed_orders)

    # Order breakdown counts
    open_orders = sum(1 for o in placed_orders if o.get("bucket") in {"open", "inflight"})
    filled_orders = sum(
        1
        for o in placed_orders
        if str(o.get("status") or "").upper() in {"FILLED", "PARTIALLY_FILLED"}
    )
    canceled_orders = sum(
        1
        for o in placed_orders
        if str(o.get("status") or "").upper() in {"CANCELED", "CANCELLED", "EXPIRED"}
    )
    rejected_orders = sum(
        1
        for o in placed_orders
        if str(o.get("status") or "").upper() in {"REJECTED", "DENIED"}
    )
    buy_orders = sum(1 for o in placed_orders if str(o.get("side") or "").upper() == "BUY")
    sell_orders = sum(1 for o in placed_orders if str(o.get("side") or "").upper() == "SELL")

    for item in open_positions + closed_positions:
        item.pop("_currency", None)

    open_count = len(open_positions)
    closed_count = len(closed_positions)
    total_fills = max(int(snapshot.get("fills_total") or 0), len(fills))

    return {
        "node_id": node_id,
        "strategy_slug": strategy_slug,
        "strategy_name": strategy_name,
        "broker_adapter": broker_adapter,
        "trading_mode": trading_mode,
        "status": status,
        "reachable": reachable,
        "snapshot_source": snapshot_source,
        "captured_at": captured_at,
        "offline_reason": offline_reason,
        "metrics": {
            "currency": currency,
            "total_trades": open_count + closed_count,
            "open_trades": open_count,
            "closed_trades": closed_count,
            "placed_orders": len(placed_orders),
            "open_orders": open_orders,
            "filled_orders": filled_orders,
            "canceled_orders": canceled_orders,
            "rejected_orders": rejected_orders,
            "buy_orders": buy_orders,
            "sell_orders": sell_orders,
            "total_fills": total_fills,
            "winning_trades": winning_trades,
            "losing_trades": losing_trades,
            "breakeven_trades": breakeven_trades,
            "win_rate_pct": win_rate_pct,
            "loss_rate_pct": loss_rate_pct,
            "realized_pnl": realized_pnl,
            "unrealized_pnl": unrealized_pnl,
            "total_pnl": total_pnl,
            "gross_profit": gross_profit,
            "gross_loss": gross_loss,
            "profit_factor": profit_factor,
            "avg_trade_pnl": avg_trade_pnl,
            "avg_win": avg_win,
            "avg_loss": avg_loss,
            "largest_win": largest_win,
            "largest_loss": largest_loss,
            "payoff_ratio": payoff_ratio,
            "max_win_streak": max_win_streak,
            "max_loss_streak": max_loss_streak,
            "total_commissions": total_commissions,
            "avg_duration_seconds": avg_duration_seconds,
        },
        "open_positions": open_positions,
        "closed_positions": closed_positions,
        "placed_orders": placed_orders,
        "fills": fills,
        "balances": balances,
    }
