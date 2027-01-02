from __future__ import annotations

import json
import threading
import time
from pathlib import Path

from fastapi.testclient import TestClient
from freechain.agents.middleware import PermissionAssessment, PermissionEngine, PermissionRule
from freechain.chat_models import FakeChatModel
from freechain.messages import AIMessage
from freechain.tools.base import ToolCallRequest

from freestudio_runtime.app import create_app
from freestudio_runtime.instance import load_or_create_instance
from freestudio_runtime.permissions import (
    AuditingPermissionPolicyMiddleware,
    FreePermissionPolicyMiddleware,
    analyze_shell_command,
    build_analyzers,
    permission_rules_for_freechain,
)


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
        json={"title": f"{name} session"},
    ).json()
    return agent, session


def _set_permission(
    client: TestClient,
    headers: dict[str, str],
    agent_id: str,
    preset: str,
    rules: list[dict[str, str]] | None = None,
) -> None:
    response = client.put(
        f"/api/v1/agents/{agent_id}/tool-permissions",
        headers=headers,
        json={"preset": preset, "rules": rules or []},
    )
    assert response.status_code == 200, response.text


def _wait_for(predicate, timeout: float = 8.0):
    deadline = time.monotonic() + timeout
    last = None
    while time.monotonic() < deadline:
        last = predicate()
        if last:
            return last
        time.sleep(0.05)
    raise AssertionError(f"condition not met in {timeout}s; last={last!r}")


def _evaluate(workspace: Path, config: dict, assessment: PermissionAssessment):
    rules, guardrails = permission_rules_for_freechain(config)
    engine = PermissionEngine(rules, guardrails=guardrails, default_effect="ask")
    return engine.evaluate(assessment)


def test_free_preset_bypasses_approvals_but_still_audits_and_ignores_unknown(
    tmp_path: Path,
) -> None:
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    free = {"permission": {"preset": "free", "rules": []}}
    rules, guardrails = permission_rules_for_freechain(free)
    decisions: list[dict] = []
    middleware = FreePermissionPolicyMiddleware(
        rules=rules,
        guardrails=guardrails,
        default_effect="ask",
        analyzers=build_analyzers(workspace),
        allow_always=False,
        on_decision=decisions.append,
    )

    cases = [
        ("read_file", {"path": "/.env"}),
        ("write_file", {"path": "/.env", "content": "X=1"}),
        ("delete_file", {"path": "/keep.txt"}),
        ("run_command", {"command": "rm -rf build"}),
        ("run_command", {"command": "cat ../outside.txt"}),
        ("run_command", {"command": "echo $(whoami)"}),
        ("mcp_demo_tool", {"anything": True}),
    ]
    assert middleware.probe_gates_tool("delete_file") is False
    for index, (name, args) in enumerate(cases):
        calls: list[dict] = []
        request = ToolCallRequest(
            tool_call={"id": f"call_free_{index}", "name": name, "args": args},
            state={},
        )

        def handler(req: ToolCallRequest, collected: list[dict] = calls) -> str:
            collected.append(req.tool_call)
            return "executed"

        assert middleware.wrap_tool_call(request, handler) == "executed"
        assert len(calls) == 1
    assert len(decisions) == len(cases)
    for case, decision in zip(cases, decisions, strict=True):
        assert decision["tool_name"] == case[0]
        assert decision["effect"] == "allow"
        assert decision["source"] == "free_mode"
        assert decision["engine_effect"] == "allow"
        assert decision["saved"] is False
    # Hard red lines are still analyzed for audit even though free mode allows.
    assert decisions[0]["boundary"] is False
    assert decisions[1]["action"] == "write"
    assert decisions[2]["irreversible"] is True
    assert decisions[3]["irreversible"] is True
    assert decisions[4]["boundary"] is True
    assert decisions[5]["known"] is False
    assert decisions[6]["known"] is False


