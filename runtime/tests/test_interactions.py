from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient
from freechain.chat_models import FakeChatModel
from freechain.messages import AIMessage

from freestudio_runtime.app import create_app
from freestudio_runtime.instance import load_or_create_instance


def _setup(tmp_path: Path):
    home = tmp_path / "home"
    home.mkdir()
    app = create_app(home=home)
    identity = load_or_create_instance(home)
    headers = {
        "Authorization": f"Bearer {identity.token}",
        "X-Freestudio-Instance": identity.instance_id,
    }
    return app, headers, home


def _setup_session(client: TestClient, headers: dict[str, str]) -> dict[str, str]:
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
            "display_name": "Demo",
            "context_length": 32768,
        },
    ).json()
    agent = client.post(
        "/api/v1/agents",
        headers=headers,
        json={"name": "Coder", "template_id": "code", "model_pk": model["id"]},
    ).json()
    session = client.post(
        f"/api/v1/agents/{agent['id']}/sessions",
        headers=headers,
        json={"title": "Interactions"},
    ).json()
    return {"agent_id": agent["id"], "session_id": session["id"]}


def test_tool_permission_approval_interrupt_and_resume(tmp_path: Path) -> None:
    app, headers, home = _setup(tmp_path)
    with TestClient(app) as client:
        ids = _setup_session(client, headers)
        strict = client.put(
            f"/api/v1/agents/{ids['agent_id']}/tool-permissions",
            headers=headers,
            json={"preset": "strict", "rules": []},
        )
        assert strict.status_code == 200, strict.text
        workspace = home / ".freestudio" / "agents" / ids["agent_id"] / "default_workspace"
        fake_model = FakeChatModel(
            [
                AIMessage(
                    content="",
                    tool_calls=[
                        {
                            "id": "call_write",
                            "name": "write_file",
                            "args": {"path": "/created.txt", "content": "hello"},
                        }
                    ],
                ),
                AIMessage(content="File created."),
            ]
        )
        app.state.runner.model_factory = lambda _config, _provider, _model: fake_model

        prompt = client.post(
            f"/api/v1/sessions/{ids['session_id']}/prompt",
            headers=headers,
            json={"content": "create created.txt"},
        )
        assert prompt.status_code == 200, prompt.text
        interrupted = prompt.json()
        assert interrupted["status"] == "interrupted"
        interaction = interrupted["interaction"]
        assert interaction is not None
        assert interaction["kind"] == "tool_approval"
        assert interaction["status"] == "pending"
        assert interaction["request"]["kind"] == "tool_approval"
        metadata = interaction["request"]["metadata"]
        assert metadata["action"] == "write"
        assert metadata["resources"] == ["/created.txt"]
        assert metadata["allowed_decisions"] == ["approve", "always", "reject"]
        assert metadata["save_rules"] == [
            {"action": "write", "resource": "/created.txt", "effect": "allow"}
        ]
        assert not (workspace / "created.txt").exists()

        pending = client.get(
            f"/api/v1/sessions/{ids['session_id']}/interactions?status=pending",
            headers=headers,
        )
        assert pending.status_code == 200
        assert [item["id"] for item in pending.json()] == [interaction["id"]]

        invalid = client.post(
            f"/api/v1/interactions/{interaction['id']}/reply",
            headers=headers,
            json={
                "version": 1,
                "id": interaction["id"],
                "cancelled": False,
                "answers": {"decision": "not-an-option"},
            },
        )
        assert invalid.status_code == 422
        assert invalid.json()["error"]["code"] == "validation"

        replied = client.post(
            f"/api/v1/interactions/{interaction['id']}/reply",
            headers=headers,
            json={
                "version": 1,
                "id": interaction["id"],
                "cancelled": False,
                "answers": {"decision": "approve"},
            },
        )
        assert replied.status_code == 200, replied.text
        completed = replied.json()
        assert completed["status"] == "completed"
        assert completed["content"] == "File created."
        assert (workspace / "created.txt").read_text(encoding="utf-8") == "hello"

        interactions = client.get(
            f"/api/v1/sessions/{ids['session_id']}/interactions", headers=headers
        ).json()
        assert interactions[0]["status"] == "resolved"
        assert interactions[0]["response"]["answers"]["decision"] == "approve"


def test_ask_user_question_interrupt_and_resume(tmp_path: Path) -> None:
    app, headers, _home = _setup(tmp_path)
    with TestClient(app) as client:
        ids = _setup_session(client, headers)
        fake_model = FakeChatModel(
            [
                AIMessage(
                    content="",
                    tool_calls=[
                        {
                            "id": "call_ask",
                            "name": "ask_user_question",
                            "args": {
                                "questions": [
                                    {
                                        "id": "color",
                                        "label": "Pick a color",
                                        "type": "single_select",
                                        "options": [
                                            {"value": "red", "label": "Red"},
                                            {"value": "blue", "label": "Blue"},
                                        ],
                                    }
                                ]
                            },
                        }
                    ],
                ),
                AIMessage(content="You picked blue."),
            ]
        )
        app.state.runner.model_factory = lambda _config, _provider, _model: fake_model
        prompt = client.post(
            f"/api/v1/sessions/{ids['session_id']}/prompt",
            headers=headers,
            json={"content": "Ask me a color"},
        )
        interrupted = prompt.json()
        assert interrupted["status"] == "interrupted"
        interaction = interrupted["interaction"]
        assert interaction["kind"] == "question"
        assert interaction["request"]["questions"][0]["id"] == "color"

        replied = client.post(
            f"/api/v1/interactions/{interaction['id']}/reply",
            headers=headers,
            json={
                "version": 1,
                "id": interaction["id"],
                "cancelled": False,
                "answers": {"color": "blue"},
            },
        )
        assert replied.status_code == 200, replied.text
        completed = replied.json()
        assert completed["status"] == "completed"
        assert completed["content"] == "You picked blue."

        # The tool result containing the structured answers reached the model.
        second_call = fake_model.calls[1]["messages"]
        joined = "\n".join(str(getattr(m, "content", "")) for m in second_call)
        assert '"color": "blue"' in joined


def test_events_endpoint_requires_auth(tmp_path: Path) -> None:
    app, _headers, _home = _setup(tmp_path)
    with TestClient(app) as client:
        response = client.get("/api/v1/events")
        assert response.status_code == 401
