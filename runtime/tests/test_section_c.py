from __future__ import annotations

import json
import re
import subprocess
import threading
import time
from pathlib import Path

from fastapi.testclient import TestClient
from freechain.chat_models import FakeChatModel, ModelProfile
from freechain.chat_models.errors import ModelRateLimitError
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


def _create_provider(
    client: TestClient,
    headers: dict[str, str],
    *,
    name: str = "Demo",
    is_local: bool = True,
) -> dict:
    response = client.post(
        "/api/v1/providers",
        headers=headers,
        json={"name": name, "base_url": "http://127.0.0.1:9999/v1", "is_local": is_local},
    )
    assert response.status_code == 201, response.text
    return response.json()


def _create_model(
    client: TestClient,
    headers: dict[str, str],
    provider_id: str,
    *,
    model_id: str = "demo-model",
    display_name: str = "Demo Model",
    capabilities: dict | None = None,
) -> str:
    payload: dict = {
        "provider_id": provider_id,
        "model_id": model_id,
        "display_name": display_name,
        "context_length": 32768,
    }
    if capabilities is not None:
        payload["capabilities"] = capabilities
    response = client.post(f"/api/v1/providers/{provider_id}/models", headers=headers, json=payload)
    assert response.status_code == 201, response.text
    return str(response.json()["id"])


def _create_agent_session(
    client: TestClient,
    headers: dict[str, str],
    *,
    models: list[str],
    name: str = "Coder",
    extra: dict | None = None,
) -> tuple[dict, dict]:
    payload = {
        "name": name,
        "template_id": "code",
        "model_pks": models,
        "default_model_pk": models[0] if models else None,
    }
    if extra:
        payload.update(extra)
    agent_response = client.post("/api/v1/agents", headers=headers, json=payload)
    assert agent_response.status_code == 201, agent_response.text
    agent = agent_response.json()
    session_response = client.post(
        f"/api/v1/agents/{agent['id']}/sessions",
        headers=headers,
        json={"title": "Section C"},
    )
    assert session_response.status_code == 201, session_response.text
    return agent, session_response.json()


def _wait_for(predicate, timeout: float = 10.0):
    deadline = time.monotonic() + timeout
    last = None
    while time.monotonic() < deadline:
        last = predicate()
        if last:
            return last
        time.sleep(0.05)
    raise AssertionError(f"condition not met in {timeout}s; last={last!r}")


def _events(app, session_id: str) -> list[tuple[str, dict]]:
    with app.state.db.connection() as conn:
        rows = conn.execute(
            "SELECT type, payload_json FROM events WHERE session_id=? ORDER BY seq",
            (session_id,),
        ).fetchall()
    return [(str(row["type"]), json.loads(row["payload_json"])) for row in rows]


