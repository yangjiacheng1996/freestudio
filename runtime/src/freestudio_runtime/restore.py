"""Validated, staged restore for remote storage backups."""

from __future__ import annotations

import base64
import hashlib
import io
import json
import os
import shutil
import sqlite3
import threading
import uuid
import zipfile
from datetime import UTC, datetime, timedelta
from pathlib import Path, PurePosixPath
from typing import Any

from .agent_io import AgentIOService
from .agents import AgentService
from .config import StoragePaths
from .credentials import CredentialCipher
from .db import SCHEMA_VERSION, Database
from .errors import ApiError
from .schemas import AgentImportIn
from .storage_lifecycle import StorageLifecycle
from .sync import _BACKUP_NAME_RE, SyncManager


def _error(code: str, message: str, status_code: int = 422) -> ApiError:
    return ApiError(code=code, message=message, status_code=status_code)


def _copy_file(source: Path, target: Path) -> None:
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(source.read_bytes())
    os.chmod(target, 0o600)


def _copy_storage(source: Path, target: Path) -> None:
    """Copy a storage root without symlinks, logs, caches or sync credentials."""
    target.mkdir(parents=True, exist_ok=False)
    excluded_root = {"logs", "cache", "tmp", "backups"}

    def copy_directory(current: Path, destination: Path) -> None:
        destination.mkdir(parents=True, exist_ok=True)
        for item in current.iterdir():
            if item.is_symlink():
                raise _error("storage.unsafe_path", f"检测到符号链接：{item}", 422)
            if current == source and item.name in excluded_root:
                continue
            if current == source / "config" and item.name == "sync.json":
                continue
            target_item = destination / item.name
            if item.is_dir():
                copy_directory(item, target_item)
            elif item.is_file():
                if (
                    item.name in {"freestudio.db", "freestudio.db-wal", "freestudio.db-shm"}
                    and item.parent == source / "data"
                ):
                    continue
                _copy_file(item, target_item)

    copy_directory(source, target)
    for name in ("logs", "cache", "tmp"):
        (target / name).mkdir(parents=True, exist_ok=True)
    source_db = source / "data" / "freestudio.db"
    target_db = target / "data" / "freestudio.db"
    target_db.parent.mkdir(parents=True, exist_ok=True)
    source_conn: sqlite3.Connection | None = None
    target_conn: sqlite3.Connection | None = None
    try:
        source_conn = sqlite3.connect(f"{source_db.resolve().as_uri()}?mode=ro", uri=True)
        target_conn = sqlite3.connect(target_db)
        source_conn.backup(target_conn)
        target_conn.close()
        target_conn = None
        source_conn.close()
        source_conn = None
        os.chmod(target_db, 0o600)
    finally:
        if target_conn is not None:
            target_conn.close()
        if source_conn is not None:
            source_conn.close()


def _read_package_manifest(data: bytes) -> dict[str, Any]:
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as archive:
            raw = archive.read("manifest.json")
        manifest = json.loads(raw)
    except (zipfile.BadZipFile, KeyError, json.JSONDecodeError) as exc:
        raise _error(
            "restore.package_invalid", "Agent 迁移包不是合法 ZIP 或缺少 manifest.json"
        ) from exc
    if not isinstance(manifest, dict) or not manifest.get("agentId"):
        raise _error("restore.package_invalid", "Agent 迁移包缺少 agentId")
    return manifest


