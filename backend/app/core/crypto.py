"""Fernet encryption vault and credential masking helpers for broker profiles."""
from __future__ import annotations

import base64
import hashlib
import json
from typing import Any

from cryptography.fernet import Fernet

from app.core.logging import get_logger

logger = get_logger(__name__)

_DEV_ENVIRONMENTS = frozenset({"development", "dev", "test", "testing"})
_EXACT_SECRET_KEYS = frozenset(
    {
        "key",
        "api_key",
        "apikey",
        "api_secret",
        "secret",
        "password",
        "passphrase",
        "token",
        "private_key",
    }
)
_SECRET_SUBSTRINGS = (
    "api_key",
    "apikey",
    "secret",
    "password",
    "passphrase",
    "token",
    "private",
)

_dev_warning_logged = False


def resolve_fernet_key(
    key: str | None = None,
    *,
    environment: str | None = None,
    secret_key: str | None = None,
) -> str:
    """Resolve and validate the Fernet key used to encrypt broker credentials."""
    from app.core.config import get_settings

    settings = get_settings() if (key is None or environment is None or secret_key is None) else None
    candidate = (key if key is not None else settings.broker_vault_key).strip()  # type: ignore[union-attr]

    if candidate:
        try:
            Fernet(candidate.encode("utf-8"))
        except (ValueError, TypeError) as exc:
            raise ValueError(
                "BROKER_VAULT_KEY must be a valid URL-safe base64-encoded 32-byte Fernet key.",
            ) from exc
        return candidate

    env = (environment if environment is not None else settings.environment).strip().lower()  # type: ignore[union-attr]
    if env not in _DEV_ENVIRONMENTS:
        raise RuntimeError(
            "BROKER_VAULT_KEY must be set to a valid Fernet key outside development/test.",
        )

    sk = secret_key if secret_key is not None else settings.secret_key  # type: ignore[union-attr]
    digest = hashlib.sha256(f"conductor-dev-vault:{sk}".encode("utf-8")).digest()
    derived = base64.urlsafe_b64encode(digest).decode("ascii")

    global _dev_warning_logged
    if not _dev_warning_logged:
        logger.warning(
            "BROKER_VAULT_KEY is not set; using deterministic dev-only Fernet key derived from SECRET_KEY.",
        )
        _dev_warning_logged = True

    return derived


def encrypt_credentials(data: dict[str, Any], *, key: str | None = None) -> str:
    """Encrypt a credentials mapping into a UTF-8 Fernet token."""
    if not isinstance(data, dict):
        raise TypeError("Credentials data must be a dictionary.")
    resolved_key = resolve_fernet_key(key)
    fernet = Fernet(resolved_key.encode("utf-8"))
    plaintext = json.dumps(data, separators=(",", ":"), sort_keys=True).encode("utf-8")
    return fernet.encrypt(plaintext).decode("ascii")


def decrypt_credentials(token: str, *, key: str | None = None) -> dict[str, Any]:
    """Decrypt a Fernet token back into a credentials dictionary."""
    if not isinstance(token, str) or not token.strip():
        raise ValueError("Encrypted credentials token must be a non-empty string.")
    resolved_key = resolve_fernet_key(key)
    fernet = Fernet(resolved_key.encode("utf-8"))
    plaintext = fernet.decrypt(token.strip().encode("utf-8"))
    parsed = json.loads(plaintext.decode("utf-8"))
    if not isinstance(parsed, dict):
        raise ValueError("Decrypted credentials payload must be a JSON object.")
    return parsed


def mask_secret(value: Any) -> str:
    """Mask a secret string, preserving at most the trailing 4 characters."""
    if value is None:
        return "****"
    text = str(value)
    if len(text) <= 4:
        return "****"
    return f"****{text[-4:]}"


def _is_secret_key(field_name: str) -> bool:
    lower = field_name.strip().lower()
    if lower in _EXACT_SECRET_KEYS or lower.endswith("_key"):
        return True
    return any(sub in lower for sub in _SECRET_SUBSTRINGS)


def _mask_value(value: Any, *, force_mask: bool) -> Any:
    """Recursively mask values when force_mask is active or any nested key is sensitive."""
    if isinstance(value, dict):
        return {
            key: _mask_value(
                val,
                force_mask=force_mask or _is_secret_key(str(key)),
            )
            for key, val in value.items()
        }
    if isinstance(value, (list, tuple)):
        return [_mask_value(item, force_mask=force_mask) for item in value]
    return mask_secret(value) if force_mask else value


def mask_credentials(creds: dict[str, Any]) -> dict[str, Any]:
    """Return a copy of credentials with nested/list secret fields masked for API responses."""
    if not isinstance(creds, dict):
        return {}
    return _mask_value(creds, force_mask=False)
