"""Storage directory pointer and runtime instance configuration management."""

from __future__ import annotations

import os
import tempfile
import tomllib
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any

DEFAULT_STORAGE_DIRNAME = ".freestudio"
POINTER_FILENAME = ".freestudio.toml"

CONFIG_ORDER = (
    "storage_dir",
    "runtime_host",
    "runtime_port",
    "instance_id",
    "token",
    "created_at",
)


class StorageConfigError(RuntimeError):
    """Raised when the storage pointer/config is corrupt or unreadable."""


@dataclass(frozen=True)
class StoragePaths:
    root: Path

    @property
    def config(self) -> Path:
        return self.root / "config"

    @property
    def agents(self) -> Path:
        return self.root / "agents"

    @property
    def memory(self) -> Path:
        return self.root / "memory"

    @property
    def notes(self) -> Path:
        return self.root / "notes"

    @property
    def rag(self) -> Path:
        return self.root / "rag"

    @property
    def data(self) -> Path:
        return self.root / "data"

    @property
    def logs(self) -> Path:
        return self.root / "logs"

    @property
    def cache(self) -> Path:
        return self.root / "cache"

    @property
    def tmp(self) -> Path:
        return self.root / "tmp"

    @property
    def db_path(self) -> Path:
        return self.data / "freestudio.db"

    def ensure_layout(self) -> None:
        for directory in (
            self.root,
            self.config,
            self.agents,
            self.memory,
            self.notes,
            self.rag,
            self.data,
            self.logs,
            self.cache,
            self.tmp,
        ):
            directory.mkdir(parents=True, exist_ok=True)


def pointer_path(home: Path) -> Path:
    return home / POINTER_FILENAME


def _toml_escape(value: str) -> str:
    return value.replace("\\", "\\\\").replace('"', '\\"')


def read_config_file(home: Path) -> dict[str, Any]:
    """Read ~/.freestudio.toml; missing file returns an empty mapping."""
    path = pointer_path(home)
    if not path.exists():
        return {}
    try:
        return tomllib.loads(path.read_text(encoding="utf-8"))
    except (OSError, tomllib.TOMLDecodeError) as exc:
        raise StorageConfigError(f"无法读取 freestudio 配置文件 {path}: {exc}") from exc


def write_config_atomic(home: Path, values: Mapping[str, str]) -> Path:
    """Atomically write ~/.freestudio.toml with 0600 permissions.

    The file contains the storage pointer and instance identity/token, so it
    must be private to the user.
    """
    path = pointer_path(home)
    home.mkdir(parents=True, exist_ok=True)
    ordered_keys = [key for key in CONFIG_ORDER if key in values]
    ordered_keys.extend(sorted(key for key in values if key not in CONFIG_ORDER))
    lines = [
        f'{key} = "{_toml_escape(str(values[key]))}"'
        for key in ordered_keys
        if values[key] is not None
    ]
    content = "\n".join(lines) + "\n"
    fd, tmp_name = tempfile.mkstemp(dir=str(home), prefix=".freestudio-", suffix=".tmp")
    tmp_path = Path(tmp_name)
    try:
        os.chmod(tmp_path, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            handle.write(content)
        os.replace(tmp_path, path)
        os.chmod(path, 0o600)
    except BaseException:
        try:
            tmp_path.unlink()
        except OSError:
            pass
        raise
    return path


def write_pointer_atomic(home: Path, storage_dir: Path) -> Path:
    """Update storage_dir while preserving existing instance fields."""
    existing: dict[str, Any] = {}
    if pointer_path(home).exists():
        existing = read_config_file(home)
    existing["storage_dir"] = str(storage_dir)
    return write_config_atomic(home, {key: str(value) for key, value in existing.items()})


def update_runtime_endpoint(home: Path, host: str, port: int) -> None:
    """Persist the active local runtime host/port into ~/.freestudio.toml."""
    existing: dict[str, Any] = {}
    if pointer_path(home).exists():
        existing = read_config_file(home)
    values = {key: str(value) for key, value in existing.items()}
    values["runtime_host"] = host
    values["runtime_port"] = str(port)
    write_config_atomic(home, values)


def load_storage_dir(home: Path) -> Path:
    """Read the storage directory from ~/.freestudio.toml.

    A missing pointer falls back to ~/.freestudio/; a corrupt pointer raises
    StorageConfigError instead of silently discarding the user's setting.
    """
    path = pointer_path(home)
    default = home / DEFAULT_STORAGE_DIRNAME
    if not path.exists():
        return default
    data = read_config_file(home)
    raw = data.get("storage_dir")
    if not isinstance(raw, str) or not raw.strip():
        raise StorageConfigError(f"存储目录指针格式错误（缺少 storage_dir）: {path}")
    return Path(raw).expanduser()


def ensure_storage(home: Path, *, override_root: Path | None = None) -> StoragePaths:
    """Ensure pointer + default storage directory exist and return the layout."""
    if override_root is not None:
        root = override_root.expanduser()
        write_pointer_atomic(home, root)
    else:
        root = load_storage_dir(home)
        if not pointer_path(home).exists():
            root.mkdir(parents=True, exist_ok=True)
            write_pointer_atomic(home, root)
    paths = StoragePaths(root=root)
    paths.ensure_layout()
    return paths
