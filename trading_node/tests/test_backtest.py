"""Native catalog replay, QuantStats reporting, and trade extraction tests."""
import io
import json
import os
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch

from nautilus_trader.model.data import Bar, BarType
from nautilus_trader.model.identifiers import InstrumentId, Symbol
from nautilus_trader.model.instruments import CryptoPerpetual
from nautilus_trader.model.objects import Currency, Price, Quantity
from nautilus_trader.persistence.catalog import ParquetDataCatalog

from trading_node.backtest import RESULT_PREFIX, _timestamp_ns, main, run_backtest, run_backtest_with_report


class BacktestTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.catalog_path = str(Path(self.temp.name) / "catalog")
        self.instrument = CryptoPerpetual(
            instrument_id=InstrumentId.from_str("BTCUSDT-LINEAR.BYBIT"), raw_symbol=Symbol("BTCUSDT"),
            base_currency=Currency.from_str("BTC"), quote_currency=Currency.from_str("USDT"),
            settlement_currency=Currency.from_str("USDT"), is_inverse=False,
            price_precision=2, size_precision=3, price_increment=Price.from_str("0.10"),
            size_increment=Quantity.from_str("0.001"), ts_event=0, ts_init=0,
        )
        self.bar_type = BarType.from_str("BTCUSDT-LINEAR.BYBIT-1-HOUR-LAST-EXTERNAL")
        self.payload = {
            "symbol": "BTCUSDT", "timeframe": "1h", "start_date": "2026-12-01T00:00:00Z",
            "end_date": "2026-12-01T03:00:00Z", "initial_balance": 10000,
            "config": {"bar_type": "BTCUSDT-LINEAR.BYBIT-1-MINUTE-LAST-EXTERNAL"},
            "strategy": {"module": "strategies.ping_bars", "class_name": "PingBars", "config_class": "PingBarsConfig"},
        }

    def write_catalog(self, hours=(1, 2, 3), closes=None):
        catalog = ParquetDataCatalog(self.catalog_path)
        catalog.write_data([self.instrument])
        start = _timestamp_ns(self.payload["start_date"])
        bars = []
        for idx, hour in enumerate(hours):
            ts = start + hour * 3_600_000_000_000
            close_px = closes[idx] if closes is not None else 101.0
            high_px = close_px + 1.0
            low_px = max(1.0, close_px - 1.0)
            bars.append(
                Bar(
                    self.bar_type,
                    Price.from_str(f"{close_px:.2f}"),
                    Price.from_str(f"{high_px:.2f}"),
                    Price.from_str(f"{low_px:.2f}"),
                    Price.from_str(f"{close_px:.2f}"),
                    Quantity.from_str("1.000"),
                    ts,
                    ts,
                )
            )
        catalog.write_data(bars)

    def test_replays_hourly_catalog_instead_of_default_minute_bars(self):
        self.write_catalog()
        result = run_backtest(self.payload, self.catalog_path)
        self.assertEqual(result["bars_processed"], 3)
        self.assertEqual(result["bar_type"], str(self.bar_type))
        self.assertEqual(result["total_orders"], 0)
        self.assertEqual(result["ending_balance"], 10000)
        self.assertEqual(result["balance_change"], 0)

    def test_runs_on_available_data_when_range_exceeds_coverage(self):
        self.write_catalog()
        self.payload["start_date"] = "2026-11-01T00:00:00Z"
        self.payload["end_date"] = "2026-12-15T00:00:00Z"
        result = run_backtest(self.payload, self.catalog_path)
        self.assertEqual(result["bars_processed"], 3)

    def test_runs_on_available_data_with_internal_gap(self):
        self.write_catalog(hours=(1, 3))
        result = run_backtest(self.payload, self.catalog_path)
        self.assertEqual(result["bars_processed"], 2)

    def test_rejects_range_with_zero_overlapping_bars(self):
        self.write_catalog()
        self.payload["start_date"] = "2026-10-01T00:00:00Z"
        self.payload["end_date"] = "2026-10-15T00:00:00Z"
        with self.assertRaisesRegex(ValueError, "No historical 1h bars in the selected range.*Available 1h coverage"):
            run_backtest(self.payload, self.catalog_path)

    def test_rejects_missing_timeframe(self):
        self.write_catalog()
        self.payload["timeframe"] = "5m"
        with self.assertRaisesRegex(ValueError, "No historical 5m bars"):
            run_backtest(self.payload, self.catalog_path)

    def test_rejects_missing_instrument(self):
        self.write_catalog()
        self.payload["symbol"] = "ETHUSDT"
        with self.assertRaisesRegex(ValueError, "found 0"):
            run_backtest(self.payload, self.catalog_path)

    def test_ping_bars_generates_quantstats_report_and_equity_curve(self):
        hours = tuple(range(1, 25))
        self.write_catalog(hours=hours)
        self.payload["end_date"] = "2026-12-02T00:00:00Z"
        summary, report = run_backtest_with_report(self.payload, self.catalog_path)
        self.assertEqual(summary["bars_processed"], 24)
        self.assertEqual(summary["total_trades"], 0)
        self.assertEqual(report["trades"], [])
        self.assertEqual(report["fills"], [])
        self.assertEqual(len(report["equity_curve"]), 25)
        self.assertIsNotNone(report["quantstats_html"])
        self.assertIn("<svg", report["quantstats_html"])
        self.assertNotIn("<script", report["quantstats_html"].lower())
        self.assertNotIn("qtpylib.io", report["quantstats_html"])
        json.dumps({"summary": summary, "report": report}, allow_nan=False)

    def test_ema_cross_extracts_all_trades_fills_and_quantstats_report(self):
        closes = (
            [120.0 - i * 1.0 for i in range(20)]
            + [101.0 + i * 2.0 for i in range(20)]
            + [140.0 - i * 2.0 for i in range(20)]
            + [101.0 + i * 2.0 for i in range(12)]
        )
        hours = tuple(range(1, len(closes) + 1))
        self.write_catalog(hours=hours, closes=closes)
        payload = {
            "symbol": "BTCUSDT",
            "timeframe": "1h",
            "start_date": "2026-12-01T00:00:00Z",
            "end_date": "2026-12-04T00:00:00Z",
            "initial_balance": 10000,
            "config": {
                "trade_size": "0.1",
                "fast_ema_period": 3,
                "slow_ema_period": 6,
            },
            "strategy": {
                "module": "strategies.ema_cross",
                "class_name": "EmaCross",
                "config_class": "EmaCrossConfig",
            },
        }
        summary, report = run_backtest_with_report(payload, self.catalog_path)
        self.assertEqual(summary["bars_processed"], 72)
        self.assertGreaterEqual(len(report["trades"]), 2)
        self.assertGreaterEqual(len(report["fills"]), 3)
        self.assertEqual(len(report["equity_curve"]), 73)
        self.assertTrue(any(abs(pt["unrealized_pnl"]) > 1e-9 for pt in report["equity_curve"]))
        self.assertIsNotNone(report["quantstats_html"])
        self.assertIn("<svg", report["quantstats_html"])
        self.assertNotIn("<script", report["quantstats_html"].lower())
        self.assertEqual(report["metrics"]["total_trades"], len(report["trades"]))
        json.dumps({"summary": summary, "report": report}, allow_nan=False)

    def test_main_writes_output_file_when_backtest_output_path_set(self):
        self.write_catalog()
        out_path = Path(self.temp.name) / "runs" / "result.json"
        stdout = io.StringIO()
        with patch.dict(
            os.environ,
            {
                "BACKTEST_CATALOG_PATH": self.catalog_path,
                "BACKTEST_PAYLOAD": json.dumps(self.payload),
                "BACKTEST_OUTPUT_PATH": str(out_path),
            },
        ), redirect_stdout(stdout):
            main()
        line = stdout.getvalue().strip().splitlines()[-1]
        self.assertTrue(line.startswith(RESULT_PREFIX))
        marker = json.loads(line[len(RESULT_PREFIX):])
        self.assertEqual(marker, {"status": "completed", "output_file": str(out_path)})
        written = json.loads(out_path.read_text(encoding="utf-8"))
        self.assertEqual(written["status"], "completed")
        self.assertEqual(written["result_summary"]["bars_processed"], 3)
        self.assertIn("quantstats_html", written["report"])
        self.assertEqual(len(written["report"]["equity_curve"]), 4)

    def test_aggregates_1m_catalog_bars_to_5m_on_the_fly(self):
        catalog = ParquetDataCatalog(self.catalog_path)
        catalog.write_data([self.instrument])
        bt_1m = BarType.from_str("BTCUSDT-LINEAR.BYBIT-1-MINUTE-LAST-EXTERNAL")
        start = _timestamp_ns("2026-12-01T00:00:00Z")
        bars_1m = []
        # 150 minutes = 30 five-minute bars; rising then falling price triggers EmaCross.
        for idx in range(1, 151):
            ts = start + idx * 60_000_000_000
            px = 100.0 + (idx * 0.5 if idx <= 80 else (160 - idx) * 0.5)
            bars_1m.append(
                Bar(
                    bt_1m,
                    Price.from_str(f"{px:.2f}"),
                    Price.from_str(f"{px + 0.5:.2f}"),
                    Price.from_str(f"{px - 0.5:.2f}"),
                    Price.from_str(f"{px:.2f}"),
                    Quantity.from_str("1.000"),
                    ts,
                    ts,
                )
            )
        catalog.write_data(bars_1m)
        payload = {
            "symbol": "BTCUSDT",
            "timeframe": "5m",
            "start_date": "2026-12-01T00:00:00Z",
            "end_date": "2026-12-01T02:30:00Z",
            "initial_balance": 10000,
            "config": {"trade_size": "0.100", "fast_ema_period": 3, "slow_ema_period": 6},
            "strategy": {"module": "strategies.ema_cross", "class_name": "EmaCross", "config_class": "EmaCrossConfig"},
        }
        summary, report = run_backtest_with_report(payload, self.catalog_path)
        self.assertEqual(
            summary["bar_type"],
            "BTCUSDT-LINEAR.BYBIT-5-MINUTE-LAST-INTERNAL@1-MINUTE-EXTERNAL",
        )
        self.assertEqual(summary["bars_processed"], 150)
        self.assertEqual(len(report["equity_curve"]), 31)  # 1 initial + 30 five-minute bars
        self.assertGreaterEqual(summary["total_orders"], 2)
        self.assertGreaterEqual(len(report["trades"]), 1)

    def test_loads_custom_strategy_from_artifact_dir(self):
        from trading_node.runtime import load_strategy_module

        self.write_catalog(hours=(1, 2, 3))
        artifacts_root = Path(self.temp.name) / "artifacts"
        pkg = artifacts_root / "strategies"
        pkg.mkdir(parents=True)
        (pkg / "__init__.py").write_text("", encoding="utf-8")
        (pkg / "u_custom_art.py").write_text(
            Path("strategies/ping_bars.py").read_text(encoding="utf-8").replace("PingBars", "CustomArt"),
            encoding="utf-8",
        )
        payload = {
            **self.payload,
            "strategy": {
                "module": "strategies.u_custom_art",
                "class_name": "CustomArt",
                "config_class": "CustomArtConfig",
                "artifact_dir": str(artifacts_root),
            },
        }
        result = run_backtest(payload, self.catalog_path)
        self.assertEqual(result["bars_processed"], 3)

        with self.assertRaises(ValueError):
            load_strategy_module("os.path", str(artifacts_root))
        with self.assertRaises(ValueError):
            load_strategy_module("strategies.a.b", str(artifacts_root))
        with self.assertRaises(ValueError):
            load_strategy_module("strategies.missing_mod", str(artifacts_root))


if __name__ == "__main__":
    unittest.main()
