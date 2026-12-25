"""Per-install instance identity and local authentication token."""

from __future__ import annotations

import json
import os
import secrets
import tempfile
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

INSTANCE_CONFIG_DIR = ".config/freestudio"
INSTANCE_FILENAME = "instance.json"


class InstanceConfigError(RuntimeError):
    """Raised when instance identity data is corrupt."""


@dataclass(frozen=True)
class InstanceIdentity:
    instance_id: str
    token: str
    created_at: str

    def to_json(self) -> dict[str, str]:
        return {
            "instance_id": self.instance_id,
            "token": self.token,
            "created_at": self.created_at,
        }


def instance_path(home: Path) -> Path:
    return home / INSTANCE_CONFIG_DIR / INSTANCE_FILENAME


def _write_private_json(path: Path, payload: dict[str, str]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(dir=str(path.parent), prefix="instance-", suffix=".tmp")
    tmp_path = Path(tmp_name)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            json.dump(payload, handle, ensure_ascii=False, indent=2)
        os.replace(tmp_path, path)
        os.chmod(path, 0o600)
    except BaseException:
        try:
            tmp_path.unlink()
        except OSError:
            pass
        raise


def load_or_create_instance(home: Path) -> InstanceIdentity:
    path = instance_path(home)
    if path.exists():
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            raise InstanceConfigError(f"无法读取实例配置 {path}: {exc}") from exc
        instance_id = data.get("instance_id")
        token = data.get("token")
        created_at = data.get("created_at")
        if (
            not isinstance(instance_id, str)
            or not instance_id
            or not isinstance(token, str)
            or not token
            or not isinstance(created_at, str)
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
    _write_private_json(path, identity.to_json())
    return identity
