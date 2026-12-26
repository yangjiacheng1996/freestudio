from __future__ import annotations

import base64
from pathlib import Path

from fastapi.testclient import TestClient
from freechain.chat_models import FakeChatModel
from freechain.messages import AIMessage

from freestudio_runtime.app import create_app
from freestudio_runtime.instance import load_or_create_instance

_TINY_PNG = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk+A8AAQUBAScY42YAAAAASUVORK5CYII="
)
_DATA_URL = f"data:image/png;base64,{base64.b64encode(_TINY_PNG).decode()}"


def _setup_runtime(tmp_path: Path):
    home = tmp_path / "home"
    home.mkdir()
    app = create_app(home=home)
    identity = load_or_create_instance(home)
    headers = {
        "Authorization": f"Bearer {identity.token}",
        "X-Freestudio-Instance": identity.instance_id,
    }
    return app, headers, home


def _create_provider_and_model(client: TestClient, headers: dict[str, str]) -> str:
    provider = client.post(
        "/api/v1/providers",
        headers=headers,
        json={
            "name": "Demo",
            "base_url": "http://127.0.0.1:9999/v1",
            "is_local": True,
        },
    ).json()
    model = client.post(
        f"/api/v1/providers/{provider['id']}/models",
        headers=headers,
        json={
            "provider_id": provider["id"],
            "model_id": "vision-demo",
            "display_name": "Vision Demo",
            "context_length": 32768,
            "capabilities": {"vision": True, "tool_calling": True},
        },
    ).json()
    return str(model["id"])


def test_agent_external_workspace_lifecycle_and_validation(tmp_path: Path) -> None:
    app, headers, home = _setup_runtime(tmp_path)
    project = tmp_path / "my-project"
    project.mkdir()
    (project / "src").mkdir()
    (project / "src" / "main.py").write_text("print('hi')\n", encoding="utf-8")
    with TestClient(app) as client:
        model_pk = _create_provider_and_model(client, headers)
        created = client.post(
            "/api/v1/agents",
            headers=headers,
            json={
                "name": "Workspace Coder",
                "template_id": "code",
                "model_pk": model_pk,
                "workspace_path": str(project),
            },
        )
        assert created.status_code == 201, created.text
        agent_id = created.json()["id"]
        assert (home / ".freestudio" / "agents" / agent_id / "default_workspace").is_dir()

        workspace = client.get(f"/api/v1/agents/{agent_id}/workspace", headers=headers)
        assert workspace.status_code == 200, workspace.text
        data = workspace.json()
        assert data["kind"] == "external"
        assert Path(data["path"]) == project.resolve()
        assert Path(data["default_path"]).name == "default_workspace"
        assert data["shared_with"] == []

        detail = client.get(f"/api/v1/agents/{agent_id}/config", headers=headers).json()
        assert detail["workspace_kind"] == "external"
        assert detail["workspace_path"] == str(project.resolve())

        _workspace_id, active = app.state.agents.active_workspace(agent_id)
        assert active == project.resolve()

        second = client.post(
            "/api/v1/agents",
            headers=headers,
            json={
                "name": "Shared Coder",
                "template_id": "code",
                "model_pk": model_pk,
                "workspace_path": str(project),
            },
        )
        assert second.status_code == 201, second.text
        shared = client.get(
            f"/api/v1/agents/{second.json()['id']}/workspace", headers=headers
        ).json()
        assert shared["shared_with"] == ["Workspace Coder"]

        missing = client.post(
            "/api/v1/agents",
            headers=headers,
            json={
                "name": "Bad Workspace",
                "template_id": "code",
                "workspace_path": str(tmp_path / "does-not-exist"),
            },
        )
        assert missing.status_code == 422

        not_dir = tmp_path / "file.txt"
        not_dir.write_text("x", encoding="utf-8")
        bad_file = client.post(
            f"/api/v1/agents/{agent_id}/workspace/external",
            headers=headers,
            json={"path": str(not_dir)},
        )
        assert bad_file.status_code == 422

        inside = home / ".freestudio" / "inside"
        inside.mkdir()
        bad_inside = client.post(
            f"/api/v1/agents/{agent_id}/workspace/external",
            headers=headers,
            json={"path": str(inside)},
        )
        assert bad_inside.status_code == 422
        assert "存储目录内部" in bad_inside.json()["error"]["message"]

        relative = client.post(
            f"/api/v1/agents/{agent_id}/workspace/external",
            headers=headers,
            json={"path": "relative/path"},
        )
        assert relative.status_code == 422

        listing = client.get(
            "/api/v1/fs/directories", headers=headers, params={"path": str(project)}
        )
        assert listing.status_code == 200, listing.text
        entries = listing.json()["entries"]
        assert [entry["name"] for entry in entries] == ["src"]
        assert Path(entries[0]["path"]) == (project / "src").resolve()
        default_listing = client.get("/api/v1/fs/directories", headers=headers)
        assert default_listing.status_code == 200
        assert Path(default_listing.json()["path"]) == Path.home().resolve()

        reset = client.post(f"/api/v1/agents/{agent_id}/workspace/reset", headers=headers)
        assert reset.status_code == 200, reset.text
        assert reset.json()["kind"] == "default"
        assert Path(reset.json()["path"]).name == "default_workspace"
        _workspace_id, active = app.state.agents.active_workspace(agent_id)
        assert active == home / ".freestudio" / "agents" / agent_id / "default_workspace"

        switched = client.post(
            f"/api/v1/agents/{agent_id}/workspace/external",
            headers=headers,
            json={"path": str(project)},
        )
        assert switched.status_code == 200, switched.text
        assert switched.json()["kind"] == "external"

        session = client.post(
            f"/api/v1/agents/{agent_id}/sessions",
            headers=headers,
            json={"title": "Running"},
        ).json()
        with app.state.db.connection() as conn:
            conn.execute("UPDATE sessions SET status='running' WHERE id=?", (session["id"],))
            conn.commit()
        blocked = client.post(f"/api/v1/agents/{agent_id}/workspace/reset", headers=headers)
        assert blocked.status_code == 409
        assert blocked.json()["error"]["code"] == "conflict.agent_running"


