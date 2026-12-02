"""Interactive Brokers (TWS / Gateway) — Nautilus default live adapters."""
from __future__ import annotations

from typing import Any

from nautilus_trader.adapters.interactive_brokers.common import IB_CLIENT_ID
from nautilus_trader.adapters.interactive_brokers.common import IBContract
from nautilus_trader.adapters.interactive_brokers.config import (
    InteractiveBrokersDataClientConfig,
)
from nautilus_trader.adapters.interactive_brokers.config import (
    InteractiveBrokersExecClientConfig,
)
from nautilus_trader.adapters.interactive_brokers.config import (
    InteractiveBrokersInstrumentProviderConfig,
)
from nautilus_trader.adapters.interactive_brokers.factories import (
    InteractiveBrokersLiveDataClientFactory,
)
from nautilus_trader.adapters.interactive_brokers.factories import (
    InteractiveBrokersLiveExecClientFactory,
)

from trading_node.brokers.types import BrokerSetup


_DEFAULT_IBG_PORTS = {
    "live": 4001,
    "paper": 4002,
}
_IBKR_LIVE_PORTS = frozenset({4001, 7496})
_IBKR_PAPER_PORTS = frozenset({4002, 7497})
_IBKR_PAPER_ACCOUNT_PREFIXES = ("DU", "DF")


def _parse_environment(raw: Any) -> str | None:
    """Validate optional IBKR environment ('live' or 'paper')."""
    if raw is None:
        return None
    key = str(raw).strip().lower()
    if key not in _DEFAULT_IBG_PORTS:
        supported = ", ".join(sorted(_DEFAULT_IBG_PORTS))
        raise ValueError(
            f"unsupported interactive_brokers environment '{raw}' (supported: {supported})",
        )
    return key


def _parse_contracts(raw: list[dict[str, Any]] | None) -> frozenset[IBContract]:
    if not raw:
        raise ValueError("broker.config.load_contracts is required")
    return frozenset(
        IBContract(
            secType=str(c["secType"]),
            symbol=str(c["symbol"]),
            exchange=str(c["exchange"]),
            currency=str(c["currency"]),
        )
        for c in raw
    )


def build_interactive_brokers(config: dict[str, Any]) -> BrokerSetup:
    account_id = config.get("account_id")
    if not account_id:
        raise ValueError("broker.config.account_id is required for interactive_brokers")

    ibg_client_id = config.get("ibg_client_id")
    if ibg_client_id is None:
        raise ValueError("broker.config.ibg_client_id is required for interactive_brokers")

    ibg_host = config.get("ibg_host")
    if not ibg_host:
        raise ValueError("broker.config.ibg_host is required for interactive_brokers")

    environment = _parse_environment(config.get("environment"))
    ibg_port = config.get("ibg_port")
    if ibg_port is None:
        if environment is None:
            raise ValueError("broker.config.ibg_port is required for interactive_brokers")
        ibg_port = _DEFAULT_IBG_PORTS[environment]
    port_int = int(ibg_port)
    account_upper = str(account_id).strip().upper()
    if environment == "paper":
        if port_int in _IBKR_LIVE_PORTS:
            raise ValueError(
                f"broker.config.ibg_port {port_int} is a live gateway/TWS port and cannot be used in paper mode",
            )
        if not account_upper.startswith(_IBKR_PAPER_ACCOUNT_PREFIXES):
            raise ValueError(
                "broker.config.account_id must start with 'DU' or 'DF' in paper mode",
            )
    elif environment == "live":
        if port_int in _IBKR_PAPER_PORTS:
            raise ValueError(
                f"broker.config.ibg_port {port_int} is a paper gateway/TWS port and cannot be used in live mode",
            )
        if account_upper.startswith(_IBKR_PAPER_ACCOUNT_PREFIXES):
            raise ValueError(
                "broker.config.account_id cannot use a paper account prefix ('DU'/'DF') in live mode",
            )

    instrument_provider = InteractiveBrokersInstrumentProviderConfig(
        load_contracts=_parse_contracts(config.get("load_contracts")),
    )
    shared_ib_kwargs = {
        "ibg_host": str(ibg_host),
        "ibg_port": port_int,
        "ibg_client_id": int(ibg_client_id),
        "instrument_provider": instrument_provider,
    }

    client_id = IB_CLIENT_ID.value
    return BrokerSetup(
        data_clients={
            client_id: InteractiveBrokersDataClientConfig(
                **shared_ib_kwargs,
                use_regular_trading_hours=bool(config.get("use_regular_trading_hours", True)),
            ),
        },
        exec_clients={
            client_id: InteractiveBrokersExecClientConfig(
                **shared_ib_kwargs,
                account_id=str(account_id),
            ),
        },
        data_factories={client_id: InteractiveBrokersLiveDataClientFactory},
        exec_factories={client_id: InteractiveBrokersLiveExecClientFactory},
    )
