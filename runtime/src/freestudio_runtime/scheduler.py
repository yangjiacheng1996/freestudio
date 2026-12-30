"""Schedule CRUD, validation, and next-run previews (SCH-01)."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from .agents import AgentService
from .cron import default_timezone, next_run, parse_cron
from .db import Database
from .errors import ApiError
from .schemas import ScheduleCreate, ScheduleDeleteIn, ScheduleOut, ScheduleUpdateIn


class ScheduleService:
    def __init__(self, db: Database, agents: AgentService) -> None:
        self.db = db
        self.agents = agents

    @staticmethod
    def _error(code: str, message: str, status_code: int = 422) -> ApiError:
        return ApiError(code=code, message=message, status_code=status_code)

    def _main_agent(self, agent_id: str) -> Any:
        row = self.agents.get_agent_row(agent_id)
        if row["type"] != "main":
            raise self._error(
                "schedule.main_agent_required", "定时任务只能关联 main Agent，不能关联 Sub Agent"
            )
        return row

    def _main_session(self, agent_id: str, session_id: str) -> Any:
        with self.db.connection() as conn:
            row = conn.execute(
                "SELECT s.* FROM sessions s JOIN agents a ON a.id=s.agent_id "
                "WHERE s.id=? AND s.agent_id=? AND a.type='main' AND s.subagent_type IS NULL",
                (session_id, agent_id),
            ).fetchone()
        if row is None:
            raise self._error(
                "schedule.session_invalid", "定时任务必须指定属于同一 main Agent 的主会话"
            )
        return row

    def _validate(self, cron: str, timezone: str | None, prompt: str) -> tuple[str, str, str]:
        try:
            parse_cron(cron)
        except ValueError as exc:
            raise self._error("schedule.invalid_cron", str(exc)) from exc
        zone = timezone.strip() if timezone and timezone.strip() else default_timezone()
        try:
            ZoneInfo(zone)
        except ZoneInfoNotFoundError as exc:
            raise self._error("schedule.invalid_timezone", f"非法时区：{zone}") from exc
        if not prompt.strip():
            raise self._error("schedule.invalid_prompt", "定时提示词不能为空")
        return cron.strip(), zone, prompt

    @staticmethod
    def _out(row: Any) -> ScheduleOut:
        return ScheduleOut(
            id=row["id"],
            agent_id=row["agent_id"],
            session_id=row["session_id"],
            cron=row["cron"],
            timezone=row["timezone"],
            prompt=row["prompt"],
            enabled=bool(row["enabled"]),
            next_run_at=row["next_run_at"],
            last_run_at=row["last_run_at"],
            last_status=row["last_status"],
            running=bool(row["running"]),
            missed=bool(row["missed"]),
            overlap_mode=row["overlap_mode"],
            retry_count=int(row["retry_count"]),
            consecutive_failures=row["consecutive_failures"],
            last_error=row["last_error"],
            last_error_code=row["last_error_code"],
            last_run_id=row["last_run_id"],
            created_at=row["created_at"],
            updated_at=row["updated_at"],
        )

    def _get_row(self, schedule_id: str) -> Any:
        with self.db.connection() as conn:
            row = conn.execute("SELECT * FROM schedules WHERE id=?", (schedule_id,)).fetchone()
        if row is None:
            raise self._error("schedule.not_found", "定时任务不存在", 404)
        self._main_agent(row["agent_id"])
        self._main_session(row["agent_id"], row["session_id"])
        return row

    def get(self, schedule_id: str) -> ScheduleOut:
        return self._out(self._get_row(schedule_id))

    def list(self, agent_id: str | None = None) -> list[ScheduleOut]:
        if agent_id is not None:
            self._main_agent(agent_id)
        with self.db.connection() as conn:
            if agent_id is None:
                rows = conn.execute(
                    "SELECT s.* FROM schedules s JOIN agents a ON a.id=s.agent_id "
                    "WHERE a.type='main' ORDER BY s.created_at, s.id"
                ).fetchall()
            else:
                rows = conn.execute(
                    "SELECT * FROM schedules WHERE agent_id=? ORDER BY created_at, id",
                    (agent_id,),
                ).fetchall()
        return [self._out(row) for row in rows]

    def create(self, payload: ScheduleCreate) -> ScheduleOut:
        self._main_agent(payload.agent_id)
        self._main_session(payload.agent_id, payload.session_id)
        cron, zone, prompt = self._validate(payload.cron, payload.timezone, payload.prompt)
        next_value = next_run(cron, zone) if payload.enabled else None
        next_at = next_value.isoformat() if next_value is not None else None
        schedule_id = f"sch_{uuid.uuid4().hex}"
        now = datetime.now().astimezone().isoformat()
        with self.db.connection() as conn:
            conn.execute(
                "INSERT INTO schedules(id, agent_id, session_id, cron, timezone, prompt, enabled, "
                "overlap_mode, next_run_at, last_run_at, last_status, created_at, updated_at) "
                "VALUES(?, ?, ?, ?, ?, ?, ?, ?, ?, NULL, NULL, ?, ?)",
                (
                    schedule_id,
                    payload.agent_id,
                    payload.session_id,
                    cron,
                    zone,
                    prompt,
                    int(payload.enabled),
                    payload.overlap_mode,
                    next_at,
                    now,
                    now,
                ),
            )
            conn.commit()
        return self.get(schedule_id)

    def update(self, schedule_id: str, payload: ScheduleUpdateIn) -> ScheduleOut:
        row = self._get_row(schedule_id)
        if row["running"] and any(
            value is not None for key, value in payload.model_dump().items() if key != "enabled"
        ):
            raise self._error("schedule.running", "定时任务运行中，禁止修改四元组或重叠策略", 409)
        agent_id = payload.agent_id or row["agent_id"]
        session_id = payload.session_id or row["session_id"]
        self._main_agent(agent_id)
        self._main_session(agent_id, session_id)
        cron = payload.cron if payload.cron is not None else row["cron"]
        timezone = payload.timezone if payload.timezone is not None else row["timezone"]
        prompt = payload.prompt if payload.prompt is not None else row["prompt"]
        enabled = payload.enabled if payload.enabled is not None else bool(row["enabled"])
        overlap_mode = (
            payload.overlap_mode if payload.overlap_mode is not None else row["overlap_mode"]
        )
        cron, zone, prompt = self._validate(cron, timezone, prompt)
        if row["running"]:
            next_at = row["next_run_at"]
        else:
            next_value = next_run(cron, zone) if enabled else None
            next_at = next_value.isoformat() if next_value is not None else None
        with self.db.connection() as conn:
            conn.execute(
                "UPDATE schedules SET agent_id=?, session_id=?, cron=?, timezone=?, "
                "prompt=?, enabled=?, overlap_mode=?, next_run_at=?, updated_at=? WHERE id=?",
                (
                    agent_id,
                    session_id,
                    cron,
                    zone,
                    prompt,
                    int(enabled),
                    overlap_mode,
                    next_at,
                    datetime.now().astimezone().isoformat(),
                    schedule_id,
                ),
            )
            conn.commit()
        return self.get(schedule_id)

    def delete(self, schedule_id: str, payload: ScheduleDeleteIn) -> None:
        if not payload.confirmed:
            raise self._error("schedule.confirmation_required", "删除定时任务需要显式确认", 409)
        row = self._get_row(schedule_id)
        if row["running"]:
            raise self._error("schedule.running", "定时任务运行中，禁止删除", 409)
        with self.db.connection() as conn:
            conn.execute("DELETE FROM schedules WHERE id=?", (schedule_id,))
            conn.commit()

    def preview(self, cron: str, timezone: str | None) -> str | None:
        cron, zone, _ = self._validate(cron, timezone, "preview")
        value = next_run(cron, zone)
        return value.isoformat() if value is not None else None
