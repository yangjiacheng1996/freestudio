from __future__ import annotations

import json
import sqlite3
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

from freestudio_runtime.config import StoragePaths, ensure_storage
from freestudio_runtime.db import SCHEMA_VERSION, SchemaVersionError
from freestudio_runtime.storage_lifecycle import StorageLifecycle, StorageLifecycleError


def _legacy_database(paths: StoragePaths, version: int = 4) -> None:
    conn = sqlite3.connect(paths.db_path)
    try:
        conn.execute(
            "CREATE TABLE schema_meta ("
            "key TEXT PRIMARY KEY, value TEXT NOT NULL, updated_at TEXT NOT NULL)"
        )
        conn.execute(
            "INSERT INTO schema_meta(key, value, updated_at) VALUES('schemaVersion', ?, 'now')",
            (str(version),),
        )
        conn.commit()
    finally:
        conn.close()


def _database_version(path: Path) -> int:
    conn = sqlite3.connect(path)
    try:
        row = conn.execute("SELECT value FROM schema_meta WHERE key='schemaVersion'").fetchone()
        return int(row[0]) if row else 0
    finally:
        conn.close()


def test_fresh_storage_writes_root_manifest(tmp_path: Path) -> None:
    paths = ensure_storage(tmp_path / "home")
    lifecycle = StorageLifecycle(paths)
    db = lifecycle.open_database()
    try:
        assert db.schema_version() == SCHEMA_VERSION
    finally:
        db.close()
    manifest = json.loads(lifecycle.manifest_path.read_text(encoding="utf-8"))
    assert manifest == {
        "formatVersion": 1,
        "schemaVersion": SCHEMA_VERSION,
        "database": "data/freestudio.db",
    }


def test_legacy_upgrade_creates_backup_and_updates_manifest(tmp_path: Path) -> None:
    paths = ensure_storage(tmp_path / "home")
    _legacy_database(paths, 4)
    (paths.logs / "runtime.log").write_text("exclude me", encoding="utf-8")
    (paths.cache / "cache.bin").write_bytes(b"exclude me")
    (paths.tmp / "tmp.bin").write_bytes(b"exclude me")
    lifecycle = StorageLifecycle(paths)

    db = lifecycle.open_database()
    try:
        assert db.schema_version() == SCHEMA_VERSION
    finally:
        db.close()

    manifest_payload = json.loads(lifecycle.manifest_path.read_text(encoding="utf-8"))
    assert manifest_payload["schemaVersion"] == SCHEMA_VERSION
    backups = list(lifecycle.backup_root.iterdir())
    assert len(backups) == 1
    backup = backups[0]
    metadata = json.loads((backup / "backup.json").read_text(encoding="utf-8"))
    assert metadata["databaseSchemaVersion"] == 4
    assert metadata["rootSchemaVersion"] is None
    assert _database_version(backup / "data" / "freestudio.db") == 4
    assert not (backup / "logs").exists()
    assert not (backup / "cache").exists()
    assert not (backup / "tmp").exists()


