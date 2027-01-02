from __future__ import annotations

import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from freestudio_runtime.__main__ import main
from freestudio_runtime.app import create_app
from freestudio_runtime.credential_audit import audit_credentials
from freestudio_runtime.credentials import CredentialCipher
from freestudio_runtime.instance import load_or_create_instance
from freestudio_runtime.providers import headers_need_encryption, migrate_plaintext_headers


class _FakeStore:
    available = True

    def __init__(self) -> None:
        self.key: str | None = None

    def read_key(self) -> str | None:
        return self.key

    def write_key(self, value: str) -> None:
        self.key = value


class _UnavailableStore:
    available = False

    def read_key(self) -> str | None:
        raise AssertionError("unavailable store must not be read")

    def write_key(self, _value: str) -> None:
        raise AssertionError("unavailable store must not be written")


def _force_local(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        "freestudio_runtime.credentials.OSCredentialStore", lambda: _UnavailableStore()
    )


def test_os_key_and_legacy_ciphertext_compatibility() -> None:
    legacy = CredentialCipher("instance-token", store=_UnavailableStore())
    ciphertext = legacy.encrypt("legacy-secret")
    os_cipher = CredentialCipher("instance-token", store=_FakeStore())

    assert legacy.storage_mode == "local"
    assert legacy.warning is not None
    assert os_cipher.storage_mode == "os"
    assert os_cipher.warning is None
    assert os_cipher.decrypt(ciphertext) == "legacy-secret"
    assert os_cipher.is_legacy_ciphertext(ciphertext)
    current = os_cipher.encrypt("current-secret")
    assert os_cipher.decrypt(current) == "current-secret"
    assert not os_cipher.is_legacy_ciphertext(current)


def test_provider_headers_are_encrypted_masked_and_audited(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _force_local(monkeypatch)
    home = tmp_path / "home"
    home.mkdir()
    app = create_app(home=home)
    identity = load_or_create_instance(home)
    headers = {
        "Authorization": f"Bearer {identity.token}",
        "X-Freestudio-Instance": identity.instance_id,
    }
    secret = "sk-abcdefgh12345678"
    with TestClient(app) as client:
        response = client.post(
            "/api/v1/providers",
            headers=headers,
            json={
                "name": "test",
                "base_url": "https://example.invalid",
                "api_key": secret,
                "headers": {"Authorization": "Bearer supersecret", "X-Test": "visible"},
            },
        )
        assert response.status_code == 201, response.text
        provider = response.json()
        assert provider["has_credential"] is True
        assert provider["headers"]["Authorization"] == "***"
        assert provider["headers"]["X-Test"] == "visible"
        with app.state.db.connection() as conn:
            row = conn.execute(
                "SELECT headers_json FROM provider_configs WHERE id=?", (provider["id"],)
            ).fetchone()
            credential = conn.execute("SELECT ciphertext FROM credentials").fetchone()
        assert "supersecret" not in row["headers_json"]
        assert secret not in bytes(credential["ciphertext"]).decode("ascii", errors="ignore")

        response = client.patch(
            f"/api/v1/providers/{provider['id']}",
            headers=headers,
            json={"headers": {"Authorization": "***", "X-Test": "changed"}},
        )
        assert response.status_code == 200
        assert response.json()["headers"]["Authorization"] == "***"
        with app.state.db.connection() as conn:
            row = conn.execute(
                "SELECT * FROM provider_configs WHERE id=?", (provider["id"],)
            ).fetchone()
        assert app.state.providers.request_headers(row)["Authorization"] == "Bearer supersecret"

        response = client.get("/api/v1/credentials/status", headers=headers)
        assert response.status_code == 200
        payload = response.json()
        assert payload["plaintextHeaders"] == 0
        assert payload["plaintextFiles"] == 0
        assert secret not in response.text
        assert "supersecret" not in response.text


def test_auth_cli_add_list_status_remove(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    _force_local(monkeypatch)
    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("USERPROFILE", str(home))
    app = create_app(home=home)
    identity = load_or_create_instance(home)
    headers = {
        "Authorization": f"Bearer {identity.token}",
        "X-Freestudio-Instance": identity.instance_id,
    }
    secret = "sk-abcdefgh12345678"
    with TestClient(app) as client:
        response = client.post(
            "/api/v1/providers",
            headers=headers,
            json={"name": "cli", "base_url": "https://example.invalid"},
        )
        provider_id = response.json()["id"]

    assert main(["auth", "add", "--provider", provider_id, "--api-key", secret, "--json"]) == 0
    captured = capsys.readouterr()
    assert secret not in captured.out + captured.err
    assert json.loads(captured.out)["storageMode"] == "local"

    assert main(["auth", "list", "--json"]) == 0
    listed = json.loads(capsys.readouterr().out)
    assert listed[0]["hasCredential"] is True
    assert main(["auth", "status", "--json"]) == 0
    status = json.loads(capsys.readouterr().out)
    assert status["plaintextHeaders"] == 0
    assert main(["auth", "remove", "--provider", provider_id, "--json"]) == 0
    capsys.readouterr()
    assert main(["auth", "list", "--json"]) == 0
    listed = json.loads(capsys.readouterr().out)
    assert listed[0]["hasCredential"] is False


def test_plaintext_header_audit_and_backup_migration(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _force_local(monkeypatch)
    home = tmp_path / "home"
    home.mkdir()
    app = create_app(home=home)
    secret = "supersecret"
    with app.state.db.connection() as conn:
        conn.execute(
            "INSERT INTO provider_configs("
            "id, name, protocol, base_url, headers_json, extra_params_json, is_local, enabled, "
            "created_at, updated_at) VALUES(?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                "prov_plaintext",
                "plaintext",
                "openai_compatible",
                "https://example.invalid",
                json.dumps({"Authorization": f"Bearer {secret}"}),
                "{}",
                0,
                1,
                "now",
                "now",
            ),
        )
        conn.commit()

    audit = audit_credentials(app.state.db, app.state.storage_paths, app.state.credential_cipher)
    assert audit["plaintextHeaders"] == 1
    assert secret not in json.dumps(audit, ensure_ascii=False)

    migrated = migrate_plaintext_headers(
        app.state.db,
        app.state.credential_cipher,
        backup=app.state.storage_lifecycle.create_backup,
    )
    assert migrated == 1
    with app.state.db.connection() as conn:
        row = conn.execute(
            "SELECT headers_json FROM provider_configs WHERE id='prov_plaintext'"
        ).fetchone()
    assert not headers_need_encryption(row["headers_json"])
    assert secret not in row["headers_json"]
    assert app.state.providers.request_headers(row)["Authorization"] == f"Bearer {secret}"
    assert app.state.storage_lifecycle.latest_backup() is not None
