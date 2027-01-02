"""Project and global instruction loading for agents (AGENTS.md / CLAUDE.md / instructions)."""

from __future__ import annotations

import glob as globlib
import logging
import urllib.request
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

from freechain.agents.middleware.base import AgentMiddleware

from .config import StoragePaths

logger = logging.getLogger("freestudio.runtime.instructions")

INSTRUCTION_NAMES = ("AGENTS.md", "CLAUDE.md")
MAX_FILE_CHARS = 50_000
MAX_URL_BYTES = 200_000
MAX_DYNAMIC_SOURCES = 40


def global_instructions_path(paths: StoragePaths) -> Path:
    return paths.config / "AGENTS.md"


def _read_instruction_file(path: Path) -> str | None:
    if not path.is_file():
        return None
    try:
        text = path.read_text(encoding="utf-8").strip()
    except (OSError, UnicodeDecodeError):
        return None
    if not text:
        return None
    if len(text) > MAX_FILE_CHARS:
        text = text[:MAX_FILE_CHARS] + "\n[instructions truncated]"
    return text


def _read_dir_instruction(directory: Path) -> tuple[Path, str] | None:
    for name in INSTRUCTION_NAMES:
        candidate = directory / name
        text = _read_instruction_file(candidate)
        if text:
            return candidate, text
    return None


def _fetch_instruction_url(url: str, timeout: float = 8.0) -> str | None:
    if not url.startswith(("http://", "https://")):
        return None
    request = urllib.request.Request(
        url,
        headers={"User-Agent": "freestudio/0.2 instruction-loader"},
        method="GET",
    )
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:  # noqa: S310
            raw = response.read(MAX_URL_BYTES + 1)
    except Exception as exc:  # noqa: BLE001
        logger.warning("instruction URL fetch failed url=%s error=%s", url, type(exc).__name__)
        return None
    text = raw[:MAX_URL_BYTES].decode("utf-8", errors="replace").strip()
    if not text:
        return None
    if len(text) > MAX_FILE_CHARS:
        text = text[:MAX_FILE_CHARS] + "\n[instructions truncated]"
    return text


def _resolve_instruction_entry(entry: str, workspace: Path) -> list[Path]:
    raw = entry.strip()
    if not raw or raw.startswith(("http://", "https://")):
        return []
    expanded = str(Path(raw).expanduser()) if raw.startswith("~") else raw
    pattern_path = Path(expanded)
    if not pattern_path.is_absolute():
        pattern_path = workspace / expanded
    pattern = str(pattern_path)
    if any(char in raw for char in "*?["):
        try:
            matches = [Path(item) for item in sorted(globlib.glob(pattern, recursive=True))]
        except (OSError, ValueError):
            matches = []
        return [item for item in matches if item.is_file()]
    candidate = pattern_path.resolve()
    return [candidate] if candidate.is_file() else []


