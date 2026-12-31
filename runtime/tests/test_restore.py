from __future__ import annotations

import sqlite3
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from freestudio_runtime.app import create_app
from freestudio_runtime.errors import ApiError
from freestudio_runtime.instance import load_or_create_instance


def _setup(tmp_path: Path):
    home = tmp_path / "home"
    home.mkdir(parents=True)
    app = create_app(home=home)
    identity = load_or_create_instance(home)
    headers = {
        "Authorization": f"Bearer {identity.token}",
        "X-Freestudio-Instance": identity.instance_id,
    }
    return app, headers


def _create_agent(
    client: TestClient, headers: dict[str, str], model_pk: str | None = None
) -> tuple[str, str]:
    if model_pk is None:
        provider = client.post(
            "/api/v1/providers",
            headers=headers,
            json={"name": "Demo", "base_url": "http://127.0.0.1:9999/v1", "is_local": True},
        ).json()
        model = client.post(
            f"/api/v1/providers/{provider['id']}/models",
            headers=headers,
            json={
                "provider_id": provider["id"],
                "model_id": "demo-model",
                "display_name": "Demo",
                "context_length": 32768,
            },
        ).json()
        model_pk = model["id"]
    agent = client.post(
        "/api/v1/agents",
        headers=headers,
        json={"name": "Coder", "template_id": "code", "model_pk": model_pk},
    ).json()
    return agent["id"], model_pk


def _copy_provider_model(source, target) -> str:
    with source.state.db.connection() as conn:
        providers = [dict(row) for row in conn.execute("SELECT * FROM provider_configs")]
        models = [dict(row) for row in conn.execute("SELECT * FROM models")]
    with target.state.db.connection() as conn:
        for table, rows in (("provider_configs", providers), ("models", models)):
            for row in rows:
                columns = list(row)
                conn.execute(
                    f"INSERT OR REPLACE INTO {table} ({','.join(columns)}) "
                    f"VALUES ({','.join('?' for _ in columns)})",
                    tuple(row[column] for column in columns),
                )
        conn.commit()
        model = conn.execute("SELECT id FROM models LIMIT 1").fetchone()
        return str(model[0])


class MemoryBackend:
    def __init__(self) -> None:
        self.files: dict[str, bytes] = {}

    def put_file(self, key: str, data: bytes) -> None:
        self.files[key] = data

    def download_file(self, key: str) -> bytes:
        return self.files[key]

    def list_objects(self, prefix: str) -> list[dict]:
        return [
            {"key": key, "size": len(data), "last_modified": None}
            for key, data in self.files.items()
            if key.startswith(prefix)
        ]

    def delete_file(self, key: str) -> None:
        del self.files[key]

    def test(self) -> dict:
        return {"ok": True, "status_code": 200, "message": "ok"}


def _enable_and_backup(app, backend: MemoryBackend) -> str:
    manager = app.state.sync_manager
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
    manager._backend = lambda: backend
    result = manager.run_module("storage")
    assert result["ok"] is True, result
    backups = manager.list_backups()
    assert len(backups) == 1
    return backups[0]["name"]


def test_restore_renames_same_name_different_id(tmp_path: Path) -> None:
    app1, headers1 = _setup(tmp_path / "one")
    app2, headers2 = _setup(tmp_path / "two")
    with TestClient(app1) as client1, TestClient(app2) as client2:
        agent_id, model_pk = _create_agent(client1, headers1)
        copied_model_pk = _copy_provider_model(app1, app2)
        local_id, _ = _create_agent(client2, headers2, copied_model_pk)
        backend = MemoryBackend()
        backup_name = _enable_and_backup(app1, backend)
        app2.state.sync_manager._backend = lambda: backend
        result = app2.state.restore_manager.restore(backup_name, confirmed=True)
        assert result["ok"] is True
        assert len(result["imported"]) == 1
        assert result["skipped"] == []
        conn = sqlite3.connect(app2.state.storage_paths.db_path)
        names = {row[0] for row in conn.execute("SELECT name FROM agents")}
        conn.close()
        assert "Coder" in names
        assert "Coder (恢复)" in names
        conn = sqlite3.connect(app2.state.storage_paths.db_path)
        ids = {row[0] for row in conn.execute("SELECT id FROM agents")}
        conn.close()
        assert local_id in ids
        assert agent_id != local_id


def test_restore_skips_same_agent_id(tmp_path: Path) -> None:
    app, headers = _setup(tmp_path)
    with TestClient(app) as client:
        agent_id, _model_pk = _create_agent(client, headers)
        backend = MemoryBackend()
        backup_name = _enable_and_backup(app, backend)
        result = app.state.restore_manager.restore(backup_name, confirmed=True)
        assert result["ok"] is True
        assert result["imported"] == []
        assert result["skipped"] == [agent_id]


def test_restore_rejects_checksum_mismatch(tmp_path: Path) -> None:
    app, headers = _setup(tmp_path)
    with TestClient(app) as client:
        _create_agent(client, headers)
        backend = MemoryBackend()
        backup_name = _enable_and_backup(app, backend)
        key = app.state.sync_manager._key("backups", backup_name, "data/freestudio.db")
        backend.files[key] = b"corrupt"
        with pytest.raises(ApiError) as caught:
            app.state.restore_manager.restore(backup_name, confirmed=True)
        assert caught.value.code == "restore.checksum_mismatch"


def test_restore_requires_confirmation(tmp_path: Path) -> None:
    app, headers = _setup(tmp_path)
    with TestClient(app) as client:
        _create_agent(client, headers)
        backend = MemoryBackend()
        backup_name = _enable_and_backup(app, backend)
        with pytest.raises(ApiError) as caught:
            app.state.restore_manager.restore(backup_name, confirmed=False)
        assert caught.value.code == "restore.confirmation_required"


def test_restore_lock_busy_is_released_after_failed_acquire(tmp_path: Path) -> None:
    app, headers = _setup(tmp_path)
    with TestClient(app) as client:
        _create_agent(client, headers)
        backend = MemoryBackend()
        backup_name = _enable_and_backup(app, backend)
        restore = app.state.restore_manager
        lock_path, token = restore._acquire_lock()
        try:
            with pytest.raises(ApiError) as caught:
                restore.restore(backup_name, confirmed=True)
            assert caught.value.code == "restore.lock_busy"
            assert restore._restore_active is False
        finally:
            restore._release_lock(lock_path, token)
        result = restore.restore(backup_name, confirmed=True)
        assert result["ok"] is True
        assert not restore._lock_path().exists()
        assert restore._restore_active is False


def test_restore_rejects_active_backup_operation(tmp_path: Path) -> None:
    app, headers = _setup(tmp_path)
    with TestClient(app) as client:
        _create_agent(client, headers)
        backend = MemoryBackend()
        backup_name = _enable_and_backup(app, backend)
        manager = app.state.sync_manager
        manager.begin_operation("storage")
        try:
            with pytest.raises(ApiError) as caught:
                app.state.restore_manager.restore(backup_name, confirmed=True)
            assert caught.value.code == "sync.backup_in_progress"
            assert not app.state.restore_manager._lock_path().exists()
        finally:
            manager.end_operation("storage")