def test_model_fallback_chain_and_session_model_switch(tmp_path: Path) -> None:
    app, headers, _home = _setup_runtime(tmp_path)
    with TestClient(app) as client:
        provider = _create_provider(client, headers)
        primary_pk = _create_model(
            client, headers, provider["id"], model_id="primary", display_name="Primary"
        )
        fallback_pk = _create_model(
            client, headers, provider["id"], model_id="fallback", display_name="Fallback"
        )
        agent, session = _create_agent_session(
            client,
            headers,
            models=[primary_pk, fallback_pk],
            extra={"fallback_model_pks": [fallback_pk]},
        )
        detail = client.get(f"/api/v1/agents/{agent['id']}/config", headers=headers).json()
        assert detail["fallback_model_pks"] == [fallback_pk]
        assert detail["local_only"] is False

        primary_model = FakeChatModel([ModelRateLimitError("rate limited")])
        fallback_model = FakeChatModel([AIMessage(content="fallback answer")])

        def factory(_config, _provider, model_row):
            if model_row["id"] == fallback_pk:
                return fallback_model
            return primary_model

        app.state.runner.model_factory = factory
        response = client.post(
            f"/api/v1/sessions/{session['id']}/prompt",
            headers=headers,
            json={"content": "hello fallback"},
        )
        assert response.status_code == 200, response.text
        assert response.json()["content"] == "fallback answer"
        events = _events(app, session["id"])
        fallback_events = [
            payload for event_type, payload in events if event_type == "model.fallback"
        ]
        assert fallback_events
        assert fallback_events[0]["from_model_pk"] == primary_pk
        assert fallback_events[0]["to_model_pk"] == fallback_pk
        assert "ModelRateLimitError" in fallback_events[0]["reason"]

        info = client.get(f"/api/v1/sessions/{session['id']}/model", headers=headers)
        assert info.status_code == 200, info.text
        body = info.json()
        assert body["model_pk"] == primary_pk
        assert body["is_local"] is True
        assert {option["id"] for option in body["options"]} == {primary_pk, fallback_pk}

        switched = client.patch(
            f"/api/v1/sessions/{session['id']}/model",
            headers=headers,
            json={"model_pk": fallback_pk},
        )
        assert switched.status_code == 200, switched.text
        assert switched.json()["model_pk"] == fallback_pk
        after = client.get(f"/api/v1/sessions/{session['id']}/model", headers=headers).json()
        assert after["model_pk"] == fallback_pk
        assert after["display_name"] == "Fallback"

        outside = _create_model(client, headers, provider["id"], model_id="outside")
        rejected = client.patch(
            f"/api/v1/sessions/{session['id']}/model",
            headers=headers,
            json={"model_pk": outside},
        )
        assert rejected.status_code == 422, rejected.text


def test_capability_degradation_without_tools_or_streaming(tmp_path: Path) -> None:
    app, headers, _home = _setup_runtime(tmp_path)
    with TestClient(app) as client:
        provider = _create_provider(client, headers)
        model_pk = _create_model(
            client,
            headers,
            provider["id"],
            model_id="plain",
            display_name="Plain",
            capabilities={
                "tool_calling": False,
                "streaming": False,
                "vision": False,
                "reasoning": False,
            },
        )
        _agent, session = _create_agent_session(client, headers, models=[model_pk])
        fake_model = FakeChatModel(
            [AIMessage(content="plain text answer")],
            profile=ModelProfile(
                provider="Demo",
                model_name="plain",
                context_window=32768,
                supports_tools=False,
                supports_streaming=False,
            ),
        )
        app.state.runner.model_factory = lambda _config, _provider, _model: fake_model
        response = client.post(
            f"/api/v1/sessions/{session['id']}/prompt",
            headers=headers,
            json={"content": "say hi"},
        )
        assert response.status_code == 200, response.text
        assert response.json()["content"] == "plain text answer"
        events = _events(app, session["id"])
        degraded = [
            payload for event_type, payload in events if event_type == "model.capability_degraded"
        ]
        assert degraded
        assert len(degraded[0]["warnings"]) == 2
        messages = client.get(f"/api/v1/sessions/{session['id']}/messages", headers=headers).json()
        notices = [message for message in messages if message["role"] == "notice"]
        assert len(notices) == 1
        assert notices[0]["content"]["notice_kind"] == "capability_degraded"
        assert "纯文本" in notices[0]["content"]["text"]
        system_prompt = str(fake_model.calls[0]["messages"][0].content)
        assert "Capability degradation notice" in system_prompt
        assert fake_model.calls[0]["kwargs"].get("tools") in (None, [])
        assert fake_model.calls[0]["stream"] is False


