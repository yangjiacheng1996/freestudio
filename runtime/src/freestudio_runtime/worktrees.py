"""Git worktree management and session workspace migration."""

from __future__ import annotations

import json
import re
import shutil
import subprocess
import uuid
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from freechain.tools import Tool, ToolException, tool

from .agents import AgentService
from .config import StoragePaths
from .db import Database
from .errors import ApiError

_NAME_RE = re.compile(r"[^A-Za-z0-9._-]+")


def _now() -> str:
    return datetime.now(UTC).isoformat()


def _git(workspace: Path, *args: str, timeout: float = 60.0) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["git", "-C", str(workspace), *args],
        capture_output=True,
        text=True,
        timeout=timeout,
        check=False,
    )


def _git_root(workspace: Path) -> Path | None:
    result = _git(workspace, "rev-parse", "--show-toplevel")
    if result.returncode != 0 or not result.stdout.strip():
        return None
    try:
        root = Path(result.stdout.strip()).resolve()
    except OSError:
        return None
    return root


class WorktreeService:
    """Manage Git worktrees under the storage data directory."""

    def __init__(self, paths: StoragePaths, db: Database, agents: AgentService) -> None:
        self.paths = paths
        self.db = db
        self.agents = agents
        self.root = paths.data / "worktrees"

    @staticmethod
    def _out(row: Any) -> dict[str, Any]:
        return {
            "id": str(row["id"]),
            "agent_id": str(row["agent_id"]),
            "session_id": str(row["session_id"]) if row["session_id"] else None,
            "name": str(row["name"]),
            "path": str(row["path"]),
            "branch": str(row["branch"]),
            "base_path": str(row["base_path"]),
            "workspace_id": str(row["workspace_id"]),
            "created_at": str(row["created_at"]),
        }

    def list(self, agent_id: str) -> list[dict[str, Any]]:
        self.agents.get_agent_row(agent_id)
        with self.db.connection() as conn:
            rows = conn.execute(
                "SELECT * FROM worktrees WHERE agent_id=? ORDER BY created_at DESC, id DESC",
                (agent_id,),
            ).fetchall()
        return [self._out(row) for row in rows]

    def _get_row(self, worktree_id: str) -> Any:
        with self.db.connection() as conn:
            row = conn.execute("SELECT * FROM worktrees WHERE id=?", (worktree_id,)).fetchone()
        if row is None:
            raise ApiError(code="not_found", message="工作树不存在", status_code=404)
        return row

    def create(
        self,
        agent_id: str,
        session_id: str | None = None,
        name: str | None = None,
        *,
        actor: str = "user",
    ) -> dict[str, Any]:
        self.agents.get_agent_row(agent_id)
        session_row = self.agents.get_session_row(session_id) if session_id else None
        if session_row is not None:
            if str(session_row["status"]) in ("running", "waiting_input"):
                raise ApiError(
                    code="conflict.agent_running",
                    message="会话正在运行，暂时不能创建工作树",
                    status_code=409,
                )
            workspace_id, base_workspace = self.agents.session_workspace(session_row)
        else:
            workspace_id, base_workspace = self.agents.active_workspace(agent_id)
        del workspace_id
        base_root = _git_root(base_workspace)
        if base_root is None or base_root != base_workspace.resolve():
            raise ApiError(
                code="worktree.not_git_repo",
                message="当前工作区不是 Git 仓库根目录，无法创建工作树",
                hint="请将 Agent 工作区设为 Git 仓库根目录后重试",
                status_code=422,
            )
        head = _git(base_root, "rev-parse", "--verify", "HEAD")
        if head.returncode != 0:
            raise ApiError(
                code="worktree.no_commit",
                message="Git 仓库还没有任何提交，无法创建工作树",
                status_code=422,
            )
        raw_name = (name or "").strip()
        if not raw_name:
            raw_name = f"wt-{uuid.uuid4().hex[:6]}"
        slug = _NAME_RE.sub("-", raw_name).strip("-._") or f"wt-{uuid.uuid4().hex[:6]}"
        slug = slug[:48]
        worktree_id = f"wtr_{uuid.uuid4().hex[:16]}"
        target_dir = self.root / agent_id / f"{slug}-{uuid.uuid4().hex[:6]}"
        target_dir.parent.mkdir(parents=True, exist_ok=True)
        branch = f"freestudio/{slug}-{uuid.uuid4().hex[:6]}"
        created = _git(
            base_root, "worktree", "add", "-b", branch, str(target_dir), "HEAD", timeout=120.0
        )
        if created.returncode != 0:
            detail = (created.stderr or created.stdout or "").strip()[-1000:]
            raise ApiError(
                code="worktree.create_failed",
                message=f"创建 Git 工作树失败: {detail or 'git worktree add failed'}",
                status_code=500,
            )
        now = _now()
        workspace_row_id = f"wsp_{uuid.uuid4().hex[:16]}"
        try:
            with self.db.connection() as conn:
                conn.execute(
                    "INSERT INTO workspaces("
                    "id, agent_id, kind, path, is_active, created_at, updated_at) "
                    "VALUES(?, ?, 'external', ?, 0, ?, ?)",
                    (workspace_row_id, agent_id, str(target_dir), now, now),
                )
                conn.execute(
                    "INSERT INTO worktrees("
                    "id, agent_id, session_id, name, path, branch, base_path, workspace_id, "
                    "created_at) VALUES(?, ?, ?, ?, ?, ?, ?, ?, ?)",
                    (
                        worktree_id,
                        agent_id,
                        session_id,
                        raw_name,
                        str(target_dir),
                        branch,
                        str(base_root),
                        workspace_row_id,
                        now,
                    ),
                )
                conn.commit()
        except Exception:
            _git(base_root, "worktree", "remove", "--force", str(target_dir))
            shutil.rmtree(target_dir, ignore_errors=True)
            raise
        del actor
        return self._out(self._get_row(worktree_id))

    def migrate_session(self, session_id: str, worktree_id: str | None) -> dict[str, Any]:
        session = self.agents.get_session_row(session_id)
        if str(session["status"]) in ("running", "waiting_input"):
            raise ApiError(
                code="conflict.agent_running",
                message="会话正在运行或等待输入，暂时不能迁移工作区",
                status_code=409,
            )
        if session["parent_session_id"]:
            raise ApiError(
                code="validation",
                message="只能迁移主会话到工作树",
                status_code=422,
            )
        agent_id = str(session["agent_id"])
        if worktree_id is None:
            workspace_id, workspace = self.agents.active_workspace(agent_id)
            target_workspace_id = workspace_id
            target_path = str(workspace)
        else:
            row = self._get_row(worktree_id)
            if str(row["agent_id"]) != agent_id:
                raise ApiError(
                    code="validation",
                    message="工作树不属于当前 Agent",
                    status_code=422,
                )
            target_path = str(row["path"])
            if not Path(target_path).is_dir():
                raise ApiError(
                    code="workspace.external_missing",
                    message=f"工作树目录不存在: {target_path}",
                    status_code=400,
                )
            target_workspace_id = str(row["workspace_id"])
        now = _now()
        with self.db.connection() as conn:
            conn.execute(
                "UPDATE sessions SET workspace_id=?, updated_at=? WHERE id=?",
                (target_workspace_id, now, session_id),
            )
            if worktree_id is not None:
                conn.execute(
                    "UPDATE worktrees SET session_id=? WHERE id=?",
                    (session_id, worktree_id),
                )
            conn.commit()
        return {
            "session_id": session_id,
            "workspace_id": target_workspace_id,
            "workspace_path": target_path,
            "worktree_id": worktree_id,
        }

    def remove(self, worktree_id: str, *, confirmed: bool = False) -> dict[str, Any]:
        if not confirmed:
            raise ApiError(
                code="validation",
                message="移除工作树会删除工作树目录及未提交修改，需要显式确认",
                status_code=400,
            )
        row = self._get_row(worktree_id)
        workspace_id = str(row["workspace_id"])
        with self.db.connection() as conn:
            active = conn.execute(
                "SELECT id FROM sessions WHERE workspace_id=? LIMIT 1", (workspace_id,)
            ).fetchone()
        if active is not None:
            raise ApiError(
                code="conflict.worktree_in_use",
                message="仍有会话正在使用该工作树，请先迁移回主工作区后再移除",
                status_code=409,
            )
        path = Path(str(row["path"]))
        base_path = Path(str(row["base_path"]))
        if base_path.is_dir():
            removed = _git(base_path, "worktree", "remove", "--force", str(path), timeout=120.0)
            if removed.returncode != 0 and path.exists():
                shutil.rmtree(path, ignore_errors=True)
        elif path.exists():
            shutil.rmtree(path, ignore_errors=True)
        with self.db.connection() as conn:
            conn.execute("DELETE FROM worktrees WHERE id=?", (worktree_id,))
            conn.execute("DELETE FROM workspaces WHERE id=?", (workspace_id,))
            conn.commit()
        return {"id": worktree_id, "ok": True}


