from __future__ import annotations

import json
import sqlite3
import threading
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from freechain.chat_models import FakeChatModel
from freechain.chat_models.errors import ModelUnknownError
from freechain.messages import AIMessage

from freestudio_runtime.app import create_app
from freestudio_runtime.instance import load_or_create_instance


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
            "model_id": "demo-model",
            "display_name": "Demo Model",
            "context_length": 32768,
            "reasoning_efforts": ["low", "medium", "high"],
            "default_reasoning_effort": "medium",
        },
    ).json()
    return model["id"]


def test_model_sampling_settings_applied_to_chat_model(tmp_path: Path) -> None:
    app, headers, _home = _setup_runtime(tmp_path)
    with TestClient(app) as client:
        model_pk = _create_provider_and_model(client, headers)
        patched = client.patch(
            f"/api/v1/models/{model_pk}",
            headers=headers,
            json={
                "max_output": 2048,
                "capabilities": {"reasoning": True, "tool_calling": True},
                "settings": {
                    "temperature": 0.3,
                    "top_p": 0.9,
                    "top_k": 40,
                    "min_p": 0.05,
                    "frequency_penalty": 0.2,
                    "presence_penalty": 0.1,
                    "repetition_penalty": 1.1,
                    "seed": 42,
                    "stop": ["END", "STOP"],
                },
            },
        )
        assert patched.status_code == 200, patched.text
        provider_service = app.state.providers
        model_row = provider_service.get_model_row(model_pk)
        provider_row = provider_service.get_provider_row(model_row["provider_id"])
        model = app.state.runner._default_model_factory({}, provider_row, model_row)
        defaults = model._default_request_kwargs
        assert defaults["temperature"] == 0.3
        assert defaults["top_p"] == 0.9
        assert defaults["top_k"] == 40
        assert defaults["min_p"] == 0.05
        assert defaults["frequency_penalty"] == 0.2
        assert defaults["presence_penalty"] == 0.1
        assert defaults["repetition_penalty"] == 1.1
        assert defaults["seed"] == 42
        assert defaults["stop"] == ["END", "STOP"]
        assert defaults["max_tokens"] == 2048
        assert defaults["reasoning_effort"] == "medium"


def test_completed_run_records_checkpoint_ref(tmp_path: Path) -> None:
    app, headers, home = _setup_runtime(tmp_path)
    with TestClient(app) as client:
        model_pk = _create_provider_and_model(client, headers)
        agent = client.post(
            "/api/v1/agents",
            headers=headers,
            json={"name": "Checkpoint Coder", "template_id": "code", "model_pk": model_pk},
        ).json()
        session = client.post(
            f"/api/v1/agents/{agent['id']}/sessions",
            headers=headers,
            json={"title": "Checkpoint ref"},
        ).json()
        fake_model = FakeChatModel([AIMessage(content="done")])
        app.state.runner.model_factory = lambda _config, _provider, _model: fake_model
        response = client.post(
            f"/api/v1/sessions/{session['id']}/prompt",
            headers=headers,
            json={"content": "hello"},
        )
        assert response.status_code == 200, response.text
        run_id = response.json()["run_id"]
        conn = sqlite3.connect(home / ".freestudio" / "data" / "freestudio.db")
        row = conn.execute("SELECT checkpoint_ref FROM runs WHERE id=?", (run_id,)).fetchone()
        conn.close()
        assert row is not None
        assert row[0]


@pytest.mark.parametrize(("status_code", "retryable"), [(400, False), (502, True)])
def test_model_error_preserves_status_and_retryable(
    tmp_path: Path, status_code: int, retryable: bool
) -> None:
    app, headers, _home = _setup_runtime(tmp_path)
    with TestClient(app) as client:
        model_pk = _create_provider_and_model(client, headers)
        agent = client.post(
            "/api/v1/agents",
            headers=headers,
            json={"name": "Model Error Coder", "template_id": "code", "model_pk": model_pk},
        ).json()
        session = client.post(
            f"/api/v1/agents/{agent['id']}/sessions",
            headers=headers,
            json={"title": "Model error"},
        ).json()

        class AlwaysFailModel(FakeChatModel):
            def _generate(self, _messages, **_kwargs):
                raise ModelUnknownError("test model failure", status_code=status_code)

            def _stream(self, _messages, **_kwargs):
                raise ModelUnknownError("test model failure", status_code=status_code)

        fake_model = AlwaysFailModel()
        app.state.runner.model_factory = lambda _config, _provider, _model: fake_model
        response = client.post(
            f"/api/v1/sessions/{session['id']}/prompt",
            headers=headers,
            json={"content": "hello"},
        )
        assert response.status_code == status_code, response.text
        error = response.json()["error"]
        assert error["code"] == "agent.run_failed"
        assert error["retryable"] is retryable


