"""Per-model-step workspace snapshots with independent undo/redo stacks."""

from __future__ import annotations

import hashlib
import json
import logging
import os
import tempfile
import threading
import uuid
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from freechain.agents.middleware.base import AgentMiddleware

from .config import StoragePaths
from .db import Database

logger = logging.getLogger("freestudio.runtime.step_snapshots")

SKIP_DIR_NAMES = {
    ".git",
    "node_modules",
    ".venv",
    "venv",
    "dist",
    "build",
    ".turbo",
    "__pycache__",
    ".next",
    ".cache",
    ".pytest_cache",
    ".mypy_cache",
    ".ruff_cache",
    "target",
}
MAX_SNAPSHOT_FILE_BYTES = 2 * 1024 * 1024


def _now() -> str:
    return datetime.now(UTC).isoformat()


class StepSnapshotManager:
    """Store manifest/blob snapshots under storage cache and track undo/redo rows."""

    def __init__(self, db: Database, paths: StoragePaths) -> None:
        self.db = db
        self.paths = paths
        self.base_dir = paths.data / "snapshots"
        self.manifest_dir = self.base_dir / "manifests"
        self.blob_dir = self.base_dir / "blobs"
        self._lock = threading.RLock()

    def _ensure_dirs(self) -> None:
        self.manifest_dir.mkdir(parents=True, exist_ok=True)
        self.blob_dir.mkdir(parents=True, exist_ok=True)

    @staticmethod
    def _hash_file(path: Path) -> tuple[str, int]:
        digest = hashlib.sha256()
        total = 0
        with path.open("rb") as handle:
            while True:
                chunk = handle.read(1024 * 1024)
                if not chunk:
                    break
                digest.update(chunk)
                total += len(chunk)
        return digest.hexdigest(), total

    def _workspace_files(self, workspace: Path) -> list[Path]:
        files: list[Path] = []
        root = workspace.resolve()
        for walk_root, dirs, names in os.walk(root, followlinks=False):
            dirs[:] = [name for name in dirs if name not in SKIP_DIR_NAMES]
            for name in names:
                candidate = Path(walk_root) / name
                try:
                    if candidate.is_symlink() or not candidate.is_file():
                        continue
                    candidate.resolve().relative_to(root)
                except (OSError, ValueError):
                    continue
                files.append(candidate)
        files.sort(key=lambda item: item.relative_to(root).as_posix())
        return files

    def _write_manifest(self, snapshot_id: str, manifest: dict[str, Any]) -> str:
        self._ensure_dirs()
        target = self.manifest_dir / f"{snapshot_id}.json"
        fd, tmp_name = tempfile.mkstemp(dir=str(self.manifest_dir), suffix=".tmp")
        tmp_path = Path(tmp_name)
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as handle:
                json.dump(manifest, handle, ensure_ascii=False, indent=2)
            os.replace(tmp_path, target)
        except BaseException:
            tmp_path.unlink(missing_ok=True)
            raise
        return str(target)

    def _store_blob(self, source: Path, digest: str) -> None:
        self._ensure_dirs()
        target = self.blob_dir / digest
        if target.exists():
            return
        fd, tmp_name = tempfile.mkstemp(dir=str(self.blob_dir), suffix=".tmp")
        tmp_path = Path(tmp_name)
        try:
            with os.fdopen(fd, "wb") as output, source.open("rb") as input_file:
                while True:
                    chunk = input_file.read(1024 * 1024)
                    if not chunk:
                        break
                    output.write(chunk)
            os.replace(tmp_path, target)
        except BaseException:
            tmp_path.unlink(missing_ok=True)
            # Another writer may have completed concurrently.
            if not target.exists():
                raise

    def capture(
        self,
        session_id: str,
        workspace: Path,
        *,
        run_id: str | None = None,
        label: str = "",
    ) -> dict[str, Any] | None:
        workspace = workspace.resolve()
        if not workspace.is_dir():
            return None
        with self._lock:
            snapshot_id = f"snap_{uuid.uuid4().hex[:16]}"
            files_manifest: dict[str, dict[str, Any]] = {}
            for path in self._workspace_files(workspace):
                relative = path.relative_to(workspace).as_posix()
                try:
                    stat = path.stat()
                except OSError:
                    continue
                if stat.st_size > MAX_SNAPSHOT_FILE_BYTES:
                    files_manifest[relative] = {
                        "skipped": True,
                        "size": stat.st_size,
                        "mtime": stat.st_mtime,
                    }
                    continue
                try:
                    digest, size = self._hash_file(path)
                    self._store_blob(path, digest)
                except OSError:
                    continue
                files_manifest[relative] = {"sha256": digest, "size": size}
            manifest = {
                "schemaVersion": 1,
                "workspace": str(workspace),
                "files": files_manifest,
                "created_at": _now(),
            }
            manifest_path = self._write_manifest(snapshot_id, manifest)
            now = _now()
            with self.db.connection() as conn:
                row = conn.execute(
                    "SELECT COALESCE(MAX(step_index), 0) AS max_step FROM file_snapshots "
                    "WHERE session_id=?",
                    (session_id,),
                ).fetchone()
                step_index = int(row["max_step"]) + 1 if row is not None else 1
                # A new step invalidates any redo branch.
                conn.execute(
                    "DELETE FROM file_snapshots WHERE session_id=? AND state='redo'",
                    (session_id,),
                )
                conn.execute(
                    "INSERT INTO file_snapshots("
                    "id, session_id, run_id, step_index, label, manifest_path, state, created_at) "
                    "VALUES(?, ?, ?, ?, ?, ?, 'active', ?)",
                    (
                        snapshot_id,
                        session_id,
                        run_id,
                        step_index,
                        label,
                        manifest_path,
                        now,
                    ),
                )
                conn.commit()
            return {
                "id": snapshot_id,
                "session_id": session_id,
                "run_id": run_id,
                "step_index": step_index,
                "label": label,
                "manifest_path": manifest_path,
                "created_at": now,
            }

    def _restore_manifest(self, manifest_path: str, workspace: Path) -> dict[str, Any]:
        manifest = json.loads(Path(manifest_path).read_text(encoding="utf-8"))
        files = manifest.get("files") if isinstance(manifest, dict) else None
        if not isinstance(files, dict):
            raise ValueError("invalid snapshot manifest")
        workspace = workspace.resolve()
        workspace.mkdir(parents=True, exist_ok=True)
        restored = 0
        skipped = 0
        # Delete files that did not exist in the snapshot.
        for path in self._workspace_files(workspace):
            relative = path.relative_to(workspace).as_posix()
            if relative not in files:
                try:
                    path.unlink()
                    restored += 1
                except OSError:
                    pass
        # Restore/create files from blobs.
        for relative, info in files.items():
            if not isinstance(info, dict) or info.get("skipped"):
                skipped += 1
                continue
            digest = info.get("sha256")
            if not isinstance(digest, str):
                continue
            blob = self.blob_dir / digest
            if not blob.is_file():
                skipped += 1
                continue
            target = (workspace / relative).resolve()
            try:
                target.relative_to(workspace)
            except ValueError:
                continue
            if target.is_symlink() or (target.exists() and target.is_dir()):
                continue
            try:
                target.parent.mkdir(parents=True, exist_ok=True)
                if target.exists():
                    try:
                        if self._hash_file(target)[0] == digest:
                            continue
                    except OSError:
                        pass
                fd, tmp_name = tempfile.mkstemp(
                    dir=str(target.parent), prefix=".freestudio-restore-", suffix=".tmp"
                )
                tmp_path = Path(tmp_name)
                with os.fdopen(fd, "wb") as output, blob.open("rb") as source:
                    while True:
                        chunk = source.read(1024 * 1024)
                        if not chunk:
                            break
                        output.write(chunk)
                os.replace(tmp_path, target)
                restored += 1
            except OSError:
                continue
        return {"restored_files": restored, "skipped_files": skipped}

    def _latest_active(self, session_id: str) -> list[Any]:
        with self.db.connection() as conn:
            return conn.execute(
                "SELECT * FROM file_snapshots WHERE session_id=? AND state='active' "
                "ORDER BY step_index DESC, rowid DESC LIMIT 2",
                (session_id,),
            ).fetchall()

    def undo(self, session_id: str, workspace: Path) -> dict[str, Any]:
        with self._lock:
            active = self._latest_active(session_id)
            if len(active) < 2:
                raise ValueError("没有可撤销的文件步骤快照")
            latest = active[0]
            target = active[1]
            restored = self._restore_manifest(str(target["manifest_path"]), workspace)
            now = _now()
            with self.db.connection() as conn:
                conn.execute(
                    "UPDATE file_snapshots SET state='redo' WHERE id=?",
                    (latest["id"],),
                )
                conn.commit()
            return {
                "ok": True,
                "restored": restored,
                "from_step": int(latest["step_index"]),
                "to_step": int(target["step_index"]),
                "snapshot_id": str(target["id"]),
                "timestamp": now,
            }

    def redo(self, session_id: str, workspace: Path) -> dict[str, Any]:
        with self._lock:
            with self.db.connection() as conn:
                rows = conn.execute(
                    "SELECT * FROM file_snapshots WHERE session_id=? AND state='redo' "
                    "ORDER BY step_index ASC, rowid ASC LIMIT 1",
                    (session_id,),
                ).fetchall()
            if not rows:
                raise ValueError("没有可重做的文件步骤快照")
            target = rows[0]
            restored = self._restore_manifest(str(target["manifest_path"]), workspace)
            now = _now()
            with self.db.connection() as conn:
                conn.execute(
                    "UPDATE file_snapshots SET state='active' WHERE id=?",
                    (target["id"],),
                )
                conn.commit()
            return {
                "ok": True,
                "restored": restored,
                "step": int(target["step_index"]),
                "snapshot_id": str(target["id"]),
                "timestamp": now,
            }

    def status(self, session_id: str) -> dict[str, Any]:
        with self.db.connection() as conn:
            rows = conn.execute(
                "SELECT state, COUNT(*) AS count FROM file_snapshots WHERE session_id=? "
                "GROUP BY state",
                (session_id,),
            ).fetchall()
        counts = {str(row["state"]): int(row["count"]) for row in rows}
        return {
            "session_id": session_id,
            "active": counts.get("active", 0),
            "redo": counts.get("redo", 0),
        }


class StepSnapshotMiddleware(AgentMiddleware):
    """Capture a file snapshot before each model step."""

    def __init__(
        self,
        manager: StepSnapshotManager,
        session_id: str,
        workspace: Path,
        *,
        run_id: str | None = None,
        on_snapshot: Callable[[dict[str, Any]], None] | None = None,
    ) -> None:
        self.manager = manager
        self.session_id = session_id
        self.workspace = workspace.resolve()
        self.run_id = run_id
        self.on_snapshot = on_snapshot
        self._step = 0

    def before_model(self, state: Any, runtime: Any) -> dict[str, Any] | None:
        del state, runtime
        self._step += 1
        try:
            snapshot = self.manager.capture(
                self.session_id,
                self.workspace,
                run_id=self.run_id,
                label=f"model step {self._step}",
            )
        except Exception as exc:  # noqa: BLE001
            logger.warning(
                "step snapshot failed session=%s step=%s error=%s",
                self.session_id,
                self._step,
                type(exc).__name__,
            )
            return None
        if snapshot is not None and self.on_snapshot is not None:
            try:
                self.on_snapshot(snapshot)
            except Exception:
                pass
        return None
