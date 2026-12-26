"""Authenticated encryption for provider/API credentials."""

from __future__ import annotations

import base64
import hashlib

from cryptography.fernet import Fernet, InvalidToken


class CredentialError(RuntimeError):
    """Raised when a credential cannot be decrypted."""


class CredentialCipher:
    def __init__(self, instance_token: str) -> None:
        material = f"freestudio-credential-v1:{instance_token}".encode()
        key = base64.urlsafe_b64encode(hashlib.sha256(material).digest())
        self._fernet = Fernet(key)

    def encrypt(self, plaintext: str) -> bytes:
        return self._fernet.encrypt(plaintext.encode("utf-8"))

    def decrypt(self, ciphertext: bytes) -> str:
        try:
            return self._fernet.decrypt(ciphertext).decode("utf-8")
        except (InvalidToken, ValueError) as exc:
            raise CredentialError("凭据解密失败") from exc
