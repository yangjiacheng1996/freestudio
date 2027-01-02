from __future__ import annotations

import io
import json
import logging
import os
import time
from pathlib import Path

import pytest

from freestudio_runtime.cleanup import CleanupManager
from freestudio_runtime.config import StorageConfigError, ensure_storage
from freestudio_runtime.log_security import (
    SecretRedactingFilter,
    audit_log_files,
    redact_text,
)


def _set_windows_symlink_mtime(path: Path, timestamp: float) -> None:
    import ctypes

    class FILETIME(ctypes.Structure):
        _fields_ = [("low", ctypes.c_uint32), ("high", ctypes.c_uint32)]

    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.CreateFileW.argtypes = [
        ctypes.c_wchar_p,
        ctypes.c_uint32,
        ctypes.c_uint32,
        ctypes.c_void_p,
        ctypes.c_uint32,
        ctypes.c_uint32,
        ctypes.c_void_p,
    ]
    kernel32.CreateFileW.restype = ctypes.c_void_p
    kernel32.SetFileTime.argtypes = [
        ctypes.c_void_p,
        ctypes.POINTER(FILETIME),
        ctypes.POINTER(FILETIME),
        ctypes.POINTER(FILETIME),
    ]
    kernel32.SetFileTime.restype = ctypes.c_int
    kernel32.CloseHandle.argtypes = [ctypes.c_void_p]
    kernel32.CloseHandle.restype = ctypes.c_int
    file_write_attributes = 0x100
    share_all = 0x7
    open_existing = 3
    flags = 0x02000000 | 0x00200000
    handle = kernel32.CreateFileW(
        str(path), file_write_attributes, share_all, None, open_existing, flags, None
    )
    if handle in (None, ctypes.c_void_p(-1).value):
        raise ctypes.WinError(ctypes.get_last_error())
    try:
        ticks = int((timestamp + 11644473600) * 10_000_000)
        filetime = FILETIME(ticks & 0xFFFFFFFF, ticks >> 32)
        if not kernel32.SetFileTime(handle, None, None, ctypes.byref(filetime)):
            raise ctypes.WinError(ctypes.get_last_error())
    finally:
        kernel32.CloseHandle(handle)


def _age(path: Path, days: int) -> None:
    timestamp = time.time() - days * 86400
    if os.name == "nt" and path.is_symlink():
        _set_windows_symlink_mtime(path, timestamp)
        return
    try:
        os.utime(path, (timestamp, timestamp), follow_symlinks=False)
    except (NotImplementedError, OSError):
        os.utime(path, (timestamp, timestamp))


def test_cleanup_defaults_and_age_based_retention(tmp_path: Path) -> None:
    paths = ensure_storage(tmp_path / "home")
    manager = CleanupManager(paths)
    assert manager.config_path.exists()
    assert json.loads(manager.config_path.read_text(encoding="utf-8"))["schemaVersion"] == 1

    old_cache = paths.cache / "old.cache"
    recent_cache = paths.cache / "recent.cache"
    old_tmp = paths.tmp / "old.tmp"
    old_log = paths.logs / "runtime.log.1"
    current_log = paths.logs / "runtime.log"
    for path in (old_cache, recent_cache, old_tmp, old_log, current_log):
        path.write_text("data", encoding="utf-8")
    _age(old_cache, 8)
    _age(old_tmp, 2)
    _age(old_log, 31)

    result = manager.run()

    assert result == {"cacheDeleted": 1, "tmpDeleted": 1, "logsDeleted": 1, "errors": 0}
    assert not old_cache.exists()
    assert recent_cache.exists()
    assert not old_tmp.exists()
    assert not old_log.exists()
    assert current_log.exists()
    manager.close()


def test_cleanup_config_update_disable_and_invalid_values(tmp_path: Path) -> None:
    paths = ensure_storage(tmp_path / "home")
    manager = CleanupManager(paths)
    old_file = paths.cache / "old.cache"
    old_file.write_text("data", encoding="utf-8")
    _age(old_file, 30)

    config = manager.update({"enabled": False, "cacheMaxAgeDays": 2})
    assert config.enabled is False
    assert config.cache_max_age_days == 2
    assert manager.run()["cacheDeleted"] == 0
    assert old_file.exists()
    with pytest.raises(StorageConfigError):
        manager.update({"cacheMaxAgeDays": 0})
    with pytest.raises(StorageConfigError):
        manager.update({"schemaVersion": 2})
    manager.close()


def test_cleanup_preserves_protected_files_and_does_not_follow_symlinks(tmp_path: Path) -> None:
    paths = ensure_storage(tmp_path / "home")
    protected = paths.tmp / "electron-browser-host-active.json"
    protected.write_text("active", encoding="utf-8")
    _age(protected, 10)
    outside = tmp_path / "outside.txt"
    outside.write_text("keep", encoding="utf-8")
    link = paths.cache / "old-link"
    link.symlink_to(outside)
    _age(link, 10)
    manager = CleanupManager(paths, protected_paths=lambda: (protected,))

    result = manager.run()

    assert protected.exists()
    assert not link.exists()
    assert outside.read_text(encoding="utf-8") == "keep"
    assert result["tmpDeleted"] == 0
    manager.close()


def test_log_redaction_filter_and_audit_do_not_expose_secrets(tmp_path: Path) -> None:
    secret = "sk-abcdefgh12345678"
    redacted = redact_text(f'Authorization: Bearer {secret} api_key="supersecret"')
    assert secret not in redacted
    assert "supersecret" not in redacted
    assert "[REDACTED]" in redacted

    stream = io.StringIO()
    handler = logging.StreamHandler(stream)
    handler.addFilter(SecretRedactingFilter())
    logger = logging.getLogger("cleanup-test")
    logger.setLevel(logging.INFO)
    logger.propagate = False
    logger.addHandler(handler)
    logger.info("Authorization: Bearer %s", secret)
    handler.close()
    logger.removeHandler(handler)
    assert secret not in stream.getvalue()
    assert "[REDACTED]" in stream.getvalue()

    log_path = tmp_path / "runtime.log"
    log_path.write_text("sk-abcdefgh12345678\nordinary message\n", encoding="utf-8")
    result = audit_log_files(tmp_path)
    assert result["findings"] == 1
    assert secret not in json.dumps(result, ensure_ascii=False)
    assert result["locations"] == [{"file": "runtime.log", "line": 1}]


def test_cleanup_config_corruption_is_explicit(tmp_path: Path) -> None:
    paths = ensure_storage(tmp_path / "home")
    config_path = paths.config / "cleanup.json"
    config_path.write_text("not json", encoding="utf-8")
    with pytest.raises(StorageConfigError):
        CleanupManager(paths)
