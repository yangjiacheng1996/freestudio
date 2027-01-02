"""Persistent cron scheduler for SCH-02.

Schedule definitions are owned by ``scheduler.ScheduleService``.  This module owns
execution state: due dispatch, missed-task recovery, bounded retries, failure
pause and in-session notice events.  All transitions use the single SQLite main
database.
"""

from __future__ import annotations

import json
import logging
import threading
import time
import uuid
from datetime import datetime
from typing import Any, Literal

from .agents import AgentService
from .cron import next_run
from .db import Database
from .errors import ApiError
from .runner import AgentRunner
from .schemas import ScheduleOut

logger = logging.getLogger(__name__)
_RETRYABLE_STATUS_CODES = {408, 429, 502, 503, 504}


def _now() -> datetime:
    return datetime.now().astimezone()


def _parse_datetime(value: str) -> datetime:
    return datetime.fromisoformat(value.replace("Z", "+00:00"))


class ScheduleRunner:
    def __init__(
        self,
        db: Database,
        agents: AgentService,
        runner: AgentRunner,
        schedule_service: Any,
        *,
        max_retries: int = 3,
        max_consecutive_failures: int = 3,
        backoff_delays: tuple[float, ...] = (1.0, 2.0, 4.0),
        poll_interval: float = 0.5,
        max_workers: int = 4,
    ) -> None:
        self.db = db
        self.agents = agents
        self.runner = runner
        self.schedule_service = schedule_service
        self.max_retries = max(0, int(max_retries))
        self.max_consecutive_failures = max(1, int(max_consecutive_failures))
        self.backoff_delays = tuple(max(0.0, float(value)) for value in backoff_delays) or (0.0,)
        self.poll_interval = max(0.05, float(poll_interval))
        self.max_workers = max(1, int(max_workers))
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self._workers: set[threading.Thread] = set()
        self._lock = threading.Lock()

    # -- lifecycle -----------------------------------------------------------

    def start(self) -> None:
        if self._thread is not None and self._thread.is_alive():
            return
        self.handle_started()
        self._stop.clear()
        self._thread = threading.Thread(
            target=self._loop, daemon=True, name="freestudio-schedule-loop"
        )
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        if self._thread is not None:
            self._thread.join(timeout=5)
        with self._lock:
            workers = list(self._workers)
        for worker in workers:
            worker.join(timeout=5.0)

    def wait_for_idle(self, timeout: float = 5.0) -> bool:
        deadline = time.monotonic() + max(0.0, timeout)
        while time.monotonic() < deadline:
            with self._lock:
                workers = list(self._workers)
            if not workers:
                return True
            for worker in workers:
                worker.join(timeout=0.05)
        self._reap_workers()
        return not self._workers

    # -- startup missed handling --------------------------------------------

    def handle_started(self) -> None:
        """Clear stale running flags and mark tasks missed while runtime was down."""
        now = _now()
        with self.db.connection() as conn:
            conn.execute(
                "UPDATE schedules SET running=0, updated_at=? WHERE running=1",
                (now.isoformat(),),
            )
            rows = conn.execute(
                "SELECT * FROM schedules WHERE enabled=1 AND missed=0 ORDER BY id"
            ).fetchall()
            conn.commit()
        for row in rows:
            schedule_id = str(row["id"])
            next_value = row["next_run_at"]
            if not next_value:
                self._repair_next_run(schedule_id)
                continue
            try:
                missed = _parse_datetime(next_value) <= now
            except (TypeError, ValueError):
                logger.error(
                    "schedule invalid next_run_at schedule=%s value=%s",
                    schedule_id,
                    next_value,
                )
                continue
            if not missed:
                continue
            with self.db.connection() as conn:
                cursor = conn.execute(
                    "UPDATE schedules SET missed=1, running=0, last_status='missed', "
                    "updated_at=? WHERE id=? AND missed=0 AND running=0",
                    (now.isoformat(), schedule_id),
                )
                conn.commit()
            if cursor.rowcount == 1:
                self._notify(
                    str(row["session_id"]),
                    "schedule.missed",
                    {
                        "schedule_id": schedule_id,
                        "agent_id": row["agent_id"],
                        "session_id": row["session_id"],
                        "next_run_at": next_value,
                        "status": "missed",
                    },
                )

    def _repair_next_run(self, schedule_id: str) -> None:
        row = self._row(schedule_id)
        if row is None or not row["enabled"] or row["missed"]:
            return
        try:
            value = next_run(row["cron"], row["timezone"], after=_now())
        except ValueError as exc:
            logger.error("schedule next_run failed schedule=%s: %s", schedule_id, exc)
            return
        with self.db.connection() as conn:
            conn.execute(
                "UPDATE schedules SET next_run_at=?, last_status='pending', updated_at=? "
                "WHERE id=? AND enabled=1 AND missed=0",
                (value.isoformat() if value is not None else None, _now().isoformat(), schedule_id),
            )
            conn.commit()

    # -- due dispatch --------------------------------------------------------

    def _loop(self) -> None:
        while not self._stop.is_set():
            try:
                self._dispatch_due()
            except Exception:
                # Dispatch failures must remain observable; never silently stop scheduling.
                logger.exception("schedule dispatch failed")
            self._stop.wait(self.poll_interval)

    def _dispatch_due(self) -> None:
        self._reap_workers()
        now = _now()
        with self.db.connection() as conn:
            rows = conn.execute(
                "SELECT id, next_run_at FROM schedules "
                "WHERE enabled=1 AND running=0 AND missed=0 AND next_run_at IS NOT NULL "
                "ORDER BY next_run_at, id"
            ).fetchall()
        due_ids: list[str] = []
        for row in rows:
            try:
                if _parse_datetime(row["next_run_at"]) <= now:
                    due_ids.append(str(row["id"]))
            except (TypeError, ValueError):
                logger.error("schedule invalid next_run_at schedule=%s", row["id"])
        for schedule_id in due_ids:
            self._reap_workers()
            with self._lock:
                active = len(self._workers)
            if active >= self.max_workers:
                break
            row = self._claim(schedule_id)
            if row is not None:
                self._start_worker(row)

    def _claim(self, schedule_id: str) -> Any | None:
        now = _now().isoformat()
        with self.db.connection() as conn:
            row = conn.execute("SELECT * FROM schedules WHERE id=?", (schedule_id,)).fetchone()
            if row is None or not row["enabled"] or row["running"] or row["missed"]:
                return None
            cursor = conn.execute(
                "UPDATE schedules SET running=1, last_status='running', last_run_at=?, "
                "updated_at=? WHERE id=? AND enabled=1 AND missed=0 AND running=0",
                (now, now, schedule_id),
            )
            conn.commit()
            if cursor.rowcount != 1:
                return None
            return conn.execute("SELECT * FROM schedules WHERE id=?", (schedule_id,)).fetchone()

    def _start_worker(self, row: Any) -> None:
        thread = threading.Thread(
            target=self._worker_main,
            args=(str(row["id"]),),
            daemon=True,
            name=f"schedule-{row['id']}",
        )
        with self._lock:
            self._workers.add(thread)
        thread.start()

    def _reap_workers(self) -> None:
        with self._lock:
            self._workers = {worker for worker in self._workers if worker.is_alive()}

    def _worker_main(self, schedule_id: str) -> None:
        try:
            row = self._row(schedule_id)
            if row is not None and row["running"]:
                self._execute_claimed(row)
        except Exception as exc:
            logger.exception("schedule worker failed schedule=%s", schedule_id)
            try:
                self._fail(
                    schedule_id,
                    ApiError(
                        code="schedule.runtime_error",
                        message=str(exc),
                        status_code=500,
                    ),
                    1,
                )
            except Exception:
                logger.exception("schedule failure persistence failed schedule=%s", schedule_id)
        finally:
            with self._lock:
                self._workers.discard(threading.current_thread())

    # -- synchronous execution and missed recovery ---------------------------

    def run_now(self, schedule_id: str) -> ScheduleOut:
        row = self._claim(schedule_id)
        if row is None:
            raise ApiError(
                code="schedule.not_ready",
                message="定时任务当前不可执行",
                status_code=409,
            )
        self._execute_claimed(row)
        return self.schedule_service.get(schedule_id)

    def resolve_missed(
        self, schedule_id: str, action: Literal["rerun_once", "skip"]
    ) -> ScheduleOut:
        row = self._row(schedule_id)
        if row is None:
            raise ApiError(code="schedule.not_found", message="定时任务不存在", status_code=404)
        if not row["missed"]:
            raise ApiError(
                code="schedule.not_missed",
                message="该定时任务没有待处理的 missed 记录",
                status_code=409,
            )
        if action == "skip":
            self._finish_without_run(schedule_id, "skipped")
            self._notify(
                str(row["session_id"]),
                "schedule.skipped",
                {"schedule_id": schedule_id, "reason": "missed_skipped", "status": "skipped"},
            )
            return self.schedule_service.get(schedule_id)
        if action == "rerun_once":
            now = _now().isoformat()
            with self.db.connection() as conn:
                cursor = conn.execute(
                    "UPDATE schedules SET missed=0, running=1, last_status='running', "
                    "last_run_at=?, updated_at=? WHERE id=? AND missed=1 AND running=0",
                    (now, now, schedule_id),
                )
                conn.commit()
            if cursor.rowcount != 1:
                raise ApiError(
                    code="schedule.busy",
                    message="定时任务正在执行，不能重复补跑",
                    status_code=409,
                )
            claimed = self._row(schedule_id)
            if claimed is not None:
                self._start_worker(claimed)
            return self.schedule_service.get(schedule_id)
        raise ApiError(
            code="schedule.invalid_action", message="非法的 missed 处理动作", status_code=422
        )

    # -- execution -----------------------------------------------------------

    def _execute_claimed(self, row: Any) -> None:
        schedule_id = str(row["id"])
        session_id = str(row["session_id"])
        if self._stop.is_set():
            self._interrupt_claimed(schedule_id)
            return
        try:
            self.agents.get_session_row(session_id)
        except ApiError:
            logger.error(
                "scheduled session missing schedule=%s session=%s", schedule_id, session_id
            )
            return
        if self._session_busy(session_id) and row["overlap_mode"] != "queue":
            self._finish_without_run(schedule_id, "skipped")
            self._notify(
                session_id,
                "schedule.skipped",
                {"schedule_id": schedule_id, "reason": "session_busy", "status": "skipped"},
            )
            return

        attempts = 0
        while True:
            if self._stop.is_set():
                self._interrupt_claimed(schedule_id)
                return
            attempts += 1
            try:
                result = self.runner.run_prompt(
                    session_id, row["prompt"], delivery="queue", confirm_remote=False
                )
            except ApiError as exc:
                if self._is_retryable(exc) and attempts <= self.max_retries:
                    delay = self.backoff_delays[min(attempts - 1, len(self.backoff_delays) - 1)]
                    if self._stop.wait(delay):
                        self._interrupt_claimed(schedule_id)
                        return
                    continue
                self._fail(schedule_id, exc, attempts)
                return None
            except Exception as exc:
                self._fail(
                    schedule_id,
                    ApiError(code="schedule.run_failed", message=str(exc), status_code=500),
                    attempts,
                )
                return None

            if result.status == "completed":
                self._succeed(schedule_id, str(result.run_id))
            elif result.status == "queued":
                self._finish_without_run(schedule_id, "queued")
                self._notify(
                    session_id,
                    "schedule.queued",
                    {"schedule_id": schedule_id, "status": "queued"},
                )
            elif result.status in {"interrupted", "cancelled"}:
                self._finish_without_run(schedule_id, str(result.status))
                self._notify(
                    session_id,
                    f"schedule.{result.status}",
                    {"schedule_id": schedule_id, "status": result.status},
                )
            return None

    def _session_busy(self, session_id: str) -> bool:
        session = self.agents.get_session_row(session_id)
        if str(session["status"]) in {"running", "waiting_input", "queued"}:
            return True
        with self.db.connection() as conn:
            pending = conn.execute(
                "SELECT 1 FROM interactions WHERE session_id=? AND status='pending' LIMIT 1",
                (session_id,),
            ).fetchone()
        return pending is not None

    @staticmethod
    def _is_retryable(exc: ApiError) -> bool:
        return bool(exc.retryable) or exc.status_code in _RETRYABLE_STATUS_CODES

    # -- state transitions ---------------------------------------------------

    def _row(self, schedule_id: str) -> Any | None:
        with self.db.connection() as conn:
            return conn.execute("SELECT * FROM schedules WHERE id=?", (schedule_id,)).fetchone()

    def _next_after(self, row: Any, now: datetime) -> str | None:
        try:
            value = next_run(row["cron"], row["timezone"], after=now)
        except ValueError as exc:
            logger.error("schedule next_run failed schedule=%s: %s", row["id"], exc)
            return None
        return value.isoformat() if value is not None else None

    def _finish_without_run(self, schedule_id: str, status: str) -> None:
        row = self._row(schedule_id)
        if row is None:
            return
        now = _now()
        if not row["enabled"]:
            status = "disabled"
            enabled = 0
            next_value = None
        else:
            next_value = self._next_after(row, now)
            if next_value is None:
                status = "exhausted"
                enabled = 0
            else:
                enabled = 1
        with self.db.connection() as conn:
            conn.execute(
                "UPDATE schedules SET running=0, missed=0, enabled=?, next_run_at=?, "
                "last_status=?, updated_at=? WHERE id=?",
                (int(enabled), next_value, status, now.isoformat(), schedule_id),
            )
            conn.commit()

    def _succeed(self, schedule_id: str, run_id: str) -> None:
        row = self._row(schedule_id)
        if row is None:
            return
        now = _now()
        if not row["enabled"]:
            next_value = None
            status = "disabled"
            enabled = 0
        else:
            next_value = self._next_after(row, now)
            if next_value is None:
                status = "exhausted"
                enabled = 0
            else:
                status = "completed"
                enabled = 1
        with self.db.connection() as conn:
            conn.execute(
                "UPDATE schedules SET running=0, missed=0, enabled=?, next_run_at=?, "
                "last_status=?, last_run_id=?, consecutive_failures=0, retry_count=0, "
                "last_error=NULL, last_error_code=NULL, updated_at=? WHERE id=?",
                (enabled, next_value, status, run_id, now.isoformat(), schedule_id),
            )
            conn.commit()
        self._notify(
            str(row["session_id"]),
            "schedule.completed",
            {"schedule_id": schedule_id, "run_id": run_id, "status": "completed"},
        )

    def _fail(self, schedule_id: str, exc: ApiError, attempts: int) -> None:
        row = self._row(schedule_id)
        if row is None:
            return
        now = _now()
        error_code = str(getattr(exc, "code", "schedule.run_failed"))
        error_text = f"{error_code}: {exc}"[:2000]
        if not row["enabled"]:
            with self.db.connection() as conn:
                conn.execute(
                    "UPDATE schedules SET running=0, missed=0, next_run_at=NULL, "
                    "last_status='disabled', last_error=?, last_error_code=?, "
                    "updated_at=? WHERE id=?",
                    (error_text, now.isoformat(), schedule_id),
                )
                conn.commit()
            return

        consecutive = int(row["consecutive_failures"]) + 1
        paused = consecutive >= self.max_consecutive_failures
        if paused:
            status = "paused"
            enabled = 0
            next_value = None
        else:
            next_value = self._next_after(row, now)
            if next_value is None:
                status = "exhausted"
                enabled = 0
            else:
                status = "failed"
                enabled = 1
        with self.db.connection() as conn:
            conn.execute(
                "UPDATE schedules SET running=0, missed=0, enabled=?, next_run_at=?, "
                "last_status=?, retry_count=?, consecutive_failures=?, last_error=?, "
                "last_error_code=?, updated_at=? WHERE id=?",
                (
                    enabled,
                    next_value,
                    status,
                    max(0, attempts - 1),
                    consecutive,
                    error_text,
                    error_code,
                    now.isoformat(),
                    schedule_id,
                ),
            )
            conn.commit()
        self._notify(
            str(row["session_id"]),
            "schedule.failed",
            {
                "schedule_id": schedule_id,
                "status": status,
                "error_code": error_code,
                "error_message": error_text[:500],
                "consecutive_failures": consecutive,
                "attempts": attempts,
            },
        )
        if paused:
            self._notify(
                str(row["session_id"]),
                "schedule.paused",
                {"schedule_id": schedule_id, "status": "paused"},
            )

    def _interrupt_claimed(self, schedule_id: str) -> None:
        with self.db.connection() as conn:
            conn.execute(
                "UPDATE schedules SET running=0, last_status='interrupted', updated_at=? "
                "WHERE id=? AND running=1",
                (_now().isoformat(), schedule_id),
            )
            conn.commit()

    # -- in-session notices ---------------------------------------------------

    def _notify(
        self,
        session_id: str,
        event_type: str,
        payload: dict[str, Any],
        run_id: str | None = None,
    ) -> None:
        try:
            event_id = f"evt_{uuid.uuid4().hex[:16]}"
            now = _now().isoformat()
            with self.db.connection() as conn:
                seq_row = conn.execute(
                    "SELECT COALESCE(MAX(seq), 0) AS max_seq FROM events WHERE session_id=?",
                    (session_id,),
                ).fetchone()
                seq = int(seq_row["max_seq"]) + 1
                conn.execute(
                    "INSERT INTO events(id, session_id, run_id, seq, type, payload_json, "
                    "created_at) VALUES(?, ?, ?, ?, ?, ?, ?)",
                    (
                        event_id,
                        session_id,
                        run_id,
                        seq,
                        event_type,
                        json.dumps(payload, ensure_ascii=False),
                        now,
                    ),
                )
                conn.execute(
                    "UPDATE sessions SET last_seq=?, updated_at=? WHERE id=?",
                    (seq, now, session_id),
                )
                conn.commit()
        except Exception:
            logger.exception(
                "schedule notification failed session=%s type=%s", session_id, event_type
            )
