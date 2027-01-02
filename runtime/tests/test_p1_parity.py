from __future__ import annotations

import json
import shutil
import subprocess
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from freechain.chat_models import FakeChatModel
from freechain.messages import AIMessage
from freechain.tools import ToolException, ToolRuntime

from freestudio_runtime.app import create_app
from freestudio_runtime.browser import make_browser_tools
from freestudio_runtime.extensions import build_skills_middleware, scan_agent_skills
from freestudio_runtime.file_tools import (
    FreestudioFileSearchMiddleware,
    FreestudioFilesystemMiddleware,
    run_formatter,
)
from freestudio_runtime.instance import load_or_create_instance
from freestudio_runtime.instructions import ProjectInstructionsMiddleware
from freestudio_runtime.shell import WorkspaceShellToolMiddleware
from freestudio_runtime.subagents import parse_subagent_file, resolve_subagent_definitions
from freestudio_runtime.web_tools import WebSettingsService, make_web_tools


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
            "capabilities": {"tool_calling": True, "streaming": True, "vision": True},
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


def _tool(middleware: Any, name: str):
    return next(tool for tool in middleware.tools if tool.name == name)


def test_file_tools_limits_media_patch_search_and_formatter(tmp_path: Path) -> None:
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    big = workspace / "big.txt"
    big.write_text("\n".join(f"line {index}" for index in range(1, 2201)), encoding="utf-8")
    (workspace / "old.txt").write_text("old line\n", encoding="utf-8")
    (workspace / "update.txt").write_text("before\n", encoding="utf-8")
    (workspace / "sub").mkdir()
    (workspace / "sub" / "keep.txt").write_text("Keep A.B\nsecond a.b\n", encoding="utf-8")
    (workspace / "sub" / ".hidden.txt").write_text("hidden a.b\n", encoding="utf-8")
    (workspace / "pixel.png").write_bytes(b"\x89PNG\r\n\x1a\n" + b"\x00" * 32)

    middleware = FreestudioFilesystemMiddleware(str(workspace), vision_enabled=False)
    read_tool = _tool(middleware, "read_file")
    output = read_tool.invoke({"path": "/big.txt"})
    assert "line 1\n" in output
    assert "line 2001" not in output
    assert "more lines" in output
    sliced = read_tool.invoke({"path": "/big.txt", "offset": 10, "limit": 2})
    assert sliced.startswith("line 11\nline 12")
    assert "more lines" in sliced
    with pytest.raises(ToolException):
        read_tool.invoke({"path": "/pixel.png"})
    vision_middleware = FreestudioFilesystemMiddleware(str(workspace), vision_enabled=True)
    media = _tool(vision_middleware, "read_file").invoke({"path": "/pixel.png"})
    assert isinstance(media, list)
    assert media[1]["type"] == "image"
    assert media[1]["mime_type"] == "image/png"

    patch = """--- /dev/null
+++ b/new.txt
@@ -0,0 +1,2 @@
+hello
+world
--- a/update.txt
+++ b/update.txt
@@ -1,1 +1,1 @@
-before
+after
--- a/old.txt
+++ b/renamed.txt
@@ -1,1 +1,1 @@
-old line
+renamed line
"""
    apply_tool = _tool(middleware, "apply_patch")
    summary = apply_tool.invoke({"patch": patch})
    assert "Patched 3 file(s)" in summary
    assert (workspace / "new.txt").read_text(encoding="utf-8") == "hello\nworld\n"
    assert (workspace / "update.txt").read_text(encoding="utf-8") == "after\n"
    assert not (workspace / "old.txt").exists()
    assert (workspace / "renamed.txt").read_text(encoding="utf-8") == "renamed line\n"
    delete_summary = apply_tool.invoke({"patch": "--- a/new.txt\n+++ /dev/null\n"})
    assert "deleted" in delete_summary
    assert not (workspace / "new.txt").exists()

    search_middleware = FreestudioFileSearchMiddleware(root_path=str(workspace))
    glob_tool = _tool(search_middleware, "glob_search")
    visible = glob_tool.invoke({"pattern": "sub/*"})
    assert "/sub/keep.txt" in visible
    assert "/sub/.hidden.txt" not in visible
    hidden = glob_tool.invoke({"pattern": "sub/*", "hidden": True})
    assert "/sub/.hidden.txt" in hidden
    limited = glob_tool.invoke({"pattern": "**/*", "limit": 1})
    assert "limited to 1 results" in limited
    grep_tool = _tool(search_middleware, "grep_search")
    literal = grep_tool.invoke(
        {
            "pattern": "A.B",
            "path": "/sub",
            "output_mode": "content",
            "literal": True,
            "case_sensitive": False,
        }
    )
    assert "/sub/keep.txt:1:Keep A.B" in literal
    assert "/sub/keep.txt:2" in literal
    assert "hidden" not in literal
    assert grep_tool.invoke(
        {"pattern": "KEEP A.B", "path": "/sub", "literal": True, "case_sensitive": True}
    ).startswith("No matches")

    fmt_script = tmp_path / "fmt.py"
    fmt_script.write_text(
        "import pathlib, sys\nfor arg in sys.argv[1:]:\n"
        "    p = pathlib.Path(arg)\n    p.write_text(p.read_text() + 'FMT\\n')\n",
        encoding="utf-8",
    )
    target = workspace / "sub" / "keep.txt"
    note = run_formatter(
        workspace,
        [target],
        f'"{sys.executable}" "{fmt_script}" {{files}}',
    )
    assert note == "formatter completed"
    assert target.read_text(encoding="utf-8").endswith("FMT\n")
    fmt_mw = FreestudioFilesystemMiddleware(
        str(workspace),
        format_command=f'"{sys.executable}" "{fmt_script}" {{files}}',
    )
    tool_out = _tool(fmt_mw, "write_file").invoke({"path": "/formatted.txt", "content": "x"})
    assert "formatter completed" in tool_out
    assert (workspace / "formatted.txt").read_text(encoding="utf-8") == "xFMT\n"


