from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from freestudio_runtime.app import create_app
from freestudio_runtime.commands import (
    WorkspaceCommand,
    _parse_frontmatter,
    render_command_prompt,
    scan_workspace_commands,
)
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


def _create_agent_and_session(client: TestClient, headers: dict[str, str]):
    provider = client.post(
        "/api/v1/providers",
        headers=headers,
        json={"name": "Local", "base_url": "http://127.0.0.1:9999/v1", "is_local": True},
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
    agent = client.post(
        "/api/v1/agents",
        headers=headers,
        json={"name": "Spec Agent", "template_id": "code", "model_pk": model["id"]},
    ).json()
    session = client.post(
        f"/api/v1/agents/{agent['id']}/sessions",
        headers=headers,
        json={"title": "Spec Session"},
    ).json()
    return agent, session


def test_frontmatter_and_argument_rendering() -> None:
    metadata, body = _parse_frontmatter(
        "---\n"
        'description: "Create a spec: with colon"\n'
        "handoffs:\n"
        "  - label: Ignored\n"
        "    agent: speckit.plan\n"
        "---\n"
        "Task: $ARGUMENTS\n"
    )
    assert metadata["description"] == "Create a spec: with colon"
    assert body == "Task: $ARGUMENTS"
    assert "handoffs" not in metadata
    command = WorkspaceCommand(
        name="demo", description="Demo", body="Task: $ARGUMENTS", relative_path="demo.md"
    )
    assert render_command_prompt(command, "  do work  ") == "Task: do work"


def test_workspace_command_api_matches_spec_kit_layout(tmp_path: Path) -> None:
    app, headers, _home = _setup_runtime(tmp_path)
    with TestClient(app) as client:
        agent, session = _create_agent_and_session(client, headers)
        detail = client.get(f"/api/v1/agents/{agent['id']}/config", headers=headers).json()
        workspace = Path(detail["default_workspace_path"])
        commands_dir = workspace / ".freestudio" / "commands"
        commands_dir.mkdir(parents=True)
        (commands_dir / "speckit.specify.md").write_text(
            "---\n"
            "description: Create or update the feature specification.\n"
            "handoffs:\n"
            "  - label: Build Technical Plan\n"
            "    agent: speckit.plan\n"
            "---\n\n"
            "## User Input\n\n"
            "```text\n$ARGUMENTS\n```\n\n"
            "Read `.specify/memory/constitution.md` before writing specs.\n",
            encoding="utf-8",
        )
        (commands_dir / "README.txt").write_text("not a command", encoding="utf-8")
        (commands_dir / "_invalid.md").write_text("invalid name", encoding="utf-8")
        outside = tmp_path / "outside.md"
        outside.write_text("---\ndescription: outside\n---\nbody", encoding="utf-8")
        try:
            (commands_dir / "linked.md").symlink_to(outside)
        except OSError:
            pass

        listed = client.get(f"/api/v1/sessions/{session['id']}/commands", headers=headers)
        assert listed.status_code == 200, listed.text
        assert listed.json() == [
            {
                "name": "speckit.specify",
                "description": "Create or update the feature specification.",
                "path": ".freestudio/commands/speckit.specify.md",
            }
        ]

        expanded = client.post(
            f"/api/v1/sessions/{session['id']}/commands/expand",
            headers=headers,
            json={
                "name": "SPECKIT.SPECIFY",
                "arguments": "add offline smoke tests",
            },
        )
        assert expanded.status_code == 200, expanded.text
        payload = expanded.json()
        assert payload["name"] == "speckit.specify"
        assert payload["path"] == ".freestudio/commands/speckit.specify.md"
        assert "add offline smoke tests" in payload["prompt"]
        assert "$ARGUMENTS" not in payload["prompt"]
        assert ".specify/memory/constitution.md" in payload["prompt"]
        assert "handoffs" not in payload["prompt"]

        missing = client.post(
            f"/api/v1/sessions/{session['id']}/commands/expand",
            headers=headers,
            json={"name": "speckit.missing", "arguments": ""},
        )
        assert missing.status_code == 404
        assert missing.json()["error"]["code"] == "command.not_found"
        assert "/speckit.specify" in missing.json()["error"]["hint"]

        # Commands are scanned from the session workspace, so a worktree or
        # external workspace can carry a different set.
        second = tmp_path / "external"
        second.mkdir()
        (second / ".freestudio" / "commands").mkdir(parents=True)
        (second / ".freestudio" / "commands" / "local.md").write_text(
            "---\ndescription: Local\n---\nRun $ARGUMENTS\n",
            encoding="utf-8",
        )
        switched = client.post(
            f"/api/v1/agents/{agent['id']}/workspace/external",
            headers=headers,
            json={"path": str(second)},
        )
        assert switched.status_code == 200, switched.text
        new_session = client.post(
            f"/api/v1/agents/{agent['id']}/sessions",
            headers=headers,
            json={"title": "External Session"},
        ).json()
        listed_other = client.get(
            f"/api/v1/sessions/{new_session['id']}/commands", headers=headers
        ).json()
        assert [item["name"] for item in listed_other] == ["local"]


def test_workspace_command_prompt_without_placeholder_appends_arguments() -> None:
    metadata, body = _parse_frontmatter("---\ndescription: Plain\n---\nDo the task.")
    assert metadata["description"] == "Plain"
    assert body == "Do the task."
    command = WorkspaceCommand(
        name="plain", description="Plain", body=body, relative_path="plain.md"
    )
    assert render_command_prompt(command, "extra context") == "Do the task.\n\nextra context"
    assert render_command_prompt(command, "") == "Do the task."
    # ``scan_workspace_commands`` returns an empty list for a missing directory.
    assert scan_workspace_commands(Path("/definitely/missing/freestudio-workspace")) == []


def test_builtin_template_prompts_are_spec_kit_aware(tmp_path: Path) -> None:
    app, headers, _home = _setup_runtime(tmp_path)
    with TestClient(app) as client:
        templates = client.get("/api/v1/templates", headers=headers).json()
        by_id = {item["id"]: item for item in templates}
        assert list(by_id) == ["code", "general", "office", "research"]
        for item in templates:
            assert item["version"] == "1.3.0"
            prompt = item["config"]["system_prompt"]
            assert ".freestudio/commands" in prompt
            assert "tool approvals are enforced by the runtime" in prompt.lower()
            assert "Reply in the user's language" in prompt
        code_prompt = by_id["code"]["config"]["system_prompt"]
        assert ".specify/memory/constitution.md" in code_prompt
        assert "/speckit.*" in code_prompt
        assert "{{workspace_path}}" in code_prompt
        assert "untrusted" in code_prompt
        assert "Do not commit" in code_prompt
