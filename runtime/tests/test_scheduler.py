from __future__ import annotations

import sqlite3
from datetime import UTC, datetime
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from freestudio_runtime.app import create_app
from freestudio_runtime.cron import default_timezone, next_run, parse_cron, resolve_timezone
from freestudio_runtime.db import Database, SchemaVersionError
from freestudio_runtime.instance import load_or_create_instance


def test_default_timezone_is_iana_compatible() -> None:
    zone = default_timezone()
    assert zone
    assert resolve_timezone(zone) is not None


def test_cron_parse_and_next_run() -> None:
    parsed = parse_cron("*/15 8-10 * * Mon-Fri")
    assert parsed.minute.values == frozenset({0, 15, 30, 45})
    assert parsed.hour.values == frozenset({8, 9, 10})
    assert parsed.weekday.values == frozenset({1, 2, 3, 4, 5})
    value = next_run(
        "*/15 8-10 * * Mon-Fri",
        "UTC",
        after=datetime(2026, 12, 30, 7, 59, tzinfo=UTC),
    )
    assert value == datetime(2026, 12, 30, 8, 0, tzinfo=UTC)
    assert next_run("0 0 1 * *", "UTC", after=datetime(2026, 1, 31, tzinfo=UTC)) == datetime(
        2026, 2, 1, tzinfo=UTC
    )
    assert next_run("0 0 30 2 *", "UTC", after=datetime(2026, 1, 1, tzinfo=UTC)) is None
    for invalid in ("@daily", "* * * *", "*/0 * * * *", "61 * * * *", "* * * Foo *"):
        with pytest.raises(ValueError):
            parse_cron(invalid)


def test_schedule_api_crud_preview_and_main_agent_guard(tmp_path: Path) -> None:
    home = tmp_path / "home"
    home.mkdir()
    app = create_app(home=home)
    identity = load_or_create_instance(home)
    headers = {
        "Authorization": f"Bearer {identity.token}",
        "X-Freestudio-Instance": identity.instance_id,
    }
    with TestClient(app) as client:
        assert app.state.db.schema_version() == 8
        main = client.post(
            "/api/v1/agents", headers=headers, json={"name": "main", "template_id": "code"}
        ).json()
        session = client.post(
            f"/api/v1/agents/{main['id']}/sessions",
            headers=headers,
            json={"title": "heartbeat"},
        ).json()
        with app.state.db.connection() as conn:
            conn.execute(
                "INSERT INTO agents(id, name, name_key, type, config_path, enabled, "
                "created_at, updated_at) VALUES('agt_sub', 'sub', 'sub', 'sub', "
                "'agents/agt_sub', 1, 'now', 'now')"
            )
            conn.commit()

        response = client.post(
            "/api/v1/schedules",
            headers=headers,
            json={
                "agent_id": main["id"],
                "session_id": session["id"],
                "cron": "*/5 * * * *",
                "timezone": "UTC",
                "prompt": "check status",
            },
        )
        assert response.status_code == 201, response.text
        schedule = response.json()
        assert schedule["next_run_at"] is not None

        response = client.get("/api/v1/schedules", headers=headers, params={"agent_id": main["id"]})
        assert response.status_code == 200
        assert len(response.json()) == 1

        response = client.post(
            "/api/v1/schedules/preview",
            headers=headers,
            json={"cron": "0 9 * * *", "timezone": "UTC"},
        )
        assert response.status_code == 200
        assert response.json()["next_run_at"] is not None

        response = client.patch(
            f"/api/v1/schedules/{schedule['id']}", headers=headers, json={"enabled": False}
        )
        assert response.status_code == 200
        assert response.json()["next_run_at"] is None

        response = client.post(
            "/api/v1/schedules",
            headers=headers,
            json={
                "agent_id": "agt_sub",
                "session_id": session["id"],
                "cron": "* * * * *",
                "prompt": "bad",
            },
        )
        assert response.status_code == 422
        assert response.json()["error"]["code"] == "schedule.main_agent_required"
        with app.state.db.connection() as conn:
            with pytest.raises(sqlite3.IntegrityError):
                conn.execute(
                    "INSERT INTO schedules(id, agent_id, session_id, cron, timezone, "
                    "prompt, enabled, created_at, updated_at) "
                    "VALUES('sch_bad', 'agt_sub', ?, '* * * * *', "
                    "'UTC', 'bad', 1, 'now', 'now')",
                    (session["id"],),
                )

        response = client.request(
            "DELETE", f"/api/v1/schedules/{schedule['id']}", headers=headers, json={}
        )
        assert response.status_code == 409
        response = client.request(
            "DELETE",
            f"/api/v1/schedules/{schedule['id']}",
            headers=headers,
            json={"confirmed": True},
        )
        assert response.status_code == 204
        assert client.get("/api/v1/schedules", headers=headers).json() == []


def test_legacy_schedule_without_session_is_rejected(tmp_path: Path) -> None:
    path = tmp_path / "legacy.db"
    conn = sqlite3.connect(path)
    conn.execute(
        "CREATE TABLE schema_meta ("
        "key TEXT PRIMARY KEY, value TEXT NOT NULL, updated_at TEXT NOT NULL)"
    )
    conn.execute(
        "INSERT INTO schema_meta(key, value, updated_at) VALUES('schemaVersion', '6', 'now')"
    )
    conn.execute(
        "CREATE TABLE schedules (id TEXT PRIMARY KEY, agent_id TEXT, cron TEXT, "
        "timezone TEXT, prompt TEXT)"
    )
    conn.execute(
        "INSERT INTO schedules(id, agent_id, cron, timezone, prompt) "
        "VALUES('sch_old', 'agt_old', '* * * * *', 'UTC', 'old')"
    )
    conn.commit()
    conn.close()

    db = Database(path)
    try:
        with pytest.raises(SchemaVersionError, match="缺少会话 ID"):
            db.migrate()
        assert db.schema_version() == 6
    finally:
        db.close()