def test_agent_detail_update_and_validation(tmp_path: Path) -> None:
    app, headers, _home = _setup_runtime(tmp_path)
    with TestClient(app) as client:
        model_a = _create_provider_and_model(client, headers)
        provider_id = client.get(f"/api/v1/models/{model_a}", headers=headers).json()["provider_id"]
        model_b = client.post(
            f"/api/v1/providers/{provider_id}/models",
            headers=headers,
            json={
                "provider_id": provider_id,
                "model_id": "demo-model-b",
                "display_name": "Demo Model B",
                "context_length": 32768,
            },
        ).json()["id"]
        created = client.post(
            "/api/v1/agents",
            headers=headers,
            json={
                "name": "Editable",
                "template_id": "code",
                "model_pks": [model_a, model_b],
            },
        ).json()
        agent_id = created["id"]
        client.post(
            "/api/v1/agents",
            headers=headers,
            json={"name": "Other", "template_id": "code"},
        )

        detail = client.get(f"/api/v1/agents/{agent_id}/config", headers=headers)
        assert detail.status_code == 200, detail.text
        data = detail.json()
        assert data["model_pks"] == [model_a, model_b]
        assert data["default_model_pk"] is None
        assert data["template_system_prompt"]
        assert data["system_prompt"] == data["template_system_prompt"]

        conflict = client.patch(
            f"/api/v1/agents/{agent_id}", headers=headers, json={"name": "other"}
        )
        assert conflict.status_code == 409

        updated = client.patch(
            f"/api/v1/agents/{agent_id}",
            headers=headers,
            json={
                "name": "Edited",
                "model_pks": [model_a, model_b],
                "default_model_pk": model_b,
                "system_prompt": "Custom prompt",
            },
        )
        assert updated.status_code == 200, updated.text
        updated_data = updated.json()
        assert updated_data["name"] == "Edited"
        assert updated_data["default_model_pk"] == model_b
        assert updated_data["system_prompt"] == "Custom prompt"
        assert updated_data["template_system_prompt"] != "Custom prompt"

        invalid_default = client.patch(
            f"/api/v1/agents/{agent_id}",
            headers=headers,
            json={"model_pks": [model_a], "default_model_pk": model_b},
        )
        assert invalid_default.status_code == 422
        assert invalid_default.json()["error"]["message"] == "默认模型必须在已选模型中"

        removed_default = client.patch(
            f"/api/v1/agents/{agent_id}",
            headers=headers,
            json={"model_pks": [model_a]},
        )
        assert removed_default.status_code == 200
        assert removed_default.json()["default_model_pk"] is None

        cleared = client.patch(
            f"/api/v1/agents/{agent_id}",
            headers=headers,
            json={"model_pks": [model_a, model_b], "default_model_pk": None},
        )
        assert cleared.status_code == 200
        assert cleared.json()["default_model_pk"] is None

        client.patch(f"/api/v1/models/{model_a}", headers=headers, json={"enabled": False})
        disabled = client.patch(
            f"/api/v1/agents/{agent_id}",
            headers=headers,
            json={"model_pks": [model_a]},
        )
        assert disabled.status_code == 422
        assert disabled.json()["error"]["message"] == "所选模型不存在或未启用"

        emptied = client.patch(
            f"/api/v1/agents/{agent_id}",
            headers=headers,
            json={"model_pks": []},
        )
        assert emptied.status_code == 200
        assert emptied.json()["model_pks"] == []
        assert emptied.json()["default_model_pk"] is None


