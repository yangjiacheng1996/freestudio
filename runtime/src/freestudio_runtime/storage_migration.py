"""Safe storage-directory migration with locking and rollback semantics."""

from __future__ import annotations

import hashlib
import os
import shutil
import uuid
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Literal

from .config import StoragePaths, pointer_path, write_pointer_atomic
from .errors import ApiError

NonemptyMode = Literal["reject", "unique_subdirectory"]


def _error(code: str, message: str, status_code: int = 409, hint: str | None = None) -> ApiError:
    return ApiError(code=code, message=message, status_code=status_code, hint=hint)


def _is_within(candidate: Path, parent: Path) -> bool:
    return candidate == parent or parent in candidate.parents


def _remove_path(path: Path) -> None:
    if path.is_symlink() or path.is_file():
        path.unlink()
    elif path.exists():
        shutil.rmtree(path)


class StorageMigrationService:
    """Migrate the single runtime storage root without losing the old pointer on failure."""

    def __init__(
        self,
        home: Path,
        current_root: Path,
        ensure_idle: Callable[[], None],
    ) -> None:
        self.home = home
        self.current_root = current_root.expanduser().resolve()
        self.ensure_idle = ensure_idle

    @contextmanager
    def _storage_lock(self) -> Iterator[None]:
        if os.name == "nt":
            # Windows refuses to rename a directory while a file inside it is open.
            lock_path = self.home / ".freestudio-storage.lock"
        else:
            lock_path = self.current_root / "data" / "storage.lock"
        lock_path.parent.mkdir(parents=True, exist_ok=True)
        handle = open(lock_path, "a+b")
        try:
            handle.seek(0, os.SEEK_END)
            if handle.tell() == 0:
                handle.write(b"\0")
                handle.flush()
            handle.seek(0)
            try:
                if os.name == "nt":
                    import msvcrt

                    msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
                else:
                    import fcntl

                    fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
            except (BlockingIOError, OSError) as exc:
                raise _error(
                    "storage.busy",
                    "存储目录已被其他 runtime 进程锁定，请稍后重试",
                    hint="请先关闭其他 freestudio 实例后重试",
                ) from exc
            yield
        finally:
            try:
                if os.name == "nt":
                    import msvcrt

                    handle.seek(0)
                    msvcrt.locking(handle.fileno(), msvcrt.LK_UNLCK, 1)
                else:
                    import fcntl

                    fcntl.flock(handle.fileno(), fcntl.LOCK_UN)
            except OSError:
                pass
            handle.close()

    def _existing_ancestor(self, path: Path) -> Path:
        current = path
        while not current.exists() and current != current.parent:
            current = current.parent
        return current

    def _validate_target(self, raw_path: str, nonempty: NonemptyMode) -> Path:
        if not raw_path.strip():
            raise _error("storage.invalid_target", "请选择有效的存储目录", 422)
        target = Path(raw_path).expanduser().resolve()
        current = self.current_root
        if _is_within(target, current) or _is_within(current, target):
            raise _error(
                "storage.invalid_target",
                "目标目录不能与当前存储目录重叠，也不能位于当前存储目录内部",
                422,
            )
        if target.is_symlink():
            raise _error("storage.invalid_target", "目标目录不能是符号链接", 422)
        if target.exists() and not target.is_dir():
            raise _error("storage.invalid_target", "目标路径不是目录", 422)
        if target.exists() and any(target.iterdir()):
            if nonempty == "reject":
                raise _error(
                    "storage.target_not_empty",
                    "目标目录非空，拒绝覆盖",
                    hint="可改选空目录，或选择“在非空目录中创建唯一子目录”",
                )
            target = target / f"freestudio-{uuid.uuid4().hex}"
            if target.exists():
                raise _error("storage.invalid_target", "无法创建唯一子目录", 422)
        return target

    def _check_permissions(self, target: Path) -> Path:
        probe = target if target.exists() else self._existing_ancestor(target)
        if not os.access(probe, os.W_OK | os.X_OK):
            raise _error("storage.invalid_target", "目标目录或其父目录不可写/不可执行", 422)
        parent = self._existing_ancestor(target.parent)
        if not os.access(parent, os.W_OK | os.X_OK):
            raise _error("storage.invalid_target", "目标父目录不可写/不可执行", 422)
        return probe

    def _directory_size(self, root: Path) -> int:
        total = 0
        if not root.exists():
            return total
        for directory, _dirnames, filenames in os.walk(root, followlinks=False):
            for filename in filenames:
                path = Path(directory) / filename
                if path.is_symlink():
                    continue
                try:
                    total += path.stat().st_size
                except OSError as exc:
                    raise _error(
                        "storage.migration_failed", f"无法读取存储目录大小: {exc}", 500
                    ) from exc
        return total

    def _check_space(self, current: Path, target: Path) -> None:
        probe = self._check_permissions(target)
        current_size = self._directory_size(current)
        required = current_size + 1024 * 1024
        try:
            free = shutil.disk_usage(probe).free
        except OSError as exc:
            raise _error("storage.migration_failed", f"无法检查目标空间: {exc}", 500) from exc
        if free < required:
            raise _error(
                "storage.insufficient_space",
                "目标目录剩余空间不足，无法完成迁移",
                hint=(f"当前存储约 {current_size} 字节，目标至少需要 {required} 字节可用空间"),
            )

    def _same_filesystem(self, current: Path, target_parent: Path) -> bool:
        ancestor = self._existing_ancestor(target_parent)
        return os.stat(current).st_dev == os.stat(ancestor).st_dev

    def _snapshot(self, root: Path) -> dict[str, tuple[Any, ...]]:
        result: dict[str, tuple[Any, ...]] = {}

        def visit(directory: Path, prefix: str = "") -> None:
            with os.scandir(directory) as entries:
                for entry in entries:
                    relative = f"{prefix}{entry.name}"
                    path = Path(entry.path)
                    if entry.is_symlink():
                        result[relative] = ("symlink", os.readlink(path))
                    elif entry.is_dir(follow_symlinks=False):
                        result[relative] = ("directory",)
                        visit(path, f"{relative}/")
                    elif entry.is_file(follow_symlinks=False):
                        digest = hashlib.sha256()
                        with open(path, "rb") as handle:
                            for chunk in iter(lambda: handle.read(1024 * 1024), b""):
                                digest.update(chunk)
                        result[relative] = (
                            "file",
                            entry.stat(follow_symlinks=False).st_size,
                            digest.hexdigest(),
                        )
                    else:
                        result[relative] = ("other",)

        visit(root)
        return result

    def _rollback(
        self,
        *,
        same_filesystem: bool,
        moved: bool,
        final_moved: bool,
        target: Path,
        temp: Path,
        current: Path,
        removed_empty_target: bool,
    ) -> None:
        if same_filesystem and moved:
            if final_moved and target.exists() and not current.exists():
                os.rename(target, current)
            elif not final_moved and temp.exists() and not current.exists():
                os.rename(temp, current)
        elif not same_filesystem:
            if final_moved and target.exists():
                _remove_path(target)
            if temp.exists():
                _remove_path(temp)
        if removed_empty_target and not target.exists():
            target.mkdir(parents=True, exist_ok=True)

    def migrate(self, raw_path: str, nonempty: NonemptyMode = "reject") -> dict[str, Any]:
        if nonempty not in {"reject", "unique_subdirectory"}:
            raise _error("validation", "非空目标处理模式非法", 422)
        current = self.current_root
        pointer = pointer_path(self.home).resolve()
        if _is_within(pointer, current):
            raise _error(
                "storage.invalid_target",
                "指针文件位于当前存储目录内，无法安全迁移",
                422,
            )
        with self._storage_lock():
            self.ensure_idle()
            target = self._validate_target(raw_path, nonempty)
            moved = False
            final_moved = False
            removed_empty_target = False
            try:
                StoragePaths(current).ensure_layout()
                self._check_space(current, target)
                rename_mode = os.name != "nt" and self._same_filesystem(current, target.parent)
                temp = target.parent / f".freestudio-migration-{uuid.uuid4().hex}.tmp"
                if temp.exists():
                    raise _error("storage.invalid_target", "临时迁移目录已存在", 422)
                source_snapshot = self._snapshot(current)
                moved = True
                if rename_mode:
                    os.rename(current, temp)
                else:
                    shutil.copytree(current, temp, symlinks=True)
                if self._snapshot(temp) != source_snapshot:
                    raise _error("storage.migration_failed", "跨文件系统复制校验失败", 500)
                if target.exists():
                    if any(target.iterdir()):
                        raise _error("storage.target_not_empty", "目标目录非空，拒绝覆盖", 409)
                    target.rmdir()
                    removed_empty_target = True
                os.rename(temp, target)
                final_moved = True
                write_pointer_atomic(self.home, target)
            except Exception as exc:
                if moved:
                    try:
                        self._rollback(
                            same_filesystem=rename_mode,
                            moved=moved,
                            final_moved=final_moved,
                            target=target,
                            temp=temp,
                            current=current,
                            removed_empty_target=removed_empty_target,
                        )
                    except OSError as rollback_error:
                        raise _error(
                            "storage.migration_failed",
                            f"存储迁移失败，且回滚失败：{rollback_error}",
                            500,
                            hint=f"原始错误：{exc}",
                        ) from exc
                if isinstance(exc, ApiError):
                    raise
                raise _error(
                    "storage.migration_failed",
                    f"存储迁移失败: {type(exc).__name__}: {exc}",
                    500,
                ) from exc

            warning: str | None = None
            if current.exists():
                try:
                    shutil.rmtree(current)
                except OSError as exc:
                    warning = f"已切换存储指针，但旧目录清理失败，请保留旧目录备份：{exc}"
            return {
                "storageDir": str(target),
                "previousStorageDir": str(current),
                "restartRequired": True,
                "warning": warning,
            }
