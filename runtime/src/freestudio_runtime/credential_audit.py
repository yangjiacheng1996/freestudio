"""Credential storage and plaintext-exposure audit without secret disclosure."""

from __future__ import annotations

import json
from typing import Any

from .config import StoragePaths
from .credentials import CredentialCipher
from .db import Database
from .log_security import contains_secret
from .providers import headers_need_encryption

_SENSITIVE_NAMES = {
    "api_key",
    "api-key",
    "apikey",
    "access_token",
    "access-token",
    "auth_token",
    "auth-token",
    "password",
    "secret",
    "authorization",
    "token",
}


def _plaintext_sensitive(value: Any) -> bool:
    if isinstance(value, dict):
        return any(_plaintext_sensitive(item) for item in value.values()) or any(
            isinstance(key, str)
            and key.strip().lower() in _SENSITIVE_NAMES
            and isinstance(item, str)
            and item
            and not item.startswith("enc:")
            and item != "***"
            for key, item in value.items()
        )
    if isinstance(value, list):
        return any(_plaintext_sensitive(item) for item in value)
    return isinstance(value, str) and contains_secret(value)


def audit_credentials(
    db: Database, paths: StoragePaths, cipher: CredentialCipher
) -> dict[str, Any]:
    with db.connection() as conn:
        credential_rows = conn.execute("SELECT alg, ciphertext FROM credentials").fetchall()
        provider_rows = conn.execute(
            "SELECT id, headers_json, extra_params_json FROM provider_configs"
        ).fetchall()

    legacy_encrypted = 0
    if cipher.storage_mode == "os":
        for row in credential_rows:
            if cipher.is_legacy_ciphertext(bytes(row["ciphertext"])):
                legacy_encrypted += 1

    plaintext_headers = 0
    locations: list[dict[str, Any]] = []
    for row in provider_rows:
        if headers_need_encryption(row["headers_json"]):
            plaintext_headers += 1
            locations.append({"file": f"provider_configs/{row['id']}.headers_json", "line": 0})
        try:
            extra = json.loads(row["extra_params_json"])
        except (TypeError, json.JSONDecodeError):
            extra = None
        if _plaintext_sensitive(extra):
            plaintext_headers += 1
            locations.append({"file": f"provider_configs/{row['id']}.extra_params_json", "line": 0})

    plaintext_files = 0
    if paths.agents.exists():
        for agent_dir in sorted(paths.agents.iterdir()):
            if not agent_dir.is_dir():
                continue
            for filename in ("agent.json", "mcp.json"):
                path = agent_dir / filename
                if not path.is_file() or path.is_symlink():
                    continue
                try:
                    document = json.loads(path.read_text(encoding="utf-8"))
                except (OSError, UnicodeDecodeError, json.JSONDecodeError):
                    plaintext_files += 1
                    locations.append({"file": str(path.relative_to(paths.root)), "line": 0})
                    continue
                if _plaintext_sensitive(document):
                    plaintext_files += 1
                    locations.append({"file": str(path.relative_to(paths.root)), "line": 0})

    return {
        "mode": cipher.storage_mode,
        "warning": cipher.warning,
        "credentials": len(credential_rows),
        "legacyEncrypted": legacy_encrypted,
        "plaintextHeaders": plaintext_headers,
        "plaintextFiles": plaintext_files,
        "locations": locations,
    }