def test_tool_call_persistence_and_timeline_api(tmp_path: Path) -> None:
    app, headers, home = _setup_runtime(tmp_path)
    with TestClient(app) as client:
        model_pk = _create_provider_and_model(client, headers)
        agent = client.post(
            "/api/v1/agents",
            headers=headers,
            json={"name": "Timeline Coder", "template_id": "code", "model_pk": model_pk},
        ).json()
        workspace = home / ".freestudio" / "agents" / agent["id"] / "default_workspace"
        (workspace / "note.txt").write_text("hello timeline", encoding="utf-8")
        session = client.post(
            f"/api/v1/agents/{agent['id']}/sessions",
            headers=headers,
            json={"title": "Tool timeline"},
        ).json()
        fake_model = FakeChatModel(
            [
                AIMessage(
                    content="",
                    tool_calls=[
                        {
                            "id": "call_read_timeline",
                            "name": "read_file",
                            "args": {"path": "/note.txt"},
                        }
                    ],
                ),
                AIMessage(content="The note says hello timeline."),
            ]
        )
        app.state.runner.model_factory = lambda _config, _provider, _model: fake_model
        result = client.post(
            f"/api/v1/sessions/{session['id']}/prompt",
            headers=headers,
            json={"content": "read the note"},
        )
        assert result.status_code == 200, result.text
        tool_calls = client.get(f"/api/v1/sessions/{session['id']}/tool-calls", headers=headers)
        assert tool_calls.status_code == 200, tool_calls.text
        calls = tool_calls.json()
        assert len(calls) == 1
        call = calls[0]
        assert call["id"] == "call_read_timeline"
        assert call["tool_name"] == "read_file"
        assert call["status"] == "completed"
        assert call["args"] == {"path": "/note.txt"}
        assert "hello timeline" in str(call["result"])
        with app.state.db.connection() as conn:
            events = conn.execute(
                "SELECT type FROM events WHERE session_id=? ORDER BY seq",
                (session["id"],),
            ).fetchall()
        event_types = [str(row["type"]) for row in events]
        assert "tool.call.started" in event_types
        assert "tool.call.completed" in event_types


def test_tool_permissions_get_update_and_validation(tmp_path: Path) -> None:
    app, headers, home = _setup_runtime(tmp_path)
    with TestClient(app) as client:
        model_pk = _create_provider_and_model(client, headers)
        agent = client.post(
            "/api/v1/agents",
            headers=headers,
            json={"name": "Permission Coder", "template_id": "code", "model_pk": model_pk},
        ).json()
        agent_id = agent["id"]
        permissions = client.get(f"/api/v1/agents/{agent_id}/tool-permissions", headers=headers)
        assert permissions.status_code == 200, permissions.text
        data = permissions.json()
        assert data["preset"] == "standard"
        assert data["rules"] == []
        guardrail_actions = {(item["action"], item["effect"]) for item in data["guardrails"]}
        assert ("read", "ask") in guardrail_actions
        assert ("shell", "ask") in guardrail_actions

        rules = [
            {"action": "shell", "resource": "rm:*", "effect": "deny"},
            {"action": "write", "resource": "/generated/*", "effect": "allow"},
        ]
        updated = client.put(
            f"/api/v1/agents/{agent_id}/tool-permissions",
            headers=headers,
            json={"preset": "strict", "rules": rules},
        )
        assert updated.status_code == 200, updated.text
        updated_data = updated.json()
        assert updated_data["preset"] == "strict"
        assert updated_data["rules"] == rules
        assert updated_data["guardrails"] == data["guardrails"]

        legacy_payload = client.put(
            f"/api/v1/agents/{agent_id}/tool-permissions",
            headers=headers,
            json={
                "mode": "loose",
                "risk_levels": {"write_file": "read"},
            },
        )
        assert legacy_payload.status_code == 422

        bad_effect = client.put(
            f"/api/v1/agents/{agent_id}/tool-permissions",
            headers=headers,
            json={
                "preset": "standard",
                "rules": [{"action": "read", "resource": "*", "effect": "maybe"}],
            },
        )
        assert bad_effect.status_code == 422

        config = app.state.agents.read_agent_config(agent_id)
        assert config["permission"]["preset"] == "strict"
        assert config["permission"]["rules"] == rules
        assert "tool_permission" not in config
        workspace = app.state.agents.active_workspace(agent_id)[1]
        graph, _provider, _model = app.state.runner.build_agent(config, workspace)
        assert graph is not None

        # Legacy tool_permission configs migrate on read: strict -> strict,
        # smart/loose -> standard; static risk_levels are ignored.
        config_path = home / ".freestudio" / "agents" / agent_id / "agent.json"
        legacy_config = dict(config)
        legacy_config.pop("permission", None)
        legacy_config["tool_permission"] = {"mode": "smart", "risk_levels": {"ls": "read"}}
        config_path.write_text(json.dumps(legacy_config, ensure_ascii=False), encoding="utf-8")
        migrated = client.get(f"/api/v1/agents/{agent_id}/tool-permissions", headers=headers).json()
        assert migrated["preset"] == "standard"
        assert migrated["rules"] == []


