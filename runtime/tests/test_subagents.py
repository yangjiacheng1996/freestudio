from __future__ import annotations

import json
import threading
import time
from pathlib import Path

from fastapi.testclient import TestClient
from freechain.chat_models import FakeChatModel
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


def _agent_and_session(
    client: TestClient, headers: dict[str, str], model_pk: str, name: str
) -> tuple[dict, dict]:
    agent = client.post(
        "/api/v1/agents",
        headers=headers,
        json={"name": name, "template_id": "code", "model_pk": model_pk},
    ).json()
    session = client.post(
        f"/api/v1/agents/{agent['id']}/sessions",
        headers=headers,
        json={"title": f"{name} parent"},
    ).json()
    return agent, session


def _wait_for(predicate, timeout: float = 8.0):
    deadline = time.monotonic() + timeout
    last = None
    while time.monotonic() < deadline:
        last = predicate()
        if last:
            return last
        time.sleep(0.05)
    raise AssertionError(f"condition not met in {timeout}s; last={last!r}")


def test_subagent_background_spawn_report_and_children_api(tmp_path: Path) -> None:
    app, headers, _home = _setup_runtime(tmp_path)
    with TestClient(app) as client:
        model_pk = _create_provider_and_model(client, headers)
        _agent, session = _agent_and_session(client, headers, model_pk, "Subagent Parent")

        parent_model = FakeChatModel(
            [
                AIMessage(
                    content="",
                    tool_calls=[
                        {
                            "id": "call_sub_1",
                            "name": "subagent",
                            "args": {
                                "agent": "general",
                                "description": "分析示例问题",
                                "prompt": "请分析当前工作区并给出结论。",
                            },
                        }
                    ],
                ),
                AIMessage(content="已派发子智能体，等待结果。"),
                AIMessage(content="已收到子智能体结果：子智能体最终结果。"),
            ]
        )
        child_model = FakeChatModel([AIMessage(content="子智能体最终结果")])

        def factory(config, _provider, _model):
            if config.get("active_subagent_type") == "general":
                return child_model
            return parent_model

        app.state.runner.model_factory = factory
        response = client.post(
            f"/api/v1/sessions/{session['id']}/prompt",
            headers=headers,
            json={"content": "请派发子智能体处理这个任务"},
        )
        assert response.status_code == 200, response.text
        assert response.json()["content"] == "已派发子智能体，等待结果。"

        # Parent received the background report and woke up to answer it.
        def parent_ready():
            messages = client.get(
                f"/api/v1/sessions/{session['id']}/messages", headers=headers
            ).json()
            final = [m for m in messages if m["role"] == "assistant"]
            return messages if len(final) >= 2 else None

        parent_messages = _wait_for(parent_ready)
        roles = [m["role"] for m in parent_messages]
        assert roles == ["user", "assistant", "subagent_result", "assistant"]
        assert parent_messages[-1]["content"]["text"] == "已收到子智能体结果：子智能体最终结果。"
        report = parent_messages[2]["content"]
        assert report["type"] == "subagent_result"
        assert report["agent"] == "general"
        assert report["description"] == "分析示例问题"
        assert report["state"] == "completed"
        assert report["text"] == "子智能体最终结果"
        assert "background-result" in report["model_text"]

        children = client.get(f"/api/v1/sessions/{session['id']}/children", headers=headers)
        assert children.status_code == 200, children.text
        child_items = children.json()
        assert len(child_items) == 1
        child = child_items[0]
        assert child["parent_session_id"] == session["id"]
        assert child["subagent_type"] == "general"
        assert child["title"] == "分析示例问题"
        assert child["status"] == "idle"
        assert child["last_run_status"] == "completed"
        assert child["summary"] == "子智能体最终结果"
        assert child["parent_tool_call_id"] == "call_sub_1"

        # Child sessions are hidden from the sidebar session list.
        sessions = client.get(f"/api/v1/agents/{_agent['id']}/sessions", headers=headers).json()
        assert [item["id"] for item in sessions] == [session["id"]]

        child_detail = client.get(f"/api/v1/sessions/{child['id']}", headers=headers).json()
        assert child_detail["parent_session_id"] == session["id"]
        assert child_detail["subagent_type"] == "general"

        child_messages = client.get(
            f"/api/v1/sessions/{child['id']}/messages", headers=headers
        ).json()
        assert [item["role"] for item in child_messages] == ["user", "assistant"]
        assert child_messages[0]["content"]["text"] == "请分析当前工作区并给出结论。"
        assert child_messages[1]["content"]["text"] == "子智能体最终结果"

        # Parent's tool call is linked and completed.
        tool_calls = client.get(
            f"/api/v1/sessions/{session['id']}/tool-calls", headers=headers
        ).json()
        assert any(
            call["id"] == "call_sub_1"
            and call["tool_name"] == "subagent"
            and call["status"] == "completed"
            and child["id"] in str(call["result"])
            for call in tool_calls
        )

        # Parent events include live subagent lifecycle and report delivery.
        with app.state.db.connection() as conn:
            rows = conn.execute(
                "SELECT type, payload_json FROM events WHERE session_id=? ORDER BY seq",
                (session["id"],),
            ).fetchall()
        events = [(str(row["type"]), json.loads(row["payload_json"])) for row in rows]
        event_types = [event_type for event_type, _payload in events]
        assert "subagent.started" in event_types
        assert "subagent.completed" in event_types
        assert "subagent.report" in event_types
        started = next(
            payload for event_type, payload in events if event_type == "subagent.started"
        )
        assert started["child_session_id"] == child["id"]
        assert started["tool_call_id"] == "call_sub_1"

        # Parent system prompt advertised the subagent tool; child got its own prompt.
        parent_system = "\n".join(
            str(getattr(message, "content", "")) for message in parent_model.calls[0]["messages"]
        )
        assert "subagent" in parent_system.lower()
        child_system = "\n".join(
            str(getattr(message, "content", "")) for message in child_model.calls[0]["messages"]
        )
        assert "subagent spawned by another session" in child_system.lower()
        assert "general-purpose subagent" in child_system.lower()
        bound_parent_tools = {
            schema["function"]["name"]
            for schema in parent_model.calls[0]["kwargs"].get("tools", [])
        }
        assert "subagent" in bound_parent_tools
        # DefaultGoalReviewer avoids hidden goal-review model calls; 2 parent loop calls + 1 wake.
        assert len(parent_model.calls) == 3
        assert len(child_model.calls) == 1