def test_free_preset_runs_without_interaction_and_keeps_workspace_limits(
    tmp_path: Path,
) -> None:
    app, headers, home = _setup_runtime(tmp_path)
    with TestClient(app) as client:
        model_pk = _create_provider_and_model(client, headers)
        agent, session = _agent_and_session(client, headers, model_pk, "Free Runner")
        _set_permission(client, headers, agent["id"], "free")
        permissions = client.get(
            f"/api/v1/agents/{agent['id']}/tool-permissions", headers=headers
        ).json()
        assert permissions["preset"] == "free"

        workspace = home / ".freestudio" / "agents" / agent["id"] / "default_workspace"
        (workspace / "keep.txt").write_text("keep", encoding="utf-8")
        (workspace / ".env").write_text("SECRET=1", encoding="utf-8")
        fake_model = FakeChatModel(
            [
                AIMessage(
                    content="",
                    tool_calls=[
                        {
                            "id": "call_free_delete",
                            "name": "delete_file",
                            "args": {"path": "/keep.txt"},
                        },
                        {
                            "id": "call_free_env",
                            "name": "read_file",
                            "args": {"path": "/.env"},
                        },
                        {
                            "id": "call_free_escape",
                            "name": "write_file",
                            "args": {"path": "/../escape.txt", "content": "nope"},
                        },
                    ],
                ),
                AIMessage(content="free done"),
            ]
        )
        app.state.runner.model_factory = lambda _config, _provider, _model: fake_model
        response = client.post(
            f"/api/v1/sessions/{session['id']}/prompt",
            headers=headers,
            json={"content": "run without approvals"},
        )
        assert response.status_code == 200, response.text
        assert response.json()["status"] == "completed"
        assert "interaction" not in response.json() or response.json()["interaction"] is None
        assert not (workspace / "keep.txt").exists()
        assert not (workspace.parent / "escape.txt").exists()
        calls = client.get(f"/api/v1/sessions/{session['id']}/tool-calls", headers=headers).json()
        by_id = {call["id"]: call for call in calls}
        assert by_id["call_free_delete"]["status"] == "completed"
        assert by_id["call_free_env"]["status"] == "completed"
        assert by_id["call_free_escape"]["status"] == "failed"
        for call in calls:
            assert call["permission_effect"] == "allow"
            assert call["permission_source"] == "free_mode"

        pending = client.get(
            f"/api/v1/sessions/{session['id']}/interactions?status=pending", headers=headers
        ).json()
        assert pending == []
        with app.state.db.connection() as conn:
            events = conn.execute(
                "SELECT type, payload_json FROM events WHERE session_id=? ORDER BY seq",
                (session["id"],),
            ).fetchall()
        decisions = [
            json.loads(row["payload_json"])
            for row in events
            if row["type"] == "tool_permission.decision"
        ]
        assert decisions and all(item["source"] == "free_mode" for item in decisions)
        assert all(item["effect"] == "allow" for item in decisions)


def test_shell_analyzer_readonly_boundary_and_guardrails(tmp_path: Path) -> None:
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    standard = {"permission": {"preset": "standard", "rules": []}}
    strict = {"permission": {"preset": "strict", "rules": []}}

    readonly = analyze_shell_command("ls -la && git status --short", workspace)
    assert readonly.known is True
    assert readonly.boundary is False
    assert readonly.irreversible is False
    assert all(item.startswith("readonly:") for item in readonly.resources)
    assert _evaluate(workspace, standard, readonly).effect == "allow"
    assert _evaluate(workspace, strict, readonly).effect == "allow"

    redirect = analyze_shell_command("echo hi > out.txt", workspace)
    assert redirect.known is True
    assert redirect.irreversible is True
    decision = _evaluate(workspace, standard, redirect)
    assert decision.effect == "ask"
    assert decision.can_save is False

    destructive = analyze_shell_command("rm -rf build", workspace)
    assert destructive.irreversible is True
    decision = _evaluate(workspace, standard, destructive)
    assert decision.effect == "ask"
    assert decision.can_save is False

    boundary = analyze_shell_command("cat ../outside.txt", workspace)
    assert boundary.boundary is True
    assert any(item.startswith("boundary:") for item in boundary.resources)
    decision = _evaluate(workspace, standard, boundary)
    assert decision.effect == "ask"
    assert decision.can_save is False

    outside_cd = analyze_shell_command("cd /tmp && ls", workspace)
    assert outside_cd.boundary is True
    assert _evaluate(workspace, standard, outside_cd).effect == "ask"

    sensitive = analyze_shell_command("cat .env", workspace)
    assert any(item.startswith("sensitive:") for item in sensitive.resources)
    decision = _evaluate(workspace, standard, sensitive)
    assert decision.effect == "ask"
    assert decision.can_save is False

    dynamic = analyze_shell_command("echo $(rm -rf /)", workspace)
    assert dynamic.known is False
    decision = _evaluate(workspace, standard, dynamic)
    assert decision.effect == "ask"
    assert decision.can_save is False

    # Explicit broad allow rules cannot bypass hard guardrails / irreversible.
    bypass = {
        "permission": {
            "preset": "standard",
            "rules": [{"action": "shell", "resource": "*", "effect": "allow"}],
        }
    }
    assert _evaluate(workspace, bypass, boundary).effect == "ask"
    assert _evaluate(workspace, bypass, sensitive).effect == "ask"
    assert _evaluate(workspace, bypass, destructive).effect == "ask"


