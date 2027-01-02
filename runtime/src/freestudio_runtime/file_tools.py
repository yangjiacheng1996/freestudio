"""Enhanced workspace file and search tools (P1 parity with OpenCode code template)."""

from __future__ import annotations

import base64
import fnmatch
import json
import os
import re
import shlex
import shutil
import subprocess
import tempfile
import time
from collections.abc import Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Literal

from freechain.agents.middleware import FilesystemFileSearchMiddleware, FilesystemMiddleware
from freechain.tools import Tool, ToolException, tool

DEFAULT_READ_LIMIT = 2000
DEFAULT_READ_MAX_BYTES = 50 * 1024
DEFAULT_MEDIA_MAX_BYTES = 20 * 1024 * 1024
DEFAULT_SEARCH_LIMIT = 100
DEFAULT_SEARCH_TIMEOUT = 30.0
DEFAULT_FORMAT_TIMEOUT = 30.0

IMAGE_MIME_TYPES: dict[str, str] = {
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".gif": "image/gif",
    ".webp": "image/webp",
}


def _detect_media_type(path: Path) -> tuple[str, str] | None:
    """Return ``(kind, mime_type)`` for supported binary media files."""
    suffix = path.suffix.lower()
    if suffix in IMAGE_MIME_TYPES:
        return "image", IMAGE_MIME_TYPES[suffix]
    if suffix == ".pdf":
        return "file", "application/pdf"
    try:
        head = path.read_bytes()[:16]
    except OSError:
        return None
    if head.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image", "image/png"
    if head.startswith(b"\xff\xd8\xff"):
        return "image", "image/jpeg"
    if head.startswith((b"GIF87a", b"GIF89a")):
        return "image", "image/gif"
    if head.startswith(b"RIFF") and head[8:12] == b"WEBP":
        return "image", "image/webp"
    if head.startswith(b"%PDF-"):
        return "file", "application/pdf"
    return None


def _format_config(config: dict[str, Any]) -> tuple[str | None, float]:
    raw = config.get("formatter")
    command: Any = None
    timeout: Any = None
    if isinstance(raw, dict):
        command = raw.get("command")
        timeout = raw.get("timeout")
    elif isinstance(raw, str):
        command = raw
    command = str(command).strip() if isinstance(command, str) else None
    try:
        timeout_value = float(timeout) if timeout is not None else DEFAULT_FORMAT_TIMEOUT
    except (TypeError, ValueError):
        timeout_value = DEFAULT_FORMAT_TIMEOUT
    timeout_value = max(1.0, min(timeout_value, 120.0))
    return (command or None, timeout_value)


def run_formatter(
    workspace: Path,
    paths: Sequence[Path],
    command: str,
    timeout: float = DEFAULT_FORMAT_TIMEOUT,
) -> str | None:
    """Run the configured formatter on the given workspace files.

    The command may contain ``{files}``; otherwise relative paths are appended.
    Returns a short status note, or ``None`` when no formatter is configured.
    """
    relative: list[str] = []
    for path in paths:
        try:
            relative.append(path.resolve().relative_to(workspace.resolve()).as_posix())
        except (OSError, ValueError):
            continue
    if not relative:
        return None
    quoted = shlex.join(relative)
    if "{files}" in command:
        rendered = command.replace("{files}", quoted)
    else:
        rendered = f"{command} {quoted}"
    try:
        proc = subprocess.run(
            rendered,
            shell=True,
            cwd=str(workspace.resolve()),
            capture_output=True,
            text=True,
            timeout=timeout,
            check=False,
        )
    except (OSError, subprocess.SubprocessError) as exc:
        return f"formatter failed: {type(exc).__name__}: {exc}"
    output = ((proc.stdout or "") + (proc.stderr or "")).strip()
    if proc.returncode != 0:
        snippet = output[:1000] or "(no output)"
        return f"formatter failed (exit {proc.returncode}): {snippet}"
    if output:
        return f"formatter: {output[:1000]}"
    return "formatter completed"


@dataclass
class _Hunk:
    old_start: int
    old_count: int
    new_start: int
    new_count: int
    lines: list[tuple[str, str]] = field(default_factory=list)


@dataclass
class _FilePatch:
    old_path: str | None
    new_path: str | None
    hunks: list[_Hunk] = field(default_factory=list)


@dataclass
class _PlannedFile:
    old_path: Path | None
    new_path: Path | None
    old_content: bytes | None
    new_content: bytes | None
    summary: str
    virtual: str


