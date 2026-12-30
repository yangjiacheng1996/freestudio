from __future__ import annotations

import os
import stat
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from freestudio_runtime.app import create_app
from freestudio_runtime.config import (
    StorageConfigError,
    ensure_storage,
    load_storage_dir,
    pointer_path,
    write_pointer_atomic,
)
from freestudio_runtime.instance import load_or_create_instance


def test_default_storage_pointer_and_layout(tmp_path: Path) -> None:
    home = tmp_path / "home"
    home.mkdir()
    assert load_storage_dir(home) == home / ".freestudio"

    paths = ensure_storage(home)
    assert paths.root == home / ".freestudio"
    assert pointer_path(home).is_file()
    assert "storage_dir" in pointer_path(home).read_text(encoding="utf-8")
    for directory in (
        paths.config,
        paths.agents,
        paths.memory,
        paths.notes,
        paths.data,
        paths.logs,
        paths.cache,
        paths.tmp,
    ):
        assert directory.is_dir()
    assert paths.db_path == paths.data / "freestudio.db"


def test_storage_override_and_corrupt_pointer(tmp_path: Path) -> None:
    home = tmp_path / "home"
    home.mkdir()
    target = tmp_path / "custom-storage"
    paths = ensure_storage(home, override_root=target)
    assert paths.root == target
    assert load_storage_dir(home) == target

    pointer_path(home).write_text("not valid toml = [", encoding="utf-8")
    with pytest.raises(StorageConfigError):
        load_storage_dir(home)


def test_atomic_pointer_write_keeps_content(tmp_path: Path) -> None:
    home = tmp_path / "home"
    home.mkdir()
    target = tmp_path / "my storage"
    write_pointer_atomic(home, target)
    assert load_storage_dir(home) == target


def test_instance_info_lives_in_single_toml(tmp_path: Path) -> None:
    home = tmp_path / "home"
    home.mkdir()
    ensure_storage(home)
    identity = load_or_create_instance(home)

    config_path = pointer_path(home)
    content = config_path.read_text(encoding="utf-8")
    assert identity.instance_id in content
    assert identity.token in content
    if os.name != "nt":
        assert stat.S_IMODE(config_path.stat().st_mode) == 0o600
    assert not (home / ".config" / "freestudio" / "instance.json").exists()

    switched = tmp_path / "switched-storage"
    ensure_storage(home, override_root=switched)
    identity_after = load_or_create_instance(home)
    assert identity_after.instance_id == identity.instance_id
    assert identity_after.token == identity.token
    assert load_storage_dir(home) == switched


def test_directory_listing_reports_empty_and_includes_hidden_directories(tmp_path: Path) -> None:
    home = tmp_path / "home"
    home.mkdir(parents=True)
    app = create_app(home=home)
    identity = load_or_create_instance(home)
    headers = {
        "Authorization": f"Bearer {identity.token}",
        "X-Freestudio-Instance": identity.instance_id,
    }
    empty = tmp_path / "empty"
    empty.mkdir()
    nonempty = tmp_path / "nonempty"
    nonempty.mkdir()
    (nonempty / "file.txt").write_text("x", encoding="utf-8")
    (nonempty / ".hidden").mkdir()
    with TestClient(app) as client:
        empty_response = client.get(
            "/api/v1/fs/directories", headers=headers, params={"path": str(empty)}
        )
        assert empty_response.status_code == 200
        assert empty_response.json()["is_empty"] is True
        nonempty_response = client.get(
            "/api/v1/fs/directories", headers=headers, params={"path": str(nonempty)}
        )
        assert nonempty_response.status_code == 200
        payload = nonempty_response.json()
        assert payload["is_empty"] is False
        assert ".hidden" in {entry["name"] for entry in payload["entries"]}
