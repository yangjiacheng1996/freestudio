from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient
from freechain.chat_models import FakeChatModel
from freechain.messages import AIMessage

from freestudio_runtime.app import create_app
from freestudio_runtime.instance import load_or_create_instance


def _setup(tmp_path: Path):
    home = tmp_path / "home"
    home.mkdir()
    app = create_app(home=home)
    identity = load_or_create_instance(home)
    headers = {
        "Authorization": f"Bearer {identity.token}",
        "X-Freestudio-Instance": identity.instance_id,
    }
    return app, headers


def _create_agent(client: TestClient, headers: dict[str, str]) -> str:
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
            "display_name": "Demo",
            "context_length": 32768,
        },
    ).json()
    agent = client.post(
        "/api/v1/agents",
        headers=headers,
        json={"name": "Coder", "template_id": "code", "model_pk": model["id"]},
    ).json()
    return agent["id"]


def test_blank_session_guard_rename_and_delete(tmp_path: Path) -> None:
    app, headers = _setup(tmp_path)
    with TestClient(app) as client:
        agent_id = _create_agent(client, headers)
        first = client.post(
            f"/api/v1/agents/{agent_id}/sessions",
            headers=headers,
            json={},
        )
        assert first.status_code == 201
        assert first.json()["title"] == ""

        second = client.post(
            f"/api/v1/agents/{agent_id}/sessions",
            headers=headers,
            json={},
        )
        assert second.status_code == 409
        assert second.json()["error"]["code"] == "conflict.blank_session"

        # 未命名空白会话存在时，定时任务新建命名会话仍应成功。
        scheduled = client.post(
            f"/api/v1/agents/{agent_id}/sessions",
            headers=headers,
            json={"title": "新建会话 · 定时任务 · 2026/12/30 21:00:00"},
        )
        assert scheduled.status_code == 201

        renamed = client.patch(
            f"/api/v1/sessions/{first.json()['id']}",
            headers=headers,
            json={"title": "My Task"},
        )
        assert renamed.status_code == 200
        assert renamed.json()["title"] == "My Task"

        # 命名后不再视为未命名空白会话，也不阻塞侧边栏“新建会话”。
        blank_again = client.post(
            f"/api/v1/agents/{agent_id}/sessions",
            headers=headers,
            json={},
        )
        assert blank_again.status_code == 201
        assert blank_again.json()["title"] == ""

        still_blocked = client.post(
            f"/api/v1/agents/{agent_id}/sessions",
            headers=headers,
            json={},
        )
        assert still_blocked.status_code == 409
        assert still_blocked.json()["error"]["code"] == "conflict.blank_session"

        deleted = client.delete(f"/api/v1/sessions/{blank_again.json()['id']}", headers=headers)
        assert deleted.status_code == 204

        fresh = client.post(
            f"/api/v1/agents/{agent_id}/sessions",
            headers=headers,
            json={"title": "Fresh"},
        )
        assert fresh.status_code == 201
        with app.state.db.connection() as conn:
            conn.execute(
                "INSERT INTO messages(id, session_id, role, content_json, status, created_at, seq) "
                "VALUES('msg_seed', ?, 'user', '{}', 'completed', 'now', 1)",
                (fresh.json()["id"],),
            )
            conn.commit()
        other = client.post(
            f"/api/v1/agents/{agent_id}/sessions",
            headers=headers,
            json={"title": "Other"},
        )
        assert other.status_code == 201
        duplicate = client.patch(
            f"/api/v1/sessions/{other.json()['id']}",
            headers=headers,
            json={"title": "fresh"},
        )
        assert duplicate.status_code == 409
        assert duplicate.json()["error"]["code"] == "conflict.session_title"


