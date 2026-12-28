from __future__ import annotations

import json
from pathlib import Path

from fastapi.testclient import TestClient
from freechain.chat_models import FakeChatModel
from freechain.messages import AIMessage, AIMessageChunk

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


def _create_provider_and_model(
    client: TestClient,
    headers: dict[str, str],
    *,
    context_length: int = 32768,
    max_output: int | None = None,
) -> str:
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
            "context_length": context_length,
            "max_output": max_output,
        },
    ).json()
    return str(model["id"])


def _agent_and_session(client: TestClient, headers: dict[str, str], model_pk: str, name: str):
    agent = client.post(
        "/api/v1/agents",
        headers=headers,
        json={"name": name, "template_id": "code", "model_pk": model_pk},
    ).json()
    session = client.post(
        f"/api/v1/agents/{agent['id']}/sessions",
        headers=headers,
        json={"title": f"{name} session"},
    ).json()
    return agent, session


def test_streaming_events_reasoning_usage_and_context_api(tmp_path: Path) -> None:
    app, headers, _home = _setup_runtime(tmp_path)
    with TestClient(app) as client:
        model_pk = _create_provider_and_model(client, headers)
        _agent, session = _agent_and_session(client, headers, model_pk, "Streaming")
        fake_model = FakeChatModel(
            [
                [
                    AIMessageChunk(content="<thinking>先分析问题</thinking>你"),
                    AIMessageChunk(
                        content="好",
                        usage_metadata={
                            "input_tokens": 120,
                            "output_tokens": 8,
                            "total_tokens": 128,
                        },
                    ),
                ]
            ]
        )
        app.state.runner.model_factory = lambda _config, _provider, _model: fake_model
        response = client.post(
            f"/api/v1/sessions/{session['id']}/prompt",
            headers=headers,
            json={"content": "打个招呼"},
        )
        assert response.status_code == 200, response.text
        assert response.json()["content"] == "你好"

        with app.state.db.connection() as conn:
            rows = conn.execute(
                "SELECT type, payload_json FROM events WHERE session_id=? ORDER BY seq",
                (session["id"],),
            ).fetchall()
        events = [(str(row["type"]), json.loads(row["payload_json"])) for row in rows]
        types = [event_type for event_type, _payload in events]
        assert "run.activity" in types
        assert "message.delta" in types
        assert "reasoning.delta" in types
        assert "context.usage" in types
        assert "run.completed" in types
        deltas = "".join(
            str(payload.get("delta", ""))
            for event_type, payload in events
            if event_type == "message.delta"
        )
        assert deltas == "你好"
        reasoning = "".join(
            str(payload.get("delta", ""))
            for event_type, payload in events
            if event_type == "reasoning.delta"
        )
        assert reasoning == "先分析问题"
        activity_phases = [
            str(payload.get("phase"))
            for event_type, payload in events
            if event_type == "run.activity"
        ]
        assert "thinking" in activity_phases
        assert "generating" in activity_phases

        messages = client.get(f"/api/v1/sessions/{session['id']}/messages", headers=headers).json()
        assistant = messages[-1]
        assert assistant["content"]["text"] == "你好"
        assert assistant["content"]["reasoning"] == "先分析问题"

        usage_events = [payload for event_type, payload in events if event_type == "context.usage"]
        assert usage_events[-1]["used_tokens"] == 128
        assert usage_events[-1]["estimated"] is False
        assert usage_events[-1]["source"] == "provider"
        breakdown = usage_events[-1]["breakdown"]
        assert breakdown["tools"] > 0
        assert breakdown["assistant"] >= 8
        assert sum(breakdown.values()) == 128

        context = client.get(f"/api/v1/sessions/{session['id']}/context", headers=headers)
        assert context.status_code == 200, context.text
        data = context.json()
        assert data["used_tokens"] == 128
        assert data["estimated"] is False
        assert data["source"] == "provider"
        assert data["context_length"] == 32768
        assert data["level"] == "ok"
        assert data["breakdown"] == breakdown


