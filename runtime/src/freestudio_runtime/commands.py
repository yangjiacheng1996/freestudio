"""Workspace custom slash commands loaded from ``.freestudio/commands``.

Each command is a Markdown file with optional YAML frontmatter.  The file stem
is the slash command name (for example ``speckit.specify.md`` becomes
``/speckit.specify``), ``description`` is shown in the composer menu, and the
body is used as the prompt template.  ``$ARGUMENTS`` is replaced with the text
the user typed after the command name.

Spec Kit's official ``generic`` integration writes this layout when
initialised with ``--commands-dir .freestudio/commands/``; freestudio does not
rewrite or reinterpret those command files.
"""

from __future__ import annotations

import json
import os
import re
from dataclasses import dataclass
from pathlib import Path

from .errors import ApiError

COMMANDS_RELATIVE_DIR = Path(".freestudio") / "commands"
MAX_COMMAND_FILES = 200
MAX_COMMAND_BYTES = 512 * 1024
MAX_EXPANDED_PROMPT_CHARS = 200_000
MAX_COMMAND_NAME_LENGTH = 128
_COMMAND_NAME_RE = re.compile(r"^[a-z0-9][a-z0-9._-]*$")


@dataclass(frozen=True)
class WorkspaceCommand:
    name: str
    description: str
    body: str
    relative_path: str


def _relative_inside(root: Path, path: Path) -> str | None:
    try:
        resolved = path.resolve()
        relative = resolved.relative_to(root)
    except (OSError, ValueError):
        return None
    if resolved.is_symlink():
        return None
    return relative.as_posix()


def _parse_frontmatter(text: str) -> tuple[dict[str, str], str]:
    """Return top-level scalar frontmatter and the Markdown body.

    Only the fields freestudio needs are parsed; nested mappings such as
    Spec Kit ``handoffs`` are intentionally ignored rather than rewritten.
    """

    if not text.startswith("---"):
        return {}, text.strip()
    lines = text.splitlines(keepends=True)
    if not lines or lines[0].strip() != "---":
        return {}, text.strip()
    end_index: int | None = None
    for index in range(1, len(lines)):
        if lines[index].strip() == "---":
            end_index = index
            break
    if end_index is None:
        return {}, text.strip()
    metadata: dict[str, str] = {}
    for raw_line in lines[1:end_index]:
        stripped = raw_line.strip()
        if not stripped or stripped.startswith("#") or raw_line[:1].isspace():
            continue
        if ":" not in raw_line:
            continue
        key, value = raw_line.split(":", 1)
        key = key.strip().lower()
        if key not in {"description", "argument-hint"}:
            continue
        parsed = value.strip()
        if parsed.startswith('"') and parsed.endswith('"'):
            try:
                parsed = str(json.loads(parsed))
            except json.JSONDecodeError:
                parsed = parsed[1:-1]
        elif parsed.startswith("'") and parsed.endswith("'"):
            parsed = parsed[1:-1].replace("''", "'")
        metadata[key] = parsed
    return metadata, "".join(lines[end_index + 1 :]).strip()


def _read_command(root: Path, path: Path) -> WorkspaceCommand | None:
    relative = _relative_inside(root, path)
    if relative is None:
        return None
    name = path.stem.strip().lower()
    if not name or len(name) > MAX_COMMAND_NAME_LENGTH or not _COMMAND_NAME_RE.fullmatch(name):
        return None
    try:
        size = path.stat().st_size
    except OSError:
        return None
    if size <= 0 or size > MAX_COMMAND_BYTES:
        return None
    try:
        text = path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        return None
    metadata, body = _parse_frontmatter(text)
    if not body:
        return None
    description = metadata.get("description", "").strip() or "工作区自定义命令"
    return WorkspaceCommand(
        name=name,
        description=description,
        body=body,
        relative_path=relative,
    )


def scan_workspace_commands(workspace: Path) -> list[WorkspaceCommand]:
    """Discover valid custom commands from ``<workspace>/.freestudio/commands``."""

    try:
        root = workspace.resolve()
        directory = (root / COMMANDS_RELATIVE_DIR).resolve()
        directory.relative_to(root)
    except (OSError, ValueError):
        return []
    if not directory.is_dir():
        return []
    commands: list[WorkspaceCommand] = []
    seen: set[str] = set()
    try:
        entries = sorted(os.scandir(directory), key=lambda item: item.name.casefold())
    except OSError:
        return []
    for entry in entries:
        if len(commands) >= MAX_COMMAND_FILES:
            break
        if entry.name.startswith(".") or not entry.name.lower().endswith(".md"):
            continue
        path = Path(entry.path)
        if entry.is_symlink() or not entry.is_file():
            continue
        command = _read_command(root, path)
        if command is None or command.name in seen:
            continue
        seen.add(command.name)
        commands.append(command)
    return commands


def render_command_prompt(command: WorkspaceCommand, arguments: str) -> str:
    args = arguments.strip()
    if "$ARGUMENTS" in command.body:
        return command.body.replace("$ARGUMENTS", args).strip()
    if args:
        return f"{command.body.rstrip()}\n\n{args}"
    return command.body.strip()


def find_workspace_command(workspace: Path, name: str) -> WorkspaceCommand:
    normalized = name.strip().lower()
    commands = scan_workspace_commands(workspace)
    for command in commands:
        if command.name == normalized:
            return command
    available = ", ".join(f"/{command.name}" for command in commands[:12])
    hint = f"可用命令：{available}" if available else "当前工作区没有自定义命令"
    raise ApiError(
        code="command.not_found",
        message=f"自定义命令 /{normalized} 不存在",
        hint=hint,
        status_code=404,
    )
