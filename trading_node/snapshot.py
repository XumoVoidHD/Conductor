"""Build an on-demand snapshot of Nautilus TradingNode state.

Called on the node's event loop thread. Each section is best-effort so a
missing Nautilus API never fails the whole response.
"""
from __future__ import annotations

from datetime import datetime
from datetime import timezone
from enum import Enum
from typing import Any

from nautilus_trader.live.node import TradingNode
from nautilus_trader.model.identifiers import StrategyId
from nautilus_trader.trading.strategy import Strategy


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _safe_str(value: Any) -> str | None:
    if value is None:
        return None
    try:
        return str(value)
    except Exception:  # noqa: BLE001
        return repr(value)


def _enum_str(value: Any) -> str | None:
    if value is None:
        return None
    if isinstance(value, Enum) or (isinstance(value, int) and not isinstance(value, bool)):
        name = getattr(value, "name", None)
        if isinstance(name, str) and name:
            return name
    return _safe_str(value)


def _safe_float(value: Any) -> float | None:
    if value is None:
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _to_jsonable(value: Any, *, depth: int = 0) -> Any:
    if value is None:
        return None
    if isinstance(value, int) and not isinstance(value, bool):
        name = getattr(value, "name", None)
        if isinstance(name, str) and name:
            return name
    if isinstance(value, (bool, int, float, str)):
        return value
    if depth > 4:
        return _safe_str(value)
    if isinstance(value, dict):
        return {str(k): _to_jsonable(v, depth=depth + 1) for k, v in value.items()}
    if isinstance(value, (list, tuple, set)):
        return [_to_jsonable(v, depth=depth + 1) for v in value]
    if hasattr(value, "to_dict"):
        try:
            return _to_jsonable(value.to_dict(), depth=depth + 1)
        except Exception:  # noqa: BLE001
            pass
    return _safe_str(value)


def _call(obj: Any, method: str, *args: Any, default: Any = None) -> Any:
    fn = getattr(obj, method, None)
    if not callable(fn):
        return default
    try:
        return fn(*args)
    except TypeError:
        try:
            return fn()
        except Exception:  # noqa: BLE001
            return default
    except Exception:  # noqa: BLE001
        return default


def _resolve_commissions(obj: Any) -> list[str]:
    raw = getattr(obj, "commissions", None)
    if callable(raw):
        try:
            raw = raw()
        except Exception:  # noqa: BLE001
            return []
    if raw is None:
        return []
    if isinstance(raw, (list, tuple, set)):
        return [s for s in (_safe_str(item) for item in raw) if s is not None]
    single = _safe_str(raw)
    return [single] if single is not None else []


def _lookup_mark_price(cache: Any, instrument_id: Any) -> Any:
    if cache is None or instrument_id is None:
        return None
    try:
        from nautilus_trader.model.enums import PriceType
    except Exception:  # noqa: BLE001
        PriceType = None

    if PriceType is not None:
        for pt_name in ("LAST", "MID", "MARK"):
            pt = getattr(PriceType, pt_name, None)
            if pt is None:
                continue
            price = _call(cache, "price", instrument_id, pt, default=None)
            if price is not None:
                return price

    tick = _call(cache, "trade_tick", instrument_id, default=None)
    if tick is not None and getattr(tick, "price", None) is not None:
        return tick.price

    bar_types = _call(cache, "bar_types", default=[]) or []
    for bt in bar_types:
        if getattr(bt, "instrument_id", None) == instrument_id or str(bt).startswith(f"{instrument_id}-"):
            bar = _call(cache, "bar", bt, default=None)
            if bar is not None and getattr(bar, "close", None) is not None:
                return bar.close
    return None