def _normalize_patch_path(raw: str) -> str:
    path = raw.strip().split("\t", 1)[0].strip()
    if path.startswith(("a/", "b/")):
        path = path[2:]
    while path.startswith("./"):
        path = path[2:]
    if not path:
        raise ToolException("Patch path must not be empty")
    if path.startswith("/") or path.startswith("~"):
        raise ToolException(f"Patch path must be relative to the workspace root: {raw!r}")
    parts = path.split("/")
    if ".." in parts or "~" in parts:
        raise ToolException(f"Path traversal not allowed in patch path: {raw!r}")
    return path


def _parse_patch(patch: str) -> list[_FilePatch]:
    lines = patch.splitlines()
    n = len(lines)
    i = 0
    files: list[_FilePatch] = []
    while i < n:
        line = lines[i]
        if not line.strip() or line.startswith("diff --git "):
            i += 1
            continue
        if not line.startswith("--- "):
            raise ToolException(f"Patch parse error at line {i + 1}: expected '--- <path>' header")
        old_spec = line[4:].split("\t", 1)[0].strip()
        i += 1
        if i >= n or not lines[i].startswith("+++ "):
            raise ToolException(
                f"Patch parse error at line {i + 1}: expected '+++ <path>' after '---'"
            )
        new_spec = lines[i][4:].split("\t", 1)[0].strip()
        i += 1
        old_path: str | None = None if old_spec == "/dev/null" else _normalize_patch_path(old_spec)
        new_path: str | None = None if new_spec == "/dev/null" else _normalize_patch_path(new_spec)
        if old_path is None and new_path is None:
            raise ToolException("Patch cannot delete /dev/null")
        hunks: list[_Hunk] = []
        while i < n and lines[i].startswith("@@"):
            match = re.match(r"^@@ -(\d+)(?:,(\d+))? \+(\d+)(?:,(\d+))? @@", lines[i])
            if not match:
                raise ToolException(
                    f"Patch parse error at line {i + 1}: malformed hunk header {lines[i][:40]!r}"
                )
            old_start = int(match.group(1))
            old_count = int(match.group(2)) if match.group(2) is not None else 1
            new_start = int(match.group(3))
            new_count = int(match.group(4)) if match.group(4) is not None else 1
            i += 1
            body: list[tuple[str, str]] = []
            seen_old = 0
            seen_new = 0
            while i < n and (seen_old < old_count or seen_new < new_count):
                raw = lines[i]
                if raw == "":
                    tag, text = " ", ""
                else:
                    tag, text = raw[0], raw[1:]
                if tag == "\\":
                    i += 1
                    continue
                if tag not in (" ", "-", "+"):
                    raise ToolException(
                        f"Patch parse error at line {i + 1}: unexpected hunk line {raw[:20]!r}"
                    )
                body.append((tag, text))
                if tag in (" ", "-"):
                    seen_old += 1
                if tag in (" ", "+"):
                    seen_new += 1
                i += 1
            while i < n and lines[i].startswith("\\"):
                i += 1
            if seen_old != old_count or seen_new != new_count:
                raise ToolException(
                    f"Patch parse error in hunk at line {old_start}: hunk line counts do not "
                    f"match the header (-{old_count} +{new_count})"
                )
            if old_count == 0 and old_start > 0 and new_start not in (old_start + 1, old_start):
                # Standard insertion hunk uses -N,0 +N+1,M; accept both.
                pass
            hunks.append(_Hunk(old_start, old_count, new_start, new_count, body))
        if old_path is None and not hunks:
            raise ToolException(f"Patch for new file {new_path!r} must include an add hunk")
        if new_path is None and hunks:
            raise ToolException(f"Patch deleting {old_path!r} must not include content hunks")
        if hunks:
            files.append(_FilePatch(old_path, new_path, hunks))
        elif old_path is not None and new_path is not None:
            # Pure rename without content hunks.
            files.append(_FilePatch(old_path, new_path, []))
        elif old_path is not None and new_path is None:
            files.append(_FilePatch(old_path, None, []))
    if not files:
        raise ToolException("Patch is empty: nothing to apply")
    return files