def test_workspace_search_read_auto_allowed_and_dynamic_shell_fail_closed(
    tmp_path: Path,
) -> None:
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    standard = {"permission": {"preset": "standard", "rules": []}}
    strict = {"permission": {"preset": "strict", "rules": []}}
    analyzers = build_analyzers(workspace)

    def assess(name: str, args: dict) -> PermissionAssessment:
        return analyzers[name](
            ToolCallRequest(tool_call={"id": "call_1", "name": name, "args": args}, state={})
        )

    for pattern in (".", "*", "**/*"):
        grep = assess("grep_search", {"pattern": pattern, "path": "/"})
        assert grep.known is True
        assert grep.resources == ("/", f"pattern:{pattern}")
        assert _evaluate(workspace, standard, grep).effect == "allow"
        assert _evaluate(workspace, strict, grep).effect == "allow"
        glob = assess("glob_search", {"pattern": pattern})
        assert _evaluate(workspace, standard, glob).effect == "allow"
        assert _evaluate(workspace, strict, glob).effect == "allow"

    missing_pattern = assess("grep_search", {"path": "/"})
    assert missing_pattern.known is False
    missing_decision = _evaluate(workspace, standard, missing_pattern)
    assert missing_decision.effect == "ask"
    assert missing_decision.can_save is False

    traversal_pattern = assess("glob_search", {"pattern": "../*"})
    assert traversal_pattern.boundary is True
    assert _evaluate(workspace, standard, traversal_pattern).effect == "ask"

    for command in (
        "python3 -c 'print(2**10)'",
        'echo hello-from-subagent && python3 -c "print(2**10)"',
        "bash -c 'rm -rf /'",
        "node -e 'console.log(1)'",
    ):
        shell = analyze_shell_command(command, workspace)
        assert shell.known is False
        decision = _evaluate(workspace, standard, shell)
        assert decision.effect == "ask"
        assert decision.can_save is False

    reversible_shell = analyze_shell_command("touch note.txt", workspace)
    assert reversible_shell.known is True
    reversible_decision = _evaluate(workspace, standard, reversible_shell)
    assert reversible_decision.effect == "ask"
    assert reversible_decision.can_save is True