def test_interrupt_endpoint_cancels_pending_approval(tmp_path: Path) -> None:
    app, headers, _home = _setup_runtime(tmp_path)
    with TestClient(app) as client:
        model_pk = _create_provider_and_model(client, headers)
        agent = client.post(
            "/api/v1/agents",
            headers=headers,
            json={"name": "Cancel Approval", "template_id": "code", "model_pk": model_pk},
        ).json()
        strict = client.put(
            f"/api/v1/agents/{agent['id']}/tool-permissions",
            headers=headers,
            json={"preset": "strict", "rules": []},
        )
        assert strict.status_code == 200, strict.text
        session = client.post(
            f"/api/v1/agents/{agent['id']}/sessions",
            headers=headers,
            json={"title": "Cancel approval"},
        ).json()
        fake_model = FakeChatModel(
            [
                AIMessage(
                    content="",
                    tool_calls=[
                        {
                            "id": "call_write_cancel",
                            "name": "write_file",
                            "args": {"path": "cancel.txt", "content": "x"},
                        }
                    ],
                ),
                AIMessage(content="done"),
            ]
        )
        app.state.runner.model_factory = lambda _config, _provider, _model: fake_model
        prompt = client.post(
            f"/api/v1/sessions/{session['id']}/prompt",
            headers=headers,
            json={"content": "write cancel.txt"},
        )
        assert prompt.status_code == 200, prompt.text
        assert prompt.json()["status"] == "interrupted"

        blocked = client.post(
            f"/api/v1/sessions/{session['id']}/prompt",
            headers=headers,
            json={"content": "another prompt while approval pending"},
        )
        assert blocked.status_code == 409
        assert blocked.json()["error"]["code"] == "conflict.pending_interaction"

        interrupted = client.post(f"/api/v1/sessions/{session['id']}/interrupt", headers=headers)
        assert interrupted.status_code == 200, interrupted.text
        data = interrupted.json()
        assert data["cancelled"] is True
        assert data["message"] == "已取消等待中的审批"
        with app.state.db.connection() as conn:
            interactions = conn.execute(
                "SELECT status FROM interactions WHERE session_id=?", (session["id"],)
            ).fetchall()
            assert [row["status"] for row in interactions] == ["cancelled"]
            run_row = conn.execute(
                "SELECT status, checkpoint_ref FROM runs WHERE id=?",
                (prompt.json()["run_id"],),
            ).fetchone()
            assert run_row["status"] == "cancelled"
            assert run_row["checkpoint_ref"]
            event_types = [
                row["type"]
                for row in conn.execute(
                    "SELECT type FROM events WHERE session_id=? ORDER BY seq",
                    (session["id"],),
                ).fetchall()
            ]
            assert "run.cancelled" in event_types
            session_row = conn.execute(
                "SELECT status FROM sessions WHERE id=?", (session["id"],)
            ).fetchone()
            assert session_row["status"] == "idle"
        tool_calls = client.get(
            f"/api/v1/sessions/{session['id']}/tool-calls", headers=headers
        ).json()
        assert tool_calls[0]["status"] == "cancelled"

        again = client.post(f"/api/v1/sessions/{session['id']}/interrupt", headers=headers)
        assert again.status_code == 200
        assert again.json()["cancelled"] is False


