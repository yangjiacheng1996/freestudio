"""Git-workspace file snapshots for edit/resend rollback (clause 39)."""

from __future__ import annotations

import logging
import os
import subprocess
import tempfile
from pathlib import Path

logger = logging.getLogger("freestudio.runtime.snapshots")


def _git(
    workspace: Path,
    *args: str,
    env: dict[str, str] | None = None,
) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["git", "-C", str(workspace), *args],
        capture_output=True,
        text=True,
        check=False,
        env=env,
        timeout=30,
    )


def _git_root(workspace: Path) -> Path | None:
    result = _git(workspace, "rev-parse", "--show-toplevel")
    if result.returncode != 0 or not result.stdout.strip():
        return None
    try:
        root = Path(result.stdout.strip()).resolve()
    except OSError:
        return None
    return root if root == workspace.resolve() else None


def _snapshot_env(index_path: Path) -> dict[str, str]:
    env = os.environ.copy()
    env["GIT_INDEX_FILE"] = str(index_path)
    env.setdefault("GIT_AUTHOR_NAME", "freestudio")
    env.setdefault("GIT_AUTHOR_EMAIL", "freestudio@local")
    env.setdefault("GIT_COMMITTER_NAME", "freestudio")
    env.setdefault("GIT_COMMITTER_EMAIL", "freestudio@local")
    return env


def capture_git_snapshot(workspace: Path) -> str | None:
    """Create a snapshot commit object for the current Git worktree state."""
    root = _git_root(workspace)
    if root is None:
        return None
    fd, raw_index = tempfile.mkstemp(prefix="freestudio-index-", suffix=".tmp")
    os.close(fd)
    index_path = Path(raw_index)
    index_path.unlink(missing_ok=True)
    try:
        env = _snapshot_env(index_path)
        head = _git(root, "rev-parse", "--verify", "HEAD", env=env)
        head_sha = head.stdout.strip() if head.returncode == 0 else None
        if head_sha:
            read_tree = _git(root, "read-tree", head_sha, env=env)
            if read_tree.returncode != 0:
                return None
        add = _git(root, "add", "-A", env=env)
        if add.returncode != 0:
            logger.warning("snapshot git add failed: %s", add.stderr.strip())
            return None
        tree = _git(root, "write-tree", env=env)
        if tree.returncode != 0 or not tree.stdout.strip():
            return None
        args = ["commit-tree", tree.stdout.strip(), "-m", "freestudio snapshot"]
        if head_sha:
            args = [*args[:1], tree.stdout.strip(), "-p", head_sha, "-m", "freestudio snapshot"]
        commit = _git(root, *args, env=env)
        if commit.returncode != 0 or not commit.stdout.strip():
            return None
        return commit.stdout.strip()
    except (OSError, subprocess.SubprocessError) as exc:
        logger.warning("snapshot capture failed: %s", type(exc).__name__)
        return None
    finally:
        index_path.unlink(missing_ok=True)
        index_path.with_suffix(index_path.suffix + ".lock").unlink(missing_ok=True)


def restore_git_snapshot(workspace: Path, snapshot_commit: str) -> bool:
    """Restore a Git worktree to a previously captured snapshot commit."""
    root = _git_root(workspace)
    if root is None:
        return False
    tree = _git(root, "rev-parse", "--verify", f"{snapshot_commit}^{{tree}}")
    if tree.returncode != 0 or not tree.stdout.strip():
        return False
    tree_sha = tree.stdout.strip()
    listed = _git(root, "ls-tree", "-r", "--name-only", tree_sha)
    if listed.returncode != 0:
        return False
    snapshot_files = {
        line.strip()
        for line in listed.stdout.splitlines()
        if line.strip() and ".." not in line.split("/")
    }
    tracked = _git(root, "ls-files")
    untracked = _git(root, "ls-files", "--others", "--exclude-standard")
    current_files = {
        line.strip()
        for line in f"{tracked.stdout}\n{untracked.stdout}".splitlines()
        if line.strip()
    }
    fd, raw_index = tempfile.mkstemp(prefix="freestudio-restore-", suffix=".tmp")
    os.close(fd)
    index_path = Path(raw_index)
    index_path.unlink(missing_ok=True)
    try:
        env = _snapshot_env(index_path)
        read_tree = _git(root, "read-tree", tree_sha, env=env)
        if read_tree.returncode != 0:
            return False
        prefix = root.as_posix().rstrip("/") + "/"
        checkout = _git(root, "checkout-index", "-a", "-f", f"--prefix={prefix}", env=env)
        if checkout.returncode != 0:
            return False
    except (OSError, subprocess.SubprocessError) as exc:
        logger.warning("snapshot restore failed: %s", type(exc).__name__)
        return False
    finally:
        index_path.unlink(missing_ok=True)
        index_path.with_suffix(index_path.suffix + ".lock").unlink(missing_ok=True)
    for relative in current_files - snapshot_files:
        candidate = (root / relative).resolve()
        try:
            candidate.relative_to(root)
        except ValueError:
            continue
        if candidate.is_file() or candidate.is_symlink():
            try:
                candidate.unlink()
                parent = candidate.parent
                while parent != root and parent.is_dir():
                    try:
                        parent.rmdir()
                    except OSError:
                        break
                    parent = parent.parent
            except OSError:
                pass
    return True