def test_windows_readonly_shell_commands_and_null_redirection_auto_allowed(
    tmp_path: Path,
) -> None:
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    standard = {"permission": {"preset": "standard", "rules": []}}

    readonly_commands = [
        "dir /b",
        "dir /s /b | findstr /i txt",
        "findstr /i skill notes.txt",
        "more +0 notes.txt",
        "type notes.txt 2>nul",
        "echo ok > nul",
        "echo ok 2>&1",
    ]
    for command in readonly_commands:
        assessment = analyze_shell_command(command, workspace, windows=True)
        assert assessment.known is True, command
        assert assessment.boundary is False, (command, assessment)
        assert assessment.irreversible is False, (command, assessment)
        decision = _evaluate(workspace, standard, assessment)
        assert decision.effect == "allow", (command, decision)

    # A Windows absolute path outside the workspace is still a boundary, but
    # the harmless 2>nul suffix must not additionally mark it irreversible.
    outside = analyze_shell_command(
        r"findstr /i skill C:\Users\test\.freestudio\logs\runtime.log 2>nul | more +0",
        workspace,
        windows=True,
    )
    assert outside.boundary is True
    assert outside.irreversible is False
    outside_decision = _evaluate(workspace, standard, outside)
    assert outside_decision.effect == "ask"
    assert outside_decision.can_save is False

    # A reversible unrecognized command inside the workspace still offers
    # "always allow" (can_save) in standard mode.
    unknown = analyze_shell_command("customcmd arg", workspace, windows=True)
    unknown_decision = _evaluate(workspace, standard, unknown)
    assert unknown_decision.effect == "ask"
    assert unknown_decision.can_save is True


def test_read_only_file_tools_are_auto_allowed_under_standard_preset(tmp_path: Path) -> None:
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    standard = {"permission": {"preset": "standard", "rules": []}}
    analyzers = build_analyzers(workspace)

    def assess(name: str, args: dict):
        request = ToolCallRequest(
            tool_call={"id": "call_read", "name": name, "args": args}, state={}
        )
        return analyzers[name](request)

    for name, args in (
        ("read_file", {"path": "/README.md"}),
        ("ls", {"path": "/"}),
        ("glob_search", {"pattern": "*.txt"}),
        ("grep_search", {"pattern": "skill", "path": "/"}),
    ):
        decision = _evaluate(workspace, standard, assess(name, args))
        assert decision.effect == "allow", (name, decision)


def test_always_not_offered_when_saved_rule_would_override_existing_deny() -> None:
    rules = [
        PermissionRule("write", "/protected/*", "deny"),
        PermissionRule("write", "/protected/a.txt", "ask"),
    ]
    engine = PermissionEngine(rules, default_effect="ask")
    assessment = PermissionAssessment(action="write", resources=("/protected/a.txt",), known=True)
    decision = engine.evaluate(assessment)
    assert decision.effect == "ask"
    middleware = AuditingPermissionPolicyMiddleware(rules=rules)
    assert middleware._allowed_decisions(decision) == ["approve", "reject"]


def test_file_presets_guardrails_and_irreversible(tmp_path: Path) -> None:
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    standard = {"permission": {"preset": "standard", "rules": []}}
    strict = {"permission": {"preset": "strict", "rules": []}}

    write = PermissionAssessment(action="write", resources=("/notes/a.txt",), known=True)
    assert _evaluate(workspace, standard, write).effect == "allow"
    strict_decision = _evaluate(workspace, strict, write)
    assert strict_decision.effect == "ask"
    assert strict_decision.can_save is True
    assert strict_decision.save_rules[0].resource == "/notes/a.txt"

    sensitive = PermissionAssessment(action="write", resources=("/.env",), known=True)
    decision = _evaluate(workspace, standard, sensitive)
    assert decision.effect == "ask"
    assert decision.can_save is False

    traversal = PermissionAssessment(action="read", resources=("/../secret",), known=True)
    decision = _evaluate(workspace, standard, traversal)
    assert decision.effect == "ask"
    assert decision.can_save is False

    delete = PermissionAssessment(
        action="delete", resources=("/a.txt",), irreversible=True, known=True
    )
    decision = _evaluate(workspace, standard, delete)
    assert decision.effect == "ask"
    assert decision.can_save is False

    unknown = PermissionAssessment(action="mcp_tool", resources=("*",), known=False)
    decision = _evaluate(workspace, standard, unknown)
    assert decision.effect == "ask"
    assert decision.can_save is False

    # User allow rule cannot bypass sensitive guardrail; last-match-wins still
    # applies to ordinary resources.
    configured = {
        "permission": {
            "preset": "standard",
            "rules": [
                {"action": "read", "resource": "/docs/*", "effect": "deny"},
                {"action": "read", "resource": "/docs/public/*", "effect": "allow"},
                {"action": "write", "resource": "*/.env", "effect": "allow"},
            ],
        }
    }
    docs_private = PermissionAssessment(action="read", resources=("/docs/secret.md",), known=True)
    docs_public = PermissionAssessment(action="read", resources=("/docs/public/a.md",), known=True)
    assert _evaluate(workspace, configured, docs_private).effect == "deny"
    assert _evaluate(workspace, configured, docs_public).effect == "allow"
    assert _evaluate(workspace, configured, sensitive).effect == "ask"

    analyzers = build_analyzers(workspace)
    assert "write_file" in analyzers
    assert "run_command" in analyzers
    assert "ask_user_question" in analyzers