def test_active_run_cancellation_preserves_checkpoint(tmp_path: Path) -> None:
    app, headers, _home = _setup_runtime(tmp_path)
    with TestClient(app) as client:
        model_pk = _create_provider_and_model(client, headers)
        agent = client.post(
            "/api/v1/agents",
            headers=headers,
            json={"name": "Active Cancel", "template_id": "code", "model_pk": model_pk},
        ).json()
        session = client.post(
            f"/api/v1/agents/{agent['id']}/sessions",
            headers=headers,
            json={"title": "Active cancel"},
        ).json()
        started = threading.Event()
        release = threading.Event()

        class SlowFakeChatModel(FakeChatModel):
            def __init__(self) -> None:
                super().__init__([AIMessage(content="slow done")])

            def _stream(self, messages, **kwargs):  # type: ignore[no-untyped-def]
                started.set()
                release.wait(timeout=10)
                yield from super()._stream(messages, **kwargs)

        slow_model = SlowFakeChatModel()
        app.state.runner.model_factory = lambda _config, _provider, _model: slow_model
        result_holder: dict[str, Any] = {}

        def run_prompt() -> None:
            try:
                result_holder["result"] = app.state.runner.run_prompt(session["id"], "slow request")
            except BaseException as exc:  # noqa: BLE001
                result_holder["error"] = exc

        thread = threading.Thread(target=run_prompt)
        thread.start()
        assert started.wait(timeout=5)
        cancelled = app.state.runner.request_cancel(session["id"])
        assert cancelled.cancelled is True
        release.set()
        thread.join(timeout=10)
        assert not thread.is_alive()
        assert "error" not in result_holder, result_holder.get("error")
        result = result_holder["result"]
        assert result.status == "cancelled"
        run_id = str(result.run_id)
        with app.state.db.connection() as conn:
            run_row = conn.execute(
                "SELECT status, checkpoint_ref FROM runs WHERE id=?", (run_id,)
            ).fetchone()
            assert run_row["status"] == "cancelled"
            assert run_row["checkpoint_ref"]
            event_types = [
                row["type"]
                for row in conn.execute(
                    "SELECT type FROM events WHERE session_id=? ORDER BY seq",
                    (session["id"],),
                ).fetchall()
            ]
            assert "run.cancelled" in event_types
            session_row = conn.execute(
                "SELECT status FROM sessions WHERE id=?", (session["id"],)
            ).fetchone()
            assert session_row["status"] == "idle"


def test_cancelled_dangling_tool_call_is_repaired_before_next_prompt(
    tmp_path: Path,
) -> None:
    app, headers, _home = _setup_runtime(tmp_path)
    with TestClient(app) as client:
        model_pk = _create_provider_and_model(client, headers)
        agent = client.post(
            "/api/v1/agents",
            headers=headers,
            json={"name": "Repair Dangling", "template_id": "code", "model_pk": model_pk},
        ).json()
        session = client.post(
            f"/api/v1/agents/{agent['id']}/sessions",
            headers=headers,
            json={"title": "Repair dangling"},
        ).json()
        started = threading.Event()
        release = threading.Event()

        class SlowToolCallModel(FakeChatModel):
            def __init__(self) -> None:
                super().__init__(
                    [
                        AIMessage(
                            content="",
                            tool_calls=[
                                {
                                    "id": "call_dangle",
                                    "name": "ask_user_question",
                                    "args": {
                                        "questions": [{"id": "q", "label": "Q", "type": "text"}]
                                    },
                                }
                            ],
                        )
                    ]
                )

            def _stream(self, messages, **kwargs):  # type: ignore[no-untyped-def]
                started.set()
                release.wait(timeout=10)
                yield from super()._stream(messages, **kwargs)

        first_model = SlowToolCallModel()
        app.state.runner.model_factory = lambda _config, _provider, _model: first_model
        holder: dict[str, Any] = {}

        def run_first() -> None:
            try:
                holder["result"] = app.state.runner.run_prompt(session["id"], "ask me")
            except BaseException as exc:  # noqa: BLE001
                holder["error"] = exc

        thread = threading.Thread(target=run_first)
        thread.start()
        assert started.wait(timeout=5)
        cancelled = app.state.runner.request_cancel(session["id"])
        assert cancelled.cancelled is True
        release.set()
        thread.join(timeout=10)
        assert not thread.is_alive()
        assert "error" not in holder, holder.get("error")
        assert holder["result"].status == "cancelled"
        # Simulate a cancelled run leaving an AI tool call without a tool result.
        config = app.state.agents.read_agent_config(agent["id"])
        workspace = app.state.agents.active_workspace(agent["id"])[1]
        repair_graph, _provider, _model = app.state.runner.build_agent(config, workspace)
        repair_graph.update_state(
            {"configurable": {"thread_id": session["id"]}},
            {
                "messages": [
                    AIMessage(
                        content="",
                        tool_calls=[
                            {
                                "id": "call_dangle",
                                "name": "ask_user_question",
                                "args": {"questions": [{"id": "q", "label": "Q", "type": "text"}]},
                            }
                        ],
                    )
                ]
            },
        )

        second_model = FakeChatModel([AIMessage(content="recovered")])
        app.state.runner.model_factory = lambda _config, _provider, _model: second_model
        recovered = client.post(
            f"/api/v1/sessions/{session['id']}/prompt",
            headers=headers,
            json={"content": "next prompt"},
        )
        assert recovered.status_code == 200, recovered.text
        assert recovered.json()["content"] == "recovered"
        first_messages = second_model.calls[0]["messages"]
        tool_messages = [
            message for message in first_messages if getattr(message, "type", None) == "tool"
        ]
        assert any(
            getattr(message, "tool_call_id", None) == "call_dangle" for message in tool_messages
        )