class ProjectInstructionsMiddleware(AgentMiddleware):
    """Dynamically load global, workspace, configured and nested instructions.

    Instructions are read on every model call (hot reload). Nested
    ``AGENTS.md``/``CLAUDE.md`` files are discovered on demand from paths
    touched by recent tool calls.
    """

    def __init__(
        self,
        workspace: Path,
        *,
        global_paths: Sequence[Path] = (),
        instructions: Sequence[str] = (),
        timeout: float = 8.0,
    ) -> None:
        self.workspace = workspace.resolve()
        self.global_paths = tuple(Path(item) for item in global_paths)
        self.instructions = tuple(str(item) for item in instructions if str(item).strip())
        self.timeout = timeout

    def _root_chain(self) -> list[tuple[Path, str]]:
        found: list[tuple[Path, str]] = []
        # Global instructions first.
        for global_path in self.global_paths:
            if global_path.is_file():
                text = _read_instruction_file(global_path)
                if text:
                    found.append((global_path.resolve(), text))
                    break
            # Support CLAUDE.md next to a missing global AGENTS.md.
            if global_path.name == "AGENTS.md":
                fallback = global_path.with_name("CLAUDE.md")
                text = _read_instruction_file(fallback)
                if text:
                    found.append((fallback.resolve(), text))
                    break
        # Ancestor chain, root -> workspace.
        chain: list[Path] = []
        current = self.workspace
        while True:
            chain.append(current)
            if current.parent == current:
                break
            current = current.parent
        for directory in reversed(chain):
            item = _read_dir_instruction(directory)
            if item is not None:
                found.append((item[0].resolve(), item[1]))
        return found

    def _configured_instructions(self) -> list[tuple[str, str]]:
        found: list[tuple[str, str]] = []
        for entry in self.instructions:
            raw = entry.strip()
            if raw.startswith(("http://", "https://")):
                text = _fetch_instruction_url(raw, timeout=self.timeout)
                if text:
                    found.append((raw, text))
                continue
            for path in _resolve_instruction_entry(raw, self.workspace):
                text = _read_instruction_file(path)
                if text:
                    found.append((str(path), text))
        return found

    def _nested_from_state(self, state: Mapping[str, Any]) -> list[tuple[Path, str]]:
        messages = state.get("messages") if isinstance(state, Mapping) else None
        if not isinstance(messages, list):
            return []
        targets: list[str] = []
        for message in messages[-24:]:
            tool_calls = getattr(message, "tool_calls", None)
            if not isinstance(tool_calls, list):
                continue
            for call in tool_calls:
                if not isinstance(call, dict):
                    continue
                name = call.get("name")
                args = call.get("args")
                if not isinstance(args, dict):
                    continue
                if name in {
                    "read_file",
                    "write_file",
                    "edit_file",
                    "delete_file",
                    "ls",
                    "glob_search",
                    "grep_search",
                }:
                    for key in ("path", "source", "destination", "workdir"):
                        value = args.get(key)
                        if isinstance(value, str) and value.strip():
                            targets.append(value.strip())
                elif name == "apply_patch":
                    patch = args.get("patch")
                    if isinstance(patch, str):
                        for line in patch.splitlines():
                            if line.startswith(("--- ", "+++ ")):
                                value = line[4:].split("\t", 1)[0].strip()
                                if value and value != "/dev/null":
                                    targets.append(value)
                elif name in {"worktree_create"}:
                    pass
        found: dict[Path, str] = {}
        for raw in targets[:MAX_DYNAMIC_SOURCES]:
            if raw.startswith("~"):
                continue
            candidate = Path(raw)
            if raw.startswith("/"):
                # Virtual workspace path unless it is an actual OS path within workspace.
                actual = Path(raw)
                try:
                    actual.relative_to(self.workspace)
                    candidate = actual
                except ValueError:
                    candidate = self.workspace / raw.lstrip("/")
            else:
                candidate = self.workspace / raw
            try:
                resolved = candidate.resolve()
                resolved.relative_to(self.workspace)
            except (OSError, ValueError):
                continue
            directory = resolved if resolved.is_dir() else resolved.parent
            while True:
                item = _read_dir_instruction(directory)
                if item is not None and item[0].resolve() not in found:
                    found[item[0].resolve()] = item[1]
                if directory == self.workspace or directory.parent == directory:
                    break
                directory = directory.parent
        return list(found.items())

    @staticmethod
    def _render(entries: Sequence[tuple[str, str]]) -> str | None:
        if not entries:
            return None
        blocks: list[str] = []
        seen: set[str] = set()
        for source, text in entries:
            marker = f"{source}\0{text}"
            if marker in seen:
                continue
            seen.add(marker)
            blocks.append(f"<!-- instruction source: {source} -->\n{text}")
        if not blocks:
            return None
        return (
            "The following project instructions (AGENTS.md / CLAUDE.md / configured instructions) "
            "apply. Follow them unless they conflict with system safety or user instructions:\n\n"
            + "\n\n".join(blocks)
        )

    def dynamic_prompt(self, state: Mapping[str, Any], runtime: Any) -> str | None:
        del runtime
        entries: list[tuple[str, str]] = [(str(path), text) for path, text in self._root_chain()]
        entries.extend(self._configured_instructions())
        entries.extend((str(path), text) for path, text in self._nested_from_state(state))
        return self._render(entries)


def parse_instructions_config(raw: Any) -> list[str]:
    if raw is None:
        return []
    if isinstance(raw, str):
        return [raw.strip()] if raw.strip() else []
    if isinstance(raw, list):
        return [str(item).strip() for item in raw if isinstance(item, str) and item.strip()]
    return []
