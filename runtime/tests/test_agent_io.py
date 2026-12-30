from __future__ import annotations

import base64
import io
import json
import sqlite3
import zipfile
from pathlib import Path

from fastapi.testclient import TestClient
from freechain.chat_models import FakeChatModel
from freechain.messages import AIMessage

from freestudio_runtime.app import create_app
from freestudio_runtime.instance import load_or_create_instance


def _setup_runtime(tmp_path: Path):
    home = tmp_path / "home"
    home.mkdir(parents=True)
    app = create_app(home=home)
    identity = load_or_create_instance(home)
    headers = {
        "Authorization": f"Bearer {identity.token}",
        "X-Freestudio-Instance": identity.instance_id,
    }
    return app, headers, home


def _create_model(client: TestClient, headers: dict[str, str]) -> str:
    provider = client.post(
        "/api/v1/providers",
        headers=headers,
        json={"name": "Demo", "base_url": "http://127.0.0.1:9999/v1", "is_local": True},
    ).json()
    model = client.post(
        f"/api/v1/providers/{provider['id']}/models",
        headers=headers,
        json={
            "provider_id": provider["id"],
            "model_id": "demo-model",
            "display_name": "Demo Model",
            "context_length": 32768,
        },
    ).json()
    return str(model["id"])


def _create_agent(client: TestClient, headers: dict[str, str], model_pk: str) -> tuple[dict, dict]:
    agent = client.post(
        "/api/v1/agents",
        headers=headers,
        json={"name": "IO Agent", "template_id": "code", "model_pk": model_pk},
    ).json()
    session = client.post(
        f"/api/v1/agents/{agent['id']}/sessions",
        headers=headers,
        json={"title": "IO session"},
    ).json()
    return agent, session


def _export(client: TestClient, headers: dict[str, str], agent_id: str) -> dict:
    response = client.post(f"/api/v1/agents/{agent_id}/export", headers=headers)
    assert response.status_code == 200, response.text
    return response.json()


def _import(client: TestClient, headers: dict[str, str], package: dict):
    return client.post(
        "/api/v1/agents/import",
        headers=headers,
        json={"package_base64": package["package_base64"]},
    )


def _zip_bytes(package: dict) -> bytes:
    return base64.b64decode(package["package_base64"])


def test_definition_package_roundtrip_and_conflicts(tmp_path: Path) -> None:
    app, headers, home = _setup_runtime(tmp_path / "source")
    with TestClient(app) as client:
        model_pk = _create_model(client, headers)
        agent, _session = _create_agent(client, headers, model_pk)
        agent_dir = home / ".freestudio" / "agents" / agent["id"]
        (agent_dir / "skills" / "demo").mkdir(parents=True)
        (agent_dir / "skills" / "demo" / "SKILL.md").write_text(
            "---\nname: demo\ndescription: demo skill\n---\nDemo body", encoding="utf-8"
        )
        (agent_dir / "tools" / "demo.py").write_text(
            "from freechain.tools import tool\n\n"
            "@tool\ndef demo(text: str) -> str:\n    return text\n",
            encoding="utf-8",
        )
        package = _export(client, headers, agent["id"])
        check = client.post(
            "/api/v1/agents/import/check",
            headers=headers,
            json={"package_base64": package["package_base64"]},
        )
        assert check.status_code == 200, check.text
        assert check.json()["conflictAgentId"] == agent["id"]
        assert check.json()["conflictAgentName"] == "IO Agent"
        assert package["manifest"]["schemaVersion"] == 7
        assert package["manifest"]["includesSqlite"] is True
        with zipfile.ZipFile(io.BytesIO(_zip_bytes(package))) as archive:
            names = set(archive.namelist())
            assert "agent/agent.json" in names
            assert "agent/skills/demo/SKILL.md" in names
            assert "agent/tools/demo.py" in names
            assert "data/agent.sqlite3" in names
            mcp = json.loads(archive.read("agent/mcp.json"))
            assert all(
                "env" not in server and "headers" not in server
                for server in mcp["mcpServers"].values()
            )

        other_app, other_headers, _ = _setup_runtime(tmp_path / "target")
        with TestClient(other_app) as other_client:
            imported = _import(other_client, other_headers, package)
            assert imported.status_code == 201, imported.text
            body = imported.json()
            assert body["agent"]["id"] != agent["id"]
            assert body["id_mapping"]["agent"][agent["id"]] == body["agent"]["id"]
            new_dir = other_app.state.storage_paths.agents / body["agent"]["id"]
            assert (new_dir / "default_workspace").is_dir()
            assert (new_dir / "mcp.json").is_file()
            duplicate = _import(other_client, other_headers, package)
            assert duplicate.status_code == 409
            assert "改名" in duplicate.json()["error"]["hint"]

        (agent_dir / "tools" / "secret.py").write_text(
            "API_KEY = 'sk-abcdefgh123456'\n", encoding="utf-8"
        )
        rejected = client.post(
            f"/api/v1/agents/{agent['id']}/export",
            headers=headers,
        )
        assert rejected.status_code == 422
        assert rejected.json()["error"]["code"] == "storage.export_sensitive_data"