def test_question_options_limited_to_four_and_custom_answer(tmp_path: Path) -> None:
    app, headers, _home = _setup_runtime(tmp_path)
    with TestClient(app) as client:
        model_pk = _create_provider_and_model(client, headers)
        agent = client.post(
            "/api/v1/agents",
            headers=headers,
            json={"name": "Question UI", "template_id": "code", "model_pk": model_pk},
        ).json()
        session = client.post(
            f"/api/v1/agents/{agent['id']}/sessions",
            headers=headers,
            json={"title": "Question UI"},
        ).json()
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
                                        "id": "choice",
                                        "label": "Pick one",
                                        "type": "single_select",
                                        "options": [
                                            {"value": f"o{i}", "label": f"Option {i}"}
                                            for i in range(6)
                                        ],
                                        "allow_custom": False,
                                    }
                                ]
                            },
                        }
                    ],
                ),
                AIMessage(content="answered"),
            ]
        )
        app.state.runner.model_factory = lambda _config, _provider, _model: fake_model
        result = client.post(
            f"/api/v1/sessions/{session['id']}/prompt",
            headers=headers,
            json={"content": "ask me a question"},
        )
        assert result.status_code == 200, result.text
        interaction = result.json()["interaction"]
        request = interaction["request"]
        assert request["title"] == "需要你的回答"
        question = request["questions"][0]
        assert len(question["options"]) == 4
        assert question["allow_custom"] is True
        assert question["options"][0]["value"] == "o0"

        replied = client.post(
            f"/api/v1/interactions/{interaction['id']}/reply",
            headers=headers,
            json={
                "version": 1,
                "id": interaction["id"],
                "cancelled": False,
                "answers": {"choice": "我的自定义答案"},
            },
        )
        assert replied.status_code == 200, replied.text
        assert replied.json()["status"] == "completed"
        assert replied.json()["content"] == "answered"


def test_delete_agent_removes_agent_and_files(tmp_path: Path) -> None:
    app, headers, home = _setup_runtime(tmp_path)
    with TestClient(app) as client:
        created = client.post(
            "/api/v1/agents",
            headers=headers,
            json={"name": "Temp Agent", "template_id": "code"},
        ).json()
        agent_dir = home / ".freestudio" / "agents" / created["id"]
        assert agent_dir.is_dir()
        deleted = client.delete(f"/api/v1/agents/{created['id']}", headers=headers)
        assert deleted.status_code == 204
        assert client.get(f"/api/v1/agents/{created['id']}", headers=headers).status_code == 404
        assert not agent_dir.exists()