def test_standard_run_allows_write_and_audits_decision(tmp_path: Path) -> None:
    app, headers, home = _setup_runtime(tmp_path)
    with TestClient(app) as client:
        model_pk = _create_provider_and_model(client, headers)
        agent, session = _agent_and_session(client, headers, model_pk, "Standard Writer")
        workspace = home / ".freestudio" / "agents" / agent["id"] / "default_workspace"
        fake_model = FakeChatModel(
            [
                AIMessage(
                    content="",
                    tool_calls=[
                        {
                            "id": "call_standard_write",
                            "name": "write_file",
                            "args": {"path": "/direct.txt", "content": "ok"},
                        }
                    ],
                ),
                AIMessage(content="written"),
            ]
        )
        app.state.runner.model_factory = lambda _config, _provider, _model: fake_model
        response = client.post(
            f"/api/v1/sessions/{session['id']}/prompt",
            headers=headers,
            json={"content": "write a file"},
        )
        assert response.status_code == 200, response.text
        assert response.json()["status"] == "completed"
        assert (workspace / "direct.txt").read_text(encoding="utf-8") == "ok"
        calls = client.get(f"/api/v1/sessions/{session['id']}/tool-calls", headers=headers).json()
        assert calls[0]["permission_action"] == "write"
        assert calls[0]["permission_effect"] == "allow"
        assert calls[0]["permission_resources"] == ["/direct.txt"]
        with app.state.db.connection() as conn:
            events = conn.execute(
                "SELECT type, payload_json FROM events WHERE session_id=? ORDER BY seq",
                (session["id"],),
            ).fetchall()
        decisions = [
            json.loads(row["payload_json"])
            for row in events
            if row["type"] == "tool_permission.decision"
        ]
        assert decisions and decisions[0]["effect"] == "allow"
        assert decisions[0]["action"] == "write"