def test_backup_name_uses_os_local_timezone(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    paths = ensure_storage(tmp_path / "home")
    lifecycle = StorageLifecycle(paths)
    db = lifecycle.open_database()
    db.close()
    local_now = datetime(
        2026,
        12,
        31,
        10,
        35,
        44,
        925123,
        tzinfo=timezone(timedelta(hours=8)),
    )
    monkeypatch.setattr("freestudio_runtime.storage_lifecycle._local_now", lambda: local_now)
    backup = lifecycle.create_backup()
    assert backup.name.startswith("backup-20261231-103544-")
    assert len(backup.name.rsplit("-", 1)[1]) == 16
    metadata = json.loads((backup / "backup.json").read_text(encoding="utf-8"))
    assert metadata["createdAt"] == "2026-12-31T10:35:44.925123+08:00"


def test_backup_name_uses_fixed_format_without_hostname(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    paths = ensure_storage(tmp_path / "home")
    instance_id = "12345678-1234-5678-9abc-def012345678"
    lifecycle = StorageLifecycle(paths, instance_id=instance_id)
    db = lifecycle.open_database()
    db.close()
    local_now = datetime(2026, 12, 31, 19, 9, 3, tzinfo=timezone(timedelta(hours=8)))
    monkeypatch.setattr("freestudio_runtime.storage_lifecycle._local_now", lambda: local_now)
    backup = lifecycle.create_backup()
    assert backup.name.startswith("backup-20261231-190903-")
    assert len(backup.name) == 39
    assert len(backup.name.rsplit("-", 1)[1]) == 16
    metadata = json.loads((backup / "backup.json").read_text(encoding="utf-8"))
    assert metadata["deviceId"] == instance_id
    assert "hostname" not in metadata


def test_latest_backup_uses_created_at_across_name_formats(tmp_path: Path) -> None:
    paths = ensure_storage(tmp_path / "home")
    lifecycle = StorageLifecycle(paths)
    db = lifecycle.open_database()
    db.close()
    newest = lifecycle.create_backup()
    legacy = paths.root / "backups" / "schema-20200101T000000000000Z-legacy"
    legacy.mkdir(parents=True)
    (legacy / "backup.json").write_text(
        json.dumps({"formatVersion": 1, "createdAt": "2020-01-01T00:00:00+00:00"}),
        encoding="utf-8",
    )
    assert lifecycle.latest_backup() == newest


def test_failed_upgrade_restores_database_and_legacy_manifest_state(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    paths = ensure_storage(tmp_path / "home")
    _legacy_database(paths, 4)
    monkeypatch.setattr("freestudio_runtime.db.MIGRATION_V5", "INVALID SQL;")
    lifecycle = StorageLifecycle(paths)

    with pytest.raises(StorageLifecycleError) as exc:
        lifecycle.open_database()

    assert exc.value.code == "storage.upgrade_failed"
    assert _database_version(paths.db_path) == 4
    assert not lifecycle.manifest_path.exists()
    assert len(list(lifecycle.backup_root.iterdir())) == 1


def test_higher_root_manifest_is_rejected_without_writes(tmp_path: Path) -> None:
    paths = ensure_storage(tmp_path / "home")
    lifecycle = StorageLifecycle(paths)
    db = lifecycle.open_database()
    db.close()
    manifest = json.loads(lifecycle.manifest_path.read_text(encoding="utf-8"))
    manifest["schemaVersion"] = SCHEMA_VERSION + 1
    lifecycle.manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
    before = paths.db_path.read_bytes()

    with pytest.raises(StorageLifecycleError) as exc:
        StorageLifecycle(paths).open_database()

    assert exc.value.code == "storage.schema_too_new"
    assert paths.db_path.read_bytes() == before
    manifest_payload = json.loads(lifecycle.manifest_path.read_text(encoding="utf-8"))
    assert manifest_payload["schemaVersion"] == SCHEMA_VERSION + 1


def test_higher_database_is_rejected_before_migration(tmp_path: Path) -> None:
    paths = ensure_storage(tmp_path / "home")
    _legacy_database(paths, SCHEMA_VERSION + 1)
    lifecycle = StorageLifecycle(paths)

    with pytest.raises(StorageLifecycleError) as exc:
        lifecycle.open_database()

    assert exc.value.code == "storage.schema_too_new"
    assert _database_version(paths.db_path) == SCHEMA_VERSION + 1
    assert not lifecycle.manifest_path.exists()


def test_corruption_and_recovery_guidance_include_latest_backup(tmp_path: Path) -> None:
    paths = ensure_storage(tmp_path / "home")
    _legacy_database(paths, 4)
    lifecycle = StorageLifecycle(paths)
    db = lifecycle.open_database()
    db.close()
    backup = lifecycle.latest_backup()
    assert backup is not None
    paths.db_path.write_bytes(b"not a sqlite database")

    with pytest.raises(StorageLifecycleError) as exc:
        StorageLifecycle(paths).open_database()

    assert exc.value.code == "storage.corrupt"
    assert str(backup) in (exc.value.hint or "")
    assert "人类确认" in (exc.value.hint or "")


def test_database_migrate_rejects_higher_version_directly(tmp_path: Path) -> None:
    paths = ensure_storage(tmp_path / "home")
    _legacy_database(paths, SCHEMA_VERSION + 1)
    from freestudio_runtime.db import Database

    db = Database(paths.db_path)
    try:
        with pytest.raises(SchemaVersionError):
            db.migrate()
        assert _database_version(paths.db_path) == SCHEMA_VERSION + 1
    finally:
        db.close()
