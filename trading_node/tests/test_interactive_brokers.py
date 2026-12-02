"""Run in the trading image: python -m unittest discover -s trading_node/tests."""
import unittest

from trading_node.brokers.interactive_brokers import build_interactive_brokers


class InteractiveBrokersSafetyTests(unittest.TestCase):
    def test_live_and_paper_configs(self):
        base = dict(ibg_host="gateway", ibg_client_id=1, load_contracts=[dict(secType="STK", symbol="AAPL", exchange="SMART", currency="USD")])
        cases = [
            ("paper", "DU123", 4002, True),
            ("paper", "DF123", 7497, True),
            ("live", "U123", 4001, True),
            ("paper", "DU123", 4001, False),
            ("paper", "DU123", 7496, False),
            ("paper", "U123", 4002, False),
            ("live", "DU123", 4001, False),
            ("live", "U123", 4002, False),
            ("live", "U123", 7497, False),
        ]
        for env, account, port, valid in cases:
            with self.subTest(env=env, account=account, port=port):
                config = {**base, "environment": env, "account_id": account, "ibg_port": port}
                if valid:
                    setup = build_interactive_brokers(config)
                    client = next(iter(setup.exec_clients.values()))
                    self.assertEqual(client.account_id, account)
                    self.assertEqual(client.ibg_port, port)
                else:
                    with self.assertRaises(ValueError):
                        build_interactive_brokers(config)