def _resolve_position_unrealized_pnl(
    position: Any,
    *,
    portfolio: Any = None,
    cache: Any = None,
) -> str | None:
    if getattr(position, "is_closed", False):
        return None
    raw = getattr(position, "unrealized_pnl", None)
    if raw is None:
        return None
    if not callable(raw):
        return _safe_str(raw)

    instrument_id = getattr(position, "instrument_id", None)
    try:
        price = _lookup_mark_price(cache, instrument_id)
        if price is not None:
            val = raw(price)
            if val is not None:
                return _safe_str(val)
    except Exception:  # noqa: BLE001
        pass

    if portfolio is not None and instrument_id is not None:
        port_fn = getattr(portfolio, "unrealized_pnl", None)
        if callable(port_fn):
            try:
                val = port_fn(instrument_id)
                if val is not None:
                    return _safe_str(val)
            except Exception:  # noqa: BLE001
                pass
    return None


def _serialize_order(order: Any) -> dict[str, Any]:
    return {
        "client_order_id": _safe_str(getattr(order, "client_order_id", None)),
        "venue_order_id": _safe_str(getattr(order, "venue_order_id", None)),
        "position_id": _safe_str(getattr(order, "position_id", None)),
        "instrument_id": _safe_str(getattr(order, "instrument_id", None)),
        "side": _enum_str(getattr(order, "side", None)),
        "order_type": _enum_str(getattr(order, "order_type", None)),
        "status": _enum_str(getattr(order, "status", None)),
        "quantity": _safe_str(getattr(order, "quantity", None)),
        "filled_qty": _safe_str(getattr(order, "filled_qty", None)),
        "leaves_qty": _safe_str(getattr(order, "leaves_qty", None)),
        "price": _safe_str(getattr(order, "price", None)),
        "avg_px": _safe_str(getattr(order, "avg_px", None)),
        "ts_init": _safe_str(getattr(order, "ts_init", None)),
        "ts_last": _safe_str(getattr(order, "ts_last", None)),
        "commissions": _resolve_commissions(order),
        "strategy_id": _safe_str(getattr(order, "strategy_id", None)),
    }


def _serialize_position(
    position: Any,
    *,
    portfolio: Any = None,
    cache: Any = None,
) -> dict[str, Any]:
    return {
        "id": _safe_str(getattr(position, "id", None)),
        "instrument_id": _safe_str(getattr(position, "instrument_id", None)),
        "entry": _enum_str(getattr(position, "entry", None)),
        "side": _enum_str(getattr(position, "side", None)),
        "quantity": _safe_str(getattr(position, "quantity", None)),
        "peak_qty": _safe_str(getattr(position, "peak_qty", None)),
        "avg_px_open": _safe_str(getattr(position, "avg_px_open", None)),
        "avg_px_close": _safe_str(getattr(position, "avg_px_close", None)),
        "realized_pnl": _safe_str(getattr(position, "realized_pnl", None)),
        "unrealized_pnl": _resolve_position_unrealized_pnl(
            position,
            portfolio=portfolio,
            cache=cache,
        ),
        "realized_return": _safe_float(getattr(position, "realized_return", None)),
        "commissions": _resolve_commissions(position),
        "duration_ns": _safe_str(getattr(position, "duration_ns", None)),
        "opening_order_id": _safe_str(getattr(position, "opening_order_id", None)),
        "closing_order_id": _safe_str(getattr(position, "closing_order_id", None)),
        "ts_opened": _safe_str(getattr(position, "ts_opened", None)),
        "ts_closed": _safe_str(getattr(position, "ts_closed", None)),
        "is_open": bool(getattr(position, "is_open", False)),
        "is_closed": bool(getattr(position, "is_closed", False)),
    }


def _serialize_account(account: Any) -> dict[str, Any]:
    balances = []
    raw_balances = getattr(account, "balances", None)
    if callable(raw_balances):
        try:
            raw_balances = raw_balances()
        except Exception:  # noqa: BLE001
            raw_balances = None
    if isinstance(raw_balances, dict):
        for currency, balance in raw_balances.items():
            balances.append(
                {
                    "currency": _safe_str(currency),
                    "total": _safe_str(getattr(balance, "total", balance)),
                    "locked": _safe_str(getattr(balance, "locked", None)),
                    "free": _safe_str(getattr(balance, "free", None)),
                },
            )
    return {
        "id": _safe_str(getattr(account, "id", None)),
        "account_type": _enum_str(getattr(account, "account_type", None)),
        "base_currency": _safe_str(getattr(account, "base_currency", None)),
        "balances": balances,
        "raw": _to_jsonable(account),
    }


