from __future__ import annotations

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from freestudio_runtime.app import create_app
from freestudio_runtime.instance import InstanceIdentity, load_or_create_instance


@pytest.fixture()
def runtime_env(tmp_path: Path) -> tuple[TestClient, dict[str, str], InstanceIdentity, Path]:
    home = tmp_path / "home"
    home.mkdir()
    app = create_app(home=home)
    identity = load_or_create_instance(home)
    headers: dict[str, str] = {
        "Authorization": f"Bearer {identity.token}",
        "X-Freestudio-Instance": identity.instance_id,
    }
    with TestClient(app) as client:
        yield client, headers, identity, home
