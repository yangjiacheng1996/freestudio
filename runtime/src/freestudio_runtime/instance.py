"""Per-install instance identity and local authentication token.

All freestudio instance information is stored in ~/.freestudio.toml.
"""

from __future__ import annotations

import secrets
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

from .config import (
    DEFAULT_STORAGE_DIRNAME,
    StorageConfigError,
    pointer_path,
    read_config_file,
    write_config_atomic,
)


class InstanceConfigError(RuntimeError):
    """Raised when instance identity data is corrupt."""


@dataclass(frozen=True)
class InstanceIdentity:
    instance_id: str
    token: str
    created_at: str

    def to_fields(self) -> dict[str, str]:
        return {
            "instance_id": self.instance_id,
            "token": self.token,
            "created_at": self.created_at,
        }


def load_or_create_instance(home: Path) -> InstanceIdentity:
    path = pointer_path(home)
    try:
        existing = read_config_file(home) if path.exists() else {}
    except StorageConfigError as exc:
        raise InstanceConfigError(str(exc)) from exc

    has_instance_fields = any(key in existing for key in ("instance_id", "token", "created_at"))
    if has_instance_fields:
        instance_id = existing.get("instance_id")
        token = existing.get("token")
        created_at = existing.get("created_at")
        if (
            not isinstance(instance_id, str)
            or not instance_id
            or not isinstance(token, str)
            or not token
            or not isinstance(created_at, str)
            or not created_at
        ):
            raise InstanceConfigError(f"实例配置缺少必要字段: {path}")
        try:
            uuid.UUID(instance_id)
        except ValueError as exc:
            raise InstanceConfigError(f"实例 UUID 非法: {instance_id!r}") from exc
        return InstanceIdentity(instance_id=instance_id, token=token, created_at=created_at)

    identity = InstanceIdentity(
        instance_id=str(uuid.uuid4()),
        token=secrets.token_urlsafe(32),
        created_at=datetime.now(UTC).isoformat(),
    )
    values: dict[str, str] = {
        key: str(value) for key, value in existing.items() if isinstance(value, str)
    }
    if "storage_dir" not in values:
        values["storage_dir"] = str(home / DEFAULT_STORAGE_DIRNAME)
    values.update(identity.to_fields())
    write_config_atomic(home, values)
    return identity
