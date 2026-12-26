"""Local OS clipboard writer for browsers that deny web clipboard permissions.

The runtime is a loopback-only local service. Some embedded browsers (such as
OpenCode's built-in browser) deny both ``navigator.clipboard.writeText`` and
``document.execCommand("copy")``, so the web UI can fall back to this
authenticated loopback endpoint to write plain text to the local clipboard.
"""

from __future__ import annotations

import json
import select
import subprocess
import sys
import threading

_TK_HELPER_SCRIPT = r"""
import json
import select
import sys
import tkinter as tk

root = tk.Tk()
root.withdraw()
while True:
    ready, _, _ = select.select([sys.stdin], [], [], 0.1)
    if ready:
        line = sys.stdin.readline()
        if not line:
            break
        try:
            text = json.loads(line)
            root.clipboard_clear()
            root.clipboard_append(text)
            root.update()
            sys.stdout.write("ok\n")
            sys.stdout.flush()
        except Exception as exc:  # pragma: no cover - defensive
            sys.stdout.write(f"err {exc}\n")
            sys.stdout.flush()
    root.update()
"""


class LocalClipboard:
    """Best-effort native clipboard writer with a persistent Tk owner on Linux."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._process: subprocess.Popen[str] | None = None

    def close(self) -> None:
        with self._lock:
            process = self._process
            self._process = None
        if process is None:
            return
        try:
            if process.stdin is not None:
                process.stdin.close()
        except OSError:
            pass
        try:
            process.terminate()
            process.wait(timeout=1)
        except Exception:  # pragma: no cover - defensive
            try:
                process.kill()
            except Exception:
                pass

    def write_text(self, text: str) -> bool:
        with self._lock:
            if sys.platform.startswith("win"):
                return self._write_windows(text)
            if sys.platform == "darwin":
                return self._write_macos(text)
            return self._write_tk(text)

    @staticmethod
    def _write_macos(text: str) -> bool:
        try:
            subprocess.run(
                ["pbcopy"],
                input=text.encode("utf-8"),
                check=True,
                timeout=2,
            )
            return True
        except (OSError, subprocess.SubprocessError):
            return False

    @staticmethod
    def _write_windows(text: str) -> bool:
        try:
            import ctypes
            from ctypes import wintypes

            cf_unicodetext = 13
            gmem_moveable = 0x0002
            user32 = ctypes.windll.user32  # type: ignore[attr-defined]
            kernel32 = ctypes.windll.kernel32  # type: ignore[attr-defined]
            kernel32.GlobalAlloc.argtypes = [wintypes.UINT, ctypes.c_size_t]
            kernel32.GlobalAlloc.restype = wintypes.HGLOBAL
            kernel32.GlobalLock.argtypes = [wintypes.HGLOBAL]
            kernel32.GlobalLock.restype = ctypes.c_void_p
            kernel32.GlobalUnlock.argtypes = [wintypes.HGLOBAL]
            user32.SetClipboardData.argtypes = [wintypes.UINT, wintypes.HANDLE]
            user32.SetClipboardData.restype = wintypes.HANDLE
            if not user32.OpenClipboard(None):
                return False
            try:
                user32.EmptyClipboard()
                payload = (text + "\0").encode("utf-16-le")
                handle = kernel32.GlobalAlloc(gmem_moveable, len(payload))
                if not handle:
                    return False
                locked = kernel32.GlobalLock(handle)
                if not locked:
                    return False
                try:
                    ctypes.memmove(locked, payload, len(payload))
                finally:
                    kernel32.GlobalUnlock(handle)
                if not user32.SetClipboardData(cf_unicodetext, handle):
                    return False
                return True
            finally:
                user32.CloseClipboard()
        except Exception:
            return False

    def _ensure_tk_process(self) -> subprocess.Popen[str] | None:
        if self._process is not None and self._process.poll() is None:
            return self._process
        try:
            self._process = subprocess.Popen(
                [sys.executable, "-c", _TK_HELPER_SCRIPT],
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL,
                text=True,
                encoding="utf-8",
                bufsize=1,
            )
        except OSError:
            self._process = None
        return self._process

    def _write_tk(self, text: str) -> bool:
        process = self._ensure_tk_process()
        if process is None or process.stdin is None or process.stdout is None:
            return False
        try:
            process.stdin.write(json.dumps(text, ensure_ascii=False) + "\n")
            process.stdin.flush()
            ready, _, _ = select.select([process.stdout], [], [], 2.0)
            if not ready:
                return False
            response = process.stdout.readline().strip()
            return response == "ok"
        except (OSError, ValueError):
            return False
