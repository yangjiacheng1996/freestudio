"""Storage directory pointer and layout management."""

from __future__ import annotations

import os
import tempfile
import tomllib
from dataclasses import dataclass
from pathlib import Path

DEFAULT_STORAGE_DIRNAME = ".freestudio"
POINTER_FILENAME = ".freestudio.toml"


class StorageConfigError(RuntimeError):
    """Raised when the storage pointer is missing/corrupt or storage layout fails."""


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


def write_pointer_atomic(home: Path, storage_dir: Path) -> Path:
    """Atomically write the storage pointer file."""
    path = pointer_path(home)
    home.mkdir(parents=True, exist_ok=True)
    content = f'storage_dir = "{_toml_escape(str(storage_dir))}"\n'
    fd, tmp_name = tempfile.mkstemp(dir=str(home), prefix=".freestudio-", suffix=".tmp")
    tmp_path = Path(tmp_name)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            handle.write(content)
        os.replace(tmp_path, path)
    except BaseException:
        try:
            tmp_path.unlink()
        except OSError:
            pass
        raise
    return path


def load_storage_dir(home: Path) -> Path:
    """Read the storage directory from ~/.freestudio.toml.

    A missing pointer falls back to ~/.freestudio/; a corrupt pointer raises
    StorageConfigError instead of silently discarding the user's setting.
    """
    path = pointer_path(home)
    default = home / DEFAULT_STORAGE_DIRNAME
    if not path.exists():
        return default
    try:
        data = tomllib.loads(path.read_text(encoding="utf-8"))
    except (OSError, tomllib.TOMLDecodeError) as exc:
        raise StorageConfigError(f"无法读取存储目录指针 {path}: {exc}") from exc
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
