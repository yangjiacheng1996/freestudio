"""Runtime-managed Electron Chromium helper process."""

from __future__ import annotations

import json
import os
import secrets
import shutil
import subprocess
import threading
import time
import uuid
from pathlib import Path
from typing import Any

import httpx
from freechain.tools import ToolException

from .config import read_config_file


class ElectronBrowserHost:
    """Start and call an Electron Chromium helper without user pairing."""

    def __init__(
        self,
        tmp_dir: Path,
        *,
        electron_bin: str | None = None,
        entry: str | None = None,
        startup_timeout_seconds: float = 20.0,
        config_home: Path | None = None,
    ) -> None:
        self.tmp_dir = tmp_dir
        self.electron_bin = electron_bin or os.environ.get("FREESTUDIO_ELECTRON_BIN")
        if not self.electron_bin and config_home is not None:
            try:
                configured = read_config_file(config_home).get("electron_bin")
                if isinstance(configured, str) and configured.strip():
                    self.electron_bin = configured.strip()
            except Exception:
                pass
        self.entry = entry or os.environ.get("FREESTUDIO_BROWSER_HOST_ENTRY")
        self.startup_timeout_seconds = startup_timeout_seconds
        self._lock = threading.RLock()
        self._process: subprocess.Popen[bytes] | None = None
        self._token = ""
        self._port: int | None = None
        self._ready_path: Path | None = None
        self._log_path: Path | None = None
        self._project_root = Path(__file__).resolve().parents[3]

    def _command(self) -> tuple[str, str]:
        raw_entry = str(self.entry).strip() if self.entry else ""
        entry_flag = raw_entry if raw_entry.startswith("--") else None
        entry: Path | str | None = None
        if entry_flag is None:
            entry = Path(raw_entry).expanduser() if raw_entry else None
            if entry is None:
                entry = self._project_root / "apps/desktop/dist/browser_host_main.js"
        if self.electron_bin:
            binary = Path(self.electron_bin).expanduser()
        else:
            candidates: list[Path] = []
            if os.name == "nt":
                candidates.extend(
                    [
                        self._project_root / "apps/desktop/node_modules/electron/dist/electron.exe",
                        self._project_root / "node_modules/electron/dist/electron.exe",
                        self._project_root / "apps/desktop/node_modules/.bin/electron.cmd",
                        self._project_root / "node_modules/.bin/electron.cmd",
                    ]
                )
            else:
                candidates.extend(
                    [
                        self._project_root / "apps/desktop/node_modules/.bin/electron",
                        self._project_root / "node_modules/.bin/electron",
                    ]
                )
            binary = next((path for path in candidates if path.exists()), None)
            if binary is None:
                discovered = shutil.which("electron")
                binary = Path(discovered) if discovered else None
        entry_ok = True if entry_flag is not None else bool(entry and Path(entry).exists())
        if binary is None or not binary.exists() or not entry_ok:
            raise ToolException(
                "未找到 Electron 浏览器宿主；请先构建 Desktop 或配置 FREESTUDIO_ELECTRON_BIN"
            )
        resolved = binary.resolve()
        dist: Path | None = None
        if resolved.name == "cli.js":
            dist = resolved.parent / "dist"
        elif binary.parent.name == ".bin":
            dist = binary.parent.parent / "electron" / "dist"
        names = ("electron.exe",) if os.name == "nt" else ("electron",)
        if dist is not None and not any((dist / name).exists() for name in names):
            raise ToolException("Electron 二进制未安装；请完成现有 electron 依赖安装后重试")
        return str(binary), str(entry_flag if entry_flag is not None else entry)

    def _stop_locked(self) -> None:
        process = self._process
        self._process = None
        self._port = None
        self._token = ""
        if process is not None and process.poll() is None:
            process.terminate()
            try:
                process.wait(timeout=3)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait(timeout=3)
        if self._ready_path is not None:
            try:
                self._ready_path.unlink()
            except OSError:
                pass
            self._ready_path = None

    def _error_detail(self) -> str:
        if self._log_path is None or not self._log_path.exists():
            return ""
        try:
            detail = self._log_path.read_text(encoding="utf-8", errors="ignore")[-2000:].strip()
        except OSError:
            return ""
        if self._token:
            detail = detail.replace(self._token, "<redacted>")
        return detail

    def ensure_started(self) -> None:
        with self._lock:
            if (
                self._process is not None
                and self._process.poll() is None
                and self._port is not None
            ):
                return
            self._stop_locked()
            binary, entry = self._command()
            self.tmp_dir.mkdir(parents=True, exist_ok=True)
            ready_path = self.tmp_dir / f"electron-browser-host-{uuid.uuid4().hex}.json"
            token = secrets.token_urlsafe(32)
            env = os.environ.copy()
            env.update(
                {
                    "FREESTUDIO_BROWSER_HOST_TOKEN": token,
                    "FREESTUDIO_BROWSER_HOST_READY": str(ready_path),
                }
            )
            log_path = self.tmp_dir / f"electron-browser-host-{uuid.uuid4().hex}.log"
            self._log_path = log_path
            try:
                with log_path.open("wb") as log_handle:
                    process = subprocess.Popen(
                        [binary, entry],
                        cwd=str(self._project_root),
                        env=env,
                        stdin=subprocess.DEVNULL,
                        stdout=log_handle,
                        stderr=log_handle,
                    )
            except OSError as exc:
                raise ToolException(f"无法启动 Electron 浏览器宿主: {type(exc).__name__}") from exc
            self._process = process
            self._token = token
            self._ready_path = ready_path
            deadline = time.monotonic() + self.startup_timeout_seconds
            while time.monotonic() < deadline:
                if ready_path.exists():
                    try:
                        payload = json.loads(ready_path.read_text(encoding="utf-8"))
                        port = int(payload["port"])
                        if port > 0:
                            self._port = port
                            return
                    except (OSError, ValueError, KeyError, TypeError, json.JSONDecodeError):
                        pass
                if process.poll() is not None:
                    detail = self._error_detail()
                    self._stop_locked()
                    message = "Electron 浏览器宿主启动后退出；请检查 Electron 二进制和 sandbox 权限"
                    if detail:
                        message += f"；错误输出：{detail}"
                    raise ToolException(message)
                time.sleep(0.05)
            detail = self._error_detail()
            self._stop_locked()
            message = "Electron 浏览器宿主启动超时；请检查 Electron 安装和 sandbox 权限"
            if detail:
                message += f"；错误输出：{detail}"
            raise ToolException(message)

    def call(self, action: str, params: dict[str, Any], *, session_id: str) -> Any:
        self.ensure_started()
        with self._lock:
            port = self._port
            token = self._token
        if port is None or not token:
            raise ToolException("Electron 浏览器宿主未就绪")
        fallback_params = dict(params)
        fallback_params["sessionId"] = session_id
        try:
            response = httpx.post(
                f"http://127.0.0.1:{port}/command",
                json={"action": action, "params": fallback_params},
                headers={"Authorization": f"Bearer {token}"},
                timeout=90.0,
            )
        except httpx.HTTPError as exc:
            raise ToolException(f"Electron 浏览器宿主请求失败: {type(exc).__name__}") from exc
        try:
            payload = response.json()
        except ValueError as exc:
            raise ToolException("Electron 浏览器宿主返回非法响应") from exc
        if response.status_code >= 400 or not payload.get("ok"):
            message = payload.get("error") or payload.get("message") or "未知错误"
            raise ToolException(f"Electron 浏览器操作失败: {message}")
        return payload.get("result")

    def protected_paths(self) -> tuple[Path, ...]:
        with self._lock:
            paths = tuple(path for path in (self._ready_path, self._log_path) if path is not None)
            return paths

    def close(self) -> None:
        with self._lock:
            self._stop_locked()