def test_remote_privacy_confirmation_consent_and_local_only(tmp_path: Path) -> None:
    app, headers, _home = _setup_runtime(tmp_path)
    with TestClient(app) as client:
        provider = _create_provider(client, headers, name="Remote", is_local=False)
        model_pk = _create_model(client, headers, provider["id"], model_id="remote-model")
        agent, session = _create_agent_session(client, headers, models=[model_pk])
        fake_model = FakeChatModel(
            [AIMessage(content="remote ok"), AIMessage(content="remote ok 2")]
        )
        app.state.runner.model_factory = lambda _config, _provider, _model: fake_model

        first = client.post(
            f"/api/v1/sessions/{session['id']}/prompt",
            headers=headers,
            json={"content": "send to remote?"},
        )
        assert first.status_code == 409, first.text
        assert first.json()["error"]["code"] == "privacy.remote_confirmation_required"

        confirmed = client.post(
            f"/api/v1/sessions/{session['id']}/prompt",
            headers=headers,
            json={"content": "send to remote?", "confirm_remote": True},
        )
        assert confirmed.status_code == 200, confirmed.text
        assert confirmed.json()["content"] == "remote ok"
        config_path = tmp_path / "home" / ".freestudio" / "agents" / agent["id"] / "agent.json"
        config = json.loads(config_path.read_text(encoding="utf-8"))
        assert provider["id"] in config["remote_consent_providers"]

        remembered = client.post(
            f"/api/v1/sessions/{session['id']}/prompt",
            headers=headers,
            json={"content": "second message"},
        )
        assert remembered.status_code == 200, remembered.text
        assert remembered.json()["content"] == "remote ok 2"

        updated = client.patch(
            f"/api/v1/agents/{agent['id']}",
            headers=headers,
            json={"local_only": True},
        )
        assert updated.status_code == 200, updated.text
        blocked = client.post(
            f"/api/v1/sessions/{session['id']}/prompt",
            headers=headers,
            json={"content": "blocked", "confirm_remote": True},
        )
        assert blocked.status_code == 403, blocked.text
        assert blocked.json()["error"]["code"] == "privacy.local_only"


def test_system_prompt_variables_history_and_restore(tmp_path: Path) -> None:
    app, headers, _home = _setup_runtime(tmp_path)
    with TestClient(app) as client:
        provider = _create_provider(client, headers)
        model_pk = _create_model(client, headers, provider["id"])
        prompt_template = (
            "Agent={{agent_name}} Session={{session_title}} WS={{workspace_path}} "
            "Date={{current_date}} Time={{current_time}} Unknown={{missing_var}}"
        )
        agent, session = _create_agent_session(
            client,
            headers,
            models=[model_pk],
            name="Prompt Agent",
            extra={"system_prompt": prompt_template},
        )
        assert session["title"] == "Section C"
        fake_model = FakeChatModel([AIMessage(content="rendered")])
        app.state.runner.model_factory = lambda _config, _provider, _model: fake_model
        response = client.post(
            f"/api/v1/sessions/{session['id']}/prompt",
            headers=headers,
            json={"content": "check prompt"},
        )
        assert response.status_code == 200, response.text
        system_prompt = str(fake_model.calls[0]["messages"][0].content)
        assert "Agent=Prompt Agent" in system_prompt
        assert "Session=Section C" in system_prompt
        assert re.search(r"Date=\d{4}-\d{2}-\d{2}", system_prompt)
        assert re.search(r"Time=\d{2}:\d{2}:\d{2}", system_prompt)
        assert "default_workspace" in system_prompt
        assert "{{missing_var}}" in system_prompt

        for next_prompt in ("Agent={{agent_name}} v2", "Agent={{agent_name}} v3"):
            updated = client.patch(
                f"/api/v1/agents/{agent['id']}",
                headers=headers,
                json={"system_prompt": next_prompt},
            )
            assert updated.status_code == 200, updated.text
        detail = client.get(f"/api/v1/agents/{agent['id']}/config", headers=headers).json()
        assert detail["system_prompt"] == "Agent={{agent_name}} v3"
        history_contents = [entry["content"] for entry in detail["system_prompt_history"]]
        assert history_contents == [prompt_template, "Agent={{agent_name}} v2"]


