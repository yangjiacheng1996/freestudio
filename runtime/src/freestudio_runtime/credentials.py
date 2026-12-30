"""Authenticated encryption for provider/API credentials with OS-key priority."""

from __future__ import annotations

import base64
import hashlib

from cryptography.fernet import Fernet, InvalidToken

from .os_credentials import OSCredentialError, OSCredentialStore


class CredentialError(RuntimeError):
    """Raised when a credential cannot be decrypted."""


def _legacy_fernet(instance_token: str) -> Fernet:
    material = f"freestudio-credential-v1:{instance_token}".encode()
    key = base64.urlsafe_b64encode(hashlib.sha256(material).digest())
    return Fernet(key)


class CredentialCipher:
    """Encrypt with an OS-held key, while retaining legacy ciphertext compatibility."""

    def __init__(self, instance_token: str, *, store: OSCredentialStore | None = None) -> None:
        self._legacy = _legacy_fernet(instance_token)
        self._fernet = self._legacy
        self.storage_mode = "local"
        self.warning = "系统安全存储不可用，已使用本地加密存储；请在 keychain 可用后迁移凭据。"
        backend = store or OSCredentialStore()
        if not backend.available:
            return
        try:
            key = backend.read_key()
            if key is None:
                key = Fernet.generate_key().decode("ascii")
                backend.write_key(key)
            self._fernet = Fernet(key.encode("ascii"))
            self.storage_mode = "os"
            self.warning = None
        except OSCredentialError as exc:
            self.warning = f"系统安全存储不可用 ({type(exc).__name__})，已使用本地加密存储。"
        except (ValueError, UnicodeError) as exc:
            raise CredentialError("OS credential key 非法，请检查 keychain") from exc

    def encrypt(self, plaintext: str) -> bytes:
        return self._fernet.encrypt(plaintext.encode("utf-8"))

    def decrypt(self, ciphertext: bytes) -> str:
        try:
            return self._fernet.decrypt(ciphertext).decode("utf-8")
        except (InvalidToken, ValueError, UnicodeDecodeError) as exc:
            if self._fernet is self._legacy:
                raise CredentialError("凭据解密失败") from exc
            try:
                return self._legacy.decrypt(ciphertext).decode("utf-8")
            except (InvalidToken, ValueError, UnicodeDecodeError) as legacy_exc:
                raise CredentialError("凭据解密失败") from legacy_exc

    def is_legacy_ciphertext(self, ciphertext: bytes) -> bool:
        if self.storage_mode == "local":
            return False
        try:
            self._fernet.decrypt(ciphertext)
            return False
        except (InvalidToken, ValueError):
            return True
