"""PingBars — logs every received bar without placing orders."""

from __future__ import annotations

from nautilus_trader.config import StrategyConfig
from nautilus_trader.model.data import Bar, BarType
from nautilus_trader.model.identifiers import InstrumentId
from nautilus_trader.trading.strategy import Strategy


class PingBarsConfig(StrategyConfig, frozen=True):
    """Market data subscription only; no sizing or order parameters."""

    instrument_id: InstrumentId
    bar_type: BarType


class PingBars(Strategy):
    """Subscribe to bars and print their complete representation in the node log."""

    def on_start(self) -> None:
        self.subscribe_bars(self.config.bar_type)

    def on_bar(self, bar: Bar) -> None:
        self.log.info(str(bar))

    def on_stop(self) -> None:
        self.unsubscribe_bars(self.config.bar_type)