def _serialize_instrument(instrument: Any) -> dict[str, Any]:
    return {
        "id": _safe_str(getattr(instrument, "id", None)),
        "raw_symbol": _safe_str(getattr(instrument, "raw_symbol", None)),
        "asset_class": _enum_str(getattr(instrument, "asset_class", None)),
        "instrument_class": _enum_str(getattr(instrument, "instrument_class", None)),
        "price_precision": getattr(instrument, "price_precision", None),
        "size_precision": getattr(instrument, "size_precision", None),
        "price_increment": _safe_str(getattr(instrument, "price_increment", None)),
        "size_increment": _safe_str(getattr(instrument, "size_increment", None)),
        "multiplier": _safe_str(getattr(instrument, "multiplier", None)),
        "raw": _to_jsonable(instrument),
    }


def _collect_fills(cache: Any) -> list[dict[str, Any]]:
    fills: list[dict[str, Any]] = []
    seen_order_ids: set[str] = set()
    # Prefer closed/open orders' fill fields; Nautilus does not always expose a fills() list.
    for getter in ("orders_closed", "orders"):
        orders = _call(cache, getter, default=[]) or []
        for order in orders:
            filled_qty = getattr(order, "filled_qty", None)
            try:
                has_fill = filled_qty is not None and float(filled_qty) > 0
            except (TypeError, ValueError):
                has_fill = filled_qty is not None and str(filled_qty) not in {"0", "0.0"}
            if not has_fill:
                continue
            client_order_id = _safe_str(getattr(order, "client_order_id", None))
            if client_order_id is not None:
                if client_order_id in seen_order_ids:
                    continue
                seen_order_ids.add(client_order_id)
            fills.append(
                {
                    "client_order_id": client_order_id,
                    "instrument_id": _safe_str(getattr(order, "instrument_id", None)),
                    "side": _enum_str(getattr(order, "side", None)),
                    "filled_qty": _safe_str(filled_qty),
                    "avg_px": _safe_str(getattr(order, "avg_px", None)),
                    "status": _enum_str(getattr(order, "status", None)),
                    "ts_last": _safe_str(getattr(order, "ts_last", None)),
                },
            )
    fills.reverse()
    return fills


def _collect_subscriptions(strategy: Strategy | None) -> dict[str, Any]:
    if strategy is None:
        return {"bars": [], "quotes": [], "trades": [], "instruments": [], "other": []}
    # Strategy keeps internal topic sets; expose whatever is discoverable.
    out: dict[str, Any] = {
        "bars": [],
        "quotes": [],
        "trades": [],
        "instruments": [],
        "other": [],
    }
    for attr, key in (
        ("_bar_types", "bars"),
        ("_quote_subscriptions", "quotes"),
        ("_trade_subscriptions", "trades"),
        ("_instrument_ids", "instruments"),
    ):
        raw = getattr(strategy, attr, None)
        if raw is None:
            continue
        try:
            items = list(raw) if not isinstance(raw, dict) else list(raw.keys())
            out[key] = [_safe_str(x) for x in items]
        except Exception:  # noqa: BLE001
            continue
    # Fall back to cache bar types as "active market data"
    return out


def _collect_indicators(strategy: Strategy | None) -> list[dict[str, Any]]:
    if strategy is None:
        return []
    indicators = list(getattr(strategy, "registered_indicators", []) or [])
    result: list[dict[str, Any]] = []
    for ind in indicators:
        value = None
        for attr in ("value", "count", "initialized"):
            if hasattr(ind, attr):
                try:
                    value = {
                        **(value or {}),
                        attr: _to_jsonable(getattr(ind, attr)),
                    }
                except Exception:  # noqa: BLE001
                    pass
        result.append(
            {
                "name": _safe_str(getattr(ind, "name", type(ind).__name__)),
                "type": type(ind).__name__,
                "initialized": bool(getattr(ind, "initialized", False)),
                "value": value if value is not None else _to_jsonable(ind),
            },
        )
    return result