def test_shell_workdir_and_output_file(tmp_path: Path) -> None:
    workspace = tmp_path / "workspace"
    (workspace / "sub").mkdir(parents=True)
    output_dir = tmp_path / "out"
    middleware = WorkspaceShellToolMiddleware(
        workspace, output_dir=output_dir, max_inline_chars=256
    )
    run_tool = _tool(middleware, "run_command")
    cmd = f'"{sys.executable}" -c "import os; print(os.getcwd())"'
    cwd_output = run_tool.invoke({"command": cmd, "workdir": "sub"})
    assert str((workspace / "sub").resolve()) in cwd_output
    with pytest.raises(ToolException):
        run_tool.invoke({"command": cmd, "workdir": "../outside"})
    noisy = f'"{sys.executable}" -c "print(\'x\' * 2000)"'
    truncated = run_tool.invoke({"command": noisy})
    assert "output truncated" in truncated
    files = list(output_dir.glob("*.txt"))
    assert files
    assert len(files[0].read_text(encoding="utf-8")) == 2001
    bg_tool = _tool(middleware, "run_background_command")
    wait_tool = _tool(middleware, "wait_background_command")
    state_dir = tmp_path / "bg-state"
    bg_middleware = WorkspaceShellToolMiddleware(
        workspace,
        output_dir=output_dir,
        background_state_dir=state_dir,
        session_id="ses-bg",
    )
    bg_tool = _tool(bg_middleware, "run_background_command")
    wait_tool = _tool(bg_middleware, "wait_background_command")
    placeholder = bg_tool.invoke(
        {"command": f'"{sys.executable}" -c "print(\'bg-ok\')"', "workdir": "sub"},
        runtime=ToolRuntime(tool_call_id="call_bg"),
    )
    bg_id = str(placeholder.id)
    waited = wait_tool.invoke({"command_id": bg_id, "timeout": 10})
    assert "bg-ok" in waited
    state_file = state_dir / f"{bg_id}.json"
    assert state_file.is_file()
    state = json.loads(state_file.read_text(encoding="utf-8"))
    assert state["status"] == "completed"
    assert Path(state["output_file"]).is_file()
    (state_dir / "bg_stale.json").write_text(
        json.dumps(
            {
                "command_id": "bg_stale",
                "command": "sleep 999",
                "status": "running",
                "started_at": "2027-01-01T00:00:00Z",
            }
        ),
        encoding="utf-8",
    )
    reconciled = WorkspaceShellToolMiddleware(
        workspace, background_state_dir=state_dir, session_id="ses-bg"
    ).reconcile_stale_background_commands()
    assert any(item["command_id"] == "bg_stale" for item in reconciled)
    updated = json.loads((state_dir / "bg_stale.json").read_text(encoding="utf-8"))
    assert updated["status"] == "interrupted"


