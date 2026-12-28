from __future__ import annotations

import json
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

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


def _create_model(client: TestClient, headers: dict[str, str]) -> tuple[dict, str]:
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
    return provider, str(model["id"])


def _create_agent(
    client: TestClient,
    headers: dict[str, str],
    model_pk: str,
    name: str = "Extension Agent",
    template_id: str = "code",
) -> tuple[dict, dict]:
    agent = client.post(
        "/api/v1/agents",
        headers=headers,
        json={"name": name, "template_id": template_id, "model_pk": model_pk},
    ).json()
    session = client.post(
        f"/api/v1/agents/{agent['id']}/sessions",
        headers=headers,
        json={"title": f"{name} session"},
    ).json()
    return agent, session


def _events(app, session_id: str) -> list[tuple[str, dict[str, Any]]]:
    with app.state.db.connection() as conn:
        rows = conn.execute(
            "SELECT type, payload_json FROM events WHERE session_id=? ORDER BY seq",
            (session_id,),
        ).fetchall()
    return [(str(row["type"]), json.loads(row["payload_json"])) for row in rows]


def _approve_pending(client: TestClient, headers: dict[str, str], prompt_body: dict) -> dict:
    assert prompt_body["status"] == "interrupted", prompt_body
    interaction = prompt_body["interaction"]
    assert interaction["kind"] == "tool_approval"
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
    return replied.json()


def _write_mcp_server(path: Path) -> None:
    path.write_text(
        """
import json
import sys

for line in sys.stdin:
    line = line.strip()
    if not line:
        continue
    request = json.loads(line)
    method = request.get("method")
    request_id = request.get("id")
    if request_id is None:
        continue
    if method == "initialize":
        result = {"protocolVersion": "2025-03-26", "serverInfo": {"name": "demo-mcp"}}
    elif method == "tools/list":
        result = {
            "tools": [
                {
                    "name": "echo",
                    "description": "Echo text through demo MCP server",
                    "inputSchema": {
                        "type": "object",
                        "properties": {"text": {"type": "string"}},
                        "required": ["text"],
                    },
                }
            ]
        }
    elif method == "tools/call":
        args = request.get("params", {}).get("arguments", {})
        result = {"content": [{"type": "text", "text": "echo:" + str(args.get("text", ""))}]}
    else:
        result = {}
    sys.stdout.write(json.dumps({"jsonrpc": "2.0", "id": request_id, "result": result}) + "\\n")
    sys.stdout.flush()
""".strip(),
        encoding="utf-8",
    )


class _TestHttpServer:
    def __init__(self) -> None:
        self.received_headers: list[dict[str, str]] = []
        server_self = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, format: str, *args: Any) -> None:  # noqa: A002
                del format, args

            def do_POST(self) -> None:  # noqa: N802
                length = int(self.headers.get("Content-Length", "0"))
                raw = self.rfile.read(length).decode("utf-8") if length else ""
                body = json.loads(raw) if raw else {}
                server_self.received_headers.append(dict(self.headers))
                payload = json.dumps(
                    {"ok": True, "received": body, "auth": self.headers.get("Authorization")}
                ).encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(payload)))
                self.end_headers()
                self.wfile.write(payload)

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.port = self.server.server_address[1]
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()

    @property
    def base_url(self) -> str:
        return f"http://127.0.0.1:{self.port}"

    def close(self) -> None:
        self.server.shutdown()
        self.server.server_close()


