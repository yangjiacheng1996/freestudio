from __future__ import annotations

import sqlite3


def test_provider_and_model_crud_and_encrypted_credentials(runtime_env) -> None:  # type: ignore[no-untyped-def]
    client, headers, _identity, home = runtime_env
    created = client.post(
        "/api/v1/providers",
        headers=headers,
        json={
            "name": "Local DeepSeek",
            "base_url": "http://127.0.0.1:11434/v1/",
            "api_key": "sk-secret-value",
            "is_local": True,
            "headers": {"X-Test": "ok"},
            "extra_params": {"reasoning": {"effort": "medium"}},
        },
    )
    assert created.status_code == 201
    provider = created.json()
    assert provider["base_url"] == "http://127.0.0.1:11434/v1"
    assert provider["has_credential"] is True
    assert "sk-secret-value" not in str(provider)
    provider_id = provider["id"]

    listed = client.get("/api/v1/providers", headers=headers)
    assert listed.status_code == 200
    assert [item["id"] for item in listed.json()] == [provider_id]

    db_path = home / ".freestudio" / "data" / "freestudio.db"
    conn = sqlite3.connect(db_path)
    row = conn.execute("SELECT ciphertext FROM credentials").fetchone()
    conn.close()
    assert row is not None
    assert b"sk-secret-value" not in bytes(row[0])

    model = client.post(
        f"/api/v1/providers/{provider_id}/models",
        headers=headers,
        json={
            "provider_id": provider_id,
            "model_id": "deepseek-chat",
            "display_name": "DeepSeek Chat",
            "context_length": 128000,
            "max_output": 8192,
            "capabilities": {"tool_calling": True, "streaming": True},
            "reasoning_efforts": ["low", "medium", "high"],
            "default_reasoning_effort": "medium",
            "settings": {"temperature": {"default": 0.7}},
        },
    )
    assert model.status_code == 201
    model_pk = model.json()["id"]
    assert model.json()["reasoning_efforts"] == ["low", "medium", "high"]

    efforts = client.get(f"/api/v1/models/{model_pk}/reasoning-efforts", headers=headers)
    assert efforts.status_code == 200
    assert efforts.json()["preferred_effort"] == "medium"
    assert efforts.json()["model_id"] == "deepseek-chat"

    patched = client.patch(
        f"/api/v1/providers/{provider_id}",
        headers=headers,
        json={"name": "Renamed", "api_key": "sk-new-secret"},
    )
    assert patched.status_code == 200
    assert patched.json()["name"] == "Renamed"
    assert patched.json()["has_credential"] is True
    assert "sk-new-secret" not in str(patched.json())

    model_patch = client.patch(
        f"/api/v1/models/{model_pk}",
        headers=headers,
        json={"display_name": "DeepSeek Chat v2", "enabled": False},
    )
    assert model_patch.status_code == 200
    assert model_patch.json()["display_name"] == "DeepSeek Chat v2"
    assert model_patch.json()["enabled"] is False

    assert client.delete(f"/api/v1/models/{model_pk}", headers=headers).status_code == 204
    assert client.get(f"/api/v1/models/{model_pk}", headers=headers).status_code == 404
    assert client.delete(f"/api/v1/providers/{provider_id}", headers=headers).status_code == 204
    assert client.get("/api/v1/providers", headers=headers).json() == []


def test_provider_validation_errors(runtime_env) -> None:  # type: ignore[no-untyped-def]
    client, headers, _identity, _home = runtime_env
    bad_url = client.post(
        "/api/v1/providers",
        headers=headers,
        json={"name": "Bad", "base_url": "ftp://example.com"},
    )
    assert bad_url.status_code == 422
    assert bad_url.json()["error"]["code"] == "validation"

    created = client.post(
        "/api/v1/providers",
        headers=headers,
        json={"name": "P", "base_url": "https://example.com/v1"},
    ).json()
    duplicate = client.post(
        f"/api/v1/providers/{created['id']}/models",
        headers=headers,
        json={
            "provider_id": created["id"],
            "model_id": "m",
            "display_name": "M",
            "context_length": 1024,
        },
    )
    assert duplicate.status_code == 201
    conflict = client.post(
        f"/api/v1/providers/{created['id']}/models",
        headers=headers,
        json={
            "provider_id": created["id"],
            "model_id": "m",
            "display_name": "M2",
            "context_length": 1024,
        },
    )
    assert conflict.status_code == 409
    assert conflict.json()["error"]["code"] == "conflict"