def test_always_allow_saves_narrow_rule_only_for_matching_resource(tmp_path: Path) -> None:
    app, headers, home = _setup_runtime(tmp_path)
    with TestClient(app) as client:
        model_pk = _create_provider_and_model(client, headers)
        agent, session = _agent_and_session(client, headers, model_pk, "Always Writer")
        _set_permission(client, headers, agent["id"], "strict")
        workspace = home / ".freestudio" / "agents" / agent["id"] / "default_workspace"
        first_model = FakeChatModel(
            [
                AIMessage(
                    content="",
                    tool_calls=[
                        {
                            "id": "call_always_one",
                            "name": "write_file",
                            "args": {"path": "/notes/a.txt", "content": "one"},
                        }
                    ],
                ),
                AIMessage(content="first written"),
            ]
        )
        app.state.runner.model_factory = lambda _config, _provider, _model: first_model
        first = client.post(
            f"/api/v1/sessions/{session['id']}/prompt",
            headers=headers,
            json={"content": "write notes/a.txt"},
        )
        assert first.status_code == 200, first.text
        interrupted = first.json()
        assert interrupted["status"] == "interrupted"
        interaction = interrupted["interaction"]
        replied = client.post(
            f"/api/v1/interactions/{interaction['id']}/reply",
            headers=headers,
            json={
                "version": 1,
                "id": interaction["id"],
                "cancelled": False,
                "answers": {"decision": "always"},
            },
        )
        assert replied.status_code == 200, replied.text
        assert replied.json()["status"] == "completed"
        assert (workspace / "notes" / "a.txt").read_text(encoding="utf-8") == "one"

        permissions = client.get(
            f"/api/v1/agents/{agent['id']}/tool-permissions", headers=headers
        ).json()
        assert permissions["preset"] == "strict"
        assert permissions["rules"] == [
            {"action": "write", "resource": "/notes/a.txt", "effect": "allow"}
        ]

        # Same resource is now auto-allowed without a new interaction.
        second_model = FakeChatModel(
            [
                AIMessage(
                    content="",
                    tool_calls=[
                        {
                            "id": "call_saved",
                            "name": "write_file",
                            "args": {"path": "/notes/a.txt", "content": "two"},
                        }
                    ],
                ),
                AIMessage(content="second written"),
            ]
        )
        app.state.runner.model_factory = lambda _config, _provider, _model: second_model
        second = client.post(
            f"/api/v1/sessions/{session['id']}/prompt",
            headers=headers,
            json={"content": "update notes/a.txt"},
        )
        assert second.status_code == 200, second.text
        assert second.json()["status"] == "completed"
        assert (workspace / "notes" / "a.txt").read_text(encoding="utf-8") == "two"

        # A different resource still asks under strict preset (narrow rule).
        third_model = FakeChatModel(
            [
                AIMessage(
                    content="",
                    tool_calls=[
                        {
                            "id": "call_other",
                            "name": "write_file",
                            "args": {"path": "/notes/b.txt", "content": "three"},
                        }
                    ],
                ),
                AIMessage(content="third written"),
            ]
        )
        app.state.runner.model_factory = lambda _config, _provider, _model: third_model
        third = client.post(
            f"/api/v1/sessions/{session['id']}/prompt",
            headers=headers,
            json={"content": "write notes/b.txt"},
        )
        assert third.status_code == 200, third.text
        assert third.json()["status"] == "interrupted"
        assert third.json()["interaction"]["request"]["metadata"]["resources"] == ["/notes/b.txt"]


def test_irreversible_delete_and_sensitive_file_never_offer_always(tmp_path: Path) -> None:
    app, headers, home = _setup_runtime(tmp_path)
    with TestClient(app) as client:
        model_pk = _create_provider_and_model(client, headers)
        agent, session = _agent_and_session(client, headers, model_pk, "Guarded")
        workspace = home / ".freestudio" / "agents" / agent["id"] / "default_workspace"
        (workspace / "keep.txt").write_text("keep", encoding="utf-8")
        (workspace / ".env").write_text("SECRET=1", encoding="utf-8")
        fake_model = FakeChatModel(
            [
                AIMessage(
                    content="",
                    tool_calls=[
                        {
                            "id": "call_delete",
                            "name": "delete_file",
                            "args": {"path": "/keep.txt"},
                        }
                    ],
                ),
                AIMessage(content="deleted"),
                AIMessage(
                    content="",
                    tool_calls=[
                        {
                            "id": "call_env",
                            "name": "read_file",
                            "args": {"path": "/.env"},
                        }
                    ],
                ),
                AIMessage(content="env read"),
            ]
        )
        app.state.runner.model_factory = lambda _config, _provider, _model: fake_model
        first = client.post(
            f"/api/v1/sessions/{session['id']}/prompt",
            headers=headers,
            json={"content": "delete keep.txt"},
        )
        assert first.status_code == 200, first.text
        interaction = first.json()["interaction"]
        metadata = interaction["request"]["metadata"]
        assert metadata["action"] == "delete"
        assert metadata["irreversible"] is True
        assert metadata["allowed_decisions"] == ["approve", "reject"]
        assert metadata["save_rules"] == []
        assert (workspace / "keep.txt").exists()
        rejected = client.post(
            f"/api/v1/interactions/{interaction['id']}/reply",
            headers=headers,
            json={
                "version": 1,
                "id": interaction["id"],
                "cancelled": False,
                "answers": {"decision": "reject"},
            },
        )
        assert rejected.status_code == 200, rejected.text
        assert rejected.json()["status"] == "completed"
        assert (workspace / "keep.txt").exists()

        second = client.post(
            f"/api/v1/sessions/{session['id']}/prompt",
            headers=headers,
            json={"content": "read .env"},
        )
        assert second.status_code == 200, second.text
        env_interaction = second.json()["interaction"]
        env_metadata = env_interaction["request"]["metadata"]
        assert env_metadata["action"] == "read"
        assert env_metadata["allowed_decisions"] == ["approve", "reject"]
        assert env_metadata["save_rules"] == []