def test_queued_prompt_runs_after_current_run_completes(tmp_path: Path) -> None:
    app, headers, _home = _setup_runtime(tmp_path)
    with TestClient(app) as client:
        provider = _create_provider(client, headers)
        model_pk = _create_model(client, headers, provider["id"])
        _agent, session = _create_agent_session(client, headers, models=[model_pk])
        entered = threading.Event()
        release = threading.Event()

        class GatedModel(FakeChatModel):
            def __init__(self) -> None:
                super().__init__(
                    [AIMessage(content="first answer"), AIMessage(content="second answer")]
                )
                self._calls = 0

            def _stream(self, messages, **kwargs):  # type: ignore[no-untyped-def]
                index = self._calls
                self._calls += 1
                if index == 0:
                    entered.set()
                    release.wait(timeout=10)
                yield from super()._stream(messages, **kwargs)

        model = GatedModel()
        app.state.runner.model_factory = lambda _config, _provider, _model: model
        holder: dict = {}

        def first_run() -> None:
            try:
                holder["result"] = app.state.runner.run_prompt(session["id"], "first prompt")
            except BaseException as exc:  # noqa: BLE001
                holder["error"] = exc

        thread = threading.Thread(target=first_run)
        thread.start()
        assert entered.wait(timeout=5)
        queued = client.post(
            f"/api/v1/sessions/{session['id']}/prompt",
            headers=headers,
            json={"content": "second prompt", "delivery": "queue"},
        )
        assert queued.status_code == 200, queued.text
        assert queued.json()["status"] == "queued"
        release.set()
        thread.join(timeout=10)
        assert not thread.is_alive()
        assert "error" not in holder, holder.get("error")
        assert holder["result"].content == "first answer"

        def all_done():
            messages = client.get(
                f"/api/v1/sessions/{session['id']}/messages", headers=headers
            ).json()
            answers = [
                message["content"]["text"] for message in messages if message["role"] == "assistant"
            ]
            return messages if answers == ["first answer", "second answer"] else None

        messages = _wait_for(all_done)
        users = [message["content"]["text"] for message in messages if message["role"] == "user"]
        assert users == ["first prompt", "second prompt"]
        # The queued message no longer carries its pending badge after being claimed.
        assert all(not message["content"].get("queued") for message in messages)
        events = _events(app, session["id"])
        assert any(
            event_type == "run.started" and payload.get("trigger") == "queued"
            for event_type, payload in events
        )


def test_steer_prompt_is_injected_before_next_model_call(tmp_path: Path) -> None:
    app, headers, home = _setup_runtime(tmp_path)
    with TestClient(app) as client:
        provider = _create_provider(client, headers)
        model_pk = _create_model(client, headers, provider["id"])
        agent, session = _create_agent_session(client, headers, models=[model_pk])
        workspace = home / ".freestudio" / "agents" / agent["id"] / "default_workspace"
        entered_second = threading.Event()
        release = threading.Event()

        class GatedToolModel(FakeChatModel):
            def __init__(self) -> None:
                super().__init__(
                    [
                        AIMessage(
                            content="",
                            tool_calls=[
                                {
                                    "id": "call_one",
                                    "name": "write_file",
                                    "args": {"path": "/one.txt", "content": "one"},
                                }
                            ],
                        ),
                        AIMessage(
                            content="",
                            tool_calls=[
                                {
                                    "id": "call_two",
                                    "name": "write_file",
                                    "args": {"path": "/two.txt", "content": "two"},
                                }
                            ],
                        ),
                        AIMessage(content="steered final"),
                    ]
                )
                self._calls = 0

            def _stream(self, messages, **kwargs):  # type: ignore[no-untyped-def]
                index = self._calls
                self._calls += 1
                if index == 1:
                    entered_second.set()
                    release.wait(timeout=10)
                yield from super()._stream(messages, **kwargs)

        model = GatedToolModel()
        app.state.runner.model_factory = lambda _config, _provider, _model: model
        holder: dict = {}

        def first_run() -> None:
            try:
                holder["result"] = app.state.runner.run_prompt(session["id"], "start work")
            except BaseException as exc:  # noqa: BLE001
                holder["error"] = exc

        thread = threading.Thread(target=first_run)
        thread.start()
        assert entered_second.wait(timeout=5)
        steered = client.post(
            f"/api/v1/sessions/{session['id']}/prompt",
            headers=headers,
            json={"content": "steer me", "delivery": "steer"},
        )
        assert steered.status_code == 200, steered.text
        assert steered.json()["status"] == "queued"
        release.set()
        thread.join(timeout=10)
        assert not thread.is_alive()
        assert "error" not in holder, holder.get("error")
        assert holder["result"].content == "steered final"
        assert (workspace / "one.txt").read_text(encoding="utf-8") == "one"
        assert (workspace / "two.txt").read_text(encoding="utf-8") == "two"
        third_call_messages = model.calls[2]["messages"]
        texts = [str(getattr(message, "content", "")) for message in third_call_messages]
        assert any("steer me" in text for text in texts)
        events = _events(app, session["id"])
        assert any(
            event_type == "message.injected" and payload.get("content") == "steer me"
            for event_type, payload in events
        )
        messages = client.get(f"/api/v1/sessions/{session['id']}/messages", headers=headers).json()
        users = [message["content"]["text"] for message in messages if message["role"] == "user"]
        assert users == ["start work", "steer me"]