def test_explore_subagent_is_read_only(tmp_path: Path) -> None:
    app, headers, _home = _setup_runtime(tmp_path)
    with TestClient(app) as client:
        model_pk = _create_provider_and_model(client, headers)
        _agent, session = _agent_and_session(client, headers, model_pk, "Explore Parent")
        parent_model = FakeChatModel(
            [
                AIMessage(
                    content="",
                    tool_calls=[
                        {
                            "id": "call_explore_1",
                            "name": "subagent",
                            "args": {
                                "agent": "explore",
                                "description": "只读探索",
                                "prompt": "查找工作区里的文件。",
                            },
                        }
                    ],
                ),
                AIMessage(content="探索已派发。"),
                AIMessage(content="探索结果已收到。"),
            ]
        )
        child_model = FakeChatModel([AIMessage(content="找到 0 个文件。")])

        def factory(config, _provider, _model):
            if config.get("active_subagent_type") == "explore":
                return child_model
            return parent_model

        app.state.runner.model_factory = factory
        response = client.post(
            f"/api/v1/sessions/{session['id']}/prompt",
            headers=headers,
            json={"content": "只读探索项目"},
        )
        assert response.status_code == 200, response.text

        def done():
            children = client.get(
                f"/api/v1/sessions/{session['id']}/children", headers=headers
            ).json()
            if children and children[0]["last_run_status"] == "completed":
                return children[0]
            return None

        child = _wait_for(done)
        assert child["subagent_type"] == "explore"
        assert child["summary"] == "找到 0 个文件。"

        bound_tools = {
            schema["function"]["name"] for schema in child_model.calls[0]["kwargs"].get("tools", [])
        }
        assert "read_file" in bound_tools
        assert "grep_search" in bound_tools
        assert "write_file" not in bound_tools
        assert "edit_file" not in bound_tools
        assert "run_command" not in bound_tools
        assert "subagent" not in bound_tools
        child_system = "\n".join(
            str(getattr(message, "content", "")) for message in child_model.calls[0]["messages"]
        )
        assert "read-only exploration subagent" in child_system.lower()


