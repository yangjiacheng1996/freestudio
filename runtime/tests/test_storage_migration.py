from __future__ import annotations

import os
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from freestudio_runtime.app import create_app
from freestudio_runtime.config import load_storage_dir, write_pointer_atomic
from freestudio_runtime.errors import ApiError
from freestudio_runtime.instance import load_or_create_instance
from freestudio_runtime.storage_migration import StorageMigrationService


def _make_storage(home: Path, root: Path) -> Path:
    home.mkdir(parents=True, exist_ok=True)
    (root / "data").mkdir(parents=True, exist_ok=True)
    (root / "agents").mkdir(parents=True, exist_ok=True)
    (root / "data" / "freestudio.db").write_bytes(b"database")
    (root / "agents" / "agent.txt").write_text("agent", encoding="utf-8")
    write_pointer_atomic(home, root)
    return root.resolve()


def test_same_filesystem_migration_updates_pointer_and_moves_data(tmp_path: Path) -> None:
    home = tmp_path / "home"
    current = _make_storage(home, tmp_path / "current")
    target = tmp_path / "target"
    service = StorageMigrationService(home, current, lambda: None)

    result = service.migrate(str(target))

    assert result["storageDir"] == str(target.resolve())
    assert result["previousStorageDir"] == str(current)
    assert result["restartRequired"] is True
    assert not current.exists()
    assert (target / "data" / "freestudio.db").read_bytes() == b"database"
    assert (target / "agents" / "agent.txt").read_text(encoding="utf-8") == "agent"
    assert load_storage_dir(home) == target.resolve()


def test_cross_filesystem_copy_and_pointer_failure_rollback(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    home = tmp_path / "home"
    current = _make_storage(home, tmp_path / "current")
    target = tmp_path / "target"
    service = StorageMigrationService(home, current, lambda: None)
    monkeypatch.setattr(service, "_same_filesystem", lambda *_args: False)

    def fail_pointer(*_args, **_kwargs) -> None:
        raise OSError("pointer failed")

    monkeypatch.setattr("freestudio_runtime.storage_migration.write_pointer_atomic", fail_pointer)
    with pytest.raises(ApiError) as exc:
        service.migrate(str(target))

    assert exc.value.code == "storage.migration_failed"
    assert current.exists()
    assert (current / "data" / "freestudio.db").read_bytes() == b"database"
    assert load_storage_dir(home) == current
    assert not target.exists()
    assert not list(tmp_path.glob(".freestudio-migration-*.tmp"))


def test_cross_filesystem_copy_failure_preserves_old_storage(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    home = tmp_path / "home"
    current = _make_storage(home, tmp_path / "current")
    target = tmp_path / "target"
    service = StorageMigrationService(home, current, lambda: None)
    monkeypatch.setattr(service, "_same_filesystem", lambda *_args: False)

    def fail_copy(*_args, **_kwargs) -> None:
        raise OSError("copy failed")

    monkeypatch.setattr("freestudio_runtime.storage_migration.shutil.copytree", fail_copy)
    with pytest.raises(ApiError) as exc:
        service.migrate(str(target))

    assert exc.value.code == "storage.migration_failed"
    assert current.exists()
    assert load_storage_dir(home) == current
    assert not target.exists()
    assert not list(tmp_path.glob(".freestudio-migration-*.tmp"))


def test_nonempty_target_rejects_or_uses_unique_subdirectory(tmp_path: Path) -> None:
    home = tmp_path / "home"
    current = _make_storage(home, tmp_path / "current")
    target = tmp_path / "target"
    target.mkdir()
    (target / "keep.txt").write_text("keep", encoding="utf-8")
    service = StorageMigrationService(home, current, lambda: None)

    with pytest.raises(ApiError) as exc:
        service.migrate(str(target))
    assert exc.value.code == "storage.target_not_empty"
    assert current.exists()

    result = service.migrate(str(target), "unique_subdirectory")
    actual = Path(result["storageDir"])
    assert actual.parent == target.resolve()
    assert actual.name.startswith("freestudio-")
    assert (target / "keep.txt").read_text(encoding="utf-8") == "keep"
    assert (actual / "data" / "freestudio.db").read_bytes() == b"database"


def test_overlapping_target_and_busy_are_rejected(tmp_path: Path) -> None:
    home = tmp_path / "home"
    current = _make_storage(home, tmp_path / "current")
    service = StorageMigrationService(home, current, lambda: None)
    with pytest.raises(ApiError) as exc:
        service.migrate(str(current / "nested"))
    assert exc.value.code == "storage.invalid_target"

    def busy() -> None:
        raise ApiError(code="storage.agent_busy", message="busy", status_code=409)

    busy_service = StorageMigrationService(home, current, busy)
    with pytest.raises(ApiError) as exc:
        busy_service.migrate(str(tmp_path / "target"))
    assert exc.value.code == "storage.agent_busy"
    assert current.exists()
    assert load_storage_dir(home) == current


@pytest.mark.skipif(os.name == "nt", reason="POSIX flock test")
def test_storage_lock_conflict(tmp_path: Path) -> None:
    import fcntl

    home = tmp_path / "home"
    current = _make_storage(home, tmp_path / "current")
    lock_path = current / "data" / "storage.lock"
    lock_path.parent.mkdir(parents=True, exist_ok=True)
    handle = open(lock_path, "a+b")
    handle.write(b"\0")
    handle.flush()
    fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
    try:
        service = StorageMigrationService(home, current, lambda: None)
        with pytest.raises(ApiError) as exc:
            service.migrate(str(tmp_path / "target"))
        assert exc.value.code == "storage.busy"
    finally:
        fcntl.flock(handle.fileno(), fcntl.LOCK_UN)
        handle.close()


def test_storage_migrate_api(tmp_path: Path) -> None:
    home = tmp_path / "home"
    home.mkdir(parents=True)
    restart_requests: list[bool] = []
    app = create_app(
        home=home,
        on_storage_migrated=lambda: restart_requests.append(True),
    )
    identity = load_or_create_instance(home)
    headers = {
        "Authorization": f"Bearer {identity.token}",
        "X-Freestudio-Instance": identity.instance_id,
    }
    target = tmp_path / "api-target"
    with TestClient(app) as client:
        response = client.post(
            "/api/v1/storage/migrate",
            headers=headers,
            json={"path": str(target), "nonempty": "reject"},
        )
        assert response.status_code == 200, response.text
        payload = response.json()
        assert payload["storageDir"] == str(target.resolve())
        assert payload["restartRequired"] is True
        assert payload["autoRestart"] is True
        assert restart_requests == [True]
        assert load_storage_dir(home) == target.resolve()


def test_storage_migrate_api_reports_restart_request_failure(tmp_path: Path) -> None:
    home = tmp_path / "home"
    home.mkdir(parents=True)

    def fail_restart() -> None:
        raise RuntimeError("restart request failed")

    app = create_app(home=home, on_storage_migrated=fail_restart)
    identity = load_or_create_instance(home)
    headers = {
        "Authorization": f"Bearer {identity.token}",
        "X-Freestudio-Instance": identity.instance_id,
    }
    target = tmp_path / "failed-restart-target"
    with TestClient(app) as client:
        response = client.post(
            "/api/v1/storage/migrate",
            headers=headers,
            json={"path": str(target), "nonempty": "reject"},
        )
        assert response.status_code == 200, response.text
        payload = response.json()
        assert payload["autoRestart"] is False
        assert "自动重启请求失败" in payload["warning"]