def test_git_workspace_snapshot_restore_on_revert_and_tool_render_contract(
    tmp_path: Path,
) -> None:
    app, headers, home = _setup_runtime(tmp_path)
    with TestClient(app) as client:
        provider = _create_provider(client, headers)
        model_pk = _create_model(client, headers, provider["id"])
        agent, session = _create_agent_session(client, headers, models=[model_pk])
        workspace = home / ".freestudio" / "agents" / agent["id"] / "default_workspace"
        workspace.mkdir(parents=True, exist_ok=True)
        subprocess.run(["git", "init", "-q", str(workspace)], check=True)
        (workspace / "base.txt").write_text("base\n", encoding="utf-8")

        fake_model = FakeChatModel(
            [
                AIMessage(
                    content="",
                    tool_calls=[
                        {
                            "id": "call_create",
                            "name": "write_file",
                            "args": {"path": "/created.txt", "content": "new content"},
                        }
                    ],
                ),
                AIMessage(content="created file"),
            ]
        )
        app.state.runner.model_factory = lambda _config, _provider, _model: fake_model
        first = client.post(
            f"/api/v1/sessions/{session['id']}/prompt",
            headers=headers,
            json={"content": "create a file"},
        )
        assert first.status_code == 200, first.text
        assert (workspace / "created.txt").exists()
        calls = client.get(f"/api/v1/sessions/{session['id']}/tool-calls", headers=headers).json()
        assert calls[0]["result"]["render"]["type"] == "file"
        assert calls[0]["result"]["render"]["version"] == 1
        assert calls[0]["result"]["render"]["payload"]["path"] == "/created.txt"

        messages = client.get(f"/api/v1/sessions/{session['id']}/messages", headers=headers).json()
        user_message_id = next(m["id"] for m in messages if m["role"] == "user")
        staged = client.post(
            f"/api/v1/sessions/{session['id']}/revert/stage",
            headers=headers,
            json={"message_id": user_message_id},
        )
        assert staged.status_code == 200, staged.text
        committed = client.post(f"/api/v1/sessions/{session['id']}/revert/commit", headers=headers)
        assert committed.status_code == 200, committed.text
        assert not (workspace / "created.txt").exists()
        assert (workspace / "base.txt").read_text(encoding="utf-8") == "base\n"
        events = _events(app, session["id"])
        committed_events = [
            payload for event_type, payload in events if event_type == "revert.committed"
        ]
        assert committed_events and committed_events[-1]["file_snapshot_restored"] is True