def _collect_venues(node: TradingNode) -> list[Any]:
    cache = getattr(node, "cache", None)
    if cache is None:
        return []
    seen: set[str] = set()
    venues: list[Any] = []
    for inst in (_call(cache, "instruments", default=[]) or []):
        venue = getattr(inst, "venue", None) or getattr(getattr(inst, "id", None), "venue", None)
        if venue is not None and str(venue) not in seen:
            seen.add(str(venue))
            venues.append(venue)
    for acct in (_call(cache, "accounts", default=[]) or []):
        acct_id = getattr(acct, "id", None)
        venue = getattr(acct_id, "venue", None)
        if venue is None and isinstance(acct_id, str) and "-" in acct_id:
            try:
                from nautilus_trader.model.identifiers import Venue

                venue = Venue(acct_id.split("-", 1)[0])
            except Exception:  # noqa: BLE001
                venue = None
        if venue is not None and str(venue) not in seen:
            seen.add(str(venue))
            venues.append(venue)
    return venues


def _collect_portfolio_stats(node: TradingNode) -> dict[str, Any]:
    portfolio = getattr(node, "portfolio", None)
    if portfolio is None:
        return {}
    stats: dict[str, Any] = {
        "initialized": bool(getattr(portfolio, "initialized", False)),
        "is_completely_flat": _call(portfolio, "is_completely_flat", default=None),
    }
    venues = _collect_venues(node)
    for method in (
        "net_exposures",
        "realized_pnls",
        "unrealized_pnls",
        "total_pnls",
        "balances_locked",
        "margins_init",
        "margins_maint",
        "mark_values",
    ):
        raw = _call(portfolio, method, default=None)
        if (raw is None or raw == {}) and venues and method != "mark_values":
            merged: dict[str, Any] = {}
            fn = getattr(portfolio, method, None)
            if callable(fn):
                for venue in venues:
                    try:
                        per_venue = fn(venue)
                        if isinstance(per_venue, dict):
                            for k, v in per_venue.items():
                                merged[str(k)] = _to_jsonable(v)
                    except Exception:  # noqa: BLE001
                        continue
            stats[method] = merged or _to_jsonable(raw)
        else:
            stats[method] = _to_jsonable(raw)

    analyzer = getattr(portfolio, "analyzer", None)
    if analyzer is not None:
        pnls = _to_jsonable(_call(analyzer, "get_performance_stats_pnls", default=None))
        general = _to_jsonable(_call(analyzer, "get_performance_stats_general", default=None))
        returns = _to_jsonable(_call(analyzer, "get_performance_stats_returns", default=None))
        stats["analyzer"] = {
            "sharpe_ratio": _to_jsonable(
                _call(analyzer, "sharpe_ratio", default=None)
                or (returns.get("Sharpe Ratio (252 days)") if isinstance(returns, dict) else None),
            ),
            "sortino_ratio": _to_jsonable(
                _call(analyzer, "sortino_ratio", default=None)
                or (returns.get("Sortino Ratio (252 days)") if isinstance(returns, dict) else None),
            ),
            "profit_factor": _to_jsonable(
                _call(analyzer, "profit_factor", default=None)
                or (returns.get("Profit Factor") if isinstance(returns, dict) else None),
            ),
            "max_drawdown": _to_jsonable(_call(analyzer, "max_drawdown", default=None)),
            "pnls": pnls,
            "general": general,
            "returns_stats": returns,
            "returns": pnls,
            "raw": _to_jsonable(_call(analyzer, "get_stats_pnls_by_currency", default=None)),
        }
    return stats