def _apply_hunks(
    original: str,
    hunks: list[_Hunk],
    virtual: str,
) -> str:
    had_newline = original.endswith("\n")
    if original == "":
        lines = []
    else:
        lines = original.split("\n")
        if had_newline:
            lines = lines[:-1]
    previous_end = 0
    ordered = sorted(hunks, key=lambda item: (item.old_start, item.new_start))
    for index, hunk in enumerate(ordered, start=1):
        if hunk.old_count == 0:
            start = hunk.old_start
            if start < 0 or start > len(lines):
                raise ToolException(f"Hunk {index} of {virtual} is out of range")
            if start < previous_end:
                raise ToolException(
                    f"Hunk {index} of {virtual} is out of order or overlaps a previous hunk"
                )
        else:
            if hunk.old_start < 1:
                raise ToolException(f"Hunk {index} of {virtual} has invalid start line")
            if hunk.old_start < previous_end + 1:
                raise ToolException(
                    f"Hunk {index} of {virtual} is out of order or overlaps a previous hunk"
                )
        previous_end = max(previous_end, hunk.old_start + max(hunk.old_count - 1, 0))

    for hunk in reversed(ordered):
        expected = [text for tag, text in hunk.lines if tag in (" ", "-")]
        replacement = [text for tag, text in hunk.lines if tag in (" ", "+")]
        start = hunk.old_start if hunk.old_count == 0 else hunk.old_start - 1
        actual = lines[start : start + hunk.old_count]
        if actual != expected:
            raise ToolException(
                f"Hunk at line {hunk.old_start} of {virtual} does not match the file content"
            )
        lines[start : start + hunk.old_count] = replacement
    return "\n".join(lines) + ("\n" if had_newline or (not original and lines) else "")


