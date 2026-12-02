"""Run in the trading image: python -m unittest discover -s trading_node/tests."""
import unittest

from nautilus_trader.adapters.binance import BINANCE
from nautilus_trader.adapters.binance import BinanceAccountType
from nautilus_trader.adapters.binance.common.enums import BinanceEnvironment

from trading_node.brokers import build_broker
from trading_node.brokers.binance import build_binance


class BinanceBrokerTests(unittest.TestCase):
    def test_valid_spot_and_futures_configs(self):
        futures = build_broker(
            "binance",
            {
                "api_key": "test-key",
                "api_secret": "test-secret",
                "environment": "testnet",
                "account_type": "usdt_futures",
                "instrument_ids": ["BTCUSDT-PERP.BINANCE"],
            },
        )
        self.assertIn(BINANCE, futures.data_clients)
        self.assertIn(BINANCE, futures.exec_clients)
        self.assertEqual(futures.data_clients[BINANCE].environment, BinanceEnvironment.TESTNET)
        self.assertEqual(
            futures.data_clients[BINANCE].account_type,
            BinanceAccountType.USDT_FUTURES,
        )

        spot = build_binance(
            {
                "api_key": "test-key",
                "api_secret": "test-secret",
                "environment": "demo",
                "account_type": "spot",
                "instrument_ids": ["BTCUSDT.BINANCE"],
            },
        )
        self.assertEqual(spot.exec_clients[BINANCE].environment, BinanceEnvironment.DEMO)
        self.assertEqual(spot.exec_clients[BINANCE].account_type, BinanceAccountType.SPOT)

        live = build_binance(
            {
                "api_key": "test-key",
                "api_secret": "test-secret",
                "environment": "mainnet",
                "load_all_instruments": True,
            },
        )
        self.assertEqual(live.data_clients[BINANCE].environment, BinanceEnvironment.LIVE)
        self.assertTrue(live.data_clients[BINANCE].instrument_provider.load_all)

    def test_invalid_configs_rejected(self):
        cases = [
            {},
            {"api_key": "k"},
            {"api_key": "k", "api_secret": "s"},
            {"api_key": "k", "api_secret": "s", "environment": "sandbox", "instrument_ids": ["BTCUSDT.BINANCE"]},
            {"api_key": "k", "api_secret": "s", "environment": "testnet"},
            {"api_key": "k", "api_secret": "s", "environment": "testnet", "account_type": "options", "instrument_ids": ["BTCUSDT.BINANCE"]},
        ]
        for cfg in cases:
            with self.subTest(cfg=cfg), self.assertRaises(ValueError):
                build_binance(cfg)
