"""Run one historical job against a native Nautilus catalog, without a broker."""
from __future__ import annotations

import importlib
import json
import logging
import math
import os
import re
import tempfile
import warnings
from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path
from typing import Any

# Configure Matplotlib/QuantStats for headless, read-only container execution before importing them.
os.environ.setdefault("MPLBACKEND", "Agg")
os.environ.setdefault("MPLCONFIGDIR", "/tmp/matplotlib")
os.environ.setdefault("XDG_CACHE_HOME", "/tmp")
os.environ.setdefault("HOME", "/tmp")

import numpy as np
import pandas as pd
import quantstats as qs
from nautilus_trader.backtest.engine import BacktestEngine
from nautilus_trader.common.actor import Actor
from nautilus_trader.config import BacktestEngineConfig, LoggingConfig
from nautilus_trader.model.data import Bar, BarType
from nautilus_trader.model.enums import AccountType, OmsType
from nautilus_trader.model.objects import Money
from nautilus_trader.persistence.catalog import ParquetDataCatalog

from trading_node.runtime import _build_strategy_config

logging.getLogger("matplotlib.font_manager").setLevel(logging.ERROR)

RESULT_PREFIX = "CONDUCTOR_BACKTEST_RESULT="
MAX_EQUITY_POINTS = 10_000


def _timestamp_ns(value: str) -> int:
    dt = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return int(dt.timestamp() * 1_000_000_000)


def _safe_float(value: Any) -> float | None:
    if value is None or isinstance(value, bool):
        return None
    if hasattr(value, "as_double"):
        num = float(value.as_double())
    elif isinstance(value, (int, float, Decimal, np.number)):
        num = float(value)
    elif isinstance(value, str):
        text = value.strip()
        if not text or text.lower() in {"nan", "nat", "none", "inf", "-inf", "+inf"}:
            return None
        token = text.split()[0]
        try:
            num = float(token)
        except ValueError:
            return None
    else:
        try:
            if pd.isna(value):
                return None
        except (TypeError, ValueError):
            pass
        try:
            num = float(value)
        except (TypeError, ValueError):
            return None
    return num if math.isfinite(num) else None


def _parse_commissions(value: Any) -> float:
    if value is None:
        return 0.0
    if isinstance(value, (list, tuple)):
        return sum(_safe_float(item) or 0.0 for item in value)
    if isinstance(value, str):
        text = value.strip()
        if text.startswith("[") and text.endswith("]"):
            inner = text[1:-1].strip()
            if not inner:
                return 0.0
            return sum(_safe_float(part.strip()) or 0.0 for part in inner.split(","))
        return _safe_float(text) or 0.0
    return _safe_float(value) or 0.0


def _iso_timestamp(value: Any) -> str | None:
    if value is None:
        return None
    if isinstance(value, (int, np.integer)):
        iv = int(value)
        if iv <= 0:
            return None
        return datetime.fromtimestamp(iv / 1_000_000_000, timezone.utc).isoformat()
    try:
        if pd.isna(value):
            return None
    except (TypeError, ValueError):
        pass
    if isinstance(value, pd.Timestamp):
        dt = value.to_pydatetime()
    elif isinstance(value, datetime):
        dt = value
    else:
        try:
            ts = pd.Timestamp(value)
        except (TypeError, ValueError):
            return None
        if pd.isna(ts):
            return None
        dt = ts.to_pydatetime()
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    else:
        dt = dt.astimezone(timezone.utc)
    return dt.isoformat()


def _clean_str(value: Any) -> str | None:
    if value is None:
        return None
    try:
        if pd.isna(value):
            return None
    except (TypeError, ValueError):
        pass
    text = str(value).strip()
    if not text or text.lower() in {"none", "nan", "nat"}:
        return None
    return text


