"""Configurable cache, temporary-file, and log retention maintenance."""

from __future__ import annotations

import errno
import json
import logging
import os
import tempfile
import threading
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from .config import StorageConfigError, StoragePaths
from .log_security import audit_log_files

CLEANUP_CONFIG_FILENAME = "cleanup.json"
CLEANUP_SCHEMA_VERSION = 1
DEFAULT_CONFIG = {
    "schemaVersion": CLEANUP_SCHEMA_VERSION,
    "enabled": True,
    "cacheMaxAgeDays": 7,
    "tmpMaxAgeDays": 1,
    "logMaxAgeDays": 30,
    "logMaxBytes": 2 * 1024 * 1024,
    "logBackupCount": 3,
    "intervalHours": 6,
}


@dataclass(frozen=True)
class CleanupConfig:
    enabled: bool = True
    cache_max_age_days: int = 7
    tmp_max_age_days: int = 1
    log_max_age_days: int = 30
    log_max_bytes: int = 2 * 1024 * 1024
    log_backup_count: int = 3
    interval_hours: int = 6

    @classmethod
    def from_mapping(cls, raw: dict[str, Any]) -> CleanupConfig:
        if raw.get("schemaVersion") != CLEANUP_SCHEMA_VERSION:
            raise StorageConfigError("cleanup.json schemaVersion 不受支持，请检查配置或升级应用")
        enabled = raw.get("enabled")
        if not isinstance(enabled, bool):
            raise StorageConfigError("cleanup.json enabled 必须是布尔值")
        values: dict[str, int] = {}
        for key in (
            "cacheMaxAgeDays",
            "tmpMaxAgeDays",
            "logMaxAgeDays",
            "logMaxBytes",
            "logBackupCount",
            "intervalHours",
        ):
            value = raw.get(key)
            if isinstance(value, bool) or not isinstance(value, int):
                raise StorageConfigError(f"cleanup.json {key} 必须是整数")
            values[key] = value
        positive_keys = (
            "cacheMaxAgeDays",
            "tmpMaxAgeDays",
            "logMaxAgeDays",
            "intervalHours",
        )
        if any(values[key] < 1 for key in positive_keys):
            raise StorageConfigError("清理天数和周期必须大于 0")
        if values["logMaxBytes"] < 1024 or values["logBackupCount"] < 1:
            raise StorageConfigError("日志大小或备份数量配置无效")
        return cls(
            enabled=enabled,
            cache_max_age_days=values["cacheMaxAgeDays"],
            tmp_max_age_days=values["tmpMaxAgeDays"],
            log_max_age_days=values["logMaxAgeDays"],
            log_max_bytes=values["logMaxBytes"],
            log_backup_count=values["logBackupCount"],
            interval_hours=values["intervalHours"],
        )

    def to_mapping(self) -> dict[str, Any]:
        return {
            "schemaVersion": CLEANUP_SCHEMA_VERSION,
            "enabled": self.enabled,
            "cacheMaxAgeDays": self.cache_max_age_days,
            "tmpMaxAgeDays": self.tmp_max_age_days,
            "logMaxAgeDays": self.log_max_age_days,
            "logMaxBytes": self.log_max_bytes,
            "logBackupCount": self.log_backup_count,
            "intervalHours": self.interval_hours,
        }


