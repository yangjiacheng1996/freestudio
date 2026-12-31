"""Root manifest, schema upgrade backups, and corruption recovery guidance."""

from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import socket
import sqlite3
import tempfile
import unicodedata
import uuid
from datetime import datetime
from pathlib import Path
from typing import Any

from .config import StoragePaths
from .db import SCHEMA_VERSION, Database, SchemaVersionError

ROOT_MANIFEST_FILENAME = "manifest.json"
ROOT_FORMAT_VERSION = 1
BACKUP_DIRNAME = "backups"


class StorageLifecycleError(RuntimeError):
    """A storage startup, upgrade, or recovery error with an actionable hint."""

    def __init__(self, code: str, message: str, *, hint: str | None = None) -> None:
        self.code = code
        self.message = message
        self.hint = hint
        super().__init__(message if hint is None else f"{message} {hint}")


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _write_json_atomic(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(dir=str(path.parent), prefix=f".{path.name}-", suffix=".tmp")
    tmp_path = Path(tmp_name)
    try:
        os.chmod(tmp_path, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            json.dump(payload, handle, ensure_ascii=False, indent=2)
            handle.write("\n")
        os.replace(tmp_path, path)
        os.chmod(path, 0o600)
    except BaseException:
        try:
            tmp_path.unlink()
        except OSError:
            pass
        raise


def _copy_atomic(source: Path, target: Path) -> None:
    target.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(
        dir=str(target.parent), prefix=f".{target.name}-", suffix=".tmp"
    )
    os.close(fd)
    tmp_path = Path(tmp_name)
    try:
        shutil.copy2(source, tmp_path)
        os.chmod(tmp_path, 0o600)
        os.replace(tmp_path, target)
        os.chmod(target, 0o600)
    except BaseException:
        try:
            tmp_path.unlink()
        except OSError:
            pass
        raise


def _local_now() -> datetime:
    """Return an aware datetime in the runtime operating system's local timezone."""
    return datetime.now().astimezone()


def _hostname_slug(value: str) -> str:
    normalized = unicodedata.normalize("NFKC", value).casefold()
    slug = re.sub(r"[^a-z0-9_.-]+", "-", normalized).strip("-._")
    slug = slug[:32].rstrip("-._")
    return slug or "unknown"


class StorageLifecycle:
    """Open and upgrade a storage root without silently downgrading it."""

    def __init__(
        self, paths: StoragePaths, *, hostname: str | None = None, instance_id: str = ""
    ) -> None:
        self.paths = paths
        self.manifest_path = paths.root / ROOT_MANIFEST_FILENAME
        self.backup_root = paths.root / BACKUP_DIRNAME
        self.hostname = hostname or socket.gethostname()
        self.hostname_slug = _hostname_slug(self.hostname)
        self.instance_id = instance_id

    def _corruption(self, message: str) -> StorageLifecycleError:
        backup = self.latest_backup()
        if backup is not None:
            hint = (
                f"请保留当前目录，并从备份 {backup} 恢复；恢复前需要人类确认。"
                "备份校验和和 schemaVersion 会在恢复时检查。"
            )
        else:
            hint = "请勿删除当前目录；检查存储目录 backups/ 是否有可用备份，或联系开发者协助恢复。"
        return StorageLifecycleError("storage.corrupt", message, hint=hint)

    def _read_manifest(self) -> dict[str, Any] | None:
        if not self.manifest_path.exists():
            return None
        try:
            payload = json.loads(self.manifest_path.read_text(encoding="utf-8"))
        except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise self._corruption(f"根清单 {self.manifest_path} 无法读取或不是合法 JSON") from exc
        if not isinstance(payload, dict):
            raise self._corruption("根清单必须是 JSON 对象")
        if payload.get("formatVersion") != ROOT_FORMAT_VERSION:
            raise self._corruption("根清单 formatVersion 不受支持")
        version = payload.get("schemaVersion")
        if isinstance(version, bool) or not isinstance(version, int) or version <= 0:
            raise self._corruption("根清单 schemaVersion 非法")
        if payload.get("database") != "data/freestudio.db":
            raise self._corruption("根清单数据库路径不匹配单一主库约定")
        return payload

    def _peek_database_version(self) -> int | None:
        path = self.paths.db_path
        if not path.exists():
            return None
        conn: sqlite3.Connection | None = None
        try:
            conn = sqlite3.connect(f"{path.resolve().as_uri()}?mode=ro", uri=True)
            integrity = conn.execute("PRAGMA integrity_check").fetchall()
            if any(row[0] != "ok" for row in integrity):
                raise self._corruption("主数据库完整性检查失败")
            table = conn.execute(
                "SELECT name FROM sqlite_master WHERE type='table' AND name='schema_meta'"
            ).fetchone()
            if table is None:
                return 0
            row = conn.execute("SELECT value FROM schema_meta WHERE key='schemaVersion'").fetchone()
            if row is None:
                return 0
            version = int(row[0])
            if version < 0:
                raise ValueError("negative schemaVersion")
            return version
        except StorageLifecycleError:
            raise
        except (OSError, sqlite3.Error, TypeError, ValueError) as exc:
            raise self._corruption(f"主数据库 {path} 损坏或无法读取") from exc
        finally:
            if conn is not None:
                conn.close()

    def _too_new(self, kind: str, version: int) -> StorageLifecycleError:
        message = (
            f"{kind} schemaVersion={version} 高于当前 runtime 支持的 {SCHEMA_VERSION}，"
            "请升级应用，禁止静默降级"
        )
        return StorageLifecycleError(
            "storage.schema_too_new",
            message,
            hint="请升级 freestudio 后再启动；不要修改或删除较高版本的数据。",
        )

    def latest_backup(self) -> Path | None:
        if not self.backup_root.exists():
            return None
        candidates: list[Path] = []
        for directory in self.backup_root.iterdir():
            if not directory.is_dir():
                continue
            metadata_path = directory / "backup.json"
            try:
                metadata = json.loads(metadata_path.read_text(encoding="utf-8"))
            except (OSError, UnicodeDecodeError, json.JSONDecodeError):
                continue
            if isinstance(metadata, dict) and metadata.get("formatVersion") == ROOT_FORMAT_VERSION:
                candidates.append(directory)
        return max(candidates, key=lambda path: path.name) if candidates else None

    def create_backup(self) -> Path:
        """Create a consistent backup for non-schema data migrations."""
        manifest = self._read_manifest()
        database_version = self._peek_database_version()
        if database_version is None:
            raise StorageLifecycleError("storage.backup_failed", "主数据库不存在，无法创建迁移备份")
        return self._create_backup(
            database_version, manifest["schemaVersion"] if manifest is not None else None
        )

    def _create_backup(self, database_version: int, manifest_version: int | None) -> Path:
        now = _local_now()
        timestamp = now.strftime("%Y%m%dT%H%M%S%f%z")
        instance_part = f"-{self.instance_id[:8]}" if self.instance_id else ""
        backup_dir = self.backup_root / (
            f"schema-{timestamp}-{self.hostname_slug}{instance_part}-{uuid.uuid4().hex}"
        )
        backup_db = backup_dir / "data" / "freestudio.db"
        backup_db.parent.mkdir(parents=True, exist_ok=True)
        source: sqlite3.Connection | None = None
        target: sqlite3.Connection | None = None
        try:
            source = sqlite3.connect(f"{self.paths.db_path.resolve().as_uri()}?mode=ro", uri=True)
            target = sqlite3.connect(backup_db)
            source.backup(target)
            target.close()
            target = None
            source.close()
            source = None
            os.chmod(backup_db, 0o600)
            manifest_existed = self.manifest_path.exists()
            if manifest_existed:
                _copy_atomic(self.manifest_path, backup_dir / ROOT_MANIFEST_FILENAME)
            metadata = {
                "formatVersion": ROOT_FORMAT_VERSION,
                "createdAt": now.isoformat(),
                "hostname": self.hostname,
                "deviceId": self.instance_id,
                "databaseSchemaVersion": database_version,
                "rootSchemaVersion": manifest_version,
                "manifestExisted": manifest_existed,
                "files": {
                    "data/freestudio.db": _sha256(backup_db),
                    "manifest.json": (
                        _sha256(backup_dir / ROOT_MANIFEST_FILENAME) if manifest_existed else None
                    ),
                },
            }
            _write_json_atomic(backup_dir / "backup.json", metadata)
            return backup_dir
        except Exception as exc:
            if target is not None:
                target.close()
            if source is not None:
                source.close()
            shutil.rmtree(backup_dir, ignore_errors=True)
            raise StorageLifecycleError(
                "storage.backup_failed",
                f"升级前备份失败，未执行数据库迁移：{type(exc).__name__}: {exc}",
                hint="请检查 backups/ 的写权限和剩余空间后重试。",
            ) from exc

    def _restore_backup_files(self, backup_dir: Path) -> None:
        backup_db = backup_dir / "data" / "freestudio.db"
        if not backup_db.is_file():
            raise StorageLifecycleError(
                "storage.restore_failed",
                f"备份缺少主数据库：{backup_db}",
                hint="请勿继续覆盖当前数据，请选择其他备份。",
            )
        for suffix in ("-wal", "-shm"):
            try:
                Path(f"{self.paths.db_path}{suffix}").unlink()
            except FileNotFoundError:
                pass
        _copy_atomic(backup_db, self.paths.db_path)
        backup_manifest = backup_dir / ROOT_MANIFEST_FILENAME
        if backup_manifest.is_file():
            _copy_atomic(backup_manifest, self.manifest_path)
        else:
            try:
                self.manifest_path.unlink()
            except FileNotFoundError:
                pass

    def _write_manifest(self) -> None:
        _write_json_atomic(
            self.manifest_path,
            {
                "formatVersion": ROOT_FORMAT_VERSION,
                "schemaVersion": SCHEMA_VERSION,
                "database": "data/freestudio.db",
            },
        )

    def open_database(self) -> Database:
        """Validate versions, back up before upgrades, and roll back on failure."""
        manifest = self._read_manifest()
        manifest_version = manifest["schemaVersion"] if manifest is not None else None
        if manifest_version is not None and manifest_version > SCHEMA_VERSION:
            raise self._too_new("根清单", manifest_version)
        database_version = self._peek_database_version()
        if database_version is not None and database_version > SCHEMA_VERSION:
            raise self._too_new("数据库", database_version)
        if manifest is not None and database_version is None:
            raise self._corruption("根清单存在但单一主数据库缺失")
        if manifest is not None and database_version == 0:
            raise self._corruption("根清单与空主数据库版本不一致")
        if (
            manifest is not None
            and database_version is not None
            and manifest_version != database_version
        ):
            message = (
                f"根清单 schemaVersion={manifest_version} "
                f"与数据库 schemaVersion={database_version} 不一致"
            )
            raise self._corruption(message)

        needs_upgrade = (database_version is not None and database_version < SCHEMA_VERSION) or (
            manifest_version is not None and manifest_version < SCHEMA_VERSION
        )
        backup: Path | None = None
        if needs_upgrade and database_version is not None:
            backup = self._create_backup(database_version, manifest_version)

        db: Database | None = None
        try:
            db = Database(self.paths.db_path)
            db.migrate()
            if manifest is None or manifest_version != SCHEMA_VERSION:
                self._write_manifest()
        except Exception as exc:
            if db is not None:
                db.close()
            if backup is not None:
                try:
                    self._restore_backup_files(backup)
                except Exception as rollback_error:
                    raise StorageLifecycleError(
                        "storage.restore_failed",
                        f"存储升级失败且回滚失败：{rollback_error}",
                        hint=f"原始错误：{exc}；请保留备份 {backup} 并联系开发者。",
                    ) from rollback_error
            if isinstance(exc, SchemaVersionError):
                raise
            if isinstance(exc, StorageLifecycleError):
                raise
            raise StorageLifecycleError(
                "storage.upgrade_failed",
                f"存储升级失败：{type(exc).__name__}: {exc}",
                hint=(
                    f"已尝试从备份 {backup} 回滚；请保留备份并检查存储权限。"
                    if backup is not None
                    else "请检查存储权限和磁盘空间，不要删除当前数据。"
                ),
            ) from exc
        return db