def test_manual_context_compaction_summarizes_checkpoint(tmp_path: Path) -> None:
    app, headers, home = _setup_runtime(tmp_path)
    with TestClient(app) as client:
        model_pk = _create_provider_and_model(client, headers, context_length=32768)
        agent, session = _agent_and_session(client, headers, model_pk, "Compaction")
        config_path = home / ".freestudio" / "agents" / agent["id"] / "agent.json"
        config = json.loads(config_path.read_text(encoding="utf-8"))
        config["context_policy"] = {
            "keep_recent_messages": 2,
            "keep_tool_results": 1,
            "warning_ratio": 0.5,
            "compact_ratio": 0.75,
        }
        config_path.write_text(json.dumps(config, ensure_ascii=False), encoding="utf-8")

        first_model = FakeChatModel([AIMessage(content="第一轮回答：" + "说明" * 160)])
        app.state.runner.model_factory = lambda _config, _provider, _model: first_model
        first = client.post(
            f"/api/v1/sessions/{session['id']}/prompt",
            headers=headers,
            json={"content": "第一轮问题：" + "背景" * 160},
        )
        assert first.status_code == 200, first.text
        second_model = FakeChatModel([AIMessage(content="第二轮回答：" + "细节" * 160)])
        app.state.runner.model_factory = lambda _config, _provider, _model: second_model
        second = client.post(
            f"/api/v1/sessions/{session['id']}/prompt",
            headers=headers,
            json={"content": "第二轮问题：" + "需求" * 160},
        )
        assert second.status_code == 200, second.text

        summary_model = FakeChatModel([AIMessage(content="这是压缩摘要")])
        app.state.runner.model_factory = lambda _config, _provider, _model: summary_model
        unconfirmed = client.post(
            f"/api/v1/sessions/{session['id']}/compact",
            headers=headers,
            json={"confirm": False},
        )
        assert unconfirmed.status_code == 400
        assert not summary_model.calls
        compacted = client.post(
            f"/api/v1/sessions/{session['id']}/compact",
            headers=headers,
            json={"confirm": True},
        )
        assert compacted.status_code == 200, compacted.text
        body = compacted.json()
        assert body["compacted"] is True
        assert summary_model.calls, "summary model was not invoked"
        assert "压缩" in body["message"]

        messages = client.get(f"/api/v1/sessions/{session['id']}/messages", headers=headers).json()
        assert any(message["role"] == "notice" for message in messages)
        assert any(
            "上下文已手动压缩" in (message["content"].get("text") or "") for message in messages
        )

        config = app.state.agents.read_agent_config(agent["id"])
        workspace = app.state.agents.active_workspace(agent["id"])[1]
        graph, _provider, _model = app.state.runner.build_agent(config, workspace)
        state = graph.get_state({"configurable": {"thread_id": session["id"]}})
        checkpoint_messages = state.values.get("messages", [])
        assert any(
            "压缩摘要" in str(getattr(message, "content", "")) for message in checkpoint_messages
        )

        third_model = FakeChatModel([AIMessage(content="压缩后回答")])
        app.state.runner.model_factory = lambda _config, _provider, _model: third_model
        third = client.post(
            f"/api/v1/sessions/{session['id']}/prompt",
            headers=headers,
            json={"content": "压缩后问题"},
        )
        assert third.status_code == 200, third.text
        assert third.json()["content"] == "压缩后回答"
        seen = "\n".join(
            str(getattr(message, "content", "")) for message in third_model.calls[0]["messages"]
        )
        assert "压缩摘要" in seen
        assert "压缩后问题" in seen

        context = client.get(f"/api/v1/sessions/{session['id']}/context", headers=headers).json()
        assert context["compactions"] >= 1