class CleanupManager:
    """Run age-based maintenance without following symlinks or deleting active logs."""

    def __init__(
        self,
        paths: StoragePaths,
        *,
        protected_paths: Callable[[], tuple[Path, ...]] | None = None,
    ) -> None:
        self.paths = paths
        self.config_path = paths.config / CLEANUP_CONFIG_FILENAME
        self.protected_paths = protected_paths
        self._config = self._load_config()
        self._cleanup_lock = threading.Lock()
        self._stop_event = threading.Event()
        self._thread: threading.Thread | None = None

    @property
    def config(self) -> CleanupConfig:
        return self._config

    def _load_config(self) -> CleanupConfig:
        if not self.config_path.exists():
            config = CleanupConfig()
            self._write_config(config)
            return config
        try:
            raw = json.loads(self.config_path.read_text(encoding="utf-8"))
        except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise StorageConfigError(f"无法读取清理配置 {self.config_path}: {exc}") from exc
        if not isinstance(raw, dict):
            raise StorageConfigError("cleanup.json 必须是 JSON 对象")
        return CleanupConfig.from_mapping(raw)

    def _write_config(self, config: CleanupConfig) -> None:
        self.config_path.parent.mkdir(parents=True, exist_ok=True)
        fd, tmp_name = tempfile.mkstemp(
            dir=str(self.config_path.parent), prefix=".cleanup-", suffix=".tmp"
        )
        tmp_path = Path(tmp_name)
        try:
            os.chmod(tmp_path, 0o600)
            with os.fdopen(fd, "w", encoding="utf-8") as handle:
                json.dump(config.to_mapping(), handle, ensure_ascii=False, indent=2)
                handle.write("\n")
            os.replace(tmp_path, self.config_path)
            os.chmod(self.config_path, 0o600)
        except BaseException:
            try:
                tmp_path.unlink()
            except OSError:
                pass
            raise

    def update(self, values: dict[str, Any]) -> CleanupConfig:
        raw = {**self._config.to_mapping(), **values}
        config = CleanupConfig.from_mapping(raw)
        self._write_config(config)
        self._config = config
        return config

    @staticmethod
    def _is_protected(path: Path, protected: set[Path]) -> bool:
        try:
            resolved = path.resolve()
        except OSError:
            resolved = path
        return resolved in protected

    def _remove_old_file(
        self, path: Path, max_age_days: int, now: float, protected: set[Path]
    ) -> int:
        """Return 1 for deleted, 0 for skipped, and -1 for an observable error."""
        if self._is_protected(path, protected):
            return 0
        try:
            if now - path.lstat().st_mtime <= max_age_days * 86400:
                return 0
            path.unlink()
            return 1
        except FileNotFoundError:
            return 0
        except OSError:
            return -1

    def _clean_directory(
        self, root: Path, max_age_days: int, now: float, protected: set[Path]
    ) -> tuple[int, int]:
        deleted = 0
        errors = 0
        if not root.exists():
            return deleted, errors

        def walk_error(_exc: OSError) -> None:
            nonlocal errors
            errors += 1

        for directory, dirnames, filenames in os.walk(
            root, topdown=False, followlinks=False, onerror=walk_error
        ):
            current = Path(directory)
            for name in filenames:
                result = self._remove_old_file(current / name, max_age_days, now, protected)
                if result == 1:
                    deleted += 1
                elif result < 0:
                    errors += 1
            for name in dirnames:
                child = current / name
                if child.is_symlink():
                    result = self._remove_old_file(child, max_age_days, now, protected)
                    if result == 1:
                        deleted += 1
                    elif result < 0:
                        errors += 1
                    continue
                try:
                    child.rmdir()
                except OSError as exc:
                    if exc.errno not in {errno.ENOTEMPTY, errno.EEXIST, errno.ENOENT}:
                        errors += 1
        return deleted, errors

    def run(self, *, force: bool = False) -> dict[str, int]:
        """Run one maintenance pass; manual runs may override the automatic switch."""
        if not self._cleanup_lock.acquire(blocking=False):
            logging.getLogger(__name__).warning("cleanup pass skipped: another pass is active")
            return {"cacheDeleted": 0, "tmpDeleted": 0, "logsDeleted": 0, "errors": 1}
        try:
            config = self._config
            if not config.enabled and not force:
                return {"cacheDeleted": 0, "tmpDeleted": 0, "logsDeleted": 0, "errors": 0}
            now = datetime.now(UTC).timestamp()
            protected: set[Path] = set()
            if self.protected_paths is not None:
                protected = {path.resolve() for path in self.protected_paths()}
            cache_deleted, cache_errors = self._clean_directory(
                self.paths.cache, config.cache_max_age_days, now, protected
            )
            tmp_deleted, tmp_errors = self._clean_directory(
                self.paths.tmp, config.tmp_max_age_days, now, protected
            )
            logs_deleted = 0
            log_errors = 0
            if self.paths.logs.exists():
                for path in self.paths.logs.glob("runtime.log.*"):
                    if path.is_file() and not path.is_symlink():
                        result = self._remove_old_file(
                            path, config.log_max_age_days, now, protected
                        )
                        if result == 1:
                            logs_deleted += 1
                        elif result < 0:
                            log_errors += 1
            result = {
                "cacheDeleted": cache_deleted,
                "tmpDeleted": tmp_deleted,
                "logsDeleted": logs_deleted,
                "errors": cache_errors + tmp_errors + log_errors,
            }
            if result["errors"]:
                logging.getLogger(__name__).warning("cleanup pass errors=%d", result["errors"])
            return result
        finally:
            self._cleanup_lock.release()

    def start(self) -> None:
        if self._thread is not None and self._thread.is_alive():
            return
        self._stop_event.clear()
        self._thread = threading.Thread(target=self._periodic_loop, daemon=True)
        self._thread.start()

    def _periodic_loop(self) -> None:
        while not self._stop_event.wait(self._config.interval_hours * 3600):
            try:
                self.run()
            except Exception as exc:
                # Maintenance failures remain observable without logging paths
                # or possible credentials.
                logging.getLogger(__name__).warning("cleanup pass failed: %s", type(exc).__name__)

    def close(self) -> None:
        self._stop_event.set()
        if self._thread is not None:
            self._thread.join(timeout=2)
            self._thread = None

    def audit_logs(self) -> dict[str, Any]:
        return audit_log_files(self.paths.logs)
