"""Workspace-scoped shell middleware with workdir, output capture and background lifecycle."""

from __future__ import annotations

import atexit
import json
import os
import signal
import subprocess
import threading
import time
import uuid
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from freechain.agents.middleware import ShellToolMiddleware
from freechain.messages import ToolMessage
from freechain.tools import Tool, ToolException, ToolRuntime, tool

DEFAULT_MAX_INLINE_OUTPUT = 30_000
DEFAULT_FOREGROUND_TIMEOUT = 120.0
DEFAULT_BACKGROUND_TIMEOUT = 600.0

_ACTIVE_PROCESSES_LOCK = threading.Lock()
_ACTIVE_PROCESSES: dict[str, subprocess.Popen[Any]] = {}


def _terminate_process(proc: subprocess.Popen[Any], *, force: bool = False) -> None:
    if proc.poll() is not None:
        return
    try:
        if os.name != "nt":
            os.killpg(proc.pid, signal.SIGKILL if force else signal.SIGTERM)
        elif force:
            proc.kill()
        else:
            proc.terminate()
    except (OSError, ProcessLookupError):
        try:
            proc.kill()
        except OSError:
            pass


def _terminate_all_active() -> None:
    with _ACTIVE_PROCESSES_LOCK:
        processes = list(_ACTIVE_PROCESSES.values())
        _ACTIVE_PROCESSES.clear()
    for proc in processes:
        _terminate_process(proc)


atexit.register(_terminate_all_active)


def _now() -> str:
    return datetime.now(UTC).isoformat()


