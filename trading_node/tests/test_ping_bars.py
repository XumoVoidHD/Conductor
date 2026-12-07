"""Exercise callbacks without connecting a broker or starting a trading node."""

from types import SimpleNamespace
import unittest
from unittest.mock import Mock

from nautilus_trader.model.data import Bar, BarType
from nautilus_trader.model.identifiers import InstrumentId
from nautilus_trader.model.objects import Price, Quantity
from strategies.ping_bars import PingBars, PingBarsConfig


class PingBarsTests(unittest.TestCase):
    def test_subscription_and_full_bar_logging_without_order_capabilities(self):
        config = PingBarsConfig(
            instrument_id=InstrumentId.from_str("BTCUSDT-LINEAR.BYBIT"),
            bar_type=BarType.from_str("BTCUSDT-LINEAR.BYBIT-1-MINUTE-LAST-EXTERNAL"),
        )
        # Deliberately provide no order factory, submit, or close-position API.
        harness = SimpleNamespace(
            config=config,
            subscribe_bars=Mock(),
            unsubscribe_bars=Mock(),
            log=SimpleNamespace(info=Mock()),
        )
        PingBars.on_start(harness)
        harness.subscribe_bars.assert_called_once_with(config.bar_type)
        bars = [
            Bar(
                config.bar_type,
                Price.from_str("100"),
                Price.from_str("102"),
                Price.from_str("99"),
                Price.from_str("101"),
                Quantity.from_str("7"),
                ts_event=123,
                ts_init=124,
            ),
            Bar(
                config.bar_type,
                Price.from_str("101"),
                Price.from_str("103"),
                Price.from_str("100"),
                Price.from_str("102"),
                Quantity.from_str("9"),
                ts_event=456,
                ts_init=457,
            ),
        ]
        for bar in bars:
            PingBars.on_bar(harness, bar)
        self.assertEqual(
            [call.args[0] for call in harness.log.info.call_args_list],
            [str(bar) for bar in bars],
        )
        PingBars.on_stop(harness)
        harness.unsubscribe_bars.assert_called_once_with(config.bar_type)
        self.assertFalse(hasattr(config, "trade_size"))
        self.assertFalse(hasattr(config, "buy_after_bars"))


if __name__ == "__main__":
    unittest.main()
