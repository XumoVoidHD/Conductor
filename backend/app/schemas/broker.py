"""Broker profile vault request and response schemas."""
from __future__ import annotations

from typing import TYPE_CHECKING
from typing import Any
from typing import Literal
from typing import Self

from pydantic import BaseModel
from pydantic import Field
from pydantic import model_validator

if TYPE_CHECKING:
    from app.db.models.broker_profile import BrokerProfile

BrokerAdapter = Literal["binance", "bybit", "interactive_brokers"]
BrokerEnvironment = Literal["testnet", "mainnet", "paper", "live", "demo"]

_COMPATIBLE_ENVIRONMENTS: dict[str, frozenset[str]] = {
    "binance": frozenset({"testnet", "mainnet", "demo", "paper", "live"}),
    "bybit": frozenset({"testnet", "mainnet", "demo", "paper"}),
    "interactive_brokers": frozenset({"paper", "live"}),
}

_BINANCE_ACCOUNT_TYPES = frozenset(
    {"spot", "margin", "isolated_margin", "usdt_futures", "coin_futures"},
)

_ALLOWED_CREDENTIAL_KEYS: dict[str, frozenset[str]] = {
    "binance": frozenset({"api_key", "api_secret"}),
    "bybit": frozenset({"api_key", "api_secret"}),
    "interactive_brokers": frozenset(
        {"account_id", "ibg_host", "ibg_port", "ibg_client_id"},
    ),
}

_IBKR_LIVE_PORTS = frozenset({4001, 7496})
_IBKR_PAPER_PORTS = frozenset({4002, 7497})
_IBKR_PAPER_ACCOUNT_PREFIXES = ("DU", "DF")

_ALLOWED_METADATA_KEYS: dict[str, frozenset[str]] = {
    "binance": frozenset({"account_type", "instrument_ids", "load_all_instruments", "us"}),
    "bybit": frozenset({"product_types", "instrument_ids", "load_all_instruments"}),
    "interactive_brokers": frozenset(
        {"load_contracts", "use_regular_trading_hours", "instrument_id"},
    ),
}


def _require_non_empty_str(creds: dict[str, Any], field: str, adapter: str) -> str:
    raw = creds.get(field)
    if not isinstance(raw, str) or not raw.strip():
        raise ValueError(f"credentials.{field} is required for adapter '{adapter}'.")
    return raw.strip()


def _require_int_field(
    creds: dict[str, Any],
    field: str,
    adapter: str,
    *,
    minimum: int,
    maximum: int | None = None,
) -> int:
    raw = creds.get(field)
    if raw is None or isinstance(raw, bool):
        raise ValueError(f"credentials.{field} must be an integer for adapter '{adapter}'.")
    try:
        value = int(raw)
    except (TypeError, ValueError) as exc:
        raise ValueError(
            f"credentials.{field} must be an integer for adapter '{adapter}'.",
        ) from exc
    if value < minimum or (maximum is not None and value > maximum):
        bound = f"[{minimum}, {maximum}]" if maximum is not None else f">= {minimum}"
        raise ValueError(f"credentials.{field} must be {bound} for adapter '{adapter}'.")
    return value


