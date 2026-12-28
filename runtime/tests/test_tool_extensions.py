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
        self.received_bodies: list[Any] = []

        server_self = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, format: str, *args: Any) -> None:  # noqa: A002
                del format, args

            def do_POST(self) -> None:  # noqa: N802
                length = int(self.headers.get("Content-Length", "0"))
                raw = self.rfile.read(length).decode("utf-8") if length else ""
                try:
                    body = json.loads(raw) if raw else {}
                except json.JSONDecodeError:
                    body = raw
                server_self.received_headers.append(dict(self.headers))
                server_self.received_bodies.append(body)
                if self.path == "/mcp":
                    method = body.get("method") if isinstance(body, dict) else None
                    request_id = body.get("id") if isinstance(body, dict) else None
                    if method == "initialize":
                        result = {"protocolVersion": "2025-03-26"}
                    elif method == "tools/list":
                        result = {
                            "tools": [
                                {
                                    "name": "ping",
                                    "description": "Ping",
                                    "inputSchema": {"type": "object", "properties": {}},
                                }
                            ]
                        }
                    elif method == "tools/call":
                        result = {"content": [{"type": "text", "text": "http-mcp-pong"}]}
                    else:
                        result = {}
                    if request_id is None:
                        self.send_response(202)
                        self.end_headers()
                        return
                    payload = json.dumps(
                        {"jsonrpc": "2.0", "id": request_id, "result": result}
                    ).encode("utf-8")
                else:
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
    app, headers, home = _setup_runtime(tmp_path)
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
        assert skills_dir.is_dir()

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
        created_names = {skill["name"]: skill for skill in created.json()["skills"]}
        assert created_names["alpha-skill"]["enabled"] is True
        alpha_file = skills_dir / "alpha-pack" / "alpha-skill" / "SKILL.md"
        assert alpha_file.is_file()
        assert "ALPHA BODY" in alpha_file.read_text(encoding="utf-8")

        # Disabling a pack/skill only updates config; other skill files stay on disk.
        disabled = client.put(
            f"/api/v1/agents/{agent['id']}/skills",
            headers=headers,
            json={"enabled": []},
        )
        assert disabled.status_code == 200, disabled.text
        assert all(not item["enabled"] for item in disabled.json()["skills"])
        assert alpha_file.is_file()

        # Malformed skill files are reported explicitly instead of crashing the API.
        bad_file = skills_dir / "broken" / "bad-skill" / "SKILL.md"
        bad_file.parent.mkdir(parents=True)
        bad_file.write_text("---\nname: bad-skill\n---\nBODY", encoding="utf-8")
        reported = client.get(f"/api/v1/agents/{agent['id']}/skills", headers=headers).json()
        bad = next(item for item in reported["skills"] if item["name"] == "bad-skill")
        assert bad["valid"] is False
        assert "description" in bad["error"]

        # Enable only alpha and verify load_skill works through the runtime.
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
        assert response.json()["content"] == "skill loaded"
        calls = client.get(f"/api/v1/sessions/{session['id']}/tool-calls", headers=headers).json()
        skill_call = next(call for call in calls if call["tool_name"] == "load_skill")
        assert skill_call["status"] == "completed"
        assert skill_call["permission_action"] == "skill"
        assert skill_call["permission_effect"] == "allow"
        assert "ALPHA BODY" in skill_call["result"]["content"]
        system_text = "\n".join(
            str(getattr(message, "content", ""))
            for message in fake_model.calls[0]["messages"]
            if getattr(message, "type", None) == "system"
        )
        assert "alpha-skill: Alpha instructions" in system_text

        # Agent-private isolation: another Agent does not see this skill.
        other_agent, _other_session = _create_agent(client, headers, model_pk, "Other Skill Agent")
        other_skills = client.get(
            f"/api/v1/agents/{other_agent['id']}/skills", headers=headers
        ).json()
        assert "alpha-skill" not in {item["name"] for item in other_skills["skills"]}

        deleted = client.delete(f"/api/v1/agents/{agent['id']}/skills/alpha-skill", headers=headers)
        assert deleted.status_code == 200, deleted.text
        assert not alpha_file.exists()

        # Existing template skill persists; delete/refresh leaves config consistent.
        config_path = home / ".freestudio" / "agents" / agent["id"] / "agent.json"
        assert config_path.is_file()