def make_worktree_tools(
    service: WorktreeService | None,
    *,
    agent_id: str | None,
    session_id: str | None,
) -> list[Tool]:
    """Expose the worktree tool namespace for an agent session."""

    @tool
    def worktree_list() -> str:
        """List Git worktrees managed for the current Agent."""
        if service is None or not agent_id:
            raise ToolException("worktree 服务不可用")
        return json.dumps(service.list(agent_id), ensure_ascii=False)

    @tool
    def worktree_create(name: str | None = None) -> str:
        """Create a Git worktree from the current workspace and return its metadata."""
        if service is None or not agent_id:
            raise ToolException("worktree 服务不可用")
        try:
            result = service.create(agent_id, session_id, name, actor="agent")
        except ApiError as exc:
            raise ToolException(exc.message) from exc
        return json.dumps(result, ensure_ascii=False)

    @tool
    def worktree_remove(worktree_id: str, confirm: bool = False) -> str:
        """Remove a managed Git worktree. Requires explicit confirm=true approval."""
        if service is None:
            raise ToolException("worktree 服务不可用")
        try:
            result = service.remove(worktree_id, confirmed=confirm)
        except ApiError as exc:
            raise ToolException(exc.message) from exc
        return json.dumps(result, ensure_ascii=False)

    return [worktree_list, worktree_create, worktree_remove]