class RestoreManager:
    def __init__(
        self,
        sync_manager: SyncManager,
        paths: StoragePaths,
        cipher: CredentialCipher,
        lifecycle: StorageLifecycle,
        agents: AgentService,
        agent_io: AgentIOService,
        ensure_idle: Any,
        device_id: str,
        on_restart: Any = None,
        before_swap: Any = None,
        after_swap: Any = None,
    ) -> None:
        self.sync_manager = sync_manager
        self.paths = paths
        self.cipher = cipher
        self.lifecycle = lifecycle
        self.agents = agents
        self.agent_io = agent_io
        self.ensure_idle = ensure_idle
        self.device_id = device_id
        self.on_restart = on_restart
        self.before_swap = before_swap
        self.after_swap = after_swap
        self._restore_lock = threading.Lock()
        self._restore_active = False

    def list_backups(self) -> list[dict[str, Any]]:
        return self.sync_manager.list_backups()

    def _download_backup(self, name: str) -> tuple[Path, dict[str, Any]]:
        if not _BACKUP_NAME_RE.fullmatch(name) or name in {"..", "."}:
            raise _error("restore.invalid_backup", "非法的备份名称")
        backend = self.sync_manager._backend()
        metadata_bytes = backend.download_file(
            self.sync_manager._key("backups", name, "backup.json")
        )
        try:
            metadata = json.loads(metadata_bytes)
        except (json.JSONDecodeError, UnicodeDecodeError) as exc:
            raise _error("restore.backup_invalid", "backup.json 不合法") from exc
        if not isinstance(metadata, dict) or metadata.get("formatVersion") != 1:
            raise _error("restore.backup_invalid", "backup.json formatVersion 不受支持")
        files = metadata.get("files")
        if not isinstance(files, dict) or not files:
            raise _error("restore.backup_invalid", "backup.json 缺少文件清单")
        database_version = metadata.get("databaseSchemaVersion")
        if not isinstance(database_version, int) or database_version > SCHEMA_VERSION:
            raise _error(
                "restore.schema_too_new",
                f"备份数据库 schemaVersion={database_version} 高于当前支持版本 {SCHEMA_VERSION}",
                409,
            )
        root_version = metadata.get("rootSchemaVersion")
        if isinstance(root_version, int) and root_version > SCHEMA_VERSION:
            raise _error(
                "restore.schema_too_new",
                f"备份根清单 schemaVersion={root_version} 高于当前支持版本 {SCHEMA_VERSION}",
                409,
            )
        target_dir = self.paths.tmp / f"restore-{uuid.uuid4().hex}"
        target_dir.mkdir(parents=True, exist_ok=False)
        try:
            for relative, expected_hash in files.items():
                pure = PurePosixPath(str(relative))
                if pure.is_absolute() or ".." in pure.parts or "\\" in str(relative):
                    raise _error("restore.unsafe_path", f"备份包含不安全路径：{relative}")
                target = target_dir.joinpath(*pure.parts)
                if target_dir not in target.parents:
                    raise _error("restore.unsafe_path", f"备份路径越界：{relative}")
                data = backend.download_file(self.sync_manager._key("backups", name, str(relative)))
                if hashlib.sha256(data).hexdigest() != expected_hash:
                    raise _error("restore.checksum_mismatch", f"文件校验和不匹配：{relative}")
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_bytes(data)
                os.chmod(target, 0o600)
            database = target_dir / "data" / "freestudio.db"
            if not database.is_file():
                raise _error("restore.backup_invalid", "备份缺少 data/freestudio.db")
            conn: sqlite3.Connection | None = None
            try:
                conn = sqlite3.connect(f"{database.resolve().as_uri()}?mode=ro", uri=True)
                if any(row[0] != "ok" for row in conn.execute("PRAGMA integrity_check")):
                    raise _error("restore.database_corrupt", "备份数据库完整性检查失败")
                row = conn.execute(
                    "SELECT value FROM schema_meta WHERE key='schemaVersion'"
                ).fetchone()
                if row is None or int(row[0]) != database_version:
                    raise _error(
                        "restore.schema_mismatch", "backup.json 与数据库 schemaVersion 不一致"
                    )
            finally:
                if conn is not None:
                    conn.close()
            return target_dir, metadata
        except BaseException:
            shutil.rmtree(target_dir, ignore_errors=True)
            raise

    def _import_agents(
        self, backup_dir: Path, metadata: dict[str, Any], staging: Path
    ) -> tuple[list[str], list[str]]:
        staging_db = Database(staging / "data" / "freestudio.db")
        staging_db.migrate()
        staging_paths = StoragePaths(root=staging)
        staging_agents = AgentService(staging_db, staging_paths, self.cipher)
        staging_io = AgentIOService(staging_db, staging_paths, staging_agents)
        imported: list[str] = []
        skipped: list[str] = []
        try:
            for relative in metadata["files"]:
                if not str(relative).startswith("agents/") or not str(relative).endswith(".zip"):
                    continue
                data = (backup_dir / relative).read_bytes()
                manifest = _read_package_manifest(data)
                old_agent_id = str(manifest["agentId"])
                with staging_db.connection() as conn:
                    exists = conn.execute(
                        "SELECT 1 FROM agents WHERE id=?", (old_agent_id,)
                    ).fetchone()
                if exists is not None:
                    skipped.append(old_agent_id)
                    continue
                package = base64.b64encode(data).decode("ascii")
                result = staging_io.import_agent(
                    AgentImportIn(package_base64=package),
                    on_name_conflict="rename",
                )
                imported.append(result.agent.id)
            return imported, skipped
        finally:
            staging_db.close()

    def _lock_path(self) -> Path:
        return self.paths.root.parent / f".{self.paths.root.name}.restore.lock"

    def _acquire_lock(self) -> tuple[Path, str]:
        lock_path = self._lock_path()
        token = uuid.uuid4().hex
        now = datetime.now(UTC)
        for _attempt in range(2):
            try:
                fd = os.open(lock_path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
            except FileExistsError:
                try:
                    payload = json.loads(lock_path.read_text(encoding="utf-8"))
                    updated = datetime.fromisoformat(payload.get("updatedAt", payload["createdAt"]))
                    stale = now - updated > timedelta(minutes=30)
                except (
                    OSError,
                    ValueError,
                    KeyError,
                    TypeError,
                    AttributeError,
                    json.JSONDecodeError,
                ):
                    try:
                        modified = datetime.fromtimestamp(lock_path.stat().st_mtime, UTC)
                        stale = now - modified > timedelta(minutes=30)
                    except FileNotFoundError:
                        continue
                    except OSError:
                        stale = False
                if not stale:
                    raise _error("restore.lock_busy", "另一个恢复任务正在进行", 409) from None
                lock_path.unlink(missing_ok=True)
                continue
            with os.fdopen(fd, "w", encoding="utf-8") as handle:
                json.dump(
                    {
                        "deviceId": self.device_id,
                        "pid": os.getpid(),
                        "token": token,
                        "createdAt": now.isoformat(),
                        "updatedAt": now.isoformat(),
                    },
                    handle,
                )
            return lock_path, token
        raise _error("restore.lock_busy", "无法获取恢复锁", 409)

    def _heartbeat_lock(self, lock_path: Path, token: str, stop: threading.Event) -> None:
        while not stop.wait(10):
            try:
                payload = json.loads(lock_path.read_text(encoding="utf-8"))
                if payload.get("token") != token:
                    return
                payload["updatedAt"] = datetime.now(UTC).isoformat()
                tmp_path = lock_path.with_name(f".{lock_path.name}.{token}.tmp")
                try:
                    tmp_path.write_text(json.dumps(payload), encoding="utf-8")
                    os.chmod(tmp_path, 0o600)
                    os.replace(tmp_path, lock_path)
                finally:
                    tmp_path.unlink(missing_ok=True)
            except (OSError, ValueError, AttributeError, json.JSONDecodeError):
                return

    def _release_lock(self, lock_path: Path, token: str) -> None:
        try:
            payload = json.loads(lock_path.read_text(encoding="utf-8"))
            if payload.get("token") == token:
                lock_path.unlink(missing_ok=True)
        except (OSError, ValueError, AttributeError, json.JSONDecodeError):
            pass

    def restore(self, name: str, confirmed: bool) -> dict[str, Any]:
        if not confirmed:
            raise _error("restore.confirmation_required", "恢复备份需要显式确认", 409)
        with self._restore_lock:
            if self._restore_active:
                raise _error("restore.lock_busy", "另一个恢复任务正在进行", 409)
            self._restore_active = True
        try:
            lock_path, token = self._acquire_lock()
        except BaseException:
            with self._restore_lock:
                self._restore_active = False
            raise
        heartbeat_stop = threading.Event()
        heartbeat = threading.Thread(
            target=self._heartbeat_lock,
            args=(lock_path, token, heartbeat_stop),
            daemon=True,
            name="freestudio-restore-lock-heartbeat",
        )
        heartbeat.start()
        try:
            self.sync_manager.begin_operation("restore")
            try:
                return self._restore_unlocked(name, confirmed)
            finally:
                self.sync_manager.end_operation("restore")
        finally:
            heartbeat_stop.set()
            heartbeat.join(timeout=2)
            self._release_lock(lock_path, token)
            with self._restore_lock:
                self._restore_active = False

    def _restore_unlocked(self, name: str, confirmed: bool) -> dict[str, Any]:
        if not confirmed:
            raise _error("restore.confirmation_required", "恢复备份需要显式确认", 409)
        self.ensure_idle()
        backup_dir, metadata = self._download_backup(name)
        staging = self.paths.root.parent / f".{self.paths.root.name}.restore-{uuid.uuid4().hex}"
        aside = self.paths.root.parent / f".{self.paths.root.name}.aside-{uuid.uuid4().hex}"
        switched = False
        try:
            _copy_storage(self.paths.root, staging)
            imported, skipped = self._import_agents(backup_dir, metadata, staging)
            database_uri = (staging / "data" / "freestudio.db").resolve().as_uri()
            conn = sqlite3.connect(f"{database_uri}?mode=ro", uri=True)
            try:
                if any(row[0] != "ok" for row in conn.execute("PRAGMA integrity_check")):
                    raise _error("restore.database_corrupt", "恢复后的数据库完整性检查失败")
            finally:
                conn.close()
            handles_paused = False
            try:
                if self.before_swap is not None:
                    self.before_swap()
                    handles_paused = True
                os.replace(self.paths.root, aside)
                switched = True
                try:
                    os.replace(staging, self.paths.root)
                    if self.on_restart is not None:
                        self.on_restart()
                except Exception:
                    if self.paths.root.exists():
                        os.replace(self.paths.root, staging)
                    os.replace(aside, self.paths.root)
                    switched = False
                    raise
            finally:
                if handles_paused and self.after_swap is not None:
                    self.after_swap()
            return {
                "ok": True,
                "status": "completed",
                "backup": name,
                "imported": imported,
                "skipped": skipped,
                "restartRequired": self.on_restart is not None,
                "warning": None,
            }
        except ApiError:
            raise
        except Exception as exc:
            raise _error("restore.failed", f"恢复失败：{type(exc).__name__}: {exc}", 500) from exc
        finally:
            shutil.rmtree(backup_dir, ignore_errors=True)
            if not switched:
                shutil.rmtree(staging, ignore_errors=True)
