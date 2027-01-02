from __future__ import annotations

import json
import threading
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from freechain.tools import ToolException

from freestudio_runtime.app import create_app
from freestudio_runtime.browser import (
    BrowserBridgeConfig,
    BrowserBridgeConnectionError,
    BrowserBridgeError,
    BrowserExtensionService,
    make_browser_tools,
)
from freestudio_runtime.instance import load_or_create_instance


def _pair(service: BrowserExtensionService, session_id: str) -> dict[str, str]:
    info = service.pairing_info(session_id)
    return service.pair(info["code"])


def _dispatch_async(service: BrowserExtensionService, session_id: str, action: str, params: dict):
    result: list = []
    error: list[Exception] = []

    def run() -> None:
        try:
            result.append(service.dispatch(session_id, action, params))
        except Exception as exc:  # pragma: no cover - asserted by the test
            error.append(exc)

    thread = threading.Thread(target=run)
    thread.start()
    return thread, result, error


def test_pairing_and_browser_instances_are_session_scoped() -> None:
    service = BrowserExtensionService("http://127.0.0.1:20001")
    info_a = service.pairing_info("session-a")
    info_b = service.pairing_info("session-b")

    assert info_a["sessionId"] == "session-a"
    assert info_b["sessionId"] == "session-b"
    assert info_a["browserInstanceId"] != info_b["browserInstanceId"]
    assert info_a["code"] != info_b["code"]

    paired_a = service.pair(info_a["code"])
    paired_b = service.pair(info_b["code"])
    assert paired_a["sessionId"] == "session-a"
    assert paired_b["sessionId"] == "session-b"
    assert paired_a["token"] != paired_b["token"]

    with pytest.raises(BrowserBridgeError):
        service.pair(info_a["code"])

    assert service.poll(paired_a["token"], "extension-a") is None
    assert service.poll(paired_b["token"], "extension-b") is None
    with pytest.raises(BrowserBridgeError) as exc:
        service.poll(paired_a["token"], "another-extension")
    assert exc.value.status_code == 409
    service.close()


def test_dispatch_cannot_cross_sessions_and_tracks_tab_id() -> None:
    service = BrowserExtensionService("http://127.0.0.1:20001", action_timeout_seconds=2)
    paired_a = _pair(service, "session-a")
    paired_b = _pair(service, "session-b")
    assert service.poll(paired_b["token"], "extension-b") is None

    # A paired extension can receive a task on its first poll, even if it has
    # not polled before the agent dispatched the action.
    thread, result, error = _dispatch_async(
        service, "session-a", "open", {"url": "http://127.0.0.1:5173"}
    )
    task = service.poll(paired_a["token"], "extension-a")
    assert task is not None
    assert task["action"] == "open"
    assert service.poll(paired_b["token"], "extension-b") is None

    with pytest.raises(BrowserBridgeError):
        service.result(paired_b["token"], task["id"], True, {"tabId": "wrong"})
    assert service.result(
        paired_a["token"],
        task["id"],
        True,
        {"tabId": "42", "url": task["params"]["url"]},
        session_id="session-a",
    )
    thread.join(timeout=2)
    assert not thread.is_alive()
    assert not error
    assert result[0]["tabId"] == "42"

    with pytest.raises(BrowserBridgeError) as exc:
        service.dispatch("session-a", "snapshot", {"tabId": "999"})
    assert exc.value.status_code == 403

    thread, result, error = _dispatch_async(service, "session-a", "snapshot", {})
    task = service.poll(paired_a["token"], "extension-a")
    assert task is not None
    assert task["params"]["tabId"] == "42"
    assert service.result(paired_a["token"], task["id"], True, {"text": "ok"})
    thread.join(timeout=2)
    assert not thread.is_alive()
    assert not error
    assert result[0] == {"text": "ok"}
    service.close()


def test_unpaired_web_session_uses_fallback_or_explicit_error() -> None:
    service = BrowserExtensionService("http://127.0.0.1:20001")
    assert service.dispatch("session-a", "open", {}, fallback=lambda _a, _p: "legacy") == "legacy"
    with pytest.raises(BrowserBridgeError) as exc:
        service.dispatch("session-a", "open", {})
    assert exc.value.status_code == 503
    service.close()