def test_skills_crud_enable_disable_isolation_and_load_skill(tmp_path: Path) -> None:
    app, headers, _home = _setup_runtime(tmp_path)
    with TestClient(app) as client:
        _provider, model_pk = _create_model(client, headers)
        agent, session = _create_agent(client, headers, model_pk, "Skill Agent")
        skills = client.get(f"/api/v1/agents/{agent['id']}/skills", headers=headers)
        assert skills.status_code == 200, skills.text
        data = skills.json()
        names = {skill["name"]: skill for skill in data["skills"]}
        assert "code-workspace-guide" in names
        assert names["code-workspace-guide"]["enabled"] is True
        assert names["code-workspace-guide"]["pack"] == "code"
        skills_dir = Path(data["skills_dir"])
        created = client.post(
            f"/api/v1/agents/{agent['id']}/skills",
            headers=headers,
            json={
                "name": "alpha-skill",
                "description": "Alpha instructions",
                "body": "ALPHA BODY: inspect before editing.",
                "pack": "alpha-pack",
                "enabled": True,
            },
        )
        assert created.status_code == 201, created.text
        alpha_file = skills_dir / "alpha-pack" / "alpha-skill" / "SKILL.md"
        assert alpha_file.is_file()
        disabled = client.put(
            f"/api/v1/agents/{agent['id']}/skills",
            headers=headers,
            json={"enabled": []},
        )
        assert disabled.status_code == 200, disabled.text
        assert all(not item["enabled"] for item in disabled.json()["skills"])
        assert alpha_file.is_file()
        bad_file = skills_dir / "broken" / "bad-skill" / "SKILL.md"
        bad_file.parent.mkdir(parents=True)
        bad_file.write_text("---\nname: bad-skill\n---\nBODY", encoding="utf-8")
        reported = client.get(f"/api/v1/agents/{agent['id']}/skills", headers=headers).json()
        bad = next(item for item in reported["skills"] if item["name"] == "bad-skill")
        assert bad["valid"] is False
        assert "description" in bad["error"]
        enabled = client.put(
            f"/api/v1/agents/{agent['id']}/skills",
            headers=headers,
            json={"enabled": ["alpha-skill"]},
        )
        assert enabled.status_code == 200
        fake_model = FakeChatModel(
            [
                AIMessage(
                    content="",
                    tool_calls=[
                        {
                            "id": "call_skill",
                            "name": "load_skill",
                            "args": {"name": "alpha-skill"},
                        }
                    ],
                ),
                AIMessage(content="skill loaded"),
            ]
        )
        app.state.runner.model_factory = lambda _config, _provider, _model: fake_model
        response = client.post(
            f"/api/v1/sessions/{session['id']}/prompt",
            headers=headers,
            json={"content": "load the alpha skill"},
        )
        assert response.status_code == 200, response.text
        assert response.json()["status"] == "completed"
        calls = client.get(f"/api/v1/sessions/{session['id']}/tool-calls", headers=headers).json()
        skill_call = next(call for call in calls if call["tool_name"] == "load_skill")
        assert skill_call["status"] == "completed"
        assert skill_call["permission_action"] == "skill"
        assert skill_call["permission_effect"] == "allow"
        assert "ALPHA BODY" in skill_call["result"]["content"]
        other_agent, _other_session = _create_agent(client, headers, model_pk, "Other Skill Agent")
        other_skills = client.get(
            f"/api/v1/agents/{other_agent['id']}/skills", headers=headers
        ).json()
        assert "alpha-skill" not in {item["name"] for item in other_skills["skills"]}
        deleted = client.delete(f"/api/v1/agents/{agent['id']}/skills/alpha-skill", headers=headers)
        assert deleted.status_code == 200, deleted.text
        assert not alpha_file.exists()


