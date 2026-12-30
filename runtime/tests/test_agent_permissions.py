from __future__ import annotations

import json
from pathlib import Path

from fastapi.testclient import TestClient

from freestudio_runtime.app import create_app
from freestudio_runtime.instance import load_or_create_instance


def test_new_agent_defaults_to_standard_even_with_strict_template(tmp_path: Path) -> None:
    home = tmp_path / "home"
    home.mkdir(parents=True)
    app = create_app(home=home)
    identity = load_or_create_instance(home)
    headers = {
        "Authorization": f"Bearer {identity.token}",
        "X-Freestudio-Instance": identity.instance_id,
    }
    with TestClient(app) as client:
        provider = client.post(
            "/api/v1/providers",
            headers=headers,
            json={
                "name": "Permission test",
                "base_url": "http://127.0.0.1:9999/v1",
                "is_local": True,
            },
        ).json()
        model = client.post(
            f"/api/v1/providers/{provider['id']}/models",
            headers=headers,
            json={
                "provider_id": provider["id"],
                "model_id": "permission-test-model",
                "display_name": "Permission test model",
                "context_length": 32768,
            },
        ).json()
        with app.state.db.connection() as conn:
            row = conn.execute("SELECT config_json FROM agent_templates WHERE id='code'").fetchone()
            config = json.loads(row["config_json"])
            config["permission"] = {"preset": "strict", "rules": []}
            conn.execute(
                "UPDATE agent_templates SET config_json=? WHERE id='code'",
                (json.dumps(config, ensure_ascii=False),),
            )
            conn.commit()
        agent = client.post(
            "/api/v1/agents",
            headers=headers,
            json={"name": "Standard default", "template_id": "code", "model_pk": model["id"]},
        ).json()
        permissions = client.get(
            f"/api/v1/agents/{agent['id']}/tool-permissions", headers=headers
        ).json()
        assert permissions["preset"] == "standard"
        assert permissions["rules"] == []
