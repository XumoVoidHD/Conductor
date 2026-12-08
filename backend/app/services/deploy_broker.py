"""Broker credential decryption and trading-mode safety validation for node deploys."""
from __future__ import annotations

from types import SimpleNamespace
from typing import Any

from cryptography.fernet import InvalidToken

from app.core.config import Settings
from app.core.crypto import decrypt_credentials
from app.core.errors import AppError
from app.core.errors import BadRequestError
from app.core.logging import get_logger

logger = get_logger(__name__)

_ALLOWED_META_KEYS: dict[str, set[str]] = {
    "binance": {
        "account_type",
        "instrument_ids",
        "load_all_instruments",
        "us",
    },
    "bybit": {"product_types", "instrument_ids", "load_all_instruments"},
    "interactive_brokers": {
        "load_contracts",
        "use_regular_trading_hours",
        "instrument_id",
    },
}


def resolve_deploy_broker_and_mode(
    *,
    settings: Settings,
    profile: SimpleNamespace | None,
    mode: str | None,
    strategy_config: dict[str, Any],
    requires_market_data: bool,
) -> tuple[dict[str, Any], str]:
    """Validate Paper/Live compatibility, decrypt vault credentials, and build broker config."""
    if profile is not None:
        profile_env = str(profile.environment).strip().lower()
        adapter = str(profile.adapter).strip().lower()
        default_mode = "paper" if profile_env in {"testnet", "paper", "demo"} else "live"
        effective_mode = mode or default_mode
        if effective_mode == "paper" and profile_env in {"mainnet", "live"}:
            raise BadRequestError(
                "Cannot deploy a mainnet/live broker profile in paper mode.",
            )
        if effective_mode == "live" and profile_env in {"testnet", "paper", "demo"}:
            raise BadRequestError(
                "Cannot deploy a testnet/paper/demo broker profile in live mode.",
            )

        try:
            decrypted_creds = decrypt_credentials(profile.encrypted_credentials)
        except (InvalidToken, ValueError) as exc:
            logger.error(
                "Failed to decrypt broker profile id=%s during deploy: %s",
                profile.id,
                type(exc).__name__,
            )
            raise AppError(
                500,
                "Unable to decrypt stored broker credentials.",
                code="vault_decrypt_error",
            ) from exc

        allowed_meta_keys = _ALLOWED_META_KEYS.get(adapter, set())
        meta = {
            k: v
            for k, v in (profile.metadata or {}).items()
            if k in allowed_meta_keys
        }
        if adapter == "binance":
            if effective_mode == "paper":
                binance_env = "demo" if profile_env == "demo" else "testnet"
            else:
                binance_env = "mainnet" if profile_env == "live" else profile_env

            account_type = (
                str(meta.get("account_type") or "usdt_futures").strip().lower()
            )
            default_instrument = (
                "BTCUSDT.BINANCE"
                if account_type in {"spot", "margin", "isolated_margin"}
                else "BTCUSDT-PERP.BINANCE"
            )
            instrument_ids = meta.get("instrument_ids") or [default_instrument]
            primary_instrument_id = (
                str(instrument_ids[0])
                if isinstance(instrument_ids, list) and instrument_ids
                else default_instrument
            )
            if "instrument_id" not in strategy_config and requires_market_data:
                strategy_config["instrument_id"] = primary_instrument_id

            broker_config: dict[str, Any] = {
                **meta,
                "api_key": decrypted_creds["api_key"],
                "api_secret": decrypted_creds["api_secret"],
                "environment": binance_env,
                "account_type": account_type,
                "instrument_ids": instrument_ids,
            }
            return {"adapter": "binance", "config": broker_config}, effective_mode

        if adapter == "bybit":
            if effective_mode == "paper":
                bybit_env = "demo" if profile_env == "demo" else "testnet"
            else:
                bybit_env = "mainnet" if profile_env == "live" else profile_env

            product_types = meta.get("product_types") or [settings.bybit_product_type]
            instrument_ids = meta.get("instrument_ids") or [settings.bybit_instrument_id]
            primary_instrument_id = (
                str(instrument_ids[0])
                if isinstance(instrument_ids, list) and instrument_ids
                else settings.bybit_instrument_id
            )
            if "instrument_id" not in strategy_config and requires_market_data:
                strategy_config["instrument_id"] = primary_instrument_id

            broker_config = {
                **meta,
                "api_key": decrypted_creds["api_key"],
                "api_secret": decrypted_creds["api_secret"],
                "environment": bybit_env,
                "product_types": product_types,
                "instrument_ids": instrument_ids,
            }
            return {"adapter": "bybit", "config": broker_config}, effective_mode

        if adapter == "interactive_brokers":
            allowed_ib_creds = {
                k: decrypted_creds[k]
                for k in ("account_id", "ibg_host", "ibg_port", "ibg_client_id")
                if k in decrypted_creds
            }
            broker_config = {**meta, **allowed_ib_creds}
            contracts = broker_config.get("load_contracts")
            if not isinstance(contracts, list) or not contracts:
                raise BadRequestError(
                    "Interactive Brokers profile requires non-empty 'load_contracts' in metadata.",
                )
            ib_env = "paper" if effective_mode == "paper" else profile_env
            raw_port = broker_config.get("ibg_port")
            try:
                port_int = (
                    int(raw_port)
                    if raw_port is not None
                    else (4002 if ib_env == "paper" else 4001)
                )
            except (TypeError, ValueError) as exc:
                raise BadRequestError(
                    "Interactive Brokers profile has an invalid ibg_port.",
                ) from exc
            account_upper = str(broker_config.get("account_id") or "").strip().upper()
            if ib_env == "paper":
                if port_int in {4001, 7496}:
                    raise BadRequestError(
                        f"Refusing paper IBKR deploy with live port {port_int}.",
                    )
                if not account_upper.startswith(("DU", "DF")):
                    raise BadRequestError(
                        "Refusing paper IBKR deploy without a paper account ID ('DU' or 'DF').",
                    )
            elif ib_env == "live":
                if port_int in {4002, 7497}:
                    raise BadRequestError(
                        f"Refusing live IBKR deploy with paper port {port_int}.",
                    )
                if account_upper.startswith(("DU", "DF")):
                    raise BadRequestError(
                        "Refusing live IBKR deploy with a paper account ID ('DU' or 'DF').",
                    )
            broker_config["environment"] = ib_env
            broker_config["ibg_port"] = port_int
            if (
                "instrument_id" not in strategy_config
                and requires_market_data
                and meta.get("instrument_id")
            ):
                strategy_config["instrument_id"] = meta["instrument_id"]
            return {
                "adapter": "interactive_brokers",
                "config": broker_config,
            }, effective_mode

        raise BadRequestError(f"Unsupported broker adapter '{profile.adapter}'.")

    env_lower = settings.bybit_environment.strip().lower()
    default_mode = "paper" if env_lower in {"testnet", "paper", "demo"} else "live"
    effective_mode = mode or default_mode
    if effective_mode == "paper" and env_lower in {"mainnet", "live"}:
        raise BadRequestError(
            "Server Bybit credentials are mainnet; cannot use paper mode without a paper/testnet broker profile.",
        )
    if effective_mode == "live" and env_lower in {"testnet", "paper", "demo"}:
        raise BadRequestError(
            "Server Bybit credentials are testnet; switch to paper mode or select a live broker profile.",
        )

    api_key, api_secret = settings.bybit_credentials()
    if not api_key or not api_secret:
        raise BadRequestError(
            "Bybit credentials missing in .env "
            "(BYBIT_TESTNET_API_KEY / BYBIT_TESTNET_API_SECRET).",
        )

    instrument_id = settings.bybit_instrument_id
    if "instrument_id" not in strategy_config and requires_market_data:
        strategy_config["instrument_id"] = instrument_id

    return (
        {
            "adapter": "bybit",
            "config": {
                "api_key": api_key,
                "api_secret": api_secret,
                "environment": settings.bybit_environment,
                "product_types": [settings.bybit_product_type],
                "instrument_ids": [instrument_id],
            },
        },
        effective_mode,
    )