def test_mcp_json_editor_status_toggle_permission_and_failure_isolation(tmp_path: Path) -> None:
    app, headers, _home = _setup_runtime(tmp_path)
    server_script = tmp_path / "demo_mcp.py"
    _write_mcp_server(server_script)
    http_server = _TestHttpServer()
    try:
        with TestClient(app) as client:
            _provider, model_pk = _create_model(client, headers)
            agent, session = _create_agent(client, headers, model_pk, "MCP Agent")
            agent_dir = tmp_path / "home" / ".freestudio" / "agents" / agent["id"]
            assert (agent_dir / "mcp.json").is_file()
            assert not (agent_dir / "tools.json").exists()
            config = client.get(f"/api/v1/agents/{agent['id']}/mcp", headers=headers)
            assert config.status_code == 200, config.text
            assert config.json()["config_path"].endswith("mcp.json")
            initial = json.loads(config.json()["content"])
            assert initial["mcpServers"]["example"]["disabled"] is True
            initial_status = client.get(
                f"/api/v1/agents/{agent['id']}/mcp/status", headers=headers
            ).json()
            assert initial_status[0]["name"] == "example"
            assert initial_status[0]["status"] == "disabled"

            document = {
                "mcpServers": {
                    "demo": {
                        "command": sys.executable,
                        "args": [str(server_script)],
                        "disabled": False,
                        "timeout": 10,
                        "description": "Demo stdio MCP",
                    },
                    "webmcp": {
                        "type": "http",
                        "url": f"{http_server.base_url}/mcpx",
                        "headers": {"Authorization": "Bearer secret-mcp-token"},
                        "disabled": False,
                        "timeout": 10,
                    },
                }
            }
            saved = client.put(
                f"/api/v1/agents/{agent['id']}/mcp",
                headers=headers,
                json={"content": json.dumps(document)},
            )
            assert saved.status_code == 200, saved.text
            saved_content = json.loads(saved.json()["content"])
            assert saved_content["mcpServers"]["webmcp"]["headers"]["Authorization"] == "***"
            raw_file = (agent_dir / "mcp.json").read_text(encoding="utf-8")
            assert "secret-mcp-token" not in raw_file

            statuses = client.get(f"/api/v1/agents/{agent['id']}/mcp/status", headers=headers)
            assert statuses.status_code == 200, statuses.text
            status_map = {item["name"]: item for item in statuses.json()}
            assert status_map["demo"]["status"] == "connected"
            assert status_map["demo"]["tools"] == ["demo_echo"]
            # /mcpx in test HTTP server returns JSON echo, not MCP; expect explicit error.
            assert status_map["webmcp"]["status"] == "error"
            assert status_map["webmcp"]["error"]

            toggled_off = client.patch(
                f"/api/v1/agents/{agent['id']}/mcp/webmcp",
                headers=headers,
                json={"enabled": False},
            )
            assert toggled_off.status_code == 200, toggled_off.text
            off_doc = json.loads(toggled_off.json()["content"])
            assert off_doc["mcpServers"]["webmcp"]["disabled"] is True
            status_after = {
                item["name"]: item
                for item in client.get(
                    f"/api/v1/agents/{agent['id']}/mcp/status", headers=headers
                ).json()
            }
            assert status_after["webmcp"]["status"] == "disabled"

            fake_model = FakeChatModel(
                [
                    AIMessage(
                        content="",
                        tool_calls=[
                            {
                                "id": "call_mcp_echo",
                                "name": "demo_echo",
                                "args": {"text": "hello mcp"},
                            }
                        ],
                    ),
                    AIMessage(content="mcp finished"),
                ]
            )
            app.state.runner.model_factory = lambda _config, _provider, _model: fake_model
            response = client.post(
                f"/api/v1/sessions/{session['id']}/prompt",
                headers=headers,
                json={"content": "call mcp echo"},
            )
            assert response.status_code == 200, response.text
            assert response.json()["status"] == "interrupted"
            metadata = response.json()["interaction"]["request"]["metadata"]
            assert metadata["action"] == "demo_echo"
            assert metadata["resources"] == ["*"]
            assert metadata["known"] is False
            calls = client.get(
                f"/api/v1/sessions/{session['id']}/tool-calls", headers=headers
            ).json()
            pending_call = next(call for call in calls if call["tool_name"] == "demo_echo")
            assert pending_call["permission_effect"] == "ask"
            approved = _approve_pending(client, headers, response.json())
            assert approved["status"] == "completed"
            assert approved["content"] == "mcp finished"
            calls = client.get(
                f"/api/v1/sessions/{session['id']}/tool-calls", headers=headers
            ).json()
            completed_call = next(call for call in calls if call["tool_name"] == "demo_echo")
            assert "echo:hello mcp" in completed_call["result"]["content"]
            assert completed_call["result"]["render"]["payload"]["source"] == "MCP · demo"

            document["mcpServers"]["broken"] = {
                "command": "/nonexistent/freestudio-mcp-binary",
                "args": [],
                "disabled": False,
                "timeout": 5,
            }
            document["mcpServers"]["webmcp"]["disabled"] = True
            updated = client.put(
                f"/api/v1/agents/{agent['id']}/mcp",
                headers=headers,
                json={"content": json.dumps(document)},
            )
            assert updated.status_code == 200, updated.text
            perms = client.get(
                f"/api/v1/agents/{agent['id']}/tool-permissions", headers=headers
            ).json()
            allow = client.put(
                f"/api/v1/agents/{agent['id']}/tool-permissions",
                headers=headers,
                json={
                    "preset": perms["preset"],
                    "rules": [
                        *perms["rules"],
                        {"action": "demo_echo", "resource": "*", "effect": "allow"},
                    ],
                },
            )
            assert allow.status_code == 200, allow.text
            second_model = FakeChatModel(
                [
                    AIMessage(
                        content="",
                        tool_calls=[
                            {
                                "id": "call_mcp_echo_2",
                                "name": "demo_echo",
                                "args": {"text": "again"},
                            }
                        ],
                    ),
                    AIMessage(content="mcp again finished"),
                ]
            )
            app.state.runner.model_factory = lambda _config, _provider, _model: second_model
            second = client.post(
                f"/api/v1/sessions/{session['id']}/prompt",
                headers=headers,
                json={"content": "call mcp again"},
            )
            assert second.status_code == 200, second.text
            assert second.json()["content"] == "mcp again finished"
            messages = client.get(
                f"/api/v1/sessions/{session['id']}/messages", headers=headers
            ).json()
            notices = [message for message in messages if message["role"] == "notice"]
            assert any(
                message["content"].get("notice_kind") == "tool_extension_error"
                and "broken" in message["content"].get("text", "")
                for message in notices
            )
            events = _events(app, session["id"])
            assert any(event_type == "tool.extension_error" for event_type, _ in events)

            invalid = client.put(
                f"/api/v1/agents/{agent['id']}/mcp",
                headers=headers,
                json={"content": "{not json"},
            )
            assert invalid.status_code == 422
            assert "mcp.json" in invalid.json()["error"]["message"]
    finally:
        http_server.close()


