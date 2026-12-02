"""Binance — Nautilus live adapters (testnet/demo/live, spot & futures)."""
from __future__ import annotations

from typing import Any

from nautilus_trader.adapters.binance import BINANCE
from nautilus_trader.adapters.binance import BinanceAccountType
from nautilus_trader.adapters.binance import BinanceDataClientConfig
from nautilus_trader.adapters.binance import BinanceExecClientConfig
from nautilus_trader.adapters.binance import BinanceInstrumentProviderConfig
from nautilus_trader.adapters.binance import BinanceLiveDataClientFactory
from nautilus_trader.adapters.binance import BinanceLiveExecClientFactory
from nautilus_trader.adapters.binance.common.enums import BinanceEnvironment
from nautilus_trader.model.identifiers import InstrumentId

from trading_node.brokers.types import BrokerSetup

_ENVIRONMENT_MAP = {
    "mainnet": BinanceEnvironment.LIVE,
    "live": BinanceEnvironment.LIVE,
    "testnet": BinanceEnvironment.TESTNET,
    "paper": BinanceEnvironment.TESTNET,
    "demo": BinanceEnvironment.DEMO,
}

_ACCOUNT_TYPE_MAP = {
    "spot": BinanceAccountType.SPOT,
    "margin": BinanceAccountType.MARGIN,
    "isolated_margin": BinanceAccountType.ISOLATED_MARGIN,
    "usdt_futures": BinanceAccountType.USDT_FUTURES,
    "coin_futures": BinanceAccountType.COIN_FUTURES,
}


def _parse_environment(raw: Any) -> BinanceEnvironment:
    if raw is None:
        raise ValueError("broker.config.environment is required for binance")
    key = str(raw).strip().lower()
    env = _ENVIRONMENT_MAP.get(key)
    if env is None:
        supported = ", ".join(sorted(_ENVIRONMENT_MAP))
        raise ValueError(f"unsupported binance environment '{raw}' (supported: {supported})")
    return env


def _parse_account_type(raw: Any) -> BinanceAccountType:
    if raw is None or not str(raw).strip():
        return BinanceAccountType.USDT_FUTURES
    key = str(raw).strip().lower()
    account_type = _ACCOUNT_TYPE_MAP.get(key)
    if account_type is None:
        supported = ", ".join(sorted(_ACCOUNT_TYPE_MAP))
        raise ValueError(f"unsupported binance account_type '{raw}' (supported: {supported})")
    return account_type


def _build_instrument_provider(config: dict[str, Any]) -> BinanceInstrumentProviderConfig:
    if config.get("load_all_instruments"):
        return BinanceInstrumentProviderConfig(load_all=True)

    instrument_ids = config.get("instrument_ids")
    if not instrument_ids:
        raise ValueError(
            "broker.config.instrument_ids is required for binance "
            "(or set load_all_instruments=true)",
        )
    if not isinstance(instrument_ids, list):
        raise ValueError("broker.config.instrument_ids must be a list")

    return BinanceInstrumentProviderConfig(
        load_all=False,
        load_ids=frozenset(InstrumentId.from_str(str(item)) for item in instrument_ids),
    )


def build_binance(config: dict[str, Any]) -> BrokerSetup:
    """Build Nautilus Binance data and execution client configs and factories."""
    api_key = config.get("api_key")
    api_secret = config.get("api_secret")
    if not api_key:
        raise ValueError("broker.config.api_key is required for binance")
    if not api_secret:
        raise ValueError("broker.config.api_secret is required for binance")

    environment = _parse_environment(config.get("environment"))
    account_type = _parse_account_type(config.get("account_type"))
    instrument_provider = _build_instrument_provider(config)

    shared_kwargs = {
        "api_key": str(api_key),
        "api_secret": str(api_secret),
        "account_type": account_type,
        "environment": environment,
        "instrument_provider": instrument_provider,
        "us": bool(config.get("us", False)),
    }

    return BrokerSetup(
        data_clients={BINANCE: BinanceDataClientConfig(**shared_kwargs)},
        exec_clients={BINANCE: BinanceExecClientConfig(**shared_kwargs)},
        data_factories={BINANCE: BinanceLiveDataClientFactory},
        exec_factories={BINANCE: BinanceLiveExecClientFactory},
    )