def _collect_risk(node: TradingNode) -> dict[str, Any]:
    risk = getattr(getattr(node, "kernel", None), "risk_engine", None)
    if risk is None:
        return {}
    return {
        "state": _enum_str(getattr(risk, "state", None)),
        "trading_state": _enum_str(getattr(risk, "trading_state", None)),
        "is_running": bool(getattr(risk, "is_running", False)),
        "is_bypassed": bool(getattr(risk, "is_bypassed", False)),
        "is_degraded": bool(getattr(risk, "is_degraded", False)),
        "is_faulted": bool(getattr(risk, "is_faulted", False)),
        "command_count": getattr(risk, "command_count", None),
        "event_count": getattr(risk, "event_count", None),
        "max_notionals_per_order": _to_jsonable(
            _call(risk, "max_notionals_per_order", default=None),
        ),
        "max_order_submit_rate": _safe_str(getattr(risk, "max_order_submit_rate", None)),
        "max_order_modify_rate": _safe_str(getattr(risk, "max_order_modify_rate", None)),
    }


def _serialize_strategy_config(cfg: Any) -> Any:
    if cfg is None:
        return None
    dict_fn = getattr(cfg, "dict", None)
    if callable(dict_fn):
        try:
            return _to_jsonable(dict_fn())
        except Exception:  # noqa: BLE001
            pass
    raw_dict = getattr(cfg, "__dict__", None)
    return _to_jsonable(raw_dict) if raw_dict is not None else None


def _collect_strategy_state(strategy: Strategy | None, strategy_id: StrategyId) -> dict[str, Any]:
    if strategy is None:
        return {"id": str(strategy_id), "state": "missing"}
    raw_state = getattr(strategy, "state", None)
    state_name = getattr(raw_state, "name", raw_state)
    normalized_name = (
        state_name.strip().upper()
        if isinstance(state_name, str) and state_name.strip()
        else None
    )
    if getattr(strategy, "is_faulted", False) is True:
        state = "faulted"
    elif getattr(strategy, "is_disposed", False) is True:
        state = "disposed"
    elif getattr(strategy, "is_degraded", False) is True:
        state = "degraded"
    elif strategy.is_running:
        state = "running"
    elif strategy.is_stopped or normalized_name in {"READY", "STOPPED"}:
        state = "stopped"
    elif normalized_name is not None:
        state = normalized_name.lower()
    else:
        state = "unknown"
    raw_indicators_init = getattr(strategy, "indicators_initialized", False)
    indicators_initialized = (
        bool(_call(strategy, "indicators_initialized", default=False))
        if callable(raw_indicators_init)
        else bool(raw_indicators_init)
    )
    return {
        "id": _safe_str(strategy.id),
        "state": state,
        "is_running": bool(strategy.is_running),
        "is_stopped": bool(strategy.is_stopped),
        "order_id_count": getattr(strategy, "order_id_count", None),
        "indicators_initialized": indicators_initialized,
        "config": _serialize_strategy_config(getattr(strategy, "config", None)),
    }


def _collect_closed_positions(cache: Any, portfolio: Any) -> list[dict[str, Any]]:
    """Collect closed positions from both ``positions_closed`` and ``position_snapshots``.

    In Nautilus NETTING mode (e.g. Binance Futures One-Way), reusing a ``PositionId``
    moves prior closed cycles into ``cache.position_snapshots()`` while the active
    ``Position`` in ``cache.positions()`` is reopened, leaving ``positions_closed()`` empty.
    """
    closed_raw = _call(cache, "positions_closed", default=[])
    closed_objs = list(closed_raw) if isinstance(closed_raw, (list, tuple, set)) else []
    snapshots_raw = _call(cache, "position_snapshots", default=[])
    snapshots = list(snapshots_raw) if isinstance(snapshots_raw, (list, tuple, set)) else []
    for snap in snapshots:
        is_closed = getattr(snap, "is_closed", None)
        ts_closed = getattr(snap, "ts_closed", None)
        side_str = _safe_str(getattr(snap, "side", None)) or ""
        if is_closed is True or ts_closed is not None or side_str.upper().endswith("FLAT"):
            closed_objs.append(snap)

    seen_keys: set[tuple[Any, ...]] = set()
    result: list[dict[str, Any]] = []
    for pos in closed_objs:
        item = _serialize_position(pos, portfolio=portfolio, cache=cache)
        opening_id = item.get("opening_order_id")
        closing_id = item.get("closing_order_id")
        ts_opened = item.get("ts_opened")
        ts_closed = item.get("ts_closed")
        if opening_id and closing_id and ts_opened is not None and ts_closed is not None:
            dedup_key: tuple[Any, ...] = ("cycle", opening_id, closing_id, ts_opened, ts_closed)
        else:
            dedup_key = ("id", item.get("id"), ts_opened, ts_closed)
        if dedup_key in seen_keys:
            continue
        seen_keys.add(dedup_key)
        result.append(item)
    return result