def test_revert_stage_clear_commit_and_edit_resend(tmp_path: Path) -> None:
    app, headers, _home = _setup_runtime(tmp_path)
    with TestClient(app) as client:
        model_pk = _create_provider_and_model(client, headers)
        _agent, session = _agent_and_session(client, headers, model_pk, "Revert")
        fake_model = FakeChatModel(
            [
                AIMessage(content="A-answer"),
                AIMessage(content="B-answer"),
                AIMessage(content="C-answer"),
            ]
        )
        app.state.runner.model_factory = lambda _config, _provider, _model: fake_model
        assert (
            client.post(
                f"/api/v1/sessions/{session['id']}/prompt",
                headers=headers,
                json={"content": "A-prompt"},
            ).status_code
            == 200
        )
        assert (
            client.post(
                f"/api/v1/sessions/{session['id']}/prompt",
                headers=headers,
                json={"content": "B-prompt"},
            ).status_code
            == 200
        )
        messages = client.get(f"/api/v1/sessions/{session['id']}/messages", headers=headers).json()
        assert [message["role"] for message in messages] == [
            "user",
            "assistant",
            "user",
            "assistant",
        ]
        prompt_b = messages[2]
        assistant_b = messages[3]

        invalid = client.post(
            f"/api/v1/sessions/{session['id']}/revert/stage",
            headers=headers,
            json={"message_id": assistant_b["id"]},
        )
        assert invalid.status_code == 422

        staged = client.post(
            f"/api/v1/sessions/{session['id']}/revert/stage",
            headers=headers,
            json={"message_id": prompt_b["id"]},
        )
        assert staged.status_code == 200, staged.text
        assert staged.json()["staged"] is True
        assert staged.json()["prompt_text"] == "B-prompt"
        hidden = client.get(f"/api/v1/sessions/{session['id']}/messages", headers=headers).json()
        assert [m["content"]["text"] for m in hidden] == ["A-prompt", "A-answer"]

        cleared = client.post(f"/api/v1/sessions/{session['id']}/revert/clear", headers=headers)
        assert cleared.status_code == 200, cleared.text
        assert cleared.json()["staged"] is False
        restored = client.get(f"/api/v1/sessions/{session['id']}/messages", headers=headers).json()
        assert len(restored) == 4

        staged_again = client.post(
            f"/api/v1/sessions/{session['id']}/revert/stage",
            headers=headers,
            json={"message_id": prompt_b["id"]},
        )
        assert staged_again.status_code == 200
        resent = client.post(
            f"/api/v1/sessions/{session['id']}/prompt",
            headers=headers,
            json={"content": "C-prompt"},
        )
        assert resent.status_code == 200, resent.text
        assert resent.json()["content"] == "C-answer"
        active = client.get(f"/api/v1/sessions/{session['id']}/messages", headers=headers).json()
        assert [m["content"]["text"] for m in active] == [
            "A-prompt",
            "A-answer",
            "C-prompt",
            "C-answer",
        ]
        assert (
            client.get(f"/api/v1/sessions/{session['id']}/revert", headers=headers).json()["staged"]
            is False
        )
        seen_messages = fake_model.calls[-1]["messages"]
        seen_text = "\n".join(str(getattr(message, "content", "")) for message in seen_messages)
        assert "A-prompt" in seen_text
        assert "B-prompt" not in seen_text
        assert "C-prompt" in seen_text


def test_auto_compaction_runs_before_model_when_over_budget(tmp_path: Path) -> None:
    app, headers, home = _setup_runtime(tmp_path)
    with TestClient(app) as client:
        model_pk = _create_provider_and_model(client, headers, context_length=2048, max_output=32)
        agent, session = _agent_and_session(client, headers, model_pk, "Auto Compact")
        config_path = home / ".freestudio" / "agents" / agent["id"] / "agent.json"
        config = json.loads(config_path.read_text(encoding="utf-8"))
        config["context_policy"] = {
            "keep_recent_messages": 2,
            "keep_tool_results": 1,
            "warning_ratio": 0.3,
            "compact_ratio": 0.5,
        }
        config_path.write_text(json.dumps(config, ensure_ascii=False), encoding="utf-8")

        first = FakeChatModel([AIMessage(content="第一轮回答：" + "说明" * 160)])
        app.state.runner.model_factory = lambda _config, _provider, _model: first
        assert (
            client.post(
                f"/api/v1/sessions/{session['id']}/prompt",
                headers=headers,
                json={"content": "第一轮问题：" + "背景" * 160},
            ).status_code
            == 200
        )
        second = FakeChatModel([AIMessage(content="第二轮回答：" + "细节" * 160)])
        app.state.runner.model_factory = lambda _config, _provider, _model: second
        assert (
            client.post(
                f"/api/v1/sessions/{session['id']}/prompt",
                headers=headers,
                json={"content": "第二轮问题：" + "需求" * 160},
            ).status_code
            == 200
        )
        third = FakeChatModel([AIMessage(content="自动压缩摘要"), AIMessage(content="第三轮回答")])
        app.state.runner.model_factory = lambda _config, _provider, _model: third
        response = client.post(
            f"/api/v1/sessions/{session['id']}/prompt",
            headers=headers,
            json={"content": "第三轮问题：" + "补充" * 160},
        )
        assert response.status_code == 200, response.text
        assert response.json()["content"] == "第三轮回答"

        with app.state.db.connection() as conn:
            row = conn.execute(
                "SELECT COUNT(*) AS count FROM events "
                "WHERE session_id=? AND type='context.compacted'",
                (session["id"],),
            ).fetchone()
        assert int(row["count"]) >= 1
        messages = client.get(f"/api/v1/sessions/{session['id']}/messages", headers=headers).json()
        assert any(message["role"] == "notice" for message in messages)
        main_call_messages = third.calls[-1]["messages"]
        joined = "\n".join(str(getattr(m, "content", "")) for m in main_call_messages)
        assert "自动压缩摘要" in joined
        assert "第三轮问题" in joined