class FreestudioFilesystemMiddleware(FilesystemMiddleware):
    """FilesystemMiddleware with bounded reads, media support, full patch and formatting."""

    def __init__(
        self,
        root_path: str,
        *,
        read_only: bool = False,
        vision_enabled: bool = False,
        format_command: str | None = None,
        format_timeout: float = DEFAULT_FORMAT_TIMEOUT,
        read_default_limit: int = DEFAULT_READ_LIMIT,
        read_max_bytes: int = DEFAULT_READ_MAX_BYTES,
        media_max_bytes: int = DEFAULT_MEDIA_MAX_BYTES,
    ) -> None:
        self.root_path = Path(root_path).resolve()
        self.read_only = read_only
        self.vision_enabled = vision_enabled
        self.format_command = (format_command or "").strip() or None
        self.format_timeout = format_timeout
        self.read_default_limit = read_default_limit
        self.read_max_bytes = read_max_bytes
        self.media_max_bytes = media_max_bytes

        @tool
        def ls(path: str = "/") -> str:
            """List files and directories at the given path within the workspace."""
            target = self._resolve(path)
            if not target.exists():
                raise ToolException(f"Path not found: {path}")
            if not target.is_dir():
                raise ToolException(f"Not a directory: {path}")
            entries: list[str] = []
            for child in sorted(target.iterdir(), key=lambda item: item.name):
                try:
                    child.relative_to(self.root_path)
                except ValueError:
                    continue
                if not self._within_root(child):
                    continue
                relative = "/" + child.relative_to(self.root_path).as_posix()
                entries.append(relative + ("/" if child.is_dir() else ""))
            return "\n".join(entries) if entries else "No files found"

        @tool
        def read_file(path: str, offset: int = 0, limit: int | None = None) -> Any:
            """Read a text file with a line/byte cap, or an image/PDF when vision is enabled."""
            if offset < 0:
                raise ToolException("offset must be >= 0")
            if limit is not None and limit < 0:
                raise ToolException("limit must be >= 0 or None")
            target = self._resolve(path)
            if not target.exists() or not target.is_file():
                raise ToolException(f"File not found: {path}")
            media = _detect_media_type(target)
            if media is not None:
                kind, mime_type = media
                size = target.stat().st_size
                if size > self.media_max_bytes:
                    raise ToolException(
                        f"Media file is too large ({size} bytes; limit {self.media_max_bytes})"
                    )
                if not self.vision_enabled:
                    raise ToolException(
                        f"Cannot read {kind} {path} because the current model does not have "
                        "vision capability enabled. Enable vision in model settings or skip "
                        "this file."
                    )
                encoded = base64.b64encode(target.read_bytes()).decode("ascii")
                label = f"Read {kind} {self._virtual(target)} ({mime_type}, {size} bytes)."
                return [
                    {"type": "text", "text": label},
                    {"type": kind, "base64": encoded, "mime_type": mime_type},
                ]
            try:
                raw = target.read_bytes()
                content = raw.decode("utf-8")
            except UnicodeDecodeError as exc:
                raise ToolException(f"File is not valid UTF-8 text: {path}") from exc
            effective_limit = (
                self.read_default_limit if limit is None else min(limit, self.read_default_limit)
            )
            lines = content.splitlines()
            total_lines = len(lines)
            start = offset
            if effective_limit == 0:
                sliced = []
            else:
                sliced = lines[start : start + effective_limit]
            remaining = max(0, total_lines - (start + len(sliced)))
            output = "\n".join(sliced)
            notes: list[str] = []
            if remaining > 0:
                notes.append(f"{remaining} more lines (use offset/limit to continue)")
            encoded_output = output.encode("utf-8")
            if len(encoded_output) > self.read_max_bytes:
                output = encoded_output[: self.read_max_bytes].decode("utf-8", errors="ignore")
                notes.append(f"truncated to {self.read_max_bytes} bytes")
            if notes:
                output = f"{output}\n\n[read_file: {'; '.join(notes)}]"
            return output

        tools: list[Tool] = [ls, read_file]
        if not read_only:

            @tool
            def write_file(path: str, content: str) -> str:
                """Create or overwrite a UTF-8 text file within the workspace."""
                target = self._resolve(path)
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_text(content, encoding="utf-8")
                note = self._format_paths([target])
                result = f"Wrote {len(content)} characters to {self._virtual(target)}"
                return f"{result}\n{note}" if note else result

            @tool
            def edit_file(
                path: str,
                old_string: str,
                new_string: str,
                replace_all: bool = False,
            ) -> str:
                """Replace an exact string in a file (optionally all occurrences)."""
                if not old_string:
                    raise ToolException("old_string must not be empty")
                target = self._resolve(path)
                if not target.exists() or not target.is_file():
                    raise ToolException(f"File not found: {path}")
                content = target.read_text(encoding="utf-8")
                occurrences = content.count(old_string)
                if occurrences == 0:
                    raise ToolException(f"old_string not found in {path}")
                if occurrences > 1 and not replace_all:
                    raise ToolException(
                        f"old_string occurs {occurrences} times in {path}; "
                        "pass replace_all=True to replace every occurrence"
                    )
                updated = (
                    content.replace(old_string, new_string)
                    if replace_all
                    else content.replace(old_string, new_string, 1)
                )
                target.write_text(updated, encoding="utf-8")
                note = self._format_paths([target])
                result = f"Edited {self._virtual(target)} ({occurrences} replacement(s))"
                return f"{result}\n{note}" if note else result

            @tool
            def delete_file(path: str) -> str:
                """Delete a single regular file within the workspace (directories are refused)."""
                candidate, target = self._check_target(path)
                if candidate.is_symlink():
                    raise ToolException(f"Refusing to delete a symlink: {path}")
                if not target.exists():
                    raise ToolException(f"File not found: {path}")
                if target.is_dir():
                    raise ToolException(
                        f"Refusing to delete a directory: {path} "
                        "(only single files can be deleted; nothing is deleted recursively)"
                    )
                if not target.is_file():
                    raise ToolException(f"Not a regular file: {path}")
                target.unlink()
                return f"Deleted {self._virtual(target)}"

            @tool
            def move_file(source: str, destination: str, overwrite: bool = False) -> str:
                """Move or rename a file within the workspace."""
                src_candidate, src = self._check_target(source)
                dst_candidate, dst = self._check_target(destination)
                if src_candidate.is_symlink():
                    raise ToolException(f"Refusing to move a symlink: {source}")
                if not src.exists():
                    raise ToolException(f"Source not found: {source}")
                if src.is_dir():
                    raise ToolException(
                        f"Source is a directory (only files can be moved): {source}"
                    )
                if not src.is_file():
                    raise ToolException(f"Source is not a regular file: {source}")
                if dst_candidate.is_symlink():
                    raise ToolException(f"Refusing to overwrite a symlink: {destination}")
                if src == dst:
                    raise ToolException("Source and destination are the same path")
                if dst.exists():
                    if dst.is_dir():
                        raise ToolException(f"Destination is a directory: {destination}")
                    if not overwrite:
                        raise ToolException(
                            f"Destination already exists: {destination} "
                            "(pass overwrite=True to replace it)"
                        )
                dst.parent.mkdir(parents=True, exist_ok=True)
                os.replace(src, dst)
                return f"Moved {self._virtual(src)} -> {self._virtual(dst)}"

            @tool
            def apply_patch(patch: str) -> str:
                """Apply a unified diff with add, update, delete and rename support."""
                if not patch.strip():
                    raise ToolException("Patch is empty: nothing to apply")
                planned = self._plan_patch(patch)
                self._commit_planned_patch(planned)
                formatted = self._format_paths(
                    [item.new_path for item in planned if item.new_path is not None]
                )
                result = f"Patched {len(planned)} file(s): " + "; ".join(
                    item.summary for item in planned
                )
                return f"{result}\n{formatted}" if formatted else result

            tools.extend([write_file, edit_file, delete_file, move_file, apply_patch])

        self.tools: tuple[Tool, ...] = tuple(tools)

    def _format_paths(self, paths: Sequence[Path]) -> str | None:
        if not self.format_command:
            return None
        # Formatting failures must not hide the fact that the write succeeded.
        return run_formatter(self.root_path, paths, self.format_command, self.format_timeout)

    def _plan_patch(self, patch: str) -> list[_PlannedFile]:
        planned: list[_PlannedFile] = []
        seen_targets: set[Path] = set()
        for file_patch in _parse_patch(patch):
            old_file: Path | None = None
            new_file: Path | None = None
            if file_patch.old_path is not None:
                old_candidate, old_resolved = self._check_target("/" + file_patch.old_path)
                if old_candidate.is_symlink():
                    raise ToolException(f"Refusing to patch a symlink: /{file_patch.old_path}")
                old_file = old_resolved
                if not old_file.exists() or not old_file.is_file():
                    raise ToolException(f"File not found: /{file_patch.old_path}")
            if file_patch.new_path is not None:
                new_candidate, new_resolved = self._check_target("/" + file_patch.new_path)
                if new_candidate.is_symlink():
                    raise ToolException(f"Refusing to patch a symlink: /{file_patch.new_path}")
                new_file = new_resolved
            if old_file is None and new_file is None:
                raise ToolException("Invalid patch: both paths are /dev/null")
            target_for_seen = new_file or old_file
            if target_for_seen is not None and target_for_seen in seen_targets:
                raise ToolException(f"Duplicate file patch target: /{file_patch.new_path}")
            if target_for_seen is not None:
                seen_targets.add(target_for_seen)

            old_content: bytes | None = None
            if old_file is not None:
                old_content = old_file.read_bytes()
            if file_patch.new_path is None:
                # Delete file.
                assert old_file is not None
                if file_patch.hunks:
                    raise ToolException("Delete patch must not include content hunks")
                planned.append(
                    _PlannedFile(
                        old_path=old_file,
                        new_path=None,
                        old_content=old_content,
                        new_content=None,
                        summary=f"/{file_patch.old_path} (deleted)",
                        virtual=f"/{file_patch.old_path}",
                    )
                )
                continue

            if old_file is None:
                # Add file.
                if new_file is not None and new_file.exists():
                    raise ToolException(f"File already exists: /{file_patch.new_path}")
                original_text = ""
            elif new_file == old_file:
                try:
                    original_text = (old_content or b"").decode("utf-8")
                except UnicodeDecodeError as exc:
                    raise ToolException(
                        f"File is not valid UTF-8 text: /{file_patch.new_path}"
                    ) from exc
            else:
                # Rename: destination must not exist.
                if new_file is not None and new_file.exists():
                    raise ToolException(f"Destination already exists: /{file_patch.new_path}")
                try:
                    original_text = (old_content or b"").decode("utf-8")
                except UnicodeDecodeError as exc:
                    raise ToolException(
                        f"File is not valid UTF-8 text: /{file_patch.old_path}"
                    ) from exc

            virtual = f"/{file_patch.new_path}"
            updated_text = _apply_hunks(original_text, file_patch.hunks, virtual)
            added = sum(1 for hunk in file_patch.hunks for tag, _ in hunk.lines if tag == "+")
            removed = sum(1 for hunk in file_patch.hunks for tag, _ in hunk.lines if tag == "-")
            if old_file is None:
                summary = f"{virtual} (added, {len(file_patch.hunks)} hunk(s))"
            elif new_file != old_file:
                summary = (
                    f"/{file_patch.old_path} -> {virtual} "
                    f"(renamed, +{added} -{removed}, {len(file_patch.hunks)} hunk(s))"
                )
            else:
                summary = f"{virtual} (+{added} -{removed}, {len(file_patch.hunks)} hunk(s))"
            planned.append(
                _PlannedFile(
                    old_path=old_file,
                    new_path=new_file,
                    old_content=old_content,
                    new_content=updated_text.encode("utf-8"),
                    summary=summary,
                    virtual=virtual,
                )
            )
        # Validate destination conflicts between operations before touching disk.
        new_paths = [item.new_path for item in planned if item.new_path is not None]
        if len(new_paths) != len(set(new_paths)):
            raise ToolException("Patch writes the same target file more than once")
        return planned

    def _commit_planned_patch(self, planned: Sequence[_PlannedFile]) -> None:
        written: list[tuple[Path, bytes | None]] = []
        removed: list[tuple[Path, bytes]] = []
        staged: list[tuple[_PlannedFile, Path]] = []
        try:
            # Stage all new content in target directories first.
            for item in planned:
                if item.new_path is None or item.new_content is None:
                    continue
                item.new_path.parent.mkdir(parents=True, exist_ok=True)
                fd, tmp_name = tempfile.mkstemp(
                    dir=str(item.new_path.parent), prefix=".freestudio-patch-", suffix=".tmp"
                )
                tmp_path = Path(tmp_name)
                try:
                    with os.fdopen(fd, "wb") as handle:
                        handle.write(item.new_content)
                except BaseException:
                    tmp_path.unlink(missing_ok=True)
                    raise
                staged.append((item, tmp_path))
            # Snapshot current bytes for rollback.
            for item in planned:
                if item.old_path is not None and item.old_content is not None:
                    if item.new_path is None:
                        removed.append((item.old_path, item.old_content))
                    elif item.new_path != item.old_path:
                        removed.append((item.old_path, item.old_content))
                        written.append((item.new_path, None))
                    else:
                        written.append((item.old_path, item.old_content))
                elif item.new_path is not None:
                    written.append((item.new_path, None))
            for item, tmp_path in staged:
                assert item.new_path is not None
                os.replace(tmp_path, item.new_path)
            for old_path, _old_content in removed:
                if old_path.exists():
                    old_path.unlink()
        except BaseException:
            for _item, tmp_path in staged:
                tmp_path.unlink(missing_ok=True)
            for path, original in reversed(written):
                try:
                    if original is None:
                        path.unlink(missing_ok=True)
                    else:
                        path.write_bytes(original)
                except OSError:
                    pass
            for path, original in removed:
                try:
                    if not path.exists():
                        path.write_bytes(original)
                except OSError:
                    pass
            raise