def test_agent_multiple_models_default_fallback_and_clearing(tmp_path: Path) -> None:
    app, headers, _home = _setup_runtime(tmp_path)
    with TestClient(app) as client:
        model_a = _create_provider_and_model(client, headers)
        provider_id = client.get(f"/api/v1/models/{model_a}", headers=headers).json()["provider_id"]
        model_b = client.post(
            f"/api/v1/providers/{provider_id}/models",
            headers=headers,
            json={
                "provider_id": provider_id,
                "model_id": "demo-model-b",
                "display_name": "Demo Model B",
                "context_length": 32768,
            },
        ).json()["id"]

        bad_default = client.post(
            "/api/v1/agents",
            headers=headers,
            json={
                "name": "Bad Default",
                "template_id": "code",
                "model_pks": [model_a],
                "default_model_pk": model_b,
            },
        )
        assert bad_default.status_code == 422
        assert bad_default.json()["error"]["message"] == "默认模型必须在已选模型中"

        multi = client.post(
            "/api/v1/agents",
            headers=headers,
            json={
                "name": "Multi",
                "template_id": "code",
                "model_pks": [model_a, model_b],
            },
        ).json()
        config = app.state.agents.read_agent_config(multi["id"])
        assert config["model_pks"] == [model_a, model_b]
        assert config["default_model_pk"] is None
        _provider, primary = app.state.runner._resolve_model_rows(config)
        assert primary["id"] == model_a

        explicit = client.post(
            "/api/v1/agents",
            headers=headers,
            json={
                "name": "Multi Default",
                "template_id": "code",
                "model_pks": [model_a, model_b],
                "default_model_pk": model_b,
            },
        ).json()
        explicit_config = app.state.agents.read_agent_config(explicit["id"])
        assert explicit_config["default_model_pk"] == model_b
        _provider, explicit_primary = app.state.runner._resolve_model_rows(explicit_config)
        assert explicit_primary["id"] == model_b

        client.patch(f"/api/v1/models/{model_b}", headers=headers, json={"enabled": False})
        cleared_config = app.state.agents.read_agent_config(explicit["id"])
        assert cleared_config["default_model_pk"] is None
        _provider, fallback_primary = app.state.runner._resolve_model_rows(cleared_config)
        assert fallback_primary["id"] == model_a

        client.patch(f"/api/v1/models/{model_b}", headers=headers, json={"enabled": True})
        still_cleared = app.state.agents.read_agent_config(explicit["id"])
        assert still_cleared["default_model_pk"] is None

        to_delete = client.post(
            "/api/v1/agents",
            headers=headers,
            json={
                "name": "Multi Delete",
                "template_id": "code",
                "model_pks": [model_a, model_b],
                "default_model_pk": model_b,
            },
        ).json()
        client.delete(f"/api/v1/models/{model_b}", headers=headers)
        after_delete = app.state.agents.read_agent_config(to_delete["id"])
        assert after_delete["default_model_pk"] is None
        _provider, delete_fallback = app.state.runner._resolve_model_rows(after_delete)
        assert delete_fallback["id"] == model_a


def test_builtin_templates_and_agent_creation(tmp_path: Path) -> None:
    app, headers, home = _setup_runtime(tmp_path)
    with TestClient(app) as client:
        templates = client.get("/api/v1/templates", headers=headers)
        assert templates.status_code == 200
        ids = [item["id"] for item in templates.json()]
        assert ids == ["code", "general", "office", "research"]

        created = client.post(
            "/api/v1/agents",
            headers=headers,
            json={"name": "My Coder", "template_id": "code"},
        )
        assert created.status_code == 201
        agent = created.json()
        assert agent["template_id"] == "code"
        assert agent["type"] == "main"
        agent_dir = home / ".freestudio" / "agents" / agent["id"]
        assert (agent_dir / "agent.json").is_file()
        assert (agent_dir / "default_workspace").is_dir()
        assert (agent_dir / "skills").is_dir()

        duplicate = client.post(
            "/api/v1/agents",
            headers=headers,
            json={"name": "my coder", "template_id": "code"},
        )
        assert duplicate.status_code == 409
        assert duplicate.json()["error"]["code"] == "conflict"

        sessions = client.get(f"/api/v1/agents/{agent['id']}/sessions", headers=headers)
        assert sessions.status_code == 200
        assert sessions.json() == []
        session = client.post(
            f"/api/v1/agents/{agent['id']}/sessions",
            headers=headers,
            json={"title": "Task 1"},
        )
        assert session.status_code == 201
        assert session.json()["agent_id"] == agent["id"]


