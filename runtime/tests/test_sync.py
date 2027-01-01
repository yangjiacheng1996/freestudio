from __future__ import annotations

import os
import stat
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from freestudio_runtime import sync as sync_module
from freestudio_runtime.app import create_app
from freestudio_runtime.errors import ApiError
from freestudio_runtime.instance import load_or_create_instance
from freestudio_runtime.sync import RemoteBackendError, S3Backend


def _setup(tmp_path: Path):
    home = tmp_path / "home"
    home.mkdir()
    app = create_app(home=home)
    identity = load_or_create_instance(home)
    headers = {
        "Authorization": f"Bearer {identity.token}",
        "X-Freestudio-Instance": identity.instance_id,
    }
    return app, headers


class FakeBackend:
    def __init__(self, *, fail: bool = False) -> None:
        self.fail = fail
        self.uploads: list[tuple[str, bytes]] = []
        self.deleted: list[str] = []
        self.attempts = 0

    def put_file(self, key: str, data: bytes) -> None:
        self.attempts += 1
        if self.fail:
            raise RemoteBackendError("network failure")
        self.uploads.append((key, data))

    def list_objects(self, prefix: str) -> list[dict]:
        return [
            {"key": key, "size": len(data), "last_modified": None}
            for key, data in self.uploads
            if key.startswith(prefix)
        ]

    def download_file(self, key: str) -> bytes:
        return dict(self.uploads)[key]

    def delete_file(self, key: str) -> None:
        self.deleted.append(key)
        self.uploads = [(item_key, data) for item_key, data in self.uploads if item_key != key]

    def test(self) -> dict:
        return {"ok": True, "status_code": 200, "message": "ok"}


def _enable_s3(manager) -> None:
    manager.update(
        {
            "enabled": True,
            "backend": "s3",
            "endpoint": "https://s3.example.com",
            "bucket": "test-bucket",
            "access_key_id": "AKID",
            "secret_access_key": "SECRET",
        }
    )


def test_sync_config_is_encrypted_and_tls_is_required(tmp_path: Path) -> None:
    app, headers = _setup(tmp_path)
    with TestClient(app) as client:
        response = client.get("/api/v1/sync", headers=headers)
        assert response.status_code == 200
        assert response.json()["enabled"] is False
        config_path = app.state.storage_paths.config / "sync.json"
        assert config_path.exists()
        if os.name != "nt":
            assert stat.S_IMODE(config_path.stat().st_mode) == 0o600

        updated = client.put(
            "/api/v1/sync",
            headers=headers,
            json={
                "enabled": True,
                "backend": "s3",
                "endpoint": "https://s3.example.com",
                "bucket": "test-bucket",
                "access_key_id": "AKID",
                "secret_access_key": "SECRET",
            },
        )
        assert updated.status_code == 200, updated.text
        assert updated.json()["has_s3_access_key"] is True
        assert updated.json()["has_s3_secret_key"] is True
        raw = config_path.read_text(encoding="utf-8")
        assert "AKID" not in raw
        assert "SECRET" not in raw
        assert (
            app.state.sync_manager._decrypt(app.state.sync_manager._config.s3_secret_access_key_enc)
            == "SECRET"
        )

        with pytest.raises(ApiError):
            app.state.sync_manager.update({"use_tls": False})
        with pytest.raises(ApiError):
            app.state.sync_manager.update({"endpoint": "http://s3.example.com"})


def test_storage_backup_uploads_consistent_files(tmp_path: Path) -> None:
    app, _headers = _setup(tmp_path)
    manager = app.state.sync_manager
    _enable_s3(manager)
    fake = FakeBackend()
    manager._backend = lambda: fake
    result = manager.run_module("storage")
    assert result["ok"] is True
    assert result["status"] == "completed"
    assert result["files"] == 3
    assert len(fake.uploads) == 3
    assert all(key.startswith("backups/") for key, _data in fake.uploads)
    assert any(key.endswith("data/freestudio.db") for key, _data in fake.uploads)
    assert any(key.endswith("backup.json") for key, _data in fake.uploads)


def test_busy_storage_is_skipped_without_upload(tmp_path: Path) -> None:
    app, _headers = _setup(tmp_path)
    manager = app.state.sync_manager
    _enable_s3(manager)

    def busy() -> None:
        raise ApiError(code="storage.agent_busy", message="busy", status_code=409)

    manager.ensure_idle = busy
    fake = FakeBackend()
    manager._backend = lambda: fake
    result = manager.run_module("storage")
    assert result["ok"] is False
    assert result["status"] == "skipped_busy"
    assert fake.uploads == []
    modules = manager.public()["modules"]
    storage = next(item for item in modules if item["module"] == "storage")
    assert storage["last_status"] == "skipped_busy"