class FreestudioFileSearchMiddleware(FilesystemFileSearchMiddleware):
    """File search with limit, timeout, hidden and case/literal controls."""

    def __init__(
        self,
        *,
        root_path: str,
        use_ripgrep: bool = True,
        max_file_size_mb: int = 10,
    ) -> None:
        super().__init__(
            root_path=root_path,
            use_ripgrep=use_ripgrep,
            max_file_size_mb=max_file_size_mb,
        )
        self.root_path = Path(root_path).resolve()
        self.use_ripgrep = use_ripgrep
        self.max_file_size_bytes = max_file_size_mb * 1024 * 1024

        @tool
        def glob_search(
            pattern: str,
            path: str = "/",
            limit: int = DEFAULT_SEARCH_LIMIT,
            hidden: bool = False,
            timeout: float = DEFAULT_SEARCH_TIMEOUT,
        ) -> str:
            """Find files matching a glob pattern, sorted by modification time.

            Supports `limit` (default 100), `hidden` files, and a timeout in seconds.
            """
            if limit < 1:
                raise ToolException("limit must be >= 1")
            if timeout <= 0:
                raise ToolException("timeout must be > 0")
            try:
                base_full = self._resolve_path(path)
            except ValueError:
                return "No files found"
            if not base_full.exists() or not base_full.is_dir():
                return "No files found"
            if pattern.startswith("/") or any(part == ".." for part in pattern.split("/")):
                return "No files found"
            deadline = time.monotonic() + min(timeout, 120.0)
            matching: list[tuple[float, str]] = []
            truncated = False
            try:
                iterator = base_full.glob(pattern)
                for match in iterator:
                    if time.monotonic() > deadline:
                        truncated = True
                        break
                    relative_parts = (
                        match.relative_to(base_full).parts if match != base_full else ()
                    )
                    if not hidden and any(part.startswith(".") for part in relative_parts):
                        continue
                    try:
                        if not match.is_file() or not _is_within_root_local(match, self.root_path):
                            continue
                        mtime = match.stat().st_mtime
                        relative = match.relative_to(self.root_path).as_posix()
                    except (OSError, ValueError):
                        continue
                    matching.append((mtime, f"/{relative}"))
                    if len(matching) >= limit:
                        break
            except (ValueError, OSError):
                return "No files found"
            if not matching:
                return "No files found"
            matching.sort(key=lambda item: item[0], reverse=True)
            lines = [item[1] for item in matching[:limit]]
            if truncated:
                lines.append(f"[glob_search: timed out after {timeout:g}s]")
            elif len(matching) >= limit:
                lines.append(f"[glob_search: limited to {limit} results]")
            return "\n".join(lines)

        @tool
        def grep_search(
            pattern: str,
            path: str = "/",
            include: str | None = None,
            output_mode: Literal["files_with_matches", "content", "count"] = "files_with_matches",
            literal: bool = False,
            case_sensitive: bool = True,
            limit: int = DEFAULT_SEARCH_LIMIT,
            timeout: float = DEFAULT_SEARCH_TIMEOUT,
            hidden: bool = False,
        ) -> str:
            """Search file contents with regex or literal matching.

            Supports `files_with_matches`, `content` (file:line:text) and `count`;
            `literal`, `case_sensitive`, `limit`, `timeout` and `hidden` options.
            """
            if limit < 1:
                raise ToolException("limit must be >= 1")
            if timeout <= 0:
                raise ToolException("timeout must be > 0")
            flags = 0 if case_sensitive else re.IGNORECASE
            if literal:
                regex_pattern = re.escape(pattern)
            else:
                regex_pattern = pattern
            try:
                re.compile(regex_pattern, flags)
            except re.error as exc:
                return f"Invalid regex pattern: {exc}"
            if include and not _valid_include(include):
                return "Invalid include pattern"
            results, truncated = self._enhanced_search(
                regex_pattern,
                pattern,
                path,
                include,
                literal=literal,
                case_sensitive=case_sensitive,
                timeout=min(timeout, 120.0),
                hidden=hidden,
                limit=limit,
            )
            if not results:
                return "No matches found"
            output = _format_results(results, output_mode, limit, truncated)
            return output

        self.tools = (glob_search, grep_search)

    def _enhanced_search(
        self,
        regex_pattern: str,
        original: str,
        base_path: str,
        include: str | None,
        *,
        literal: bool,
        case_sensitive: bool,
        timeout: float,
        hidden: bool,
        limit: int,
    ) -> tuple[dict[str, list[tuple[int, str]]], bool]:
        try:
            base_full = self._resolve_path(base_path)
        except ValueError:
            return {}, False
        if self.use_ripgrep and shutil.which("rg") is not None:
            result = self._enhanced_ripgrep(
                regex_pattern if not literal else original,
                base_full,
                include,
                literal=literal,
                case_sensitive=case_sensitive,
                timeout=timeout,
                hidden=hidden,
                limit=limit,
            )
            if result is not None:
                return result
        return self._enhanced_python(
            regex_pattern,
            base_path,
            include,
            case_sensitive=case_sensitive,
            timeout=timeout,
            hidden=hidden,
            limit=limit,
        )

    def _enhanced_ripgrep(
        self,
        pattern: str,
        base_full: Path,
        include: str | None,
        *,
        literal: bool,
        case_sensitive: bool,
        timeout: float,
        hidden: bool,
        limit: int,
    ) -> tuple[dict[str, list[tuple[int, str]]], bool] | None:
        cmd = ["rg", "--json", "--no-config"]
        if hidden:
            cmd.append("--hidden")
        if literal:
            cmd.append("--fixed-strings")
        if not case_sensitive:
            cmd.append("--ignore-case")
        if include:
            cmd.extend(["--glob", include])
        cmd.extend(["--", pattern, str(base_full)])
        try:
            proc = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout, check=False)
        except (OSError, subprocess.TimeoutExpired):
            return None
        if proc.returncode not in (0, 1):
            return None
        results: dict[str, list[tuple[int, str]]] = {}
        count = 0
        for line in proc.stdout.splitlines():
            try:
                entry = json.loads(line)
            except json.JSONDecodeError:
                continue
            if not isinstance(entry, dict) or entry.get("type") != "match":
                continue
            data = entry.get("data")
            if not isinstance(data, dict):
                continue
            raw_path = data.get("path")
            raw_text = isinstance(raw_path, dict) and raw_path.get("text")
            if not isinstance(raw_text, str):
                continue
            file_path = Path(raw_text)
            if not _is_within_root_local(file_path, self.root_path):
                continue
            try:
                if file_path.stat().st_size > self.max_file_size_bytes:
                    continue
                relative = file_path.relative_to(self.root_path).as_posix()
            except (OSError, ValueError):
                continue
            line_number = data.get("line_number")
            lines = data.get("lines")
            line_text = isinstance(lines, dict) and lines.get("text")
            if not isinstance(line_number, int) or not isinstance(line_text, str):
                continue
            results.setdefault(f"/{relative}", []).append((line_number, line_text.rstrip("\n")))
            count += 1
            if count >= limit:
                return results, True
        return results, False

    def _enhanced_python(
        self,
        regex_pattern: str,
        base_path: str,
        include: str | None,
        *,
        case_sensitive: bool,
        timeout: float,
        hidden: bool,
        limit: int,
    ) -> tuple[dict[str, list[tuple[int, str]]], bool]:
        try:
            base_full = self._resolve_path(base_path)
        except ValueError:
            return {}, False
        if not base_full.exists():
            return {}, False
        regex = re.compile(regex_pattern, 0 if case_sensitive else re.IGNORECASE)
        deadline = time.monotonic() + timeout
        results: dict[str, list[tuple[int, str]]] = {}
        count = 0
        if base_full.is_file():
            candidates = [base_full]
        else:
            candidates = []
            for walk_root, dirs, files in os.walk(base_full, followlinks=False):
                if not hidden:
                    dirs[:] = [item for item in dirs if not item.startswith(".")]
                for name in files:
                    if not hidden and name.startswith("."):
                        continue
                    candidates.append(Path(walk_root) / name)
        for file_path in candidates:
            if time.monotonic() > deadline:
                return results, True
            if not _is_within_root_local(file_path, self.root_path):
                continue
            if not file_path.is_file():
                continue
            if include and not _match_include(file_path.name, include):
                continue
            try:
                if file_path.stat().st_size > self.max_file_size_bytes:
                    continue
                content = file_path.read_text(encoding="utf-8")
            except (OSError, UnicodeDecodeError):
                continue
            try:
                relative = file_path.relative_to(self.root_path).as_posix()
            except ValueError:
                continue
            virtual_path = f"/{relative}"
            for line_number, line in enumerate(content.splitlines(), 1):
                if regex.search(line):
                    results.setdefault(virtual_path, []).append((line_number, line))
                    count += 1
                    if count >= limit:
                        return results, True
        return results, False