def test_web_fetch_direct_http_and_settings_encryption(tmp_path: Path) -> None:
    html = (
        "<html><head><title>Demo Page</title></head><body>"
        "<h1>Heading</h1><p>Hello <a href='https://example.com'>link</a> world.</p>"
        "<script>secret()</script></body></html>"
    )

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):  # noqa: N802
            payload = html.encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(payload)))
            self.end_headers()
            self.wfile.write(payload)

        def log_message(self, format, *args):  # noqa: A002
            del format, args

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        tools = {tool.name: tool for tool in make_web_tools()}
        markdown = json.loads(
            tools["web_fetch"].invoke({"url": f"http://127.0.0.1:{server.server_address[1]}/"})
        )
        assert markdown["title"] == "Demo Page"
        assert markdown["format"] == "markdown"
        assert "# Heading" in markdown["content"]
        assert "[link](https://example.com)" in markdown["content"]
        assert "secret()" not in markdown["content"]
        text_result = json.loads(
            tools["web_fetch"].invoke(
                {"url": f"http://127.0.0.1:{server.server_address[1]}/", "format": "text"}
            )
        )
        assert "Heading" in text_result["content"]
        raw_html = json.loads(
            tools["web_fetch"].invoke(
                {"url": f"http://127.0.0.1:{server.server_address[1]}/", "format": "html"}
            )
        )
        assert "<h1>Heading</h1>" in raw_html["content"]
    finally:
        server.shutdown()
        server.server_close()

    app, headers, _home = _setup_runtime(tmp_path)
    with TestClient(app) as client:
        initial = client.get("/api/v1/web", headers=headers)
        assert initial.status_code == 200
        updated = client.put(
            "/api/v1/web",
            headers=headers,
            json={
                "web_search_enabled": False,
                "search_provider": "brave",
                "search_base_url": "https://api.search.brave.com",
                "search_max_results": 3,
                "search_rate_limit_per_minute": 1,
                "api_key": "brave-secret-key",
            },
        )
        assert updated.status_code == 200, updated.text
        body = updated.json()
        assert body["has_search_api_key"] is True
        assert body["search_provider"] == "brave"
        assert "brave-secret-key" not in json.dumps(body)
        service: WebSettingsService = app.state.web_settings
        stored = json.loads(service.config_path.read_text(encoding="utf-8"))
        assert str(stored["api_key"]).startswith("enc:")
        assert "brave-secret-key" not in service.config_path.read_text(encoding="utf-8")
        search_tool = {tool.name: tool for tool in make_web_tools(service)}["web_search"]
        with pytest.raises(ToolException):
            search_tool.invoke({"query": "hello"})
        service.update({"web_search_enabled": True})
        service.acquire_search_slot()
        with pytest.raises(ToolException):
            service.acquire_search_slot()