def test_subagent_continuation_by_session_id(tmp_path: Path) -> None:
    app, headers, _home = _setup_runtime(tmp_path)
    with TestClient(app) as client:
        model_pk = _create_provider_and_model(client, headers)
        _agent, session = _agent_and_session(client, headers, model_pk, "Continue Parent")
        parent_model = FakeChatModel(
            [
                AIMessage(
                    content="",
                    tool_calls=[
                        {
                            "id": "call_a",
                            "name": "subagent",
                            "args": {
                                "agent": "general",
                                "description": "第一轮",
                                "prompt": "第一次任务",
                            },
                        }
                    ],
                ),
                AIMessage(content="第一轮派发。"),
                AIMessage(content="第一轮完成。"),
                AIMessage(
                    content="",
                    tool_calls=[
                        {
                            "id": "call_b",
                            "name": "subagent",
                            "args": {
                                "agent": "general",
                                "description": "第二轮",
                                "prompt": "第二次任务",
                                "sessionID": "PENDING_CHILD_ID",
                            },
                        }
                    ],
                ),
                AIMessage(content="第二轮派发。"),
                AIMessage(content="第二轮完成。"),
            ]
        )
        child_model = FakeChatModel([AIMessage(content="子结果 1"), AIMessage(content="子结果 2")])

        def factory(config, _provider, _model):
            if config.get("active_subagent_type") == "general":
                return child_model
            return parent_model

        app.state.runner.model_factory = factory
        first = client.post(
            f"/api/v1/sessions/{session['id']}/prompt",
            headers=headers,
            json={"content": "开始第一次"},
        )
        assert first.status_code == 200, first.text
        assert first.json()["content"] == "第一轮派发。"

        def first_done():
            messages = client.get(
                f"/api/v1/sessions/{session['id']}/messages", headers=headers
            ).json()
            if any(m["role"] == "subagent_result" for m in messages) and any(
                m["role"] == "assistant" and m["content"].get("text") == "第一轮完成。"
                for m in messages
            ):
                return messages
            return None

        _wait_for(first_done)
        children = client.get(f"/api/v1/sessions/{session['id']}/children", headers=headers).json()
        assert len(children) == 1
        child_id = children[0]["id"]
        for response in parent_model._responses:
            for call in getattr(response, "tool_calls", None) or []:
                args = call.get("args", {})
                if args.get("sessionID") == "PENDING_CHILD_ID":
                    args["sessionID"] = child_id

        second = client.post(
            f"/api/v1/sessions/{session['id']}/prompt",
            headers=headers,
            json={"content": "继续第二轮"},
        )
        assert second.status_code == 200, second.text
        assert second.json()["content"] == "第二轮派发。"

        def second_done():
            messages = client.get(
                f"/api/v1/sessions/{session['id']}/messages", headers=headers
            ).json()
            reports = [m for m in messages if m["role"] == "subagent_result"]
            final = [
                m
                for m in messages
                if m["role"] == "assistant" and m["content"].get("text") == "第二轮完成。"
            ]
            return messages if len(reports) >= 2 and final else None

        messages2 = _wait_for(second_done)
        reports2 = [m for m in messages2 if m["role"] == "subagent_result"]
        assert [item["content"]["text"] for item in reports2] == ["子结果 1", "子结果 2"]

        child_messages = client.get(f"/api/v1/sessions/{child_id}/messages", headers=headers).json()
        assert [item["role"] for item in child_messages] == [
            "user",
            "assistant",
            "user",
            "assistant",
        ]
        assert [item["content"]["text"] for item in child_messages] == [
            "第一次任务",
            "子结果 1",
            "第二次任务",
            "子结果 2",
        ]
        children_after = client.get(
            f"/api/v1/sessions/{session['id']}/children", headers=headers
        ).json()
        assert len(children_after) == 1
        tool_calls = client.get(
            f"/api/v1/sessions/{session['id']}/tool-calls", headers=headers
        ).json()
        subagent_calls = [call for call in tool_calls if call["tool_name"] == "subagent"]
        assert len(subagent_calls) == 2
        assert subagent_calls[1]["args"]["sessionID"] == child_id