class WorkspaceShellToolMiddleware(ShellToolMiddleware):
    """Run shell tools inside the workspace with optional workdir and output files."""

    def __init__(
        self,
        workspace: Path,
        *,
        output_dir: Path | None = None,
        background_state_dir: Path | None = None,
        session_id: str | None = None,
        max_inline_chars: int = DEFAULT_MAX_INLINE_OUTPUT,
        timeout: float = DEFAULT_FOREGROUND_TIMEOUT,
        background_timeout: float = DEFAULT_BACKGROUND_TIMEOUT,
        max_background: int = 16,
    ) -> None:
        self.workspace = workspace.resolve()
        self.output_dir = output_dir.resolve() if output_dir is not None else None
        self.background_state_dir = (
            background_state_dir.resolve() if background_state_dir is not None else None
        )
        self.session_id = session_id
        self.max_inline_chars = max(256, int(max_inline_chars))
        self._background_ids: set[str] = set()
        self._background_processes: dict[str, subprocess.Popen[Any]] = {}
        super().__init__(
            timeout=timeout,
            background_timeout=background_timeout,
            max_background=max_background,
        )

        @tool
        def run_command(
            command: str,
            timeout: float | None = None,
            workdir: str | None = None,
        ) -> str:
            """Run a short shell command in the workspace and block until it finishes.

            `workdir` must stay inside the workspace (default: workspace root).
            Large output is truncated inline and the full output saved to a file.
            """
            effective_timeout = self.timeout if timeout is None else float(timeout)
            resolved_workdir = self._resolve_workdir(workdir)
            output = self._run_shell(command, effective_timeout, resolved_workdir)
            return self._store_and_format(output, "fg")

        @tool
        def run_background_command(
            command: str,
            runtime: ToolRuntime,
            timeout: float | None = None,
            workdir: str | None = None,
        ) -> ToolMessage:
            """Start a long shell command in the background; returns immediately.

            `workdir` must stay inside the workspace. Background commands are
            process-local and are not automatically resumed after a runtime restart.
            """
            effective_timeout = self.background_timeout if timeout is None else float(timeout)
            resolved_workdir = self._resolve_workdir(workdir)
            return self._start_background(command, effective_timeout, resolved_workdir, runtime)

        @tool
        def wait_background_command(
            command_id: str | None = None,
            timeout: float = 60.0,
            command: str | None = None,
        ) -> str:
            """Block until a background command finishes and return its output."""
            return self._wait(command_id, timeout, command)

        self.tools: tuple[Tool, ...] = (
            run_command,
            run_background_command,
            wait_background_command,
        )

    @property
    def active_command_ids(self) -> set[str]:
        return set(self._background_ids)

    def reconcile_stale_background_commands(self) -> list[dict[str, Any]]:
        """Mark background commands left 'running' by a previous runtime process."""
        if self.background_state_dir is None or not self.background_state_dir.is_dir():
            return []
        with _ACTIVE_PROCESSES_LOCK:
            still_active = set(_ACTIVE_PROCESSES)
        stale: list[dict[str, Any]] = []
        for path in sorted(self.background_state_dir.glob("*.json")):
            try:
                data = json.loads(path.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError):
                continue
            if not isinstance(data, dict) or data.get("status") != "running":
                continue
            command_id = str(data.get("command_id") or path.stem)
            if command_id in still_active:
                continue
            data["status"] = "interrupted"
            data["finished_at"] = _now()
            data["error"] = "runtime restarted before the background command finished"
            try:
                self._write_state(path, data)
            except OSError:
                continue
            stale.append(data)
        return stale

    def _write_state(self, path: Path, data: dict[str, Any]) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(path.suffix + ".tmp")
        tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
        os.replace(tmp, path)

    def _update_state(self, command_id: str, **changes: Any) -> None:
        if self.background_state_dir is None:
            return
        path = self.background_state_dir / f"{command_id}.json"
        try:
            data = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
            if not isinstance(data, dict):
                data = {}
            data["command_id"] = command_id
            data.update(changes)
            self._write_state(path, data)
        except (OSError, json.JSONDecodeError):
            pass

    def _resolve_workdir(self, workdir: str | None) -> Path:
        if workdir is None or not str(workdir).strip():
            return self.workspace
        raw = str(workdir).strip()
        if raw.startswith("~") or ".." in Path(raw).parts:
            raise ToolException("workdir must stay inside the workspace")
        candidate = Path(raw)
        if not candidate.is_absolute():
            candidate = self.workspace / raw.lstrip("/")
        resolved = candidate.resolve()
        try:
            resolved.relative_to(self.workspace)
        except ValueError as exc:
            raise ToolException(f"workdir is outside the workspace: {workdir}") from exc
        if not resolved.exists():
            raise ToolException(f"workdir does not exist: {workdir}")
        if not resolved.is_dir():
            raise ToolException(f"workdir is not a directory: {workdir}")
        return resolved

    def _run_shell(self, command: str, timeout: float, workdir: Path) -> str:
        if timeout <= 0:
            raise ToolException("timeout must be > 0")
        try:
            proc = subprocess.run(
                command,
                shell=True,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=timeout,
                check=False,
                cwd=str(workdir),
            )
        except subprocess.TimeoutExpired as exc:
            raw_stdout = exc.stdout or ""
            raw_stderr = exc.stderr or ""
            partial_out = (
                raw_stdout.decode("utf-8", errors="replace")
                if isinstance(raw_stdout, bytes)
                else raw_stdout
            )
            partial_err = (
                raw_stderr.decode("utf-8", errors="replace")
                if isinstance(raw_stderr, bytes)
                else raw_stderr
            )
            note = f"[process timed out after {timeout}s and was killed]"
            return f"{partial_out}{partial_err}\n{note}".strip()
        except OSError as exc:
            raise ToolException(f"failed to execute command: {type(exc).__name__}: {exc}") from exc
        text = (proc.stdout or "") + (proc.stderr or "")
        if proc.returncode != 0:
            text = f"{text}\n[exit code {proc.returncode}]".strip()
        return text or "(no output)"

    def _execute(self, command: str, timeout: float, workdir: Path | None = None) -> str:
        """Backward-compatible helper used by tests and parent internals."""
        return self._run_shell(command, timeout, workdir or self.workspace)

    def _store_and_format(self, output: str, prefix: str) -> str:
        if len(output) <= self.max_inline_chars:
            return output
        tail = output[-1200:]
        head = output[: self.max_inline_chars - len(tail)]
        inline = (
            f"{head}\n\n[output truncated: {len(output)} characters total; showing head and tail"
            f"{'; full output saved to file' if self.output_dir else ''}]\n{tail}"
        )
        if self.output_dir is not None:
            try:
                self.output_dir.mkdir(parents=True, exist_ok=True)
                filename = f"{prefix}-{int(time.time() * 1000)}-{uuid.uuid4().hex[:8]}.txt"
                target = (self.output_dir / filename).resolve()
                target.relative_to(self.output_dir.resolve())
                target.write_text(output, encoding="utf-8")
                inline += f"\n[full output: {target}]"
            except OSError:
                pass
        return inline

    def _save_full_output(self, command_id: str, output: str) -> str | None:
        if self.output_dir is None:
            return None
        try:
            self.output_dir.mkdir(parents=True, exist_ok=True)
            target = (self.output_dir / f"{command_id}.txt").resolve()
            target.relative_to(self.output_dir.resolve())
            target.write_text(output, encoding="utf-8")
            return str(target)
        except OSError:
            return None

    def _start_background(
        self,
        command: str,
        timeout: float,
        workdir: Path,
        runtime: ToolRuntime,
    ) -> ToolMessage:
        if timeout <= 0:
            raise ToolException("timeout must be > 0")
        with self._lock:
            active = [entry for entry in self._background if not entry.injected]
            if len(active) >= self.max_background:
                raise ToolException(
                    f"too many background commands running (max {self.max_background})"
                )
            command_id = f"bg_{uuid.uuid4().hex[:12]}"
            placeholder = ToolMessage(
                content=(
                    f"Background command started (id={command_id}). "
                    "Use wait_background_command to block on it, or wait for the "
                    "result to be inserted automatically."
                ),
                tool_call_id=runtime.tool_call_id or "",
                id=command_id,
            )
            from freechain.agents.middleware.shell import _BackgroundCommand

            entry = _BackgroundCommand(
                command_id=command_id,
                command=command,
                placeholder=placeholder,
            )
            self._background.append(entry)
            self._background_ids.add(command_id)
            try:
                kwargs: dict[str, Any] = {}
                if os.name == "nt":
                    kwargs["creationflags"] = getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
                else:
                    kwargs["start_new_session"] = True
                proc = subprocess.Popen(
                    command,
                    shell=True,
                    stdout=subprocess.PIPE,
                    stderr=subprocess.PIPE,
                    text=True,
                    encoding="utf-8",
                    errors="replace",
                    cwd=str(workdir),
                    **kwargs,
                )
            except OSError as exc:
                self._background_ids.discard(command_id)
                raise ToolException(
                    f"failed to start background command: {type(exc).__name__}: {exc}"
                ) from exc
            self._background_processes[command_id] = proc
            with _ACTIVE_PROCESSES_LOCK:
                _ACTIVE_PROCESSES[command_id] = proc
            self._update_state(
                command_id,
                command=command,
                workdir=str(workdir),
                pid=proc.pid,
                status="running",
                started_at=_now(),
                session_id=self.session_id,
            )

        def worker() -> None:
            status = "completed"
            timed_out = False
            try:
                stdout, stderr = proc.communicate(timeout=timeout)
                output = (stdout or "") + (stderr or "")
                if proc.returncode not in (0, None):
                    output = f"{output}\n[exit code {proc.returncode}]".strip()
            except subprocess.TimeoutExpired:
                timed_out = True
                _terminate_process(proc, force=True)
                try:
                    stdout, stderr = proc.communicate(timeout=5)
                except Exception:
                    stdout, stderr = "", ""
                output = (
                    f"{stdout or ''}{stderr or ''}\n"
                    f"[process timed out after {timeout}s and was killed]"
                ).strip()
                status = "timeout"
            except Exception as exc:  # noqa: BLE001
                status = "failed"
                output = f"[background command failed: {type(exc).__name__}: {exc}]"
            finally:
                with self._lock:
                    self._background_ids.discard(entry.command_id)
                    self._background_processes.pop(entry.command_id, None)
                with _ACTIVE_PROCESSES_LOCK:
                    _ACTIVE_PROCESSES.pop(entry.command_id, None)
            output = output or "(no output)"
            output_path = self._save_full_output(entry.command_id, output)
            entry.output = self._store_and_format(output, entry.command_id)
            entry.done = True
            self._update_state(
                entry.command_id,
                status=status,
                finished_at=_now(),
                exit_code=None if timed_out else proc.returncode,
                output_file=output_path,
            )

        entry.thread = threading.Thread(target=worker, daemon=True)
        entry.thread.start()
        return placeholder

    def _wait(self, command_id: str | None, timeout: float, command: str | None = None) -> str:
        with self._lock:
            if command_id is not None:
                entry = next(
                    (item for item in self._background if item.command_id == command_id),
                    None,
                )
                label = repr(command_id)
            elif command is not None:
                entry = next(
                    (item for item in self._background if item.command.startswith(command)),
                    None,
                )
                label = repr(command)
            else:
                entry = None
                label = "(none provided)"
        if entry is None:
            known = ", ".join(item.command_id for item in self._background) or "(none)"
            raise ToolException(f"unknown background command {label}; known: {known}")
        if timeout > 0:
            entry.thread.join(timeout)
        if entry.done:
            return entry.output or "(no output)"
        return f"Command {entry.command_id} is still running after {timeout}s."
