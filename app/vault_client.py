"""Minimal ForgeVault client for resolving provider API keys by secret UUID.

Used by MCP `add_provider(..., vault_secret_id=...)` so providers can be onboarded
directly from ForgeVault without editing ForgeRouter's `.env` or restarting the
container. Plaintext secret values are never logged or included in error messages.
"""
from __future__ import annotations

import json
import os
import urllib.error
import urllib.request
import uuid

DEFAULT_FORGEVAULT_URL = "https://forgevault.darckware.net"


class VaultClientError(RuntimeError):
    """Raised when ForgeVault is unconfigured, unreachable, or denies a reveal."""


def validate_secret_uuid(secret_id: str) -> str:
    try:
        return str(uuid.UUID(secret_id.strip()))
    except (ValueError, AttributeError) as exc:
        raise VaultClientError("vault_secret_id must be a valid UUID") from exc


def reveal_vault_secret(secret_id: str, timeout: float = 10.0) -> str:
    """Fetch a secret's current plaintext value from ForgeVault (REVEAL mode).

    Requires `FORGEVAULT_TOKEN` (`fv_sa_...` read-only Service Account token) in
    ForgeRouter's environment. Every call is audited by ForgeVault as SECRET_REVEAL
    or FAILED_ACCESS.
    """
    normalized_id = validate_secret_uuid(secret_id)
    base_url = os.environ.get("FORGEVAULT_URL", DEFAULT_FORGEVAULT_URL).strip().rstrip("/")
    token = os.environ.get("FORGEVAULT_TOKEN", "").strip()
    if not token:
        raise VaultClientError(
            "FORGEVAULT_TOKEN is not configured in ForgeRouter's environment."
        )

    url = f"{base_url}/api/v1/secrets/{normalized_id}/value?mode=REVEAL"
    req = urllib.request.Request(
        url,
        headers={
            "Authorization": f"Bearer {token}",
            "Accept": "application/json",
            "User-Agent": "forgerouter/1.0",
        },
        method="GET",
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            data = json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        if exc.code == 403:
            raise VaultClientError("ForgeVault denied access to this secret (403 forbidden).") from None
        if exc.code == 404:
            raise VaultClientError("Secret not found in ForgeVault (404).") from None
        if exc.code == 409:
            raise VaultClientError("Secret is revoked or expired in ForgeVault (409).") from None
        raise VaultClientError(f"ForgeVault request failed with HTTP {exc.code}.") from None
    except Exception:
        raise VaultClientError("Could not reach ForgeVault to resolve vault_secret_id.") from None

    if not isinstance(data, dict):
        raise VaultClientError("ForgeVault returned an invalid response payload.")
    credentials = data.get("credentials")
    raw_value = credentials.get("value") if isinstance(credentials, dict) else None
    value = raw_value.strip() if isinstance(raw_value, str) else ""
    if not value:
        raise VaultClientError("ForgeVault returned an empty credential value.")
    return value