def test_subagent_depth_limit_and_custom_definition(tmp_path: Path) -> None:
    app, headers, home = _setup_runtime(tmp_path)
    with TestClient(app) as client:
        model_pk = _create_provider_and_model(client, headers)
        agent, session = _agent_and_session(client, headers, model_pk, "Depth Parent")
        config_path = home / ".freestudio" / "agents" / agent["id"] / "agent.json"
        config = json.loads(config_path.read_text(encoding="utf-8"))
        config["subagent_depth"] = 1
        config["subagents"] = {"general": {"can_delegate": True}}
        config_path.write_text(json.dumps(config, ensure_ascii=False, indent=2), encoding="utf-8")

        parent_model = FakeChatModel(
            [
                AIMessage(
                    content="",
                    tool_calls=[
                        {
                            "id": "call_outer",
                            "name": "subagent",
                            "args": {
                                "agent": "general",
                                "description": "外层任务",
                                "prompt": "尝试嵌套派发",
                            },
                        }
                    ],
                ),
                AIMessage(content="外层已派发。"),
                AIMessage(content="嵌套被拒绝，外层已完成。"),
            ]
        )
        child_model = FakeChatModel(
            [
                AIMessage(
                    content="",
                    tool_calls=[
                        {
                            "id": "call_nested",
                            "name": "subagent",
                            "args": {
                                "agent": "general",
                                "description": "内层任务",
                                "prompt": "不应被派发",
                            },
                        }
                    ],
                ),
                AIMessage(content="无法继续派发，返回外层结果。"),
            ]
        )

        def factory(config, _provider, _model):
            if config.get("active_subagent_type") == "general":
                return child_model
            return parent_model

        app.state.runner.model_factory = factory
        response = client.post(
            f"/api/v1/sessions/{session['id']}/prompt",
            headers=headers,
            json={"content": "测试嵌套深度"},
        )
        assert response.status_code == 200, response.text

        def done():
            messages = client.get(
                f"/api/v1/sessions/{session['id']}/messages", headers=headers
            ).json()
            return messages if any(m["role"] == "subagent_result" for m in messages) else None

        parent_messages = _wait_for(done)
        report = next(m for m in parent_messages if m["role"] == "subagent_result")
        assert report["content"]["text"] == "无法继续派发，返回外层结果。"
        children = client.get(f"/api/v1/sessions/{session['id']}/children", headers=headers).json()
        assert len(children) == 1
        child_id = children[0]["id"]
        child_children = client.get(f"/api/v1/sessions/{child_id}/children", headers=headers).json()
        assert child_children == []
        child_tool_calls = client.get(
            f"/api/v1/sessions/{child_id}/tool-calls", headers=headers
        ).json()
        nested_call = next(call for call in child_tool_calls if call["id"] == "call_nested")
        assert nested_call["status"] == "failed"
        assert "depth limit reached" in str(nested_call["result"])