def test_complete_sqlite_package_roundtrip_and_safe_paths(tmp_path: Path) -> None:
    app, headers, home = _setup_runtime(tmp_path / "source")
    with TestClient(app) as client:
        model_pk = _create_model(client, headers)
        agent, session = _create_agent(client, headers, model_pk)
        fake_model = FakeChatModel([AIMessage(content="hello from agent")])
        app.state.runner.model_factory = lambda _config, _provider, _model: fake_model
        response = client.post(
            f"/api/v1/sessions/{session['id']}/prompt",
            headers=headers,
            json={"content": "hello"},
        )
        assert response.status_code == 200, response.text
        (
            home / ".freestudio" / "agents" / agent["id"] / "default_workspace" / "note.txt"
        ).write_text("workspace note", encoding="utf-8")
        package = _export(client, headers, agent["id"])
        assert package["manifest"]["includesSqlite"] is True
        with zipfile.ZipFile(io.BytesIO(_zip_bytes(package))) as archive:
            sqlite_bytes = archive.read("data/agent.sqlite3")
        agent_db = sqlite3.connect(":memory:")
        agent_db.deserialize(sqlite_bytes)
        assert agent_db.execute("SELECT COUNT(*) FROM sessions").fetchone()[0] == 1
        assert agent_db.execute("SELECT COUNT(*) FROM messages").fetchone()[0] >= 1
        agent_db.close()

        other_app, other_headers, _ = _setup_runtime(tmp_path / "target")
        with TestClient(other_app) as other_client:
            imported = _import(other_client, other_headers, package)
            assert imported.status_code == 201, imported.text
            body = imported.json()
            new_agent_id = body["agent"]["id"]
            assert new_agent_id != agent["id"]
            with other_app.state.db.connection() as conn:
                assert (
                    conn.execute(
                        "SELECT COUNT(*) FROM sessions WHERE agent_id=?", (new_agent_id,)
                    ).fetchone()[0]
                    == 1
                )
                assert (
                    conn.execute(
                        "SELECT COUNT(*) FROM messages WHERE session_id IN "
                        "(SELECT id FROM sessions WHERE agent_id=?)",
                        (new_agent_id,),
                    ).fetchone()[0]
                    >= 1
                )
                assert conn.execute("PRAGMA foreign_key_check").fetchall() == []
            new_dir = other_app.state.storage_paths.agents / new_agent_id
            assert (new_dir / "default_workspace" / "note.txt").is_file()

            bad_buffer = io.BytesIO()
            with zipfile.ZipFile(bad_buffer, "w") as archive:
                archive.writestr("../escape.txt", "bad")
                archive.writestr("manifest.json", "{}")
                archive.writestr("agent/agent.json", "{}")
            bad_package = {
                "package_base64": base64.b64encode(bad_buffer.getvalue()).decode("ascii")
            }
            rejected = _import(other_client, other_headers, bad_package)
            assert rejected.status_code == 422

            newer_buffer = io.BytesIO()
            with zipfile.ZipFile(newer_buffer, "w") as archive:
                archive.writestr("agent/agent.json", "{}")
                archive.writestr(
                    "manifest.json",
                    json.dumps(
                        {
                            "formatVersion": 1,
                            "schemaVersion": 999,
                            "agentId": "agt_old",
                            "files": {},
                        }
                    ),
                )
            newer_package = {
                "package_base64": base64.b64encode(newer_buffer.getvalue()).decode("ascii")
            }
            rejected = _import(other_client, other_headers, newer_package)
            assert rejected.status_code == 422
            assert rejected.json()["error"]["code"] == "storage.schema_too_new"


def test_empty_workspace_package_roundtrip(tmp_path: Path) -> None:
    app, headers, _home = _setup_runtime(tmp_path / "source")
    with TestClient(app) as client:
        model_pk = _create_model(client, headers)
        agent, _session = _create_agent(client, headers, model_pk)
        package = _export(client, headers, agent["id"])
        other_app, other_headers, _ = _setup_runtime(tmp_path / "target")
        with TestClient(other_app) as other_client:
            imported = _import(other_client, other_headers, package)
            assert imported.status_code == 201, imported.text
            new_dir = other_app.state.storage_paths.agents / imported.json()["agent"]["id"]
            assert (new_dir / "default_workspace").is_dir()


def test_export_requires_idle_agent(tmp_path: Path) -> None:
    app, headers, _home = _setup_runtime(tmp_path)
    with TestClient(app) as client:
        model_pk = _create_model(client, headers)
        agent, session = _create_agent(client, headers, model_pk)
        with app.state.db.connection() as conn:
            conn.execute("UPDATE sessions SET status='running' WHERE id=?", (session["id"],))
            conn.commit()
        rejected = client.post(f"/api/v1/agents/{agent['id']}/export", headers=headers)
        assert rejected.status_code == 409, rejected.text
        assert rejected.json()["error"]["code"] == "storage.agent_busy"
        with app.state.db.connection() as conn:
            conn.execute("UPDATE sessions SET status='idle' WHERE id=?", (session["id"],))
            conn.commit()
        assert _export(client, headers, agent["id"])["manifest"]["includesSqlite"] is True