def _create_session(client: TestClient, headers: dict[str, str]) -> str:
    provider = client.post(
        "/api/v1/providers",
        headers=headers,
        json={"name": "Browser test", "base_url": "http://127.0.0.1:9999/v1", "is_local": True},
    ).json()
    model = client.post(
        f"/api/v1/providers/{provider['id']}/models",
        headers=headers,
        json={
            "provider_id": provider["id"],
            "model_id": "browser-test-model",
            "display_name": "Browser test model",
            "context_length": 32768,
        },
    ).json()
    agent = client.post(
        "/api/v1/agents",
        headers=headers,
        json={"name": "Browser test agent", "template_id": "code", "model_pk": model["id"]},
    ).json()
    session = client.post(
        f"/api/v1/agents/{agent['id']}/sessions",
        headers=headers,
        json={"title": "Browser test session"},
    ).json()
    return str(session["id"])


def test_web_pairing_api_and_extension_bridge_contract(tmp_path: Path) -> None:
    home = tmp_path / "home"
    home.mkdir(parents=True)
    app = create_app(home=home, browser_bridge_url="http://127.0.0.1:20001")
    identity = load_or_create_instance(home)
    headers = {
        "Authorization": f"Bearer {identity.token}",
        "X-Freestudio-Instance": identity.instance_id,
    }
    with TestClient(app) as client:
        session_id = _create_session(client, headers)
        pairing_response = client.get(
            f"/api/v1/sessions/{session_id}/browser/pairing", headers=headers
        )
        assert pairing_response.status_code == 200, pairing_response.text
        pairing = pairing_response.json()
        assert pairing["sessionId"] == session_id
        assert pairing["bridgeUrl"] == "http://127.0.0.1:20001"

        app.state.electron_host.ensure_started = lambda: None
        app.state.electron_host.call = lambda *args, **kwargs: {"sessionId": session_id}
        ensure_response = client.post(
            f"/api/v1/sessions/{session_id}/browser/ensure", headers=headers
        )
        assert ensure_response.status_code == 200, ensure_response.text
        assert ensure_response.json()["status"] == "electron"
        assert ensure_response.json()["browserInstanceId"] == pairing["browserInstanceId"]

        assert client.get(f"/api/v1/sessions/{session_id}/browser/pairing").status_code == 401
        pair_response = client.post(
            "/browser-bridge/pair",
            headers={"Host": "127.0.0.1:20001", "Origin": "chrome-extension://test"},
            json={"code": pairing["code"]},
        )
        assert pair_response.status_code == 200, pair_response.text
        assert pair_response.headers["access-control-allow-origin"] == "*"
        paired = pair_response.json()["result"]
        assert paired["sessionId"] == session_id
        assert paired["browserInstanceId"] == pairing["browserInstanceId"]

        poll_response = client.post(
            "/browser-bridge/poll",
            headers={
                "Host": "127.0.0.1:20001",
                "Authorization": f"Bearer {paired['token']}",
            },
            json={"clientId": "extension-a"},
        )
        assert poll_response.status_code == 200
        assert poll_response.json()["result"] is None

        service = app.state.browser_extensions
        thread, _result, _error = _dispatch_async(
            service, session_id, "open", {"url": "http://127.0.0.1:5173"}
        )
        task_response = client.post(
            "/browser-bridge/poll",
            headers={
                "Host": "127.0.0.1:20001",
                "Authorization": f"Bearer {paired['token']}",
            },
            json={"clientId": "extension-a"},
        )
        task = task_response.json()["result"]
        assert task["sessionId"] == session_id
        result_response = client.post(
            "/browser-bridge/result",
            headers={
                "Host": "127.0.0.1:20001",
                "Authorization": f"Bearer {paired['token']}",
            },
            json={
                "id": task["id"],
                "ok": True,
                "result": {"tabId": "42"},
                "sessionId": session_id,
            },
        )
        assert result_response.status_code == 200, result_response.text
        thread.join(timeout=2)
        assert not thread.is_alive()
        assert not _error


class _FakeBrowserHost:
    def __init__(self) -> None:
        self.calls: list[tuple[str, dict, str]] = []

    def call(self, action: str, params: dict, *, session_id: str):
        self.calls.append((action, dict(params), session_id))
        return {"action": action, "params": dict(params), "sessionId": session_id}


