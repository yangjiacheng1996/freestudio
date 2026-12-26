"""Workspace-scoped shell middleware adapter."""

from __future__ import annotations

import subprocess
from pathlib import Path

from freechain.agents.middleware import ShellToolMiddleware


class WorkspaceShellToolMiddleware(ShellToolMiddleware):
    """Run shell tools with the workspace root as their working directory."""

    def __init__(self, workspace: Path, **kwargs: object) -> None:
        self.workspace = workspace.resolve()
        super().__init__(**kwargs)  # type: ignore[arg-type]

    def _execute(self, command: str, timeout: float) -> str:
        try:
            proc = subprocess.run(
                command,
                shell=True,
                capture_output=True,
                text=True,
                timeout=timeout,
                check=False,
                cwd=str(self.workspace),
            )
        except subprocess.TimeoutExpired as exc:
            raw = exc.stdout or ""
            partial = raw.decode("utf-8", errors="replace") if isinstance(raw, bytes) else raw
            note = f"[process timed out after {timeout}s and was killed]"
            return f"{partial}\n{note}".strip()
        text = (proc.stdout or "") + (proc.stderr or "")
        if proc.returncode != 0:
            text = f"{text}\n[exit code {proc.returncode}]".strip()
        return text or "(no output)"