def test_named_schedule_session_does_not_block_sidebar_session(tmp_path: Path) -> None:
    app, headers = _setup(tmp_path)
    with TestClient(app) as client:
        agent_id = _create_agent(client, headers)
        scheduled = client.post(
            f"/api/v1/agents/{agent_id}/sessions",
            headers=headers,
            json={"title": "新建会话 · 定时任务 · 2026/12/30 21:00:00"},
        )
        assert scheduled.status_code == 201

        sidebar = client.post(
            f"/api/v1/agents/{agent_id}/sessions",
            headers=headers,
            json={},
        )
        assert sidebar.status_code == 201
        assert sidebar.json()["title"] == ""


def test_auto_title_on_first_prompt(tmp_path: Path) -> None:
    app, headers = _setup(tmp_path)
    with TestClient(app) as client:
        agent_id = _create_agent(client, headers)
        session = client.post(
            f"/api/v1/agents/{agent_id}/sessions",
            headers=headers,
            json={},
        ).json()
        fake_model = FakeChatModel(
            [
                AIMessage(content='  "Fix file bug"  '),
                AIMessage(content="Done."),
            ]
        )
        app.state.runner.model_factory = lambda _config, _provider, _model: fake_model
        prompt = client.post(
            f"/api/v1/sessions/{session['id']}/prompt",
            headers=headers,
            json={"content": "Please fix the bug in the file"},
        )
        assert prompt.status_code == 200, prompt.text
        assert prompt.json()["content"] == "Done."
        refreshed = client.get(f"/api/v1/sessions/{session['id']}", headers=headers)
        assert refreshed.json()["title"] == "Fix file bug"
        assert len(refreshed.json()["title"]) <= 20


def test_session_event_cursor_tracks_latest_event(tmp_path: Path) -> None:
    app, headers = _setup(tmp_path)
    with TestClient(app) as client:
        agent_id = _create_agent(client, headers)
        created = client.post(
            f"/api/v1/agents/{agent_id}/sessions",
            headers=headers,
            json={"title": "Cursor"},
        ).json()
        session_id = created["id"]
        initial = client.get(f"/api/v1/sessions/{session_id}/event-cursor", headers=headers)
        assert initial.status_code == 200, initial.text
        assert initial.json()["cursor"] == 0

        fake_model = FakeChatModel([AIMessage(content="hello cursor")])
        app.state.runner.model_factory = lambda _config, _provider, _model: fake_model
        prompt = client.post(
            f"/api/v1/sessions/{session_id}/prompt",
            headers=headers,
            json={"content": "hello"},
        )
        assert prompt.status_code == 200, prompt.text

        cursor = client.get(f"/api/v1/sessions/{session_id}/event-cursor", headers=headers)
        assert cursor.status_code == 200, cursor.text
        assert cursor.json()["cursor"] > 0
        missing = client.get("/api/v1/sessions/ses_missing/event-cursor", headers=headers)
        assert missing.status_code == 404


def test_session_event_list_returns_runtime_events(tmp_path: Path) -> None:
    app, headers = _setup(tmp_path)
    with TestClient(app) as client:
        agent_id = _create_agent(client, headers)
        session = client.post(
            f"/api/v1/agents/{agent_id}/sessions",
            headers=headers,
            json={"title": "Schedule events"},
        ).json()
        session_id = session["id"]
        app.state.schedule_runner._notify(session_id, "schedule.completed", {"status": "completed"})
        response = client.get(f"/api/v1/sessions/{session_id}/events", headers=headers)
        assert response.status_code == 200, response.text
        events = response.json()
        assert len(events) == 1
        assert events[0]["type"] == "schedule.completed"
        assert events[0]["sessionId"] == session_id
        assert events[0]["payload"] == {"status": "completed"}
        assert events[0]["protocolVersion"] == 1
        missing = client.get("/api/v1/sessions/ses_missing/events", headers=headers)
        assert missing.status_code == 404
        cursor = client.get("/api/v1/events/cursor", headers=headers)
        assert cursor.status_code == 200, cursor.text
        assert cursor.json()["cursor"] >= 1
