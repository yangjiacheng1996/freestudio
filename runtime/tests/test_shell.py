from __future__ import annotations

import os
import sys
from pathlib import Path

from freestudio_runtime.shell import WorkspaceShellToolMiddleware


def test_workspace_shell_uses_workspace_as_cwd(tmp_path: Path) -> None:
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    middleware = WorkspaceShellToolMiddleware(workspace)
    command = f'"{sys.executable}" -c "import os; print(os.getcwd())"'
    output = middleware._execute(command, 10.0)
    assert os.path.normcase(str(workspace.resolve())) in os.path.normcase(output)