def test_browser_open_no_args_and_workspace_preview(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.delenv("FREESTUDIO_BRIDGE_URL", raising=False)
    monkeypatch.delenv("FREESTUDIO_BRIDGE_TOKEN", raising=False)
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    (workspace / "report.html").write_text("<h1>report</h1>", encoding="utf-8")
    (workspace / "payload.exe").write_text("nope", encoding="utf-8")
    (tmp_path / "outside.html").write_text("outside", encoding="utf-8")
    host = _FakeBrowserHost()
    tools = {
        tool.name: tool
        for tool in make_browser_tools(
            workspace,
            session_id="ses_preview",
            electron_host=host,  # type: ignore[arg-type]
        )
    }
    blank = json.loads(tools["browser_open"].invoke({}))
    assert blank["action"] == "open"
    assert blank["params"] == {}
    assert host.calls[-1][2] == "ses_preview"

    preview = json.loads(tools["browser_open"].invoke({"path": "report.html"}))
    assert preview["params"]["path"] == str((workspace / "report.html").resolve())

    with pytest.raises(ToolException):
        tools["browser_open"].invoke({"path": "../outside.html"})
    with pytest.raises(ToolException):
        tools["browser_open"].invoke({"path": "payload.exe"})
    with pytest.raises(ToolException):
        tools["browser_open"].invoke({"url": "https://example.com", "path": "report.html"})


def test_browser_bridge_registration_and_stale_bridge_fallback(tmp_path: Path, monkeypatch) -> None:
    home = tmp_path / "home"
    home.mkdir(parents=True)
    app = create_app(home=home, browser_bridge_url="http://127.0.0.1:20001")
    identity = load_or_create_instance(home)
    headers = {
        "Authorization": f"Bearer {identity.token}",
        "X-Freestudio-Instance": identity.instance_id,
    }
    with TestClient(app) as client:
        session_id = _create_session(client, headers)
        bad = client.put(
            "/api/v1/browser/bridge",
            headers=headers,
            json={"url": "http://example.com:1234", "token": "secret"},
        )
        assert bad.status_code == 422
        registered = client.put(
            "/api/v1/browser/bridge",
            headers=headers,
            json={"url": "http://127.0.0.1:23456/", "token": "bridge-token"},
        )
        assert registered.status_code == 200, registered.text
        assert registered.json() == {"url": "http://127.0.0.1:23456", "status": "ok"}
        config: BrowserBridgeConfig = app.state.browser_bridge_config
        assert config.current() == ("http://127.0.0.1:23456", "bridge-token")

        calls: list[tuple[str, dict, str | None]] = []
        config.call = lambda action, params=None, *, session_id=None: (  # type: ignore[method-assign]
            calls.append((action, dict(params or {}), session_id)) or {"ok": True}
        )
        app.state.electron_host.ensure_started = lambda: (_ for _ in ()).throw(
            AssertionError("electron helper must not start when desktop bridge is registered")
        )
        ensured = client.post(f"/api/v1/sessions/{session_id}/browser/ensure", headers=headers)
        assert ensured.status_code == 200, ensured.text
        assert calls == [("ensure", {}, session_id)]

        # If the registered bridge is stale, ensure falls back to the Electron helper.
        def failing_call(action, params=None, *, session_id=None):
            raise BrowserBridgeConnectionError("connection refused")

        config.call = failing_call  # type: ignore[method-assign]
        helper_calls: list[tuple[str, str]] = []
        app.state.electron_host.ensure_started = lambda: None
        app.state.electron_host.call = lambda action, params, *, session_id: helper_calls.append(
            (action, session_id)
        )
        ensured_fallback = client.post(
            f"/api/v1/sessions/{session_id}/browser/ensure", headers=headers
        )
        assert ensured_fallback.status_code == 200, ensured_fallback.text
        assert helper_calls == [("ensure", session_id)]

    # make_browser_tools also falls back to electron_host when the bridge is dead.
    monkeypatch.delenv("FREESTUDIO_BRIDGE_URL", raising=False)
    monkeypatch.delenv("FREESTUDIO_BRIDGE_TOKEN", raising=False)
    workspace = tmp_path / "ws"
    workspace.mkdir()
    stale = BrowserBridgeConfig()
    stale.update("http://127.0.0.1:1", "stale-token")
    host = _FakeBrowserHost()
    tools = {
        tool.name: tool
        for tool in make_browser_tools(
            workspace,
            session_id="ses_fallback",
            electron_host=host,  # type: ignore[arg-type]
            bridge_config=stale,
        )
    }
    result = json.loads(tools["browser_open"].invoke({}))
    assert result["action"] == "open"
    assert host.calls and host.calls[0][2] == "ses_fallback"