def test_child_tool_approval_and_parent_wake_after_resume(tmp_path: Path) -> None:
    app, headers, home = _setup_runtime(tmp_path)
    with TestClient(app) as client:
        model_pk = _create_provider_and_model(client, headers)
        agent, session = _agent_and_session(client, headers, model_pk, "Approve Parent")
        strict = client.put(
            f"/api/v1/agents/{agent['id']}/tool-permissions",
            headers=headers,
            json={"preset": "strict", "rules": []},
        )
        assert strict.status_code == 200, strict.text
        parent_model = FakeChatModel(
            [
                AIMessage(
                    content="",
                    tool_calls=[
                        {
                            "id": "call_child_write",
                            "name": "subagent",
                            "args": {
                                "agent": "general",
                                "description": "写入文件",
                                "prompt": "创建 created.txt",
                            },
                        }
                    ],
                ),
                AIMessage(content="子智能体已派发。"),
                AIMessage(content="子智能体写文件完成。"),
            ]
        )
        child_model = FakeChatModel(
            [
                AIMessage(
                    content="",
                    tool_calls=[
                        {
                            "id": "call_write_child",
                            "name": "write_file",
                            "args": {"path": "/created.txt", "content": "hello"},
                        }
                    ],
                ),
                AIMessage(content="文件已创建。"),
            ]
        )

        def factory(config, _provider, _model):
            if config.get("active_subagent_type") == "general":
                return child_model
            return parent_model

        app.state.runner.model_factory = factory
        response = client.post(
            f"/api/v1/sessions/{session['id']}/prompt",
            headers=headers,
            json={"content": "派发子智能体写文件"},
        )
        assert response.status_code == 200, response.text
        assert response.json()["content"] == "子智能体已派发。"

        def waiting():
            children = client.get(
                f"/api/v1/sessions/{session['id']}/children", headers=headers
            ).json()
            if children and children[0]["status"] == "waiting_input":
                return children[0]
            return None

        child = _wait_for(waiting)
        child_id = child["id"]
        child_pending = client.get(
            f"/api/v1/sessions/{child_id}/interactions?status=pending", headers=headers
        ).json()
        assert child_pending == []
        pending = client.get(
            f"/api/v1/sessions/{session['id']}/interactions?status=pending", headers=headers
        ).json()
        assert len(pending) == 1
        interaction = pending[0]
        assert interaction["kind"] == "tool_approval"
        assert interaction["session_id"] == session["id"]
        assert interaction["origin_session_id"] == child_id
        assert interaction["origin_subagent_type"] == "general"
        assert interaction["request"]["metadata"]["origin_session_id"] == child_id
        workspace = home / ".freestudio" / "agents" / agent["id"] / "default_workspace"
        assert not (workspace / "created.txt").exists()

        # Parent has not received a final report while the child waits for approval.
        parent_messages = client.get(
            f"/api/v1/sessions/{session['id']}/messages", headers=headers
        ).json()
        assert not any(m["role"] == "subagent_result" for m in parent_messages)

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
        assert (workspace / "created.txt").read_text(encoding="utf-8") == "hello"

        def parent_after_resume():
            messages = client.get(
                f"/api/v1/sessions/{session['id']}/messages", headers=headers
            ).json()
            if any(m["role"] == "subagent_result" for m in messages) and any(
                m["role"] == "assistant" and m["content"].get("text") == "子智能体写文件完成。"
                for m in messages
            ):
                return messages
            return None

        parent_messages = _wait_for(parent_after_resume)
        report = next(m for m in parent_messages if m["role"] == "subagent_result")
        assert report["content"]["text"] == "文件已创建。"
        children = client.get(f"/api/v1/sessions/{session['id']}/children", headers=headers).json()
        assert children[0]["status"] == "idle"
        assert children[0]["last_run_status"] == "completed"
        assert children[0]["summary"] == "文件已创建。"