def _is_within_root_local(candidate: Path, root: Path) -> bool:
    try:
        return candidate.resolve().is_relative_to(root.resolve())
    except (OSError, ValueError):
        return False


def _expand_include(pattern: str) -> list[str] | None:
    if "}" in pattern and "{" not in pattern:
        return None
    expanded: list[str] = []

    def expand(current: str) -> None:
        start = current.find("{")
        if start == -1:
            expanded.append(current)
            return
        end = current.find("}", start)
        if end == -1:
            raise ValueError
        inner = current[start + 1 : end]
        if not inner:
            raise ValueError
        for option in inner.split(","):
            expand(current[:start] + option + current[end + 1 :])

    try:
        expand(pattern)
    except ValueError:
        return None
    return expanded


def _valid_include(pattern: str) -> bool:
    if not pattern or any(char in pattern for char in ("\x00", "\n", "\r")):
        return False
    expanded = _expand_include(pattern)
    if expanded is None:
        return False
    try:
        for item in expanded:
            re.compile(fnmatch.translate(item))
    except re.error:
        return False
    return True


def _match_include(basename: str, pattern: str) -> bool:
    expanded = _expand_include(pattern)
    if not expanded:
        return False
    return any(fnmatch.fnmatch(basename, item) for item in expanded)


def _format_results(
    results: dict[str, list[tuple[int, str]]],
    output_mode: str,
    limit: int,
    truncated: bool,
) -> str:
    lines: list[str] = []
    remaining = limit
    if output_mode == "content":
        for file_path in sorted(results):
            for line_number, line in results[file_path]:
                if remaining <= 0:
                    truncated = True
                    break
                lines.append(f"{file_path}:{line_number}:{line}")
                remaining -= 1
            if remaining <= 0:
                break
    elif output_mode == "count":
        for file_path in sorted(results):
            if remaining <= 0:
                truncated = True
                break
            lines.append(f"{file_path}:{len(results[file_path])}")
            remaining -= 1
    else:
        for file_path in sorted(results):
            if remaining <= 0:
                truncated = True
                break
            lines.append(file_path)
            remaining -= 1
    if truncated:
        lines.append(f"[grep_search: limited to {limit} results]")
    return "\n".join(lines)


def filesystem_middleware_config(agent_config: dict[str, Any]) -> tuple[str | None, float]:
    return _format_config(agent_config)
