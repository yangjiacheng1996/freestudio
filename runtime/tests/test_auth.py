from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from freestudio_runtime.app import create_app
from freestudio_runtime.instance import load_or_create_instance
from freestudio_runtime.security import INSTANCE_HEADER


def test_ping_public_and_health_requires_auth(runtime_env) -> None:  # type: ignore[no-untyped-def]
    client, headers, identity, _home = runtime_env
    assert client.get("/api/v1/ping").status_code == 200

    missing = client.get("/api/v1/health")
    assert missing.status_code == 401
    assert missing.json()["error"]["code"] == "auth.missing_token"

    wrong_token = client.get(
        "/api/v1/health",
        headers={"Authorization": "Bearer wrong", INSTANCE_HEADER: identity.instance_id},
    )
    assert wrong_token.status_code == 401
    assert wrong_token.json()["error"]["code"] == "auth.invalid_token"

    wrong_instance = client.get(
        "/api/v1/health",
        headers={
            "Authorization": f"Bearer {identity.token}",
            INSTANCE_HEADER: "00000000-0000-0000-0000-000000000000",
        },
    )
    assert wrong_instance.status_code == 403
    assert wrong_instance.json()["error"]["code"] == "auth.instance_mismatch"

    ok = client.get("/api/v1/health", headers=headers)
    assert ok.status_code == 200
    body = ok.json()
    assert body["status"] == "ok"
    assert body["instanceId"] == identity.instance_id
    assert ok.headers[INSTANCE_HEADER] == identity.instance_id


def test_origin_rejection_and_rate_limit(tmp_path: Path) -> None:
    home = tmp_path / "home"
    home.mkdir()
    app = create_app(home=home)
    identity = load_or_create_instance(home)
    with TestClient(app) as client:
        rejected = client.get(
            "/api/v1/ping",
            headers={"Origin": "http://localhost.evil.example"},
        )
        assert rejected.status_code == 403
        assert rejected.json()["error"]["code"] == "auth.origin_rejected"

        bad_headers = {
            "Authorization": "Bearer bad",
            INSTANCE_HEADER: identity.instance_id,
        }
        for _ in range(5):
            assert client.get("/api/v1/health", headers=bad_headers).status_code == 401
        limited = client.get("/api/v1/health", headers=bad_headers)
        assert limited.status_code == 429
        assert limited.json()["error"]["code"] == "auth.rate_limited"


def test_cors_allows_local_and_file_origins(runtime_env) -> None:  # type: ignore[no-untyped-def]
    client, headers, _identity, _home = runtime_env
    preflight = client.options(
        "/api/v1/health",
        headers={
            "Origin": "null",
            "Access-Control-Request-Method": "PUT",
            "Access-Control-Request-Headers": "authorization,x-freestudio-instance",
        },
    )
    assert preflight.status_code == 204
    assert preflight.headers["access-control-allow-origin"] == "null"
    assert "PUT" in preflight.headers["access-control-allow-methods"]
    allowed_headers = preflight.headers["access-control-allow-headers"].lower()
    assert "authorization" in allowed_headers
    assert "x-freestudio-instance" in allowed_headers

    health = client.get(
        "/api/v1/health",
        headers={**headers, "Origin": "http://localhost:5173"},
    )
    assert health.status_code == 200
    assert health.headers["access-control-allow-origin"] == "http://localhost:5173"
    assert health.headers["access-control-expose-headers"] == INSTANCE_HEADER

    rejected = client.get(
        "/api/v1/health",
        headers={**headers, "Origin": "http://localhost.evil.example"},
    )
    assert rejected.status_code == 403
    assert "access-control-allow-origin" not in rejected.headers


def test_storage_endpoint_returns_pointer_and_schema_version(runtime_env) -> None:  # type: ignore[no-untyped-def]
    client, headers, _identity, home = runtime_env
    response = client.get("/api/v1/storage", headers=headers)
    assert response.status_code == 200
    body = response.json()
    assert body["schemaVersion"] == 7
    assert body["storageDir"] == str(home / ".freestudio")
    assert body["pointerFile"] == str(home / ".freestudio.toml")
