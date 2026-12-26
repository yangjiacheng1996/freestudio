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


def test_discover_models_creates_models_from_provider_list(runtime_env, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    import freestudio_runtime.providers as providers_module

    class FakeResponse:
        status_code = 200

        def json(self) -> dict[str, object]:
            return {
                "data": [
                    {
                        "id": "deepseek-chat",
                        "context_length": 65536,
                        "max_output": 8192,
                    },
                    {
                        "id": "deepseek-reasoner",
                        "limit": {"context": 131072, "output": 16384},
                    },
                ]
            }

    class FakeClient:
        def __init__(self, *args, **kwargs):  # type: ignore[no-untyped-def]
            pass

        def __enter__(self):  # type: ignore[no-untyped-def]
            return self

        def __exit__(self, *args):  # type: ignore[no-untyped-def]
            return False

        def get(self, url: str, headers: dict[str, str]):  # type: ignore[no-untyped-def]
            assert url.endswith("/models")
            return FakeResponse()

    monkeypatch.setattr(providers_module.httpx, "Client", FakeClient)
    client, headers, _identity, _home = runtime_env
    provider = client.post(
        "/api/v1/providers",
        headers=headers,
        json={"name": "Local", "base_url": "http://127.0.0.1:11434/v1", "is_local": True},
    ).json()
    discovered = client.post(f"/api/v1/providers/{provider['id']}/models/discover", headers=headers)
    assert discovered.status_code == 200, discovered.text
    models = discovered.json()
    assert [item["model_id"] for item in models] == ["deepseek-chat", "deepseek-reasoner"]
    chat = models[0]
    assert chat["context_length"] == 65536
    assert chat["max_output"] == 8192
    assert chat["capabilities"]["tool_calling"] is True
    reasoner = models[1]
    assert reasoner["context_length"] == 131072
    assert reasoner["capabilities"]["reasoning"] is True
    assert "medium" in reasoner["reasoning_efforts"]
    # Existing models are not duplicated on repeated discovery.
    again = client.post(f"/api/v1/providers/{provider['id']}/models/discover", headers=headers)
    assert len(again.json()) == 2


def test_discover_models_infers_vision_capabilities(runtime_env, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    import freestudio_runtime.providers as providers_module

    class FakeResponse:
        status_code = 200

        def json(self) -> dict[str, object]:
            return {
                "data": [
                    {"id": "MiniMax-M2.5"},
                    {"id": "MiniMax-M3"},
                    {"id": "MiniMax-M3.1-Flash"},
                    {"id": "MiniMax-M4"},
                    {
                        "id": "custom-vision",
                        "architecture": {"modality": "text+image->text"},
                    },
                ]
            }

    class FakeClient:
        def __init__(self, *args, **kwargs):  # type: ignore[no-untyped-def]
            pass

        def __enter__(self):  # type: ignore[no-untyped-def]
            return self

        def __exit__(self, *args):  # type: ignore[no-untyped-def]
            return False

        def get(self, url: str, headers: dict[str, str]):  # type: ignore[no-untyped-def]
            assert url.endswith("/models")
            return FakeResponse()

    monkeypatch.setattr(providers_module.httpx, "Client", FakeClient)
    client, headers, _identity, _home = runtime_env
    provider = client.post(
        "/api/v1/providers",
        headers=headers,
        json={"name": "MiniMax", "base_url": "https://api.minimaxi.com/v1"},
    ).json()
    models = client.post(
        f"/api/v1/providers/{provider['id']}/models/discover", headers=headers
    ).json()
    vision = {item["model_id"]: item["capabilities"]["vision"] for item in models}
    assert vision["MiniMax-M2.5"] is False
    assert vision["MiniMax-M3"] is True
    assert vision["MiniMax-M3.1-Flash"] is True
    assert vision["MiniMax-M4"] is True
    assert vision["custom-vision"] is True


def test_model_test_endpoint_reports_success_and_failure(runtime_env, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    import freestudio_runtime.providers as providers_module

    state = {"status_code": 200, "body": {"choices": [{"message": {"content": "pong"}}]}}

    class FakeResponse:
        def __init__(self) -> None:
            self.status_code = state["status_code"]

        def json(self) -> dict[str, object]:
            return state["body"]  # type: ignore[return-value]

    class FakeClient:
        def __init__(self, *args, **kwargs):  # type: ignore[no-untyped-def]
            pass

        def __enter__(self):  # type: ignore[no-untyped-def]
            return self

        def __exit__(self, *args):  # type: ignore[no-untyped-def]
            return False

        def post(self, url: str, headers: dict[str, str], json: dict[str, object]):  # type: ignore[no-untyped-def]
            assert url.endswith("/chat/completions")
            assert json["model"] == "deepseek-chat"
            assert headers["Authorization"] == "Bearer sk-secret"
            return FakeResponse()

    monkeypatch.setattr(providers_module.httpx, "Client", FakeClient)
    client, headers, _identity, _home = runtime_env
    provider = client.post(
        "/api/v1/providers",
        headers=headers,
        json={
            "name": "DeepSeek",
            "base_url": "https://api.deepseek.com/v1",
            "api_key": "sk-secret",
        },
    ).json()
    model = client.post(
        f"/api/v1/providers/{provider['id']}/models",
        headers=headers,
        json={
            "provider_id": provider["id"],
            "model_id": "deepseek-chat",
            "display_name": "DeepSeek Chat",
            "context_length": 65536,
        },
    ).json()
    tested = client.post(f"/api/v1/models/{model['id']}/test", headers=headers)
    assert tested.status_code == 200, tested.text
    assert tested.json()["ok"] is True
    assert tested.json()["message"] == "模型连接成功"
    assert (
        client.get(f"/api/v1/providers/{provider['id']}", headers=headers).json()[
            "last_test_status"
        ]
        == "ok"
    )

    state["status_code"] = 401
    state["body"] = {"error": {"message": "invalid api key"}}
    failed = client.post(f"/api/v1/models/{model['id']}/test", headers=headers)
    assert failed.status_code == 200
    assert failed.json()["ok"] is False
    assert failed.json()["status_code"] == 401
    assert "invalid api key" in failed.json()["message"]
    assert (
        client.get(f"/api/v1/providers/{provider['id']}", headers=headers).json()[
            "last_test_status"
        ]
        == "failed"
    )
    # Changing credentials clears stale test status.
    patched = client.patch(
        f"/api/v1/providers/{provider['id']}",
        headers=headers,
        json={"api_key": "sk-new-secret"},
    )
    assert patched.json()["last_test_status"] is None
    assert patched.json()["last_test_at"] is None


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

    model_pk = duplicate.json()["id"]
    client.patch(f"/api/v1/models/{model_pk}", headers=headers, json={"enabled": False})
    blocked_agent = client.post(
        "/api/v1/agents",
        headers=headers,
        json={"name": "Blocked Model", "template_id": "code", "model_pk": model_pk},
    )
    assert blocked_agent.status_code == 422
    assert blocked_agent.json()["error"]["message"] == "所选模型不存在或未启用"


def test_discover_models_infers_context_windows_and_updates_legacy_defaults(
    runtime_env, monkeypatch
) -> None:  # type: ignore[no-untyped-def]
    import freestudio_runtime.providers as providers_module

    class FakeResponse:
        status_code = 200

        def json(self) -> dict[str, object]:
            return {
                "data": [
                    {"id": "DeepSeek-Flash"},
                    {"id": "MiniMax-M4"},
                    {"id": "MiniMax-M3"},
                    {"id": "MiniMax-M3.1-Flash"},
                    {"id": "MiniMax-M2.7"},
                    {"id": "MiniMax-M2.5"},
                    {"id": "MiniMax-M2.1"},
                ]
            }

    class FakeClient:
        def __init__(self, *args, **kwargs):  # type: ignore[no-untyped-def]
            pass

        def __enter__(self):  # type: ignore[no-untyped-def]
            return self

        def __exit__(self, *args):  # type: ignore[no-untyped-def]
            return False

        def get(self, url: str, headers: dict[str, str]):  # type: ignore[no-untyped-def]
            assert url.endswith("/models")
            return FakeResponse()

    monkeypatch.setattr(providers_module.httpx, "Client", FakeClient)
    client, headers, _identity, _home = runtime_env
    provider = client.post(
        "/api/v1/providers",
        headers=headers,
        json={"name": "MiniMax", "base_url": "https://api.minimaxi.com/v1"},
    ).json()
    models = client.post(
        f"/api/v1/providers/{provider['id']}/models/discover", headers=headers
    ).json()
    contexts = {item["model_id"]: item["context_length"] for item in models}
    assert contexts["DeepSeek-Flash"] == 1_000_000
    assert contexts["MiniMax-M4"] == 1_000_000
    assert contexts["MiniMax-M3"] == 1_000_000
    assert contexts["MiniMax-M3.1-Flash"] == 1_000_000
    assert contexts["MiniMax-M2.7"] == 204_800
    assert contexts["MiniMax-M2.5"] == 196_608
    assert contexts["MiniMax-M2.1"] == 204_800

    legacy = client.post(
        f"/api/v1/providers/{provider['id']}/models",
        headers=headers,
        json={
            "provider_id": provider["id"],
            "model_id": "legacy-model",
            "display_name": "Legacy",
            "context_length": 32768,
        },
    ).json()
    assert legacy["context_length"] == 32768
    manual = client.post(
        f"/api/v1/providers/{provider['id']}/models",
        headers=headers,
        json={
            "provider_id": provider["id"],
            "model_id": "manual-model",
            "display_name": "Manual",
            "context_length": 64000,
        },
    ).json()

    # Re-discover existing models: only legacy 32K defaults are upgraded, manual values kept.
    class FakeResponse2:
        status_code = 200

        def json(self) -> dict[str, object]:
            return {
                "data": [
                    {"id": "DeepSeek-Flash"},
                    {"id": "MiniMax-M4"},
                    {"id": "MiniMax-M3"},
                    {"id": "MiniMax-M3.1-Flash"},
                    {"id": "MiniMax-M2.7"},
                    {"id": "MiniMax-M2.5"},
                    {"id": "MiniMax-M2.1"},
                    {"id": "legacy-model"},
                    {"id": "manual-model"},
                ]
            }

    monkeypatch.setattr(
        providers_module.httpx,
        "Client",
        type(
            "FakeClient2",
            (FakeClient,),
            {"get": lambda self, url, headers: FakeResponse2()},
        ),
    )
    updated = client.post(
        f"/api/v1/providers/{provider['id']}/models/discover", headers=headers
    ).json()
    by_id = {item["id"]: item for item in updated}
    assert by_id[legacy["id"]]["context_length"] == 1_000_000
    assert by_id[manual["id"]]["context_length"] == 64000