def test_prompt_with_image_uses_vision_blocks_and_persists_image(tmp_path: Path) -> None:
    app, headers, _home = _setup_runtime(tmp_path)
    with TestClient(app) as client:
        model_pk = _create_provider_and_model(client, headers)
        agent = client.post(
            "/api/v1/agents",
            headers=headers,
            json={"name": "Vision Coder", "template_id": "code", "model_pk": model_pk},
        ).json()
        session = client.post(
            f"/api/v1/agents/{agent['id']}/sessions",
            headers=headers,
            json={"title": "Vision session"},
        ).json()
        fake_model = FakeChatModel([AIMessage(content="I can see the image.")])
        app.state.runner.model_factory = lambda _config, _provider, _model: fake_model

        result = client.post(
            f"/api/v1/sessions/{session['id']}/prompt",
            headers=headers,
            json={
                "content": "What is in this image?",
                "images": [{"data_url": _DATA_URL, "filename": "dot.png"}],
            },
        )
        assert result.status_code == 200, result.text
        assert result.json()["content"] == "I can see the image."
        assert len(fake_model.calls) == 1
        human = fake_model.calls[0]["messages"][-1]
        assert human.content_blocks[0]["type"] == "text"
        assert human.content_blocks[1]["type"] == "image"
        assert human.content_blocks[1]["mime_type"] == "image/png"
        assert human.content_blocks[1]["base64"] == base64.b64encode(_TINY_PNG).decode()

        messages = client.get(f"/api/v1/sessions/{session['id']}/messages", headers=headers).json()
        user_message = messages[0]
        assert user_message["content"]["text"] == "What is in this image?"
        assert user_message["content"]["images"][0]["data_url"] == _DATA_URL
        assert user_message["content"]["images"][0]["filename"] == "dot.png"

        client.patch(
            f"/api/v1/models/{model_pk}",
            headers=headers,
            json={"capabilities": {"vision": False, "tool_calling": True}},
        )
        rejected = client.post(
            f"/api/v1/sessions/{session['id']}/prompt",
            headers=headers,
            json={"content": "again", "images": [{"data_url": _DATA_URL}]},
        )
        assert rejected.status_code == 400
        assert rejected.json()["error"]["code"] == "config.vision_unsupported"

        invalid_image = client.post(
            f"/api/v1/sessions/{session['id']}/prompt",
            headers=headers,
            json={"content": "bad", "images": [{"data_url": "data:text/plain;base64,aGk="}]},
        )
        assert invalid_image.status_code == 422
        empty = client.post(
            f"/api/v1/sessions/{session['id']}/prompt",
            headers=headers,
            json={"content": "   "},
        )
        assert empty.status_code == 422