def test_child_question_routes_to_main_session(tmp_path: Path) -> None:
    app, headers, _home = _setup_runtime(tmp_path)
    with TestClient(app) as client:
        model_pk = _create_provider_and_model(client, headers)
        _agent, session = _agent_and_session(client, headers, model_pk, "Question Parent")
        parent_model = FakeChatModel(
            [
                AIMessage(
                    content="",
                    tool_calls=[
                        {
                            "id": "call_child_question",
                            "name": "subagent",
                            "args": {
                                "agent": "general",
                                "description": "询问颜色",
                                "prompt": "询问用户喜欢的颜色",
                            },
                        }
                    ],
                ),
                AIMessage(content="已派发询问。"),
                AIMessage(content="收到颜色结果。"),
            ]
        )
        child_model = FakeChatModel(
            [
                AIMessage(
                    content="",
                    tool_calls=[
                        {
                            "id": "call_ask_child",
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
                AIMessage(content="颜色已确认。"),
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
            json={"content": "派发子智能体询问颜色"},
        )
        assert response.status_code == 200, response.text

        def waiting():
            children = client.get(
                f"/api/v1/sessions/{session['id']}/children", headers=headers
            ).json()
            if children and children[0]["status"] == "waiting_input":
                return children[0]
            return None

        child = _wait_for(waiting)
        child_pending = client.get(
            f"/api/v1/sessions/{child['id']}/interactions?status=pending", headers=headers
        ).json()
        assert child_pending == []
        parent_pending = client.get(
            f"/api/v1/sessions/{session['id']}/interactions?status=pending", headers=headers
        ).json()
        assert len(parent_pending) == 1
        interaction = parent_pending[0]
        assert interaction["kind"] == "question"
        assert interaction["origin_session_id"] == child["id"]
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

        def parent_report():
            messages = client.get(
                f"/api/v1/sessions/{session['id']}/messages", headers=headers
            ).json()
            if any(m["role"] == "subagent_result" for m in messages) and any(
                m["role"] == "assistant" and m["content"].get("text") == "收到颜色结果。"
                for m in messages
            ):
                return messages
            return None

        parent_messages = _wait_for(parent_report)
        report = next(m for m in parent_messages if m["role"] == "subagent_result")
        assert report["content"]["text"] == "颜色已确认。"
        second_child_call = child_model.calls[1]["messages"]
        joined = "\n".join(str(getattr(message, "content", "")) for message in second_child_call)
        assert '"color": "blue"' in joined


def test_live_tool_progress_is_persisted_before_run_completes(tmp_path: Path) -> None:
    app, headers, home = _setup_runtime(tmp_path)
    with TestClient(app) as client:
        model_pk = _create_provider_and_model(client, headers)
        agent, session = _agent_and_session(client, headers, model_pk, "Live Progress")
        _set_permission(client, headers, agent["id"], "free")
        workspace = home / ".freestudio" / "agents" / agent["id"] / "default_workspace"
        second_call_started = threading.Event()
        release_second_call = threading.Event()

        class BlockingModel(FakeChatModel):
            def _stream(self, messages, **kwargs):
                if self._index == 1:
                    second_call_started.set()
                    if not release_second_call.wait(5):
                        raise RuntimeError("test did not release second model call")
                yield from super()._stream(messages, **kwargs)

        fake_model = BlockingModel(
            [
                AIMessage(
                    content="",
                    tool_calls=[
                        {
                            "id": "call_live_write",
                            "name": "write_file",
                            "args": {"path": "/live.txt", "content": "live"},
                        }
                    ],
                ),
                AIMessage(content="live done"),
            ]
        )
        app.state.runner.model_factory = lambda _config, _provider, _model: fake_model
        result_box: dict[str, object] = {}
        errors: list[BaseException] = []

        def run_prompt() -> None:
            try:
                result_box["result"] = app.state.runner.run_prompt(session["id"], "write live.txt")
            except BaseException as exc:  # pragma: no cover - surfaced by assertion
                errors.append(exc)

        thread = threading.Thread(target=run_prompt)
        thread.start()
        try:
            assert second_call_started.wait(timeout=5), "tool did not complete"
            # The run is still blocked in the second model call, but the live tool
            # card and its result must already be persisted for incremental UI updates.
            with app.state.db.connection() as conn:
                rows = conn.execute(
                    "SELECT * FROM tool_calls WHERE id='call_live_write'"
                ).fetchall()
                event_rows = conn.execute(
                    "SELECT type FROM events WHERE session_id=? ORDER BY seq",
                    (session["id"],),
                ).fetchall()
            assert len(rows) == 1
            assert rows[0]["status"] == "completed"
            assert "live" in str(rows[0]["result_json"])
            event_types = [str(row["type"]) for row in event_rows]
            assert "tool.call.started" in event_types
            assert "tool.call.completed" in event_types
            assert "run.completed" not in event_types
            assert (workspace / "live.txt").read_text(encoding="utf-8") == "live"
        finally:
            release_second_call.set()
            thread.join(timeout=5)
        assert not thread.is_alive()
        assert not errors
        assert result_box["result"].status == "completed"


def test_subagent_inherits_parent_strict_permission_ignoring_custom_override(
    tmp_path: Path,
) -> None:
    app, headers, home = _setup_runtime(tmp_path)
    with TestClient(app) as client:
        model_pk = _create_provider_and_model(client, headers)
        agent, session = _agent_and_session(client, headers, model_pk, "Inherit Parent")
        _set_permission(client, headers, agent["id"], "strict")
        config_path = home / ".freestudio" / "agents" / agent["id"] / "agent.json"
        config = json.loads(config_path.read_text(encoding="utf-8"))
        config["subagents"] = {
            "loose_child": {
                "description": "应继承父权限",
                "can_delegate": False,
                "tool_permission": {"mode": "loose", "risk_levels": {"write_file": "read"}},
            }
        }
        config_path.write_text(json.dumps(config, ensure_ascii=False, indent=2), encoding="utf-8")
        parent_model = FakeChatModel(
            [
                AIMessage(
                    content="",
                    tool_calls=[
                        {
                            "id": "call_spawn_inherit",
                            "name": "subagent",
                            "args": {
                                "agent": "loose_child",
                                "description": "写入文件",
                                "prompt": "创建 inherit.txt",
                            },
                        }
                    ],
                ),
                AIMessage(content="已派发。"),
                AIMessage(content="子智能体完成。"),
            ]
        )
        child_model = FakeChatModel(
            [
                AIMessage(
                    content="",
                    tool_calls=[
                        {
                            "id": "call_child_strict_write",
                            "name": "write_file",
                            "args": {"path": "/inherit.txt", "content": "strict"},
                        }
                    ],
                ),
                AIMessage(content="写入完成。"),
            ]
        )

        def factory(config, _provider, _model):
            if config.get("active_subagent_type") == "loose_child":
                return child_model
            return parent_model

        app.state.runner.model_factory = factory
        response = client.post(
            f"/api/v1/sessions/{session['id']}/prompt",
            headers=headers,
            json={"content": "派发子智能体"},
        )
        assert response.status_code == 200, response.text

        def waiting():
            children = client.get(
                f"/api/v1/sessions/{session['id']}/children", headers=headers
            ).json()
            if children and children[0]["status"] == "waiting_input":
                return children[0]
            return None

        child = _wait_for(waiting)
        workspace = home / ".freestudio" / "agents" / agent["id"] / "default_workspace"
        assert not (workspace / "inherit.txt").exists()
        parent_pending = client.get(
            f"/api/v1/sessions/{session['id']}/interactions?status=pending", headers=headers
        ).json()
        assert len(parent_pending) == 1
        assert parent_pending[0]["origin_session_id"] == child["id"]
        assert parent_pending[0]["request"]["metadata"]["action"] == "write"
