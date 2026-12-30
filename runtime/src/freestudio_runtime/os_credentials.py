"""Operating-system credential-key storage without adding dependencies."""

from __future__ import annotations

import ctypes
import os
import shutil
import subprocess
import sys
from typing import Any

SERVICE_NAME = "freestudio"
ACCOUNT_NAME = "credential-key"


class OSCredentialError(RuntimeError):
    """The OS credential store is unavailable or cannot complete an operation."""


class OSCredentialStore:
    """Store only the encryption key in the OS security store."""

    @property
    def available(self) -> bool:
        if os.name == "nt" or sys.platform == "darwin":
            return True
        return shutil.which("secret-tool") is not None

    def read_key(self) -> str | None:
        if os.name == "nt":
            return self._windows_read()
        if sys.platform == "darwin":
            return self._macos_read()
        if shutil.which("secret-tool") is None:
            return None
        return self._linux_read()

    def write_key(self, value: str) -> None:
        if os.name == "nt":
            self._windows_write(value)
            return
        if sys.platform == "darwin":
            self._macos_write(value)
            return
        if shutil.which("secret-tool") is None:
            raise OSCredentialError("Secret Service is unavailable")
        self._linux_write(value)

    def _linux_read(self) -> str | None:
        try:
            result = subprocess.run(
                [
                    "secret-tool",
                    "lookup",
                    "service",
                    SERVICE_NAME,
                    "account",
                    ACCOUNT_NAME,
                ],
                capture_output=True,
                text=True,
                timeout=10,
                check=False,
            )
        except (OSError, subprocess.SubprocessError) as exc:
            raise OSCredentialError("无法读取 Secret Service") from exc
        if result.returncode != 0:
            return None
        return result.stdout.strip() or None

    def _linux_write(self, value: str) -> None:
        try:
            result = subprocess.run(
                [
                    "secret-tool",
                    "store",
                    "--label",
                    "freestudio credential key",
                    "service",
                    SERVICE_NAME,
                    "account",
                    ACCOUNT_NAME,
                ],
                input=value,
                capture_output=True,
                text=True,
                timeout=10,
                check=False,
            )
        except (OSError, subprocess.SubprocessError) as exc:
            raise OSCredentialError("无法写入 Secret Service") from exc
        if result.returncode != 0:
            raise OSCredentialError("Secret Service 写入失败")

    def _macos_read(self) -> str | None:
        security = shutil.which("security")
        if security is None:
            return None
        try:
            result = subprocess.run(
                [
                    security,
                    "find-generic-password",
                    "-a",
                    ACCOUNT_NAME,
                    "-s",
                    SERVICE_NAME,
                    "-w",
                ],
                capture_output=True,
                text=True,
                timeout=10,
                check=False,
            )
        except (OSError, subprocess.SubprocessError) as exc:
            raise OSCredentialError("无法读取 macOS Keychain") from exc
        if result.returncode != 0:
            return None
        return result.stdout.strip() or None

    def _macos_write(self, value: str) -> None:
        security = shutil.which("security")
        if security is None:
            raise OSCredentialError("macOS Keychain is unavailable")
        try:
            result = subprocess.run(
                [
                    security,
                    "add-generic-password",
                    "-a",
                    ACCOUNT_NAME,
                    "-s",
                    SERVICE_NAME,
                    "-w",
                    value,
                    "-U",
                ],
                capture_output=True,
                text=True,
                timeout=10,
                check=False,
            )
        except (OSError, subprocess.SubprocessError) as exc:
            raise OSCredentialError("无法写入 macOS Keychain") from exc
        if result.returncode != 0:
            raise OSCredentialError("macOS Keychain 写入失败")

    @staticmethod
    def _windows_api() -> tuple[Any, Any, Any, Any]:
        if os.name != "nt":
            raise OSCredentialError("Windows Credential Manager is unavailable")
        advapi = ctypes.WinDLL("advapi32", use_last_error=True)

        class FILETIME(ctypes.Structure):
            _fields_ = [("low", ctypes.c_uint32), ("high", ctypes.c_uint32)]

        class CREDENTIALW(ctypes.Structure):
            _fields_ = [
                ("Flags", ctypes.c_uint32),
                ("Type", ctypes.c_uint32),
                ("TargetName", ctypes.c_wchar_p),
                ("Comment", ctypes.c_wchar_p),
                ("LastWritten", FILETIME),
                ("CredentialBlobSize", ctypes.c_uint32),
                ("CredentialBlob", ctypes.c_void_p),
                ("Persist", ctypes.c_uint32),
                ("AttributeCount", ctypes.c_uint32),
                ("Attributes", ctypes.c_void_p),
                ("TargetAlias", ctypes.c_wchar_p),
                ("UserName", ctypes.c_wchar_p),
            ]

        advapi.CredReadW.argtypes = [
            ctypes.c_wchar_p,
            ctypes.c_uint32,
            ctypes.POINTER(ctypes.POINTER(CREDENTIALW)),
        ]
        advapi.CredReadW.restype = ctypes.c_int
        advapi.CredCreateW.argtypes = [ctypes.POINTER(CREDENTIALW), ctypes.c_uint32]
        advapi.CredCreateW.restype = ctypes.c_int
        advapi.CredFree.argtypes = [ctypes.c_void_p]
        advapi.CredFree.restype = None
        return advapi, CREDENTIALW, FILETIME, ctypes

    def _windows_read(self) -> str | None:
        advapi, credential_type, _filetime, _ct = self._windows_api()
        credential = ctypes.POINTER(credential_type)()
        target = f"{SERVICE_NAME}:{ACCOUNT_NAME}"
        try:
            if not advapi.CredReadW(target, 1, ctypes.byref(credential)):
                error = ctypes.get_last_error()
                if error == 1202:
                    return None
                raise OSCredentialError(f"Windows Credential Manager 读取失败 ({error})")
            item = credential.contents
            value = _ct.string_at(item.CredentialBlob, item.CredentialBlobSize).decode("utf-8")
            return value or None
        except (UnicodeDecodeError, ValueError) as exc:
            raise OSCredentialError("Windows Credential Manager 数据非法") from exc
        finally:
            if credential:
                advapi.CredFree(credential)

    def _windows_write(self, value: str) -> None:
        advapi, credential_type, _filetime, _ct = self._windows_api()
        target = f"{SERVICE_NAME}:{ACCOUNT_NAME}"
        data = value.encode("utf-8")
        blob = _ct.create_string_buffer(data)
        credential = credential_type()
        credential.Type = 1
        credential.TargetName = target
        credential.CredentialBlobSize = len(data)
        credential.CredentialBlob = _ct.cast(blob, _ct.c_void_p)
        credential.Persist = 2
        credential.UserName = ACCOUNT_NAME
        if not advapi.CredCreateW(ctypes.byref(credential), 0):
            error = ctypes.get_last_error()
            raise OSCredentialError(f"Windows Credential Manager 写入失败 ({error})")


__all__ = ["OSCredentialError", "OSCredentialStore"]