class BrokerProfileCreateRequest(BaseModel):
    label: str = Field(..., min_length=1, max_length=128, examples=["Bybit Testnet Main"])
    adapter: BrokerAdapter
    environment: BrokerEnvironment
    credentials: dict[str, Any]
    metadata: dict[str, Any] = Field(default_factory=dict)

    @model_validator(mode="after")
    def validate_adapter_and_credentials(self) -> Self:
        cleaned_label = self.label.strip()
        if not cleaned_label:
            raise ValueError("label must not be blank.")
        self.label = cleaned_label

        allowed_envs = _COMPATIBLE_ENVIRONMENTS[self.adapter]
        if self.environment not in allowed_envs:
            allowed_list = ", ".join(sorted(allowed_envs))
            raise ValueError(
                f"Environment '{self.environment}' is not valid for adapter '{self.adapter}' "
                f"(allowed: {allowed_list}).",
            )

        creds = dict(self.credentials)
        allowed_creds = _ALLOWED_CREDENTIAL_KEYS[self.adapter]
        unexpected_creds = sorted(set(creds) - allowed_creds)
        if unexpected_creds:
            raise ValueError(
                f"Unexpected credential key(s) for adapter '{self.adapter}': "
                f"{', '.join(unexpected_creds)}",
            )

        if self.adapter in {"binance", "bybit"}:
            creds["api_key"] = _require_non_empty_str(creds, "api_key", self.adapter)
            creds["api_secret"] = _require_non_empty_str(creds, "api_secret", self.adapter)
        elif self.adapter == "interactive_brokers":
            creds["account_id"] = _require_non_empty_str(
                creds, "account_id", "interactive_brokers",
            )
            creds["ibg_host"] = _require_non_empty_str(
                creds, "ibg_host", "interactive_brokers",
            )
            creds["ibg_port"] = _require_int_field(
                creds,
                "ibg_port",
                "interactive_brokers",
                minimum=1,
                maximum=65535,
            )
            creds["ibg_client_id"] = _require_int_field(
                creds,
                "ibg_client_id",
                "interactive_brokers",
                minimum=0,
            )
            account_upper = creds["account_id"].upper()
            port_val = creds["ibg_port"]
            if self.environment == "paper":
                if port_val in _IBKR_LIVE_PORTS:
                    raise ValueError(
                        f"IBKR paper profile cannot use live port {port_val} "
                        "(use paper port such as 4002 or 7497).",
                    )
                if not account_upper.startswith(_IBKR_PAPER_ACCOUNT_PREFIXES):
                    raise ValueError(
                        "IBKR paper profile requires a paper account ID (prefix 'DU' or 'DF').",
                    )
            elif self.environment == "live":
                if port_val in _IBKR_PAPER_PORTS:
                    raise ValueError(
                        f"IBKR live profile cannot use paper port {port_val} "
                        "(use live port such as 4001 or 7496).",
                    )
                if account_upper.startswith(_IBKR_PAPER_ACCOUNT_PREFIXES):
                    raise ValueError(
                        "IBKR live profile cannot use a paper account ID (prefix 'DU' or 'DF').",
                    )

        self.credentials = creds

        raw_meta = dict(self.metadata or {})
        allowed_meta = _ALLOWED_METADATA_KEYS[self.adapter]
        unexpected = sorted(set(raw_meta) - allowed_meta)
        if unexpected:
            raise ValueError(
                f"Unexpected metadata key(s) for adapter '{self.adapter}': "
                f"{', '.join(unexpected)}",
            )

        if self.adapter == "binance" and "account_type" in raw_meta:
            raw_acct = raw_meta["account_type"]
            acct_norm = str(raw_acct).strip().lower() if raw_acct is not None else ""
            if acct_norm not in _BINANCE_ACCOUNT_TYPES:
                allowed_acct = ", ".join(sorted(_BINANCE_ACCOUNT_TYPES))
                raise ValueError(
                    f"Unsupported metadata.account_type '{raw_acct}' for adapter 'binance' "
                    f"(allowed: {allowed_acct}).",
                )
            raw_meta["account_type"] = acct_norm

        if self.adapter == "interactive_brokers" and "load_contracts" in raw_meta:
            contracts = raw_meta["load_contracts"]
            if not isinstance(contracts, list) or not contracts:
                raise ValueError(
                    "metadata.load_contracts must be a non-empty list for adapter 'interactive_brokers'.",
                )
            for idx, entry in enumerate(contracts):
                if not isinstance(entry, dict):
                    raise ValueError(
                        f"metadata.load_contracts[{idx}] must be an object.",
                    )
                for req_key in ("secType", "symbol", "exchange", "currency"):
                    val = entry.get(req_key)
                    if not isinstance(val, str) or not val.strip():
                        raise ValueError(
                            f"metadata.load_contracts[{idx}].{req_key} must be a non-empty string.",
                        )

        self.metadata = raw_meta
        return self


class BrokerProfileResponse(BaseModel):
    id: str
    label: str
    adapter: str
    environment: str
    masked_credentials: dict[str, Any]
    metadata: dict[str, Any] = Field(default_factory=dict)
    created_at: str

    @classmethod
    def from_model(
        cls,
        row: BrokerProfile,
        masked_credentials: dict[str, Any],
    ) -> Self:
        return cls(
            id=str(row.id),
            label=row.label,
            adapter=row.adapter,
            environment=row.environment,
            masked_credentials=masked_credentials,
            metadata=dict(row.profile_metadata or {}),
            created_at=row.created_at.isoformat() if row.created_at else "",
        )


class BrokerProfileListResponse(BaseModel):
    status: str = "ok"
    message: str
    profiles: list[BrokerProfileResponse]
    items: list[BrokerProfileResponse]
    total: int
    limit: int
    offset: int
    has_more: bool


class BrokerProfileDeleteResponse(BaseModel):
    status: str = "ok"
    message: str
    id: str