def _sanitize_json(value: Any) -> Any:
    if value is None or isinstance(value, (str, bool)):
        return value
    if isinstance(value, np.bool_):
        return bool(value)
    if isinstance(value, (int, np.integer)):
        return int(value)
    if isinstance(value, (float, np.floating, Decimal)):
        num = float(value)
        return num if math.isfinite(num) else None
    if isinstance(value, (datetime, pd.Timestamp)):
        return _iso_timestamp(value)
    if isinstance(value, dict):
        return {str(k): _sanitize_json(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_sanitize_json(v) for v in value]
    if hasattr(value, "as_double"):
        return _safe_float(value)
    return str(value)


def _safe_stat(fn: Any, *args: Any, **kwargs: Any) -> float | None:
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            res = fn(*args, **kwargs)
        if isinstance(res, pd.Series):
            res = res.iloc[0] if not res.empty else None
        return _safe_float(res)
    except (ValueError, ZeroDivisionError, FloatingPointError, TypeError, IndexError, KeyError):
        return None


def _sanitize_quantstats_html(html: str) -> str:
    cleaned = re.sub(r'<link[^>]+rel=["\']shortcut icon["\'][^>]*>', "", html, flags=re.IGNORECASE)
    cleaned = re.sub(r"<script\b[^>]*>.*?</script>", "", cleaned, flags=re.IGNORECASE | re.DOTALL)
    override_css = ".container{max-width:1120px}body{margin:24px}"
    if "</style>" in cleaned:
        cleaned = cleaned.replace("</style>", f"{override_css}</style>", 1)
    return cleaned


class EquityRecorder(Actor):
    """Records post-fill mark-to-market equity at each bar tick and account event."""

    def __init__(self, bar_type: BarType, instrument_id: Any, currency: Any) -> None:
        super().__init__()
        self._bar_type = bar_type
        self._instrument_id = instrument_id
        self._currency = currency
        self.points: dict[int, tuple[float, float, float]] = {}
        self.bar_timestamps: list[int] = []

    def on_start(self) -> None:
        self.subscribe_bars(self._bar_type)
        self.msgbus.subscribe("events.account.*", self._on_account_state)

    def snapshot(self, ts_ns: int) -> None:
        acct = self.portfolio.account(self._instrument_id.venue)
        bal = acct.balance_total(self._currency).as_double() if acct else 0.0
        upnl_map = self.portfolio.unrealized_pnls(self._instrument_id.venue)
        upnl_money = upnl_map.get(self._currency) if upnl_map else None
        upnl = upnl_money.as_double() if upnl_money is not None else 0.0
        self.points[ts_ns] = (bal, upnl, bal + upnl)

    def on_bar(self, bar: Bar) -> None:
        self.bar_timestamps.append(bar.ts_event)
        self.snapshot(bar.ts_event)

    def _on_account_state(self, event: Any) -> None:
        ts_event = getattr(event, "ts_event", 0)
        if ts_event and ts_event > 0:
            self.snapshot(ts_event)


def _extract_trades(pos_df: pd.DataFrame | None) -> list[dict[str, Any]]:
    if pos_df is None or pos_df.empty:
        return []
    df = pos_df.reset_index()
    trades: list[dict[str, Any]] = []
    for row in df.to_dict("records"):
        entry = _clean_str(row.get("entry"))
        pos_side_raw = _clean_str(row.get("side"))
        if entry == "BUY":
            side = "LONG"
        elif entry == "SELL":
            side = "SHORT"
        else:
            side = pos_side_raw or entry or "UNKNOWN"

        opened_at = _iso_timestamp(row.get("ts_opened")) or _iso_timestamp(row.get("ts_init"))
        closed_at = _iso_timestamp(row.get("ts_closed"))
        status = "CLOSED" if (pos_side_raw == "FLAT" or closed_at is not None) else "OPEN"

        peak_qty = _safe_float(row.get("peak_qty"))
        qty = _safe_float(row.get("quantity"))
        trade_qty = peak_qty if (peak_qty is not None and peak_qty > 0) else qty

        duration_ns = _safe_float(row.get("duration_ns"))
        duration_seconds = round(duration_ns / 1_000_000_000.0, 3) if duration_ns is not None else None

        trades.append(
            {
                "position_id": _clean_str(row.get("position_id")) or _clean_str(row.get("index")),
                "instrument_id": _clean_str(row.get("instrument_id")),
                "side": side,
                "status": status,
                "entry": entry,
                "quantity": trade_qty,
                "avg_px_open": _safe_float(row.get("avg_px_open")),
                "avg_px_close": _safe_float(row.get("avg_px_close")),
                "opened_at": opened_at,
                "closed_at": closed_at,
                "duration_seconds": duration_seconds,
                "commissions": _parse_commissions(row.get("commissions")),
                "realized_pnl": _safe_float(row.get("realized_pnl")),
                "realized_return": _safe_float(row.get("realized_return")),
                "opening_order_id": _clean_str(row.get("opening_order_id")),
                "closing_order_id": _clean_str(row.get("closing_order_id")),
            }
        )
    trades.sort(key=lambda t: t.get("opened_at") or "")
    return trades


def _extract_fills(fills_df: pd.DataFrame | None) -> list[dict[str, Any]]:
    if fills_df is None or fills_df.empty:
        return []
    df = fills_df.reset_index()
    fills: list[dict[str, Any]] = []
    for row in df.to_dict("records"):
        fills.append(
            {
                "client_order_id": _clean_str(row.get("client_order_id")) or _clean_str(row.get("index")),
                "venue_order_id": _clean_str(row.get("venue_order_id")),
                "position_id": _clean_str(row.get("position_id")),
                "instrument_id": _clean_str(row.get("instrument_id")),
                "side": _clean_str(row.get("side")),
                "order_type": _clean_str(row.get("type")),
                "quantity": _safe_float(row.get("quantity")),
                "filled_qty": _safe_float(row.get("filled_qty")),
                "avg_px": _safe_float(row.get("avg_px")),
                "slippage": _safe_float(row.get("slippage")),
                "commissions": _parse_commissions(row.get("commissions")),
                "liquidity_side": _clean_str(row.get("liquidity_side")),
                "status": _clean_str(row.get("status")),
                "timestamp": _iso_timestamp(row.get("ts_last")) or _iso_timestamp(row.get("ts_init")),
            }
        )
    fills.sort(key=lambda f: f.get("timestamp") or "")
    return fills


def _downsample_equity_curve(points: list[dict[str, Any]], max_points: int = MAX_EQUITY_POINTS) -> list[dict[str, Any]]:
    n = len(points)
    if n <= max_points:
        return points
    peak_idx = max(range(n), key=lambda i: points[i]["equity"])
    trough_idx = min(range(n), key=lambda i: points[i]["equity"])
    keep = {0, n - 1, peak_idx, trough_idx}
    step = (n - 1) / (max_points - len(keep) - 1)
    idx = 0.0
    while len(keep) < max_points and int(round(idx)) < n:
        keep.add(int(round(idx)))
        idx += step
    return [points[i] for i in sorted(keep)]


def _build_quantstats_artifacts(
    equity_ts_ns: list[int],
    equity_values: list[float],
    *,
    title: str,
    periods_per_year: int,
) -> tuple[str | None, dict[str, float | None], str | None]:
    idx = pd.to_datetime(equity_ts_ns, unit="ns", utc=True).tz_localize(None)
    equity_series = pd.Series(equity_values, index=idx, dtype="float64", name="equity")
    returns = equity_series.pct_change().dropna().replace([np.inf, -np.inf], np.nan).fillna(0.0)

    qs_metrics: dict[str, float | None] = {
        "cumulative_return": _safe_stat(qs.stats.comp, returns),
        "cagr": _safe_stat(qs.stats.cagr, returns, periods=periods_per_year),
        "sharpe": _safe_stat(qs.stats.sharpe, returns, periods=periods_per_year),
        "sortino": _safe_stat(qs.stats.sortino, returns, periods=periods_per_year),
        "max_drawdown": _safe_stat(qs.stats.max_drawdown, returns),
        "calmar": _safe_stat(qs.stats.calmar, returns, periods=periods_per_year),
        "volatility": _safe_stat(qs.stats.volatility, returns, periods=periods_per_year),
        "profit_factor": _safe_stat(qs.stats.profit_factor, returns),
        "win_rate_periods": _safe_stat(qs.stats.win_rate, returns),
        "exposure": _safe_stat(qs.stats.exposure, returns),
    }

    if len(returns) < 2:
        return None, qs_metrics, "At least 2 bars are required to generate a QuantStats report."

    tmp_path: str | None = None
    try:
        tmp_dir = os.getenv("TMPDIR", "/tmp")
        Path(tmp_dir).mkdir(parents=True, exist_ok=True)
        with tempfile.NamedTemporaryFile(suffix=".html", dir=tmp_dir, delete=False) as tmp:
            tmp_path = tmp.name
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            qs.reports.html(
                returns,
                output=tmp_path,
                title=title,
                periods_per_year=periods_per_year,
            )
        html = Path(tmp_path).read_text(encoding="utf-8", errors="replace")
        return _sanitize_quantstats_html(html), qs_metrics, None
    except Exception as exc:
        return None, qs_metrics, f"QuantStats report generation failed: {exc}"[:1000]
    finally:
        if tmp_path:
            try:
                Path(tmp_path).unlink(missing_ok=True)
            except OSError:
                pass


def run_backtest_with_report(
    payload: dict[str, Any],
    catalog_path: str,
) -> tuple[dict[str, Any], dict[str, Any]]:
    if not Path(catalog_path).is_dir():
        raise ValueError("Historical data catalog is missing. Import Nautilus data into data/catalog first.")
    catalog = ParquetDataCatalog(catalog_path)
    symbol = payload["symbol"]
    instruments = catalog.instruments()
    matches = [i for i in instruments if symbol in {str(i.id), str(i.raw_symbol)}]
    if len(matches) != 1:
        raise ValueError(f"Expected one catalog instrument for {symbol}; found {len(matches)}. Use its full Nautilus instrument ID.")
    instrument = matches[0]
    timeframe = payload["timeframe"].lower()
    match = re.fullmatch(r"([1-9][0-9]*)(m|h|d)", timeframe)
    if not match:
        raise ValueError("Timeframe must be a positive number followed by m, h, or d (e.g. 1h).")
    step, unit = int(match[1]), match[2]
    aggregation, seconds = {"m": ("MINUTE", 60), "h": ("HOUR", 3600), "d": ("DAY", 86400)}[unit]
    interval = step * seconds * 1_000_000_000
    direct_bar_type = BarType.from_str(f"{instrument.id}-{step}-{aggregation}-LAST-EXTERNAL")
    start, end = _timestamp_ns(payload["start_date"]), _timestamp_ns(payload["end_date"])
    # Catalog bars are timestamped at close. Replay only complete candles whose
    # open is at/after the requested start and whose close is at/before its end.
    first_close = ((start + interval - 1) // interval + 1) * interval
    last_close = end // interval * interval
    expected_count = max(0, (last_close - first_close) // interval + 1)
    if expected_count == 0:
        raise ValueError("The selected date range contains no complete candles.")

    def iso(ts: int) -> str:
        return datetime.fromtimestamp(ts / 1_000_000_000, timezone.utc).isoformat()

    available = catalog.bars(bar_types=[str(direct_bar_type)])
    if available:
        bar_type = direct_bar_type
        bars = [b for b in available if first_close <= b.ts_event <= last_close]
        if len(bars) != expected_count or any(b.ts_event != first_close + idx * interval for idx, b in enumerate(bars)):
            raise ValueError(
                f"Historical data does not cover the selected range without gaps. "
                f"Available {timeframe} coverage: {iso(available[0].ts_event - interval)} to {iso(available[-1].ts_event)}. "
                "Choose a covered range or import the missing candles."
            )
    elif interval > 60_000_000_000:
        minute_ns = 60_000_000_000
        source_bar_type = BarType.from_str(f"{instrument.id}-1-MINUTE-LAST-EXTERNAL")
        first_source_close = first_close - interval + minute_ns
        available_1m = catalog.bars(
            bar_types=[str(source_bar_type)],
            start=first_source_close,
            end=last_close,
        )
        if not available_1m:
            all_1m = catalog.bars(bar_types=[str(source_bar_type)])
            if not all_1m:
                raise ValueError(f"No historical {timeframe} bars for {instrument.id} in data/catalog.")
            raise ValueError(
                f"Historical data does not cover the selected range without gaps. "
                f"Available 1m coverage: {iso(all_1m[0].ts_event - minute_ns)} to {iso(all_1m[-1].ts_event)}. "
                "Choose a covered range or import the missing candles."
            )
        bars = [b for b in available_1m if first_source_close <= b.ts_event <= last_close]
        expected_1m = (last_close - first_source_close) // minute_ns + 1
        if len(bars) != expected_1m or any(b.ts_event != first_source_close + idx * minute_ns for idx, b in enumerate(bars)):
            all_1m = catalog.bars(bar_types=[str(source_bar_type)])
            raise ValueError(
                f"Historical data does not cover the selected range without gaps. "
                f"Available 1m coverage: {iso(all_1m[0].ts_event - minute_ns)} to {iso(all_1m[-1].ts_event)}. "
                "Choose a covered range or import the missing candles."
            )
        bar_type = BarType.from_str(f"{instrument.id}-{step}-{aggregation}-LAST-INTERNAL@1-MINUTE-EXTERNAL")
    else:
        raise ValueError(f"No historical {timeframe} bars for {instrument.id} in data/catalog.")
    spec = payload["strategy"]
    if not spec["module"].startswith("strategies."):
        raise ValueError("Backtests require a strategy module under strategies.*.")
    module = importlib.import_module(spec["module"])
    config_cls = getattr(module, spec["config_class"])
    config = dict(payload["config"])
    fields = config_cls.__struct_fields__
    if "instrument_id" in fields:
        config["instrument_id"] = str(instrument.id)
    if "bar_type" in fields:
        config["bar_type"] = str(bar_type)
    # All historical input is supplied by the engine; do not request live warmup.
    if "request_historical_bars" in fields:
        config["request_historical_bars"] = False
    strategy = getattr(module, spec["class_name"])(config=_build_strategy_config(config_cls, config))
    currency = instrument.settlement_currency or instrument.quote_currency
    balance = Decimal(str(payload["initial_balance"]))
    initial_balance_f = float(balance)

    engine = BacktestEngine(config=BacktestEngineConfig(logging=LoggingConfig(bypass_logging=True)))
    try:
        engine.add_venue(
            venue=instrument.id.venue, oms_type=OmsType.NETTING,
            account_type=AccountType.MARGIN, base_currency=currency,
            starting_balances=[Money(balance, currency)], default_leverage=Decimal(1),
        )
        engine.add_instrument(instrument)
        engine.add_data(bars)
        engine.add_strategy(strategy)
        recorder = EquityRecorder(bar_type, instrument.id, currency)
        engine.add_actor(recorder)
        engine.run()

        # Refresh final bar tick so any fill triggered on the closing bar is included.
        recorder.snapshot(last_close)
        result = engine.get_result()
        ending_balance = engine.portfolio.account(instrument.id.venue).balance_total(currency).as_double()

        # Build bar-by-bar equity ticks starting with initial balance at the first bar open.
        target_closes = recorder.bar_timestamps if recorder.bar_timestamps else list(range(first_close, last_close + 1, interval))
        equity_ts_ns: list[int] = [first_close - interval]
        equity_values: list[float] = [initial_balance_f]
        equity_curve_full: list[dict[str, Any]] = [
            {
                "timestamp": _iso_timestamp(first_close - interval),
                "balance": initial_balance_f,
                "unrealized_pnl": 0.0,
                "equity": initial_balance_f,
                "return_pct": 0.0,
                "drawdown_pct": 0.0,
            }
        ]
        prev_bal, prev_upnl, prev_eq = initial_balance_f, 0.0, initial_balance_f
        peak_equity = initial_balance_f
        for ts_ns in target_closes:
            bal, upnl, eq = recorder.points.get(ts_ns, (prev_bal, prev_upnl, prev_eq))
            prev_bal, prev_upnl, prev_eq = bal, upnl, eq
            if eq > peak_equity:
                peak_equity = eq
            ret_pct = ((eq - initial_balance_f) / initial_balance_f * 100.0) if initial_balance_f else 0.0
            dd_pct = ((eq - peak_equity) / peak_equity * 100.0) if peak_equity > 0 else 0.0
            equity_ts_ns.append(ts_ns)
            equity_values.append(eq)
            equity_curve_full.append(
                {
                    "timestamp": _iso_timestamp(ts_ns),
                    "balance": bal,
                    "unrealized_pnl": upnl,
                    "equity": eq,
                    "return_pct": ret_pct,
                    "drawdown_pct": dd_pct,
                }
            )

        ending_equity = equity_values[-1]
        trades = _extract_trades(engine.trader.generate_positions_report())
        fills = _extract_fills(engine.trader.generate_order_fills_report())
    finally:
        engine.dispose()

    periods_per_year = max(1, round((365 * 86400) / (step * seconds)))
    report_title = f"{spec['class_name']} — {instrument.id} ({timeframe})"
    quantstats_html, qs_metrics, report_error = _build_quantstats_artifacts(
        equity_ts_ns,
        equity_values,
        title=report_title,
        periods_per_year=periods_per_year,
    )

    closed_trades = [t for t in trades if t.get("status") == "CLOSED"]
    winning_trades = sum(1 for t in closed_trades if (t.get("realized_pnl") or 0.0) > 0)
    losing_trades = sum(1 for t in closed_trades if (t.get("realized_pnl") or 0.0) < 0)
    trade_win_rate = (winning_trades / len(closed_trades)) if closed_trades else None
    total_commissions = (
        sum((t.get("commissions") or 0.0) for t in trades)
        if trades
        else sum((f.get("commissions") or 0.0) for f in fills)
    )
    net_pnl = ending_equity - initial_balance_f
    return_pct = (net_pnl / initial_balance_f * 100.0) if initial_balance_f else 0.0

    # QuantStats ratio fields (cumulative_return, cagr, max_drawdown, volatility, win_rate_periods,
    # exposure, trade_win_rate) are decimal ratios (e.g., -0.012 = -1.2%); return_pct is percentage points.
    metrics: dict[str, Any] = {
        **qs_metrics,
        "total_trades": len(trades),
        "closed_trades": len(closed_trades),
        "winning_trades": winning_trades,
        "losing_trades": losing_trades,
        "trade_win_rate": trade_win_rate,
        "total_commissions": total_commissions,
        "net_pnl": net_pnl,
        "return_pct": return_pct,
        "initial_balance": initial_balance_f,
        "ending_balance": ending_balance,
        "ending_equity": ending_equity,
        "currency": str(currency),
        "periods_per_year": periods_per_year,
        "bars_processed": result.iterations,
        "total_orders": result.total_orders,
        "total_positions": result.total_positions,
    }

    result_summary: dict[str, Any] = {
        "bars_processed": result.iterations,
        "total_orders": result.total_orders,
        "total_positions": result.total_positions,
        "total_trades": len(trades),
        "initial_balance": initial_balance_f,
        "ending_balance": ending_balance,
        "ending_equity": ending_equity,
        "balance_change": ending_balance - initial_balance_f,
        "return_pct": return_pct,
        "currency": str(currency),
        "instrument_id": str(instrument.id),
        "bar_type": str(bar_type),
    }
    if qs_metrics.get("sharpe") is not None:
        result_summary["sharpe"] = qs_metrics["sharpe"]
    if qs_metrics.get("max_drawdown") is not None:
        result_summary["max_drawdown"] = qs_metrics["max_drawdown"]
    if trade_win_rate is not None:
        result_summary["win_rate"] = trade_win_rate

    report: dict[str, Any] = {
        "quantstats_html": quantstats_html,
        "metrics": metrics,
        "equity_curve": _downsample_equity_curve(equity_curve_full),
        "trades": trades,
        "fills": fills,
        "report_error": report_error,
    }
    return _sanitize_json(result_summary), _sanitize_json(report)


def run_backtest(payload: dict[str, Any], catalog_path: str) -> dict[str, Any]:
    summary, _report = run_backtest_with_report(payload, catalog_path)
    return summary


def main() -> None:
    try:
        summary, report = run_backtest_with_report(
            json.loads(os.environ["BACKTEST_PAYLOAD"]),
            os.getenv("BACKTEST_CATALOG_PATH", "/catalog"),
        )
        result = _sanitize_json({"status": "completed", "result_summary": summary, "report": report})
    except Exception as exc:
        result = {"status": "failed", "error_message": str(exc)[:2000]}

    output_path = os.getenv("BACKTEST_OUTPUT_PATH")
    if output_path:
        dest = Path(output_path)
        dest.parent.mkdir(parents=True, exist_ok=True)
        tmp_path: str | None = None
        try:
            with tempfile.NamedTemporaryFile(
                mode="w",
                encoding="utf-8",
                dir=str(dest.parent),
                prefix=".result-",
                suffix=".tmp",
                delete=False,
            ) as tmp:
                tmp_path = tmp.name
                json.dump(result, tmp, allow_nan=False)
                tmp.flush()
                os.fsync(tmp.fileno())
            os.replace(tmp_path, dest)
            tmp_path = None
        finally:
            if tmp_path:
                try:
                    Path(tmp_path).unlink(missing_ok=True)
                except OSError:
                    pass
        print(
            RESULT_PREFIX + json.dumps({"status": result["status"], "output_file": output_path}, allow_nan=False),
            flush=True,
        )
    else:
        print(RESULT_PREFIX + json.dumps(result, allow_nan=False), flush=True)


if __name__ == "__main__":
    main()