def test_mcp_tools_permission_ask_and_failure_isolation(tmp_path: Path) -> None:
    app, headers, _home = _setup_runtime(tmp_path)
    server_script = tmp_path / "demo_mcp.py"
    _write_mcp_server(server_script)
    http_server = _TestHttpServer()
    try:
        with TestClient(app) as client:
            _provider, model_pk = _create_model(client, headers)
            agent, session = _create_agent(client, headers, model_pk, "MCP Agent")
            initial_tools = client.get(f"/api/v1/agents/{agent['id']}/tools", headers=headers)
            assert initial_tools.status_code == 200, initial_tools.text
            initial_servers = initial_tools.json()["mcp_servers"]
            assert any(
                item["name"] == "example" and item["enabled"] is False for item in initial_servers
            )

            payload = {
                "custom_tools": [],
                "mcp_servers": [
                    {
                        "name": "demo",
                        "description": "Demo stdio MCP",
                        "transport": "stdio",
                        "command": sys.executable,
                        "args": [str(server_script)],
                        "timeout": 10,
                        "enabled": True,
                    },
                    {
                        "name": "webmcp",
                        "description": "Demo HTTP MCP",
                        "transport": "http",
                        "url": f"{http_server.base_url}/mcp",
                        "headers": {"Authorization": "Bearer secret-mcp-token"},
                        "timeout": 10,
                        "enabled": True,
                    },
                ],
            }
            saved = client.put(f"/api/v1/agents/{agent['id']}/tools", headers=headers, json=payload)
            assert saved.status_code == 200, saved.text
            saved_servers = {item["name"]: item for item in saved.json()["mcp_servers"]}
            assert saved_servers["webmcp"]["headers"]["Authorization"] == "***"
            tools_file = Path(saved.json()["config_path"])
            assert "secret-mcp-token" not in tools_file.read_text(encoding="utf-8")

            tested = client.post(f"/api/v1/agents/{agent['id']}/mcp/demo/test", headers=headers)
            assert tested.status_code == 200, tested.text
            assert tested.json()["ok"] is True
            assert tested.json()["tools"] == ["demo_echo"]
            tested_http = client.post(
                f"/api/v1/agents/{agent['id']}/mcp/webmcp/test", headers=headers
            )
            assert tested_http.status_code == 200, tested_http.text
            assert tested_http.json()["ok"] is True
            assert tested_http.json()["tools"] == ["webmcp_ping"]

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
            interaction = response.json()["interaction"]
            metadata = interaction["request"]["metadata"]
            assert metadata["action"] == "demo_echo"
            assert metadata["resources"] == ["*"]
            assert metadata["known"] is False
            calls = client.get(
                f"/api/v1/sessions/{session['id']}/tool-calls", headers=headers
            ).json()
            pending_call = next(call for call in calls if call["tool_name"] == "demo_echo")
            assert pending_call["permission_effect"] == "ask"
            assert pending_call["permission_action"] == "demo_echo"
            assert pending_call["permission_resources"] == ["*"]

            approved = _approve_pending(client, headers, response.json())
            assert approved["status"] == "completed", approved
            assert approved["content"] == "mcp finished"
            calls = client.get(
                f"/api/v1/sessions/{session['id']}/tool-calls", headers=headers
            ).json()
            completed_call = next(call for call in calls if call["tool_name"] == "demo_echo")
            assert completed_call["status"] == "completed"
            assert "echo:hello mcp" in completed_call["result"]["content"]
            assert completed_call["result"]["render"]["payload"]["source"] == "MCP · demo"

            # Add a broken server alongside the working one: failure is isolated.
            payload["mcp_servers"].append(
                {
                    "name": "broken",
                    "description": "Missing binary",
                    "transport": "stdio",
                    "command": "/nonexistent/freestudio-mcp-binary",
                    "args": [],
                    "timeout": 5,
                    "enabled": True,
                }
            )
            updated = client.put(
                f"/api/v1/agents/{agent['id']}/tools", headers=headers, json=payload
            )
            assert updated.status_code == 200, updated.text
            broken_test = client.post(
                f"/api/v1/agents/{agent['id']}/mcp/broken/test", headers=headers
            )
            assert broken_test.status_code == 200
            assert broken_test.json()["ok"] is False
            # Allow demo_echo so the second run does not need approval again.
            perms = client.get(
                f"/api/v1/agents/{agent['id']}/tool-permissions", headers=headers
            ).json()
            allow = client.put(
                f"/api/v1/agents/{agent['id']}/tool-permissions",
                headers=headers,
                json={
                    "preset": perms["preset"],
                    "rules": [
                        *[rule for rule in perms["rules"] if True],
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
    finally:
        http_server.close()


def test_custom_http_and_python_tools_sandbox_and_trust(tmp_path: Path) -> None:
    app, headers, home = _setup_runtime(tmp_path)
    http_server = _TestHttpServer()
    try:
        with TestClient(app) as client:
            _provider, model_pk = _create_model(client, headers)
            agent, session = _create_agent(client, headers, model_pk, "Custom Tools Agent")
            workspace = home / ".freestudio" / "agents" / agent["id"] / "default_workspace"
            payload = {
                "custom_tools": [
                    {
                        "name": "echo_py",
                        "description": "Echo via sandboxed Python",
                        "kind": "python",
                        "enabled": True,
                        "trusted": False,
                        "input_schema": {
                            "type": "object",
                            "properties": {"text": {"type": "string"}},
                            "required": ["text"],
                        },
                        "python": {
                            "function": "run",
                            "code": (
                                "def run(args):\n    return 'py:' + str(args.get('text', ''))\n"
                            ),
                        },
                    },
                    {
                        "name": "write_outside",
                        "description": "Attempt write outside temp dir",
                        "kind": "python",
                        "enabled": True,
                        "trusted": False,
                        "input_schema": {
                            "type": "object",
                            "properties": {"path": {"type": "string"}},
                            "required": ["path"],
                        },
                        "python": {
                            "function": "run",
                            "code": (
                                "def run(args):\n"
                                "    with open(args['path'], 'w', encoding='utf-8') as f:\n"
                                "        f.write('sandboxed')\n"
                                "    return 'written'\n"
                            ),
                        },
                    },
                    {
                        "name": "http_echo",
                        "description": "Echo via HTTP",
                        "kind": "http",
                        "enabled": True,
                        "trusted": False,
                        "input_schema": {
                            "type": "object",
                            "properties": {"message": {"type": "string"}},
                            "required": ["message"],
                        },
                        "http": {
                            "method": "POST",
                            "url": f"{http_server.base_url}/echo",
                            "headers": {"Authorization": "Bearer custom-secret"},
                            "timeout": 10,
                        },
                    },
                ],
                "mcp_servers": [],
            }
            saved = client.put(f"/api/v1/agents/{agent['id']}/tools", headers=headers, json=payload)
            assert saved.status_code == 200, saved.text
            saved_http = next(
                item for item in saved.json()["custom_tools"] if item["name"] == "http_echo"
            )
            assert saved_http["http"]["headers"]["Authorization"] == "***"
            tools_file = Path(saved.json()["config_path"])
            assert "custom-secret" not in tools_file.read_text(encoding="utf-8")

            # Python sandbox tool: call, approve, verify sandboxed result and ask.
            model = FakeChatModel(
                [
                    AIMessage(
                        content="",
                        tool_calls=[
                            {
                                "id": "call_echo_py",
                                "name": "echo_py",
                                "args": {"text": "hi"},
                            }
                        ],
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
            calls = client.get(
                f"/api/v1/sessions/{session['id']}/tool-calls", headers=headers
            ).json()
            py_call = next(call for call in calls if call["tool_name"] == "echo_py")
            assert py_call["status"] == "completed"
            assert py_call["result"]["content"] == "py:hi"
            assert "Python（沙箱）" in py_call["result"]["render"]["payload"]["source"]
            assert py_call["permission_action"] == "echo_py"

            # HTTP custom tool: decrypted secret header is sent, not leaked.
            http_model = FakeChatModel(
                [
                    AIMessage(
                        content="",
                        tool_calls=[
                            {
                                "id": "call_http_echo",
                                "name": "http_echo",
                                "args": {"message": "hello http"},
                            }
                        ],
                    ),
                    AIMessage(content="http done"),
                ]
            )
            app.state.runner.model_factory = lambda _config, _provider, _model: http_model
            second = client.post(
                f"/api/v1/sessions/{session['id']}/prompt",
                headers=headers,
                json={"content": "run http_echo"},
            )
            assert second.status_code == 200, second.text
            assert second.json()["status"] == "interrupted"
            approved_http = _approve_pending(client, headers, second.json())
            assert approved_http["status"] == "completed"
            assert approved_http["content"] == "http done"
            calls = client.get(
                f"/api/v1/sessions/{session['id']}/tool-calls", headers=headers
            ).json()
            http_call = next(call for call in calls if call["tool_name"] == "http_echo")
            assert http_call["status"] == "completed"
            body = json.loads(http_call["result"]["content"])
            assert body["received"] == {"message": "hello http"}
            assert body["auth"] == "Bearer custom-secret"
            assert http_call["result"]["render"]["payload"]["source"] == "自定义工具 · HTTP"

            # Untrusted Python write outside temp is blocked.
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
            third = client.post(
                f"/api/v1/sessions/{session['id']}/prompt",
                headers=headers,
                json={"content": "try write outside"},
            )
            assert third.status_code == 200, third.text
            assert third.json()["status"] == "interrupted"
            approved_sandbox = _approve_pending(client, headers, third.json())
            assert approved_sandbox["status"] == "completed"
            assert not target_file.exists()
            calls = client.get(
                f"/api/v1/sessions/{session['id']}/tool-calls", headers=headers
            ).json()
            blocked_call = next(call for call in calls if call["tool_name"] == "write_outside")
            assert blocked_call["status"] == "failed"
            assert "sandbox" in str(blocked_call["result"]["content"]).lower()

            # Promote to trusted via UI/config update; now absolute workspace write works.
            current = client.get(f"/api/v1/agents/{agent['id']}/tools", headers=headers).json()
            trusted_tools = []
            for item in current["custom_tools"]:
                if item["name"] == "write_outside":
                    item["trusted"] = True
                trusted_tools.append(item)
            promoted = client.put(
                f"/api/v1/agents/{agent['id']}/tools",
                headers=headers,
                json={"custom_tools": trusted_tools, "mcp_servers": current["mcp_servers"]},
            )
            assert promoted.status_code == 200, promoted.text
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
            fourth = client.post(
                f"/api/v1/sessions/{session['id']}/prompt",
                headers=headers,
                json={"content": "write trusted"},
            )
            assert fourth.status_code == 200, fourth.text
            assert fourth.json()["status"] == "interrupted"
            approved_trusted = _approve_pending(client, headers, fourth.json())
            assert approved_trusted["status"] == "completed"
            assert target_file.read_text(encoding="utf-8") == "sandboxed"
    finally:
        http_server.close()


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
            assert config["model"]["required_capabilities"]

        agent, session = _create_agent(client, headers, model_pk, "Template Agent")
        detail = client.get(f"/api/v1/agents/{agent['id']}/config", headers=headers).json()
        assert detail["template_version"] == "1.2.0"
        assert detail["template_latest_version"] == "1.2.0"
        assert detail["template_update_available"] is False
        agent_dir = home / ".freestudio" / "agents" / agent["id"]
        assert (agent_dir / "skills" / "code" / "code-workspace-guide" / "SKILL.md").is_file()
        tools = client.get(f"/api/v1/agents/{agent['id']}/tools", headers=headers).json()
        assert any(item["name"] == "format_json" for item in tools["custom_tools"])
        assert (agent_dir / "tools.json").is_file()
        # Prompt template skill works through runtime.
        fake_model = FakeChatModel([AIMessage(content="template ok")])
        app.state.runner.model_factory = lambda _config, _provider, _model: fake_model
        first = client.post(
            f"/api/v1/sessions/{session['id']}/prompt",
            headers=headers,
            json={"content": "hello template"},
        )
        assert first.status_code == 200, first.text

        # Simulate an older agent template version and custom prompt/skill.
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
        prompt_history_text = "\n".join(
            entry["content"] for entry in reset_data["system_prompt_history"]
        )
        assert "Custom old prompt" in prompt_history_text
        skills_after = client.get(f"/api/v1/agents/{agent['id']}/skills", headers=headers).json()
        skill_map = {item["name"]: item for item in skills_after["skills"]}
        assert skill_map["my-extra"]["valid"] is True
        assert skill_map["my-extra"]["enabled"] is False
        assert skill_map["code-workspace-guide"]["enabled"] is True

        # Built-in templates are read-only; fork -> edit -> delete custom template.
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
        assert custom_template["version"] == "1.0.0"
        config = custom_template["config"]
        config["system_prompt"] = "Forked prompt"
        updated_template = client.patch(
            f"/api/v1/templates/{custom_template['id']}",
            headers=headers,
            json={"name": "My Code Template v2", "config": config},
        )
        assert updated_template.status_code == 200, updated_template.text
        assert updated_template.json()["name"] == "My Code Template v2"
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
        assert custom_detail["template_id"] == custom_template["id"]

        # Clone agent copies skills/tools/config/default workspace files.
        source_workspace = home / ".freestudio" / "agents" / agent["id"] / "default_workspace"
        (source_workspace / "note.txt").write_text("copied", encoding="utf-8")
        cloned = client.post(
            f"/api/v1/agents/{agent['id']}/clone",
            headers=headers,
            json={"name": "Cloned Template Agent"},
        )
        assert cloned.status_code == 201, cloned.text
        cloned_id = cloned.json()["id"]
        assert cloned.json()["template_id"] == "code"
        cloned_dir = home / ".freestudio" / "agents" / cloned_id
        assert (cloned_dir / "default_workspace" / "note.txt").read_text(
            encoding="utf-8"
        ) == "copied"
        assert (cloned_dir / "skills" / "code" / "code-workspace-guide" / "SKILL.md").is_file()
        assert (cloned_dir / "tools.json").is_file()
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
        after_delete = client.get("/api/v1/templates", headers=headers).json()
        assert all(item["id"] != custom_template["id"] for item in after_delete)