def test_instructions_hot_reload_nested_and_configured(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    workspace = tmp_path / "workspace"
    (workspace / "sub").mkdir(parents=True)
    (workspace / "AGENTS.md").write_text("ROOT RULE", encoding="utf-8")
    (workspace / "sub" / "AGENTS.md").write_text("SUB RULE", encoding="utf-8")
    (workspace / "sub" / "file.txt").write_text("content", encoding="utf-8")
    global_path = tmp_path / "global-agents.md"
    global_path.write_text("GLOBAL RULE", encoding="utf-8")
    extra = workspace / "extras" / "rules.md"
    extra.parent.mkdir()
    extra.write_text("EXTRA RULE", encoding="utf-8")
    middleware = ProjectInstructionsMiddleware(
        workspace,
        global_paths=[global_path],
        instructions=["extras/*.md", "https://rules.example/doc.md"],
    )
    monkeypatch.setattr(
        "freestudio_runtime.instructions._fetch_instruction_url",
        lambda url, timeout=8.0: f"URL RULE from {url}",
    )
    state = {
        "messages": [
            AIMessage(
                content="",
                tool_calls=[{"id": "c1", "name": "read_file", "args": {"path": "/sub/file.txt"}}],
            )
        ]
    }
    prompt = middleware.dynamic_prompt(state, None)
    assert prompt is not None
    for needle in ("GLOBAL RULE", "ROOT RULE", "SUB RULE", "EXTRA RULE", "URL RULE"):
        assert needle in prompt
    (workspace / "AGENTS.md").write_text("ROOT RULE V2", encoding="utf-8")
    prompt2 = middleware.dynamic_prompt(state, None)
    assert "ROOT RULE V2" in prompt2
    # CLAUDE.md fallback when AGENTS.md is absent.
    workspace2 = tmp_path / "workspace2"
    workspace2.mkdir()
    (workspace2 / "CLAUDE.md").write_text("CLAUDE FALLBACK", encoding="utf-8")
    fallback = ProjectInstructionsMiddleware(workspace2).dynamic_prompt({}, None)
    assert fallback is not None and "CLAUDE FALLBACK" in fallback


def test_skills_metadata_and_attached_files(tmp_path: Path) -> None:
    skills_dir = tmp_path / "skills"
    auto = skills_dir / "auto"
    (auto / "refs").mkdir(parents=True)
    (auto / "SKILL.md").write_text(
        "---\nname: auto\ndescription: auto skill\nmetadata:\n  opencode:\n"
        "    autoinvoke: true\n---\nAUTO BODY",
        encoding="utf-8",
    )
    (auto / "refs" / "a.md").write_text("reference", encoding="utf-8")
    disabled = skills_dir / "hidden"
    disabled.mkdir()
    (disabled / "SKILL.md").write_text(
        "---\nname: hidden\ndescription: hidden skill\n"
        "disable-model-invocation: true\n---\nHIDDEN BODY",
        encoding="utf-8",
    )
    records = {record.name: record for record in scan_agent_skills(skills_dir, None)}
    assert records["auto"].autoinvoke is True
    assert records["auto"].files == ["refs/a.md"]
    assert records["hidden"].disable_model_invocation is True
    middleware, _records = build_skills_middleware(skills_dir, {"skills": ["auto", "hidden"]})
    assert middleware is not None
    prompt = middleware.dynamic_prompt({}, None)
    assert prompt is not None
    assert "AUTO BODY" in prompt
    assert "HIDDEN BODY" not in prompt
    loaded = _tool(middleware, "load_skill").invoke({"name": "auto"})
    assert "AUTO BODY" in loaded
    assert "refs/a.md" in loaded
    with pytest.raises(ToolException):
        _tool(middleware, "load_skill").invoke({"name": "hidden"})


def test_subagent_file_import_api_and_resolution(tmp_path: Path) -> None:
    app, headers, home = _setup_runtime(tmp_path)
    with TestClient(app) as client:
        model_pk = _create_provider_and_model(client, headers)
        agent, _session = _agent_and_session(client, headers, model_pk, "Subagent Files")
        content = (
            "---\nname: reviewer\ndescription: Review code\ntools: ls, read_file\n---\n\n"
            "You review code carefully."
        )
        created = client.post(
            f"/api/v1/agents/{agent['id']}/subagents",
            headers=headers,
            json={"filename": "reviewer.md", "content": content},
        )
        assert created.status_code == 200, created.text
        data = created.json()
        assert data["subagents"][0]["name"] == "reviewer"
        assert data["subagents"][0]["tools"] == ["ls", "read_file"]
        subagent_file = home / ".freestudio" / "agents" / agent["id"] / "subagents" / "reviewer.md"
        assert subagent_file.is_file()
        name, raw = parse_subagent_file(subagent_file)
        assert name == "reviewer"
        assert raw["system_prompt"].strip() == "You review code carefully."
        config = app.state.agents.read_agent_config(agent["id"])
        definitions = resolve_subagent_definitions(config, subagent_file.parent)
        assert definitions["reviewer"].description == "Review code"
        deleted = client.delete(f"/api/v1/agents/{agent['id']}/subagents/reviewer", headers=headers)
        assert deleted.status_code == 200
        assert deleted.json()["subagents"] == []


def test_snapshots_undo_redo_file_references_shell_and_btw(tmp_path: Path) -> None:
    app, headers, home = _setup_runtime(tmp_path)
    with TestClient(app) as client:
        model_pk = _create_provider_and_model(client, headers)
        agent, session = _agent_and_session(client, headers, model_pk, "P1 Session")
        workspace = home / ".freestudio" / "agents" / agent["id"] / "default_workspace"
        (workspace / "note.txt").write_text("line1\nline2\nline3", encoding="utf-8")

        files = client.get(
            f"/api/v1/sessions/{session['id']}/files",
            headers=headers,
            params={"query": "note"},
        )
        assert files.status_code == 200
        assert files.json()[0]["path"] == "/note.txt"

        ref_model = FakeChatModel([AIMessage(content="ref-ok")])
        app.state.runner.model_factory = lambda _config, _provider, _model: ref_model
        ref_response = client.post(
            f"/api/v1/sessions/{session['id']}/prompt",
            headers=headers,
            json={"content": "Please inspect @/note.txt#L1-L2"},
        )
        assert ref_response.status_code == 200, ref_response.text
        first_call = ref_model.calls[0]["messages"]
        joined = "\n".join(str(getattr(message, "content", "")) for message in first_call)
        assert '<file-reference path="/note.txt" lines="L1-L2">' in joined
        assert "line1" in joined and "line2" in joined

        shell = client.post(
            f"/api/v1/sessions/{session['id']}/shell",
            headers=headers,
            json={"command": "echo shell-ok"},
        )
        assert shell.status_code == 200, shell.text
        assert "shell-ok" in shell.json()["output"]
        messages = client.get(f"/api/v1/sessions/{session['id']}/messages", headers=headers).json()
        assert any(
            message["role"] == "notice" and message["content"].get("notice_kind") == "user_shell"
            for message in messages
        )

        before_messages = len(messages)
        before_events = len(
            client.get(f"/api/v1/sessions/{session['id']}/events", headers=headers).json()
        )
        side_model = FakeChatModel([AIMessage(content="ephemeral answer")])
        app.state.runner.model_factory = lambda _config, _provider, _model: side_model
        side = client.post(
            f"/api/v1/sessions/{session['id']}/btw",
            headers=headers,
            json={"content": "quick side question"},
        )
        assert side.status_code == 200, side.text
        assert side.json()["answer"] == "ephemeral answer"
        after_messages = client.get(
            f"/api/v1/sessions/{session['id']}/messages", headers=headers
        ).json()
        assert len(after_messages) == before_messages
        assert (
            len(client.get(f"/api/v1/sessions/{session['id']}/events", headers=headers).json())
            == before_events
        )

        # Per-model-step snapshots with independent undo/redo on a non-Git workspace.
        write_model = FakeChatModel(
            [
                AIMessage(
                    content="",
                    tool_calls=[
                        {
                            "id": "call_write",
                            "name": "write_file",
                            "args": {"path": "/note.txt", "content": "changed\n"},
                        }
                    ],
                ),
                AIMessage(content="written"),
            ]
        )
        app.state.runner.model_factory = lambda _config, _provider, _model: write_model
        written = client.post(
            f"/api/v1/sessions/{session['id']}/prompt",
            headers=headers,
            json={"content": "update note"},
        )
        assert written.status_code == 200, written.text
        assert (workspace / "note.txt").read_text(encoding="utf-8") == "changed\n"
        status = client.get(f"/api/v1/sessions/{session['id']}/snapshots", headers=headers).json()
        assert status["active"] >= 2
        undone = client.post(f"/api/v1/sessions/{session['id']}/undo", headers=headers)
        assert undone.status_code == 200, undone.text
        assert (workspace / "note.txt").read_text(encoding="utf-8") == "line1\nline2\nline3"
        redone = client.post(f"/api/v1/sessions/{session['id']}/redo", headers=headers)
        assert redone.status_code == 200, redone.text
        assert (workspace / "note.txt").read_text(encoding="utf-8") == "changed\n"


@pytest.mark.skipif(shutil.which("git") is None, reason="git is required")
def test_worktree_create_migrate_and_remove(tmp_path: Path) -> None:
    app, headers, home = _setup_runtime(tmp_path)
    with TestClient(app) as client:
        model_pk = _create_provider_and_model(client, headers)
        agent, session = _agent_and_session(client, headers, model_pk, "Worktree Agent")
        workspace = home / ".freestudio" / "agents" / agent["id"] / "default_workspace"
        (workspace / "README.md").write_text("hello\n", encoding="utf-8")

        def git(*args: str) -> None:
            proc = subprocess.run(
                ["git", "-C", str(workspace), *args],
                capture_output=True,
                text=True,
                check=False,
            )
            assert proc.returncode == 0, proc.stderr or proc.stdout

        git("init")
        git("config", "user.email", "test@example.com")
        git("config", "user.name", "Test User")
        git("add", "README.md")
        git("commit", "-m", "init")
        created = client.post(
            f"/api/v1/sessions/{session['id']}/worktrees",
            headers=headers,
            json={"name": "feature"},
        )
        assert created.status_code == 200, created.text
        worktree = created.json()
        assert Path(worktree["path"]).is_dir()
        assert worktree["branch"].startswith("freestudio/feature-")
        migrated = client.post(
            f"/api/v1/sessions/{session['id']}/worktree",
            headers=headers,
            json={"worktree_id": worktree["id"]},
        )
        assert migrated.status_code == 200, migrated.text
        session_row = app.state.agents.get_session_row(session["id"])
        _workspace_id, session_workspace = app.state.agents.session_workspace(session_row)
        assert session_workspace.resolve() == Path(worktree["path"]).resolve()
        blocked = client.request(
            "DELETE",
            f"/api/v1/worktrees/{worktree['id']}",
            headers=headers,
            json={"confirmed": True},
        )
        assert blocked.status_code == 409
        back = client.post(
            f"/api/v1/sessions/{session['id']}/worktree",
            headers=headers,
            json={"worktree_id": None},
        )
        assert back.status_code == 200, back.text
        removed = client.request(
            "DELETE",
            f"/api/v1/worktrees/{worktree['id']}",
            headers=headers,
            json={"confirmed": True},
        )
        assert removed.status_code == 200, removed.text
        assert not Path(worktree["path"]).exists()
        listed = client.get(f"/api/v1/agents/{agent['id']}/worktrees", headers=headers)
        assert listed.json() == []


def test_browser_tool_namespace_and_download_validation(tmp_path: Path) -> None:
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    tools = {tool.name: tool for tool in make_browser_tools(workspace)}
    expected = {
        "browser_open",
        "browser_snapshot",
        "browser_click",
        "browser_type",
        "browser_scroll",
        "browser_screenshot",
        "browser_tabs",
        "browser_find",
        "browser_wait_for",
        "browser_evaluate",
        "browser_console",
        "browser_network",
        "browser_upload",
        "browser_download",
        "browser_trace",
    }
    assert expected <= set(tools)
    with pytest.raises(ToolException):
        tools["browser_download"].invoke(
            {"url": "http://127.0.0.1:1/file", "path": "../escape.bin"}
        )
