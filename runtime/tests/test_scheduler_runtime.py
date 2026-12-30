from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from freestudio_runtime.app import create_app
from freestudio_runtime.errors import ApiError
from freestudio_runtime.instance import load_or_create_instance
from freestudio_runtime.scheduler_runtime import ScheduleRunner
from freestudio_runtime.schemas import PromptOut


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


def _create_agent(client: TestClient, headers: dict[str, str]) -> tuple[str, str]:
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
    session = client.post(
        f"/api/v1/agents/{agent['id']}/sessions",
        headers=headers,
        json={"title": "Scheduled"},
    ).json()
    return agent["id"], session["id"]


def _create_schedule(
    client: TestClient,
    headers: dict[str, str],
    agent_id: str,
    session_id: str,
    *,
    overlap_mode: str = "skip",
) -> dict:
    response = client.post(
        "/api/v1/schedules",
        headers=headers,
        json={
            "agent_id": agent_id,
            "session_id": session_id,
            "cron": "* * * * *",
            "timezone": "UTC",
            "prompt": "scheduled prompt",
            "enabled": True,
            "overlap_mode": overlap_mode,
        },
    )
    assert response.status_code == 201, response.text
    return response.json()


class FakeRunner:
    def __init__(self, *, status: str = "completed", error: ApiError | None = None) -> None:
        self.status = status
        self.error = error
        self.calls: list[tuple[str, str]] = []
        self.db = None

    def run_prompt(self, session_id: str, content: str, **kwargs):
        self.calls.append((session_id, content))
        if self.error is not None:
            raise self.error
        run_id = f"run_{len(self.calls)}"
        if self.db is not None:
            with self.db.connection() as conn:
                session = conn.execute(
                    "SELECT agent_id FROM sessions WHERE id=?", (session_id,)
                ).fetchone()
                conn.execute(
                    "INSERT INTO runs(id, session_id, agent_id, status, trigger, started_at) "
                    "VALUES(?, ?, ?, 'completed', 'user', ?)",
                    (run_id, session_id, session["agent_id"], "2026-01-01T00:00:00+00:00"),
                )
                conn.commit()
        return PromptOut(run_id=run_id, status=self.status)


def _scheduler(app, runner: FakeRunner, **kwargs) -> ScheduleRunner:
    runner.db = app.state.db
    return ScheduleRunner(
        app.state.db,
        app.state.agents,
        runner,
        app.state.schedule_service,
        backoff_delays=(0.0,),
        **kwargs,
    )


def _make_due(app, schedule_id: str) -> None:
    with app.state.db.connection() as conn:
        conn.execute(
            "UPDATE schedules SET next_run_at=? WHERE id=?",
            ("2020-01-01T00:00:00+00:00", schedule_id),
        )
        conn.commit()


def test_schedule_run_success_and_next_occurrence(tmp_path: Path) -> None:
    app, headers = _setup(tmp_path)
    with TestClient(app) as client:
        agent_id, session_id = _create_agent(client, headers)
        schedule = _create_schedule(client, headers, agent_id, session_id)
        fake = FakeRunner()
        scheduler = _scheduler(app, fake)
        result = scheduler.run_now(schedule["id"])
        assert result.last_status == "completed"
        assert result.running is False
        assert result.missed is False
        assert result.last_run_id == "run_1"
        assert result.consecutive_failures == 0
        assert result.next_run_at is not None
        assert fake.calls == [(session_id, "scheduled prompt")]


def test_missed_skip_and_rerun_once(tmp_path: Path) -> None:
    app, headers = _setup(tmp_path)
    with TestClient(app) as client:
        agent_id, session_id = _create_agent(client, headers)
        schedule = _create_schedule(client, headers, agent_id, session_id)
        scheduler = _scheduler(app, FakeRunner())
        _make_due(app, schedule["id"])
        scheduler.handle_started()
        missed = app.state.schedule_service.get(schedule["id"])
        assert missed.missed is True
        assert missed.last_status == "missed"
        with app.state.db.connection() as conn:
            count = conn.execute(
                "SELECT COUNT(*) AS count FROM events WHERE type='schedule.missed'"
            ).fetchone()[0]
        assert count == 1

        skipped = scheduler.resolve_missed(schedule["id"], "skip")
        assert skipped.missed is False
        assert skipped.last_status == "skipped"
        assert skipped.next_run_at is not None

        _make_due(app, schedule["id"])
        scheduler.handle_started()
        fake = FakeRunner()
        fake.db = app.state.db
        scheduler.runner = fake
        scheduler.resolve_missed(schedule["id"], "rerun_once")
        assert scheduler.wait_for_idle(5)
        completed = app.state.schedule_service.get(schedule["id"])
        assert completed.last_status == "completed"
        assert len(fake.calls) == 1


def test_retryable_failure_pauses_after_consecutive_failures(tmp_path: Path) -> None:
    app, headers = _setup(tmp_path)
    with TestClient(app) as client:
        agent_id, session_id = _create_agent(client, headers)
        schedule = _create_schedule(client, headers, agent_id, session_id)
        fake = FakeRunner(
            error=ApiError(code="model.timeout", message="timeout", status_code=502, retryable=True)
        )
        scheduler = _scheduler(app, fake, max_retries=2, max_consecutive_failures=3)
        first = scheduler.run_now(schedule["id"])
        assert first.retry_count == 2
        assert first.consecutive_failures == 1
        assert len(fake.calls) == 3
        second = scheduler.run_now(schedule["id"])
        assert second.consecutive_failures == 2
        paused = scheduler.run_now(schedule["id"])
        assert paused.enabled is False
        assert paused.last_status == "paused"
        assert paused.next_run_at is None
        assert paused.consecutive_failures == 3
        assert len(fake.calls) == 9


def test_non_retryable_failure_is_not_retried(tmp_path: Path) -> None:
    app, headers = _setup(tmp_path)
    with TestClient(app) as client:
        agent_id, session_id = _create_agent(client, headers)
        schedule = _create_schedule(client, headers, agent_id, session_id)
        fake = FakeRunner()
        fake.error = ApiError(code="config.model_missing", message="missing", status_code=400)
        scheduler = _scheduler(app, fake)
        result = scheduler.run_now(schedule["id"])
        assert result.last_status == "failed"
        assert result.retry_count == 0
        assert result.consecutive_failures == 1
        assert result.next_run_at is not None
        assert len(fake.calls) == 1


def test_busy_session_skips_and_queue_policy_queues(tmp_path: Path) -> None:
    app, headers = _setup(tmp_path)
    with TestClient(app) as client:
        agent_id, session_id = _create_agent(client, headers)
        with app.state.db.connection() as conn:
            conn.execute("UPDATE sessions SET status='running' WHERE id=?", (session_id,))
            conn.commit()
        skipped_schedule = _create_schedule(client, headers, agent_id, session_id)
        fake = FakeRunner()
        scheduler = _scheduler(app, fake)
        skipped = scheduler.run_now(skipped_schedule["id"])
        assert skipped.last_status == "skipped"
        assert fake.calls == []

        queued_schedule = _create_schedule(
            client, headers, agent_id, session_id, overlap_mode="queue"
        )
        fake = FakeRunner(status="queued")
        scheduler = _scheduler(app, fake)
        queued = scheduler.run_now(queued_schedule["id"])
        assert queued.last_status == "queued"
        assert len(fake.calls) == 1