def build_node_snapshot(
    node: TradingNode,
    *,
    strategy_id: StrategyId,
    node_id: str,
    user_id: str,
    recent_logs: list[str] | None = None,
    recent_errors: list[str] | None = None,
    shutting_down: bool = False,
    fill_limit: int | None = None,
) -> dict[str, Any]:
    """Return a JSON-serializable snapshot of the live trading node."""
    cache = getattr(node, "cache", None)
    strategy = None
    for s in node.trader.strategies():
        if s.id == strategy_id:
            strategy = s
            break

    section_errors: list[str] = list(recent_errors or [])

    def section(name: str, fn):  # noqa: ANN001
        try:
            return fn()
        except Exception as exc:  # noqa: BLE001
            section_errors.append(f"{name}: {exc}")
            return None

    portfolio = getattr(node, "portfolio", None)
    positions_open = section(
        "positions_open",
        lambda: [
            _serialize_position(p, portfolio=portfolio, cache=cache)
            for p in (_call(cache, "positions_open", default=[]) or [])
        ],
    )
    positions_closed = section(
        "positions_closed",
        lambda: _collect_closed_positions(cache, portfolio),
    )
    orders_open = section(
        "orders_open",
        lambda: [_serialize_order(o) for o in (_call(cache, "orders_open", default=[]) or [])],
    )
    orders_closed = section(
        "orders_closed",
        lambda: [_serialize_order(o) for o in (_call(cache, "orders_closed", default=[]) or [])],
    )
    accounts = section(
        "accounts",
        lambda: [_serialize_account(a) for a in (_call(cache, "accounts", default=[]) or [])],
    )
    instruments = section(
        "instruments",
        lambda: [_serialize_instrument(i) for i in (_call(cache, "instruments", default=[]) or [])],
    )
    fills = section("fills", lambda: _collect_fills(cache))
    fills_total = len(fills) if fills is not None else 0
    if fills and fill_limit is not None and fill_limit > 0:
        fills = fills[:fill_limit]
    subscriptions = section("subscriptions", lambda: _collect_subscriptions(strategy))
    # Enrich subscriptions with cache bar types when strategy internals are empty
    if isinstance(subscriptions, dict) and cache is not None:
        bar_types = _call(cache, "bar_types", default=[]) or []
        if bar_types and not subscriptions.get("bars"):
            subscriptions["bars"] = [_safe_str(b) for b in bar_types]

    return {
        "schema_version": 1,
        "captured_at": _now_iso(),
        "node": {
            "node_id": node_id,
            "user_id": user_id,
            "trader_id": _safe_str(getattr(node, "trader_id", None)),
            "is_running": bool(_call(node, "is_running", default=False)),
            "shutting_down": shutting_down,
        },
        "health": {
            "node_running": bool(_call(node, "is_running", default=False)),
            "shutting_down": shutting_down,
            "strategy_state": _collect_strategy_state(strategy, strategy_id).get("state"),
            "kernel_loop_alive": getattr(getattr(node, "kernel", None), "loop", None) is not None,
            "data_engine_running": bool(
                getattr(getattr(getattr(node, "kernel", None), "data_engine", None), "is_running", False),
            ),
            "exec_engine_running": bool(
                getattr(getattr(getattr(node, "kernel", None), "exec_engine", None), "is_running", False),
            ),
            "risk_engine_running": bool(
                getattr(getattr(getattr(node, "kernel", None), "risk_engine", None), "is_running", False),
            ),
        },
        "strategy": section("strategy", lambda: _collect_strategy_state(strategy, strategy_id)),
        "indicators": section("indicators", lambda: _collect_indicators(strategy)),
        "positions": {
            "open": positions_open or [],
            "closed": positions_closed or [],
            "open_count": _call(cache, "positions_open_count", default=len(positions_open or [])),
            "closed_count": max(
                len(positions_closed or []),
                int(_call(cache, "positions_closed_count", default=0) or 0),
            ),
        },
        "orders": {
            "open": orders_open or [],
            "closed": orders_closed or [],
            "inflight": section(
                "orders_inflight",
                lambda: [_serialize_order(o) for o in (_call(cache, "orders_inflight", default=[]) or [])],
            )
            or [],
            "open_count": _call(cache, "orders_open_count", default=len(orders_open or [])),
            "closed_count": _call(cache, "orders_closed_count", default=len(orders_closed or [])),
        },
        "fills": fills or [],
        "fills_total": fills_total,
        "balances": accounts or [],
        "portfolio": section("portfolio", lambda: _collect_portfolio_stats(node)) or {},
        "market_data_subscriptions": subscriptions or {},
        "instruments": instruments or [],
        "risk": section("risk", lambda: _collect_risk(node)) or {},
        "logs": list(recent_logs or [])[-200:],
        "errors": section_errors[-200:],
    }


