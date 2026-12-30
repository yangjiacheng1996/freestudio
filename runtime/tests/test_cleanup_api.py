from __future__ import annotations

import json
import os
import time
from pathlib import Path

from fastapi.testclient import TestClient

from freestudio_runtime.app import create_app
from freestudio_runtime.instance import load_or_create_instance


def test_cleanup_api_config_run_and_audit(tmp_path: Path) -> None:
    home = tmp_path / "home"
    home.mkdir()
    app = create_app(home=home)
    identity = load_or_create_instance(home)
    headers = {
        "Authorization": f"Bearer {identity.token}",
        "X-Freestudio-Instance": identity.instance_id,
    }
    with TestClient(app) as client:
        response = client.get("/api/v1/storage/cleanup", headers=headers)
        assert response.status_code == 200
        assert response.json()["cacheMaxAgeDays"] == 7

        response = client.patch(
            "/api/v1/storage/cleanup",
            headers=headers,
            json={"enabled": False, "cacheMaxAgeDays": 2},
        )
        assert response.status_code == 200
        assert response.json()["enabled"] is False
        assert response.json()["cacheMaxAgeDays"] == 2
        config_path = home / ".freestudio/config/cleanup.json"
        assert json.loads(config_path.read_text())["cacheMaxAgeDays"] == 2

        response = client.patch(
            "/api/v1/storage/cleanup", headers=headers, json={"cacheMaxAgeDays": 0}
        )
        assert response.status_code == 422

        old_file = home / ".freestudio/cache/old.cache"
        old_file.write_text("old", encoding="utf-8")
        timestamp = time.time() - 40 * 86400
        os.utime(old_file, (timestamp, timestamp))

        response = client.post("/api/v1/storage/cleanup/run", headers=headers, json={})
        assert response.status_code == 409
        assert response.json()["error"]["code"] == "storage.cleanup_confirmation_required"
        response = client.post(
            "/api/v1/storage/cleanup/run", headers=headers, json={"confirmed": True}
        )
        assert response.status_code == 200
        assert response.json()["cacheDeleted"] == 1
        assert response.json()["errors"] == 0
        assert not old_file.exists()

        secret = "sk-abcdefgh12345678"
        (home / ".freestudio/logs/runtime.log").write_text(secret, encoding="utf-8")
        response = client.get("/api/v1/storage/cleanup/audit", headers=headers)
        assert response.status_code == 200
        assert response.json()["findings"] == 1
        assert secret not in response.text