def test_custom_tool_files_syntax_gate_blocking_modal_flow_sandbox_and_trust(
    tmp_path: Path,
) -> None:
    app, headers, home = _setup_runtime(tmp_path)
    with TestClient(app) as client:
        _provider, model_pk = _create_model(client, headers)
        agent, session = _create_agent(client, headers, model_pk, "Custom Tools Agent")
        agent_dir = home / ".freestudio" / "agents" / agent["id"]
        assert (agent_dir / "tools").is_dir()
        assert (agent_dir / "tools" / "format_json.py").is_file()
        assert not (agent_dir / "tools.json").exists()
        tools = client.get(f"/api/v1/agents/{agent['id']}/tools", headers=headers)
        assert tools.status_code == 200, tools.text
        tools_data = tools.json()
        assert tools_data["valid"] is True
        assert tools_data["errors"] == []
        file_names = {item["path"] for item in tools_data["files"]}
        assert "format_json.py" in file_names
        assert any(item["name"] == "format_json" for item in tools_data["tools"])

        echo_code = (
            "from freechain.tools import tool\n\n"
            "@tool\n"
            "def echo_py(text: str) -> str:\n"
            '    """Echo via sandboxed Python"""\n'
            "    return 'py:' + text\n"
        )
        added = client.post(
            f"/api/v1/agents/{agent['id']}/tools/files",
            headers=headers,
            json={"path": "echo_py.py", "content": echo_code},
        )
        assert added.status_code == 201, added.text
        write_code = (
            "@tool\n"
            "def write_outside(path: str) -> str:\n"
            '    """Attempt to write a file"""\n'
            "    with open(path, 'w', encoding='utf-8') as handle:\n"
            "        handle.write('sandboxed')\n"
            "    return 'written'\n"
        )
        added_write = client.post(
            f"/api/v1/agents/{agent['id']}/tools/files",
            headers=headers,
            json={"path": "write_outside.py", "content": write_code},
        )
        assert added_write.status_code == 201, added_write.text
        added_broken = client.post(
            f"/api/v1/agents/{agent['id']}/tools/files",
            headers=headers,
            json={"path": "broken.py", "content": "def broken(:\n    pass\n"},
        )
        assert added_broken.status_code == 201, added_broken.text
        broken_data = added_broken.json()
        assert broken_data["valid"] is False
        assert any("broken.py" in error for error in broken_data["errors"])
        assert any("SyntaxError" in error for error in broken_data["errors"])
        broken_file = next(item for item in broken_data["files"] if item["path"] == "broken.py")
        assert broken_file["valid"] is False

        # Invalid tools block agent startup before a run/message is created.
        blocked = client.post(
            f"/api/v1/sessions/{session['id']}/prompt",
            headers=headers,
            json={"content": "try to start"},
        )
        assert blocked.status_code == 422, blocked.text
        assert blocked.json()["error"]["code"] == "tool.custom_tools_invalid"
        assert "broken.py" in blocked.json()["error"]["hint"]
        messages = client.get(f"/api/v1/sessions/{session['id']}/messages", headers=headers).json()
        assert messages == []

        # Fix the broken file via the UI API; the agent can start again.
        fixed_code = (
            "from freechain.tools import tool\n\n"
            "@tool\n"
            "def fixed_tool() -> str:\n"
            '    """Fixed tool"""\n'
            "    return 'fixed'\n"
        )
        fixed = client.post(
            f"/api/v1/agents/{agent['id']}/tools/files",
            headers=headers,
            json={"path": "broken.py", "content": fixed_code},
        )
        assert fixed.status_code == 201, fixed.text
        assert fixed.json()["valid"] is True

        model = FakeChatModel(
            [
                AIMessage(
                    content="",
                    tool_calls=[{"id": "call_echo_py", "name": "echo_py", "args": {"text": "hi"}}],
                ),
                AIMessage(content="py done"),
            ]
        )
        app.state.runner.model_factory = lambda _config, _provider, _model: model
        first = client.post(
            f"/api/v1/sessions/{session['id']}/prompt",
            headers=headers,
            json={"content": "run echo_py"},
        )
        assert first.status_code == 200, first.text
        assert first.json()["status"] == "interrupted"
        first_metadata = first.json()["interaction"]["request"]["metadata"]
        assert first_metadata["action"] == "echo_py"
        assert first_metadata["resources"] == ["*"]
        assert first_metadata["known"] is False
        approved = _approve_pending(client, headers, first.json())
        assert approved["status"] == "completed"
        assert approved["content"] == "py done"
        calls = client.get(f"/api/v1/sessions/{session['id']}/tool-calls", headers=headers).json()
        py_call = next(call for call in calls if call["tool_name"] == "echo_py")
        assert py_call["result"]["content"] == "py:hi"
        assert "echo_py.py（沙箱）" in py_call["result"]["render"]["payload"]["source"]

        workspace = agent_dir / "default_workspace"
        target_file = workspace / "blocked.txt"
        sandbox_model = FakeChatModel(
            [
                AIMessage(
                    content="",
                    tool_calls=[
                        {
                            "id": "call_write_outside",
                            "name": "write_outside",
                            "args": {"path": str(target_file)},
                        }
                    ],
                ),
                AIMessage(content="sandbox handled"),
            ]
        )
        app.state.runner.model_factory = lambda _config, _provider, _model: sandbox_model
        second = client.post(
            f"/api/v1/sessions/{session['id']}/prompt",
            headers=headers,
            json={"content": "try write outside"},
        )
        assert second.status_code == 200, second.text
        assert second.json()["status"] == "interrupted"
        approved_sandbox = _approve_pending(client, headers, second.json())
        assert approved_sandbox["status"] == "completed"
        assert not target_file.exists()
        calls = client.get(f"/api/v1/sessions/{session['id']}/tool-calls", headers=headers).json()
        blocked_call = next(call for call in calls if call["tool_name"] == "write_outside")
        assert blocked_call["status"] == "failed"
        assert "sandbox" in str(blocked_call["result"]["content"]).lower()

        promoted = client.put(
            f"/api/v1/agents/{agent['id']}/tools/trust",
            headers=headers,
            json={"trusted": ["write_outside"]},
        )
        assert promoted.status_code == 200, promoted.text
        assert promoted.json()["trusted_tools"] == ["write_outside"]
        trusted_model = FakeChatModel(
            [
                AIMessage(
                    content="",
                    tool_calls=[
                        {
                            "id": "call_write_trusted",
                            "name": "write_outside",
                            "args": {"path": str(target_file)},
                        }
                    ],
                ),
                AIMessage(content="trusted handled"),
            ]
        )
        app.state.runner.model_factory = lambda _config, _provider, _model: trusted_model
        third = client.post(
            f"/api/v1/sessions/{session['id']}/prompt",
            headers=headers,
            json={"content": "write trusted"},
        )
        assert third.status_code == 200, third.text
        assert third.json()["status"] == "interrupted"
        approved_trusted = _approve_pending(client, headers, third.json())
        assert approved_trusted["status"] == "completed"
        assert target_file.read_text(encoding="utf-8") == "sandboxed"

        deleted = client.delete(
            f"/api/v1/agents/{agent['id']}/tools/files/write_outside.py",
            headers=headers,
        )
        assert deleted.status_code == 200, deleted.text
        assert not (agent_dir / "tools" / "write_outside.py").exists()
        assert all(item["path"] != "write_outside.py" for item in deleted.json()["files"])

        # Duplicate tool names across files are reported and block startup.
        duplicate = client.post(
            f"/api/v1/agents/{agent['id']}/tools/files",
            headers=headers,
            json={
                "path": "duplicate.py",
                "content": (
                    "from freechain.tools import tool\n\n"
                    "@tool\n"
                    "def echo_py(text: str) -> str:\n"
                    '    """Duplicate"""\n'
                    "    return text\n"
                ),
            },
        )
        assert duplicate.status_code == 201, duplicate.text
        assert duplicate.json()["valid"] is False
        assert any(
            "工具名重复" in error and "echo_py" in error for error in duplicate.json()["errors"]
        )