def build_node_summary(
    node: TradingNode,
    *,
    strategy_id: StrategyId,
    node_id: str,
    user_id: str,
    shutting_down: bool = False,
) -> dict[str, Any]:
    """Lightweight trader summary for dashboard list views (not full snapshot)."""
    cache = getattr(node, "cache", None)
    strategy = None
    for s in node.trader.strategies():
        if s.id == strategy_id:
            strategy = s
            break

    strategy_state = _collect_strategy_state(strategy, strategy_id)
    open_positions = _call(cache, "positions_open_count", default=None)
    if open_positions is None:
        open_positions = len(_call(cache, "positions_open", default=[]) or [])
    open_orders = _call(cache, "orders_open_count", default=None)
    if open_orders is None:
        open_orders = len(_call(cache, "orders_open", default=[]) or [])

    return {
        "schema_version": 1,
        "kind": "summary",
        "captured_at": _now_iso(),
        "node_id": node_id,
        "user_id": user_id,
        "trader_id": _safe_str(getattr(node, "trader_id", None)),
        "strategy": {
            "id": strategy_state.get("id"),
            "state": strategy_state.get("state"),
        },
        "positions_open": int(open_positions or 0),
        "orders_open": int(open_orders or 0),
        "health": {
            "node_running": bool(_call(node, "is_running", default=False)),
            "shutting_down": shutting_down,
            "strategy_state": strategy_state.get("state"),
        },
    }


def summary_from_full_snapshot(snapshot: dict[str, Any]) -> dict[str, Any]:
    """Derive a list-row summary from a full snapshot (compat / fallback)."""
    node = snapshot.get("node") or {}
    strategy = snapshot.get("strategy") or {}
    positions = snapshot.get("positions") or {}
    orders = snapshot.get("orders") or {}
    health = snapshot.get("health") or {}
    return {
        "schema_version": 1,
        "kind": "summary",
        "captured_at": snapshot.get("captured_at") or _now_iso(),
        "node_id": node.get("node_id"),
        "user_id": node.get("user_id"),
        "trader_id": node.get("trader_id"),
        "strategy": {
            "id": strategy.get("id"),
            "state": strategy.get("state") or health.get("strategy_state"),
        },
        "positions_open": int(positions.get("open_count") or len(positions.get("open") or [])),
        "orders_open": int(orders.get("open_count") or len(orders.get("open") or [])),
        "health": {
            "node_running": bool(health.get("node_running") or node.get("is_running")),
            "shutting_down": bool(health.get("shutting_down") or node.get("shutting_down")),
            "strategy_state": strategy.get("state") or health.get("strategy_state"),
        },
    }