def test_parent_cancel_stops_child_tree_and_suppresses_report(tmp_path: Path) -> None:
    app, headers, _home = _setup_runtime(tmp_path)
    with TestClient(app) as client:
        model_pk = _create_provider_and_model(client, headers)
        _agent, session = _agent_and_session(client, headers, model_pk, "Cancel Parent")
        parent_model = FakeChatModel(
            [
                AIMessage(
                    content="",
                    tool_calls=[
                        {
                            "id": "call_cancel_child",
                            "name": "subagent",
                            "args": {
                                "agent": "general",
                                "description": "慢任务",
                                "prompt": "慢慢处理",
                            },
                        }
                    ],
                ),
                AIMessage(content="已派发慢任务。"),
                AIMessage(content="不应被唤醒。"),
            ]
        )
        child_model = FakeChatModel([AIMessage(content="迟到的结果")])
        started = threading.Event()
        release = threading.Event()
        original_next = child_model._next

        def slow_next():
            started.set()
            release.wait(timeout=5)
            return original_next()

        child_model._next = slow_next  # type: ignore[method-assign]

        def factory(config, _provider, _model):
            if config.get("active_subagent_type") == "general":
                return child_model
            return parent_model

        app.state.runner.model_factory = factory
        response = client.post(
            f"/api/v1/sessions/{session['id']}/prompt",
            headers=headers,
            json={"content": "派发后我会取消"},
        )
        assert response.status_code == 200, response.text
        assert response.json()["content"] == "已派发慢任务。"
        assert started.wait(timeout=5), "child model was not invoked"

        interrupted = client.post(f"/api/v1/sessions/{session['id']}/interrupt", headers=headers)
        assert interrupted.status_code == 200, interrupted.text
        assert interrupted.json()["cancelled"] is True
        assert "子智能体" in interrupted.json()["message"]
        release.set()

        def child_cancelled():
            children = client.get(
                f"/api/v1/sessions/{session['id']}/children", headers=headers
            ).json()
            if children and children[0]["last_run_status"] == "cancelled":
                return children[0]
            return None

        child = _wait_for(child_cancelled)
        assert child["status"] == "idle"
        time.sleep(0.3)
        parent_messages = client.get(
            f"/api/v1/sessions/{session['id']}/messages", headers=headers
        ).json()
        assert [m["role"] for m in parent_messages] == ["user", "assistant"]
        with app.state.db.connection() as conn:
            reports = conn.execute(
                "SELECT COUNT(*) AS count FROM subagent_reports WHERE parent_session_id=?",
                (session["id"],),
            ).fetchone()
            event_types = [
                str(row["type"])
                for row in conn.execute(
                    "SELECT type FROM events WHERE session_id=? ORDER BY seq",
                    (session["id"],),
                ).fetchall()
            ]
        assert int(reports["count"]) == 0
        assert "subagent.cancelled" in event_types
        assert "subagent.report" not in event_types
        assert len(parent_model.calls) == 2


def test_deleting_parent_session_cascades_to_children(tmp_path: Path) -> None:
    app, headers, _home = _setup_runtime(tmp_path)
    with TestClient(app) as client:
        model_pk = _create_provider_and_model(client, headers)
        _agent, session = _agent_and_session(client, headers, model_pk, "Delete Parent")
        parent_model = FakeChatModel(
            [
                AIMessage(
                    content="",
                    tool_calls=[
                        {
                            "id": "call_delete_spawn",
                            "name": "subagent",
                            "args": {
                                "agent": "explore",
                                "description": "探索",
                                "prompt": "查找",
                            },
                        }
                    ],
                ),
                AIMessage(content="已派发。"),
                AIMessage(content="完成。"),
            ]
        )
        child_model = FakeChatModel([AIMessage(content="结果")])

        def factory(config, _provider, _model):
            if config.get("active_subagent_type") == "explore":
                return child_model
            return parent_model

        app.state.runner.model_factory = factory
        response = client.post(
            f"/api/v1/sessions/{session['id']}/prompt",
            headers=headers,
            json={"content": "派发后删除"},
        )
        assert response.status_code == 200, response.text

        def child_done():
            children = client.get(
                f"/api/v1/sessions/{session['id']}/children", headers=headers
            ).json()
            if children and children[0]["last_run_status"] == "completed":
                return children[0]
            return None

        child = _wait_for(child_done)
        deleted = client.delete(f"/api/v1/sessions/{session['id']}", headers=headers)
        assert deleted.status_code == 204
        child_after = client.get(f"/api/v1/sessions/{child['id']}", headers=headers)
        assert child_after.status_code == 404