def test_template_four_elements_fork_clone_reset_and_upgrade(tmp_path: Path) -> None:
    app, headers, home = _setup_runtime(tmp_path)
    with TestClient(app) as client:
        _provider, model_pk = _create_model(client, headers)
        templates = client.get("/api/v1/templates", headers=headers)
        assert templates.status_code == 200
        items = templates.json()
        assert [item["id"] for item in items] == ["code", "general", "office", "research"]
        for item in items:
            config = item["config"]
            assert item["version"] == "1.2.0"
            assert config["system_prompt"]
            assert config["skills"]
            assert config["skill_definitions"]
            assert config["custom_tools"]
            assert config["tool_files"]
            assert config["model"]["required_capabilities"]

        agent, session = _create_agent(client, headers, model_pk, "Template Agent")
        detail = client.get(f"/api/v1/agents/{agent['id']}/config", headers=headers).json()
        assert detail["template_version"] == "1.2.0"
        assert detail["template_latest_version"] == "1.2.0"
        assert detail["template_update_available"] is False
        agent_dir = home / ".freestudio" / "agents" / agent["id"]
        assert (agent_dir / "skills" / "code" / "code-workspace-guide" / "SKILL.md").is_file()
        assert (agent_dir / "tools" / "format_json.py").is_file()
        assert (agent_dir / "mcp.json").is_file()
        tools = client.get(f"/api/v1/agents/{agent['id']}/tools", headers=headers).json()
        assert any(item["name"] == "format_json" for item in tools["tools"])
        fake_model = FakeChatModel([AIMessage(content="template ok")])
        app.state.runner.model_factory = lambda _config, _provider, _model: fake_model
        first = client.post(
            f"/api/v1/sessions/{session['id']}/prompt",
            headers=headers,
            json={"content": "hello template"},
        )
        assert first.status_code == 200, first.text

        with app.state.db.connection() as conn:
            conn.execute("UPDATE agents SET template_version='1.1.0' WHERE id=?", (agent["id"],))
            conn.commit()
        client.patch(
            f"/api/v1/agents/{agent['id']}",
            headers=headers,
            json={"system_prompt": "Custom old prompt"},
        )
        client.post(
            f"/api/v1/agents/{agent['id']}/skills",
            headers=headers,
            json={
                "name": "my-extra",
                "description": "Extra custom skill",
                "body": "Extra body",
                "pack": "extra",
                "enabled": True,
            },
        )
        (agent_dir / "tools" / "format_json.py").write_text("# broken replaced\n", encoding="utf-8")
        outdated = client.get(f"/api/v1/agents/{agent['id']}/config", headers=headers).json()
        assert outdated["template_update_available"] is True
        assert outdated["template_latest_version"] == "1.2.0"
        assert outdated["template_version"] == "1.1.0"
        reset = client.post(f"/api/v1/agents/{agent['id']}/reset-template", headers=headers)
        assert reset.status_code == 200, reset.text
        reset_data = reset.json()
        assert reset_data["template_version"] == "1.2.0"
        assert reset_data["template_update_available"] is False
        assert reset_data["system_prompt"] == reset_data["template_system_prompt"]
        assert "Custom old prompt" in "\n".join(
            entry["content"] for entry in reset_data["system_prompt_history"]
        )
        assert "@tool" in (agent_dir / "tools" / "format_json.py").read_text(encoding="utf-8")
        skills_after = client.get(f"/api/v1/agents/{agent['id']}/skills", headers=headers).json()
        skill_map = {item["name"]: item for item in skills_after["skills"]}
        assert skill_map["my-extra"]["valid"] is True
        assert skill_map["my-extra"]["enabled"] is False
        assert skill_map["code-workspace-guide"]["enabled"] is True

        builtin_patch = client.patch(
            "/api/v1/templates/code", headers=headers, json={"description": "hack"}
        )
        assert builtin_patch.status_code == 403
        builtin_delete = client.delete("/api/v1/templates/code", headers=headers)
        assert builtin_delete.status_code == 403
        forked = client.post(
            "/api/v1/templates/code/fork",
            headers=headers,
            json={"name": "My Code Template", "description": "Custom fork"},
        )
        assert forked.status_code == 201, forked.text
        custom_template = forked.json()
        assert custom_template["kind"] == "custom"
        assert custom_template["source_template_id"] == "code"
        config = custom_template["config"]
        config["system_prompt"] = "Forked prompt"
        updated_template = client.patch(
            f"/api/v1/templates/{custom_template['id']}",
            headers=headers,
            json={"name": "My Code Template v2", "config": config},
        )
        assert updated_template.status_code == 200, updated_template.text
        custom_agent, _custom_session = _create_agent(
            client,
            headers,
            model_pk,
            "From Custom Template",
            template_id=custom_template["id"],
        )
        custom_detail = client.get(
            f"/api/v1/agents/{custom_agent['id']}/config", headers=headers
        ).json()
        assert custom_detail["system_prompt"] == "Forked prompt"

        source_workspace = agent_dir / "default_workspace"
        (source_workspace / "note.txt").write_text("copied", encoding="utf-8")
        cloned = client.post(
            f"/api/v1/agents/{agent['id']}/clone",
            headers=headers,
            json={"name": "Cloned Template Agent"},
        )
        assert cloned.status_code == 201, cloned.text
        cloned_id = cloned.json()["id"]
        cloned_dir = home / ".freestudio" / "agents" / cloned_id
        assert (cloned_dir / "default_workspace" / "note.txt").read_text(
            encoding="utf-8"
        ) == "copied"
        assert (cloned_dir / "tools" / "format_json.py").is_file()
        assert (cloned_dir / "mcp.json").is_file()
        cloned_config = app.state.agents.read_agent_config(cloned_id)
        assert cloned_config["forked_from_agent_id"] == agent["id"]
        dup_clone = client.post(
            f"/api/v1/agents/{agent['id']}/clone",
            headers=headers,
            json={"name": "cloned template agent"},
        )
        assert dup_clone.status_code == 409
        deleted_template = client.delete(
            f"/api/v1/templates/{custom_template['id']}", headers=headers
        )
        assert deleted_template.status_code == 204