def test_storage_retry_failure(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(sync_module, "_BACKOFF_SECONDS", (0.0,))
    app, _headers = _setup(tmp_path)
    manager = app.state.sync_manager
    _enable_s3(manager)
    fake = FakeBackend()
    manager._backend = lambda: fake
    result = manager.run_module("storage")
    assert result["ok"] is True
    assert result["files"] == 3
    assert fake.uploads[0][0].startswith("backups/")

    failing = FakeBackend(fail=True)
    manager._backend = lambda: failing
    manager.update({"max_retries": 2})
    failed = manager.run_module("storage")
    assert failed["ok"] is False
    assert failed["status"] == "failed"
    assert failing.attempts == 3


def test_sync_run_and_test_routes(tmp_path: Path) -> None:
    app, headers = _setup(tmp_path)
    with TestClient(app) as client:
        manager = app.state.sync_manager
        _enable_s3(manager)
        fake = FakeBackend()
        manager._backend = lambda: fake
        run = client.post(
            "/api/v1/sync/run", headers=headers, json={"module": "storage", "confirmed": True}
        )
        assert run.status_code == 200
        assert run.json()["ok"] is True
        test = client.post("/api/v1/sync/test", headers=headers)
        assert test.status_code == 200
        assert test.json()["ok"] is True


def test_clear_errors_removes_historical_error_text(tmp_path: Path) -> None:
    app, _headers = _setup(tmp_path)
    manager = app.state.sync_manager
    manager._record_status("storage", "failed", "old error", 0)
    assert manager.public()["modules"][0]["last_error"] == "old error"
    result = manager.clear_errors()
    assert all(item["last_error"] is None for item in result["modules"])


def test_backup_requires_confirmation_and_rejects_concurrent_run(tmp_path: Path) -> None:
    app, _headers = _setup(tmp_path)
    manager = app.state.sync_manager
    _enable_s3(manager)
    with pytest.raises(ApiError) as caught:
        manager.run_module("config", confirmed=False)
    assert caught.value.code == "sync.confirmation_required"

    manager._running_modules.add("storage")
    with pytest.raises(ApiError) as caught:
        manager.run_module("storage")
    assert caught.value.code == "sync.backup_in_progress"
    manager._running_modules.discard("storage")


def test_retention_limit_blocks_new_backup(tmp_path: Path) -> None:
    app, _headers = _setup(tmp_path)
    manager = app.state.sync_manager
    _enable_s3(manager)
    fake = FakeBackend()
    manager._backend = lambda: fake
    first = manager.run_module("storage")
    assert first["ok"] is True
    manager.update({"max_backups": 1})
    with pytest.raises(ApiError) as caught:
        manager.run_module("storage")
    assert caught.value.code == "sync.retention_limit"


def test_manual_backup_allowed_when_automatic_schedule_disabled(tmp_path: Path) -> None:
    app, _headers = _setup(tmp_path)
    manager = app.state.sync_manager
    _enable_s3(manager)
    manager.update({"storage_interval_hours": 0})
    fake = FakeBackend()
    manager._backend = lambda: fake
    result = manager.run_module("storage")
    assert result["ok"] is True


def test_remote_backup_delete_requires_confirmation_and_removes_version(
    tmp_path: Path,
) -> None:
    app, headers = _setup(tmp_path)
    manager = app.state.sync_manager
    _enable_s3(manager)
    fake = FakeBackend()
    manager._backend = lambda: fake
    backup = manager.run_module("storage")
    assert backup["ok"] is True
    name = manager.list_backups()[0]["name"]
    with pytest.raises(ApiError) as caught:
        manager.delete_backup(name, confirmed=False)
    assert caught.value.code == "sync.confirmation_required"
    assert fake.uploads

    result = manager.delete_backup(name, confirmed=True)
    assert result == {"ok": True, "name": name, "deleted": 3}
    assert fake.uploads == []
    assert fake.deleted[-1].endswith("/backup.json")
    assert manager.list_backups() == []

    with TestClient(app) as client:
        response = client.request(
            "DELETE",
            f"/api/v1/sync/backups/{name}",
            headers=headers,
            json={"confirmed": True},
        )
        assert response.status_code == 404
        assert response.json()["error"]["code"] == "sync.backup_not_found"


def test_backup_and_restore_operations_are_mutually_exclusive(tmp_path: Path) -> None:
    app, _headers = _setup(tmp_path)
    manager = app.state.sync_manager
    manager.begin_operation("restore")
    with pytest.raises(ApiError) as caught:
        manager.run_module("storage")
    assert caught.value.code == "sync.backup_in_progress"
    manager.end_operation("restore")
    manager.begin_operation("delete")
    with pytest.raises(ApiError) as caught:
        manager.run_module("storage")
    assert caught.value.code == "sync.backup_in_progress"
    manager.end_operation("delete")


def test_backup_name_accepts_fixed_and_legacy_formats() -> None:
    assert sync_module._BACKUP_NAME_RE.fullmatch("backup-20261231-190903-0123456789abcdef")
    assert sync_module._BACKUP_NAME_RE.fullmatch("schema-20261231T103544925123+0800-abc123")
    assert sync_module._BACKUP_NAME_RE.fullmatch(
        "schema-20261231T103544925123+0800-my-host-12345678-abc123"
    )
    assert sync_module._BACKUP_NAME_RE.fullmatch("schema-20261231T023544912018Z-abc123")


def test_s3_sigv4_request_is_signed() -> None:
    backend = S3Backend("https://s3.example.com", "test-bucket", "us-east-1", "AKID", "SECRET")
    url, headers = backend._signed_request("PUT", "backups/test/file.txt", b"abc")
    assert url.startswith("https://s3.example.com/test-bucket/backups/test/file.txt")
    assert backend._url("backups/test", "list-type=2&max-keys=1").endswith(
        "?list-type=2&max-keys=1"
    )
    assert headers["Authorization"].startswith("AWS4-HMAC-SHA256")
    assert headers["x-amz-content-sha256"] == (
        "ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad"
    )