def test_code_agent_prompt_with_tool_and_agents_md(tmp_path: Path) -> None:
    app, headers, home = _setup_runtime(tmp_path)
    with TestClient(app) as client:
        model_pk = _create_provider_and_model(client, headers)
        agent = client.post(
            "/api/v1/agents",
            headers=headers,
            json={"name": "Coder", "template_id": "code", "model_pk": model_pk},
        ).json()
        workspace = home / ".freestudio" / "agents" / agent["id"] / "default_workspace"
        (workspace / "note.txt").write_text("hello from workspace", encoding="utf-8")
        (workspace / "AGENTS.md").write_text(
            "# Rules\n- Always answer concisely.\n", encoding="utf-8"
        )
        session = client.post(
            f"/api/v1/agents/{agent['id']}/sessions",
            headers=headers,
            json={"title": "Read note"},
        ).json()

        fake_model = FakeChatModel(
            [
                AIMessage(
                    content="",
                    tool_calls=[
                        {"id": "call_1", "name": "read_file", "args": {"path": "/note.txt"}}
                    ],
                ),
                AIMessage(content="The file says hello."),
            ]
        )
        app.state.runner.model_factory = lambda _config, _provider, _model: fake_model

        prompt = client.post(
            f"/api/v1/sessions/{session['id']}/prompt",
            headers=headers,
            json={"content": "Read note.txt and summarize"},
        )
        assert prompt.status_code == 200, prompt.text
        result = prompt.json()
        assert result["content"] == "The file says hello."
        assert result["status"] == "completed"

        # AGENTS.md is injected into the system prompt sent to the model.
        first_call_messages = fake_model.calls[0]["messages"]
        joined = "\n".join(str(getattr(m, "content", "")) for m in first_call_messages)
        assert "Always answer concisely." in joined
        assert "browser_open()" in joined
        assert "Never probe runtime ports" in joined
        bound_tools = {
            schema["function"]["name"] for schema in fake_model.calls[0]["kwargs"].get("tools", [])
        }
        assert {
            "browser_open",
            "browser_snapshot",
            "web_fetch",
            "web_search",
            "run_command",
            "run_background_command",
            "wait_background_command",
        } <= bound_tools

        # Tool result reached the second model call.
        second_call_messages = fake_model.calls[1]["messages"]
        joined2 = "\n".join(str(getattr(m, "content", "")) for m in second_call_messages)
        assert "hello from workspace" in joined2

        messages = client.get(f"/api/v1/sessions/{session['id']}/messages", headers=headers).json()
        assert [item["role"] for item in messages] == ["user", "assistant"]
        assert messages[-1]["content"]["text"] == "The file says hello."


def test_checkpoint_history_survives_runtime_restart(tmp_path: Path) -> None:
    app1, headers, home = _setup_runtime(tmp_path)
    with TestClient(app1) as client:
        model_pk = _create_provider_and_model(client, headers)
        agent = client.post(
            "/api/v1/agents",
            headers=headers,
            json={"name": "Resume Coder", "template_id": "code", "model_pk": model_pk},
        ).json()
        session = client.post(
            f"/api/v1/agents/{agent['id']}/sessions",
            headers=headers,
            json={"title": "Resume test"},
        ).json()
        first_model = FakeChatModel([AIMessage(content="First answer")])
        app1.state.runner.model_factory = lambda _config, _provider, _model: first_model
        first = client.post(
            f"/api/v1/sessions/{session['id']}/prompt",
            headers=headers,
            json={"content": "Remember alpha"},
        )
        assert first.status_code == 200
        assert first.json()["content"] == "First answer"
        session_id = session["id"]

    app2 = create_app(home=home)
    identity = load_or_create_instance(home)
    headers2 = {
        "Authorization": f"Bearer {identity.token}",
        "X-Freestudio-Instance": identity.instance_id,
    }
    with TestClient(app2) as client2:
        second_model = FakeChatModel([AIMessage(content="Second answer")])
        app2.state.runner.model_factory = lambda _config, _provider, _model: second_model
        second = client2.post(
            f"/api/v1/sessions/{session_id}/prompt",
            headers=headers2,
            json={"content": "What did I ask before?"},
        )
        assert second.status_code == 200, second.text
        assert second.json()["content"] == "Second answer"
        history_text = "\n".join(
            str(getattr(message, "content", "")) for message in second_model.calls[0]["messages"]
        )
        assert "Remember alpha" in history_text
        assert "First answer" in history_text
        messages = client2.get(f"/api/v1/sessions/{session_id}/messages", headers=headers2).json()
        assert len(messages) == 4