def test_legacy_tools_json_migrates_to_mcp_json(tmp_path: Path) -> None:
    app, headers, home = _setup_runtime(tmp_path)
    with TestClient(app) as client:
        _provider, model_pk = _create_model(client, headers)
        agent, _session = _create_agent(client, headers, model_pk, "Legacy Agent")
        agent_dir = home / ".freestudio" / "agents" / agent["id"]
        (agent_dir / "mcp.json").unlink()
        legacy = {
            "schemaVersion": 1,
            "custom_tools": [],
            "mcp_servers": [
                {
                    "name": "legacy",
                    "transport": "stdio",
                    "command": "python",
                    "args": ["server.py"],
                    "env": {"TOKEN": "plain-token"},
                    "enabled": True,
                    "timeout": 15,
                }
            ],
        }
        (agent_dir / "tools.json").write_text(json.dumps(legacy), encoding="utf-8")
        migrated = client.get(f"/api/v1/agents/{agent['id']}/mcp", headers=headers)
        assert migrated.status_code == 200, migrated.text
        content = json.loads(migrated.json()["content"])
        assert content["mcpServers"]["legacy"]["command"] == "python"
        assert content["mcpServers"]["legacy"]["disabled"] is False
        assert content["mcpServers"]["legacy"]["env"]["TOKEN"] == "***"
        assert (agent_dir / "mcp.json").is_file()
        assert not (agent_dir / "tools.json").exists()
        assert "plain-token" not in (agent_dir / "mcp.json").read_text(encoding="utf-8")
