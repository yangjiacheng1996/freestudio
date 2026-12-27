"""Agent Runner: assemble freechain agents and execute session prompts."""

from __future__ import annotations

import base64
import json
import logging
import re
import sqlite3
import threading
import uuid
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from freechain.agents import create_agent
from freechain.agents.middleware import (
    FilesystemFileSearchMiddleware,
    FilesystemMiddleware,
    InteractionValidationError,
    SummarizationMiddleware,
    TodoListMiddleware,
    ToolPermissionPolicyMiddleware,
    count_tokens_approximately,
    resume_with_interaction,
    validate_interaction_response,
)
from freechain.chat_models import BaseChatModel, OpenAIChatModel
from freechain.messages import AIMessage, HumanMessage, ToolMessage
from freechain.persistence import register_message_types
from freegraph.contracts import RemoveMessage
from freegraph.persistence import SqliteSaver, TypeCodec

from .agents import AgentService
from .browser import make_browser_tools
from .cancellation import CancellationMiddleware, RunCancelled
from .config import StoragePaths
from .context import (
    ContextPolicy,
    RunActivityMiddleware,
    RunTracker,
    build_context_middlewares,
    compute_budget,
    estimate_breakdown,
    scale_breakdown,
)
from .db import Database
from .errors import ApiError
from .providers import ProviderService
from .questions import FreestudioAskUserQuestionMiddleware, normalize_question_payload
from .schemas import (
    ContextCompactOut,
    ContextUsageOut,
    InteractionOut,
    InteractionReplyIn,
    PromptImage,
    PromptOut,
    SessionInterruptOut,
    SessionRevertOut,
    ToolCallOut,
)
from .shell import WorkspaceShellToolMiddleware

ModelFactory = Callable[[dict[str, Any], Any, Any], BaseChatModel]

logger = logging.getLogger("freestudio.runtime.runner")


def _now() -> str:
    return datetime.now(UTC).isoformat()


class AgentRunner:
    def __init__(
        self,
        db: Database,
        paths: StoragePaths,
        agents: AgentService,
        providers: ProviderService,
    ) -> None:
        self.db = db
        self.paths = paths
        self.agents = agents
        self.providers = providers
        self._checkpoint_conn = sqlite3.connect(str(db.path), check_same_thread=False)
        saver = SqliteSaver(self._checkpoint_conn).with_registered_types(
            (
                TypeCodec(
                    cls=RemoveMessage,
                    encoder=lambda message: message.id,
                    decoder=lambda value: RemoveMessage(id=str(value)),
                    type_id="freegraph.remove_message.v1",
                ),
            )
        )
        self.checkpointer = register_message_types(saver)
        self.model_factory: ModelFactory = self._default_model_factory
        self._cancel_lock = threading.Lock()
        self._cancel_events: dict[str, threading.Event] = {}
        self._context_trackers: dict[str, RunTracker] = {}

    def close(self) -> None:
        self._checkpoint_conn.close()

    # -- model resolution ---------------------------------------------------

    def _resolve_model_rows(self, config: dict[str, Any]) -> tuple[Any, Any]:
        selected = config.get("model_pks")
        if isinstance(selected, list) and selected:
            ordered: list[str] = []
            default_pk = config.get("default_model_pk")
            if isinstance(default_pk, str) and default_pk:
                ordered.append(default_pk)
            for pk in selected:
                if isinstance(pk, str) and pk and pk not in ordered:
                    ordered.append(pk)
            for pk in ordered:
                with self.db.connection() as conn:
                    model_row = conn.execute(
                        "SELECT * FROM models WHERE id=? AND enabled=1", (pk,)
                    ).fetchone()
                if model_row is None:
                    continue
                provider_row = self.providers.get_provider_row(model_row["provider_id"])
                if not provider_row["enabled"]:
                    continue
                return provider_row, model_row
            raise ApiError(
                code="config.model_missing",
                message="Agent 所选模型均不可用，请启用模型或重新选择模型",
                status_code=400,
            )
        model_pk = config.get("model_pk")
        with self.db.connection() as conn:
            if model_pk:
                model_row = conn.execute(
                    "SELECT * FROM models WHERE id=? AND enabled=1", (model_pk,)
                ).fetchone()
            else:
                model_row = conn.execute(
                    "SELECT * FROM models WHERE enabled=1 ORDER BY created_at, id LIMIT 1"
                ).fetchone()
        if model_row is None:
            raise ApiError(
                code="config.model_missing",
                message="未找到可用模型，请先在模型管理中配置供应商与模型",
                status_code=400,
            )
        provider_row = self.providers.get_provider_row(model_row["provider_id"])
        if not provider_row["enabled"]:
            raise ApiError(
                code="config.provider_disabled",
                message="模型所属供应商已被禁用",
                status_code=400,
            )
        return provider_row, model_row

    def _default_model_factory(
        self, agent_config: dict[str, Any], provider_row: Any, model_row: Any
    ) -> BaseChatModel:
        headers = json.loads(provider_row["headers_json"]) or {}
        extra_params = json.loads(provider_row["extra_params_json"]) or {}
        protected = {"model", "api_key", "base_url", "headers"}
        request_defaults = {
            key: value for key, value in extra_params.items() if key not in protected
        }
        model_settings = json.loads(model_row["settings_json"]) or {}
        sampling_keys = (
            "temperature",
            "top_p",
            "top_k",
            "min_p",
            "frequency_penalty",
            "presence_penalty",
            "repetition_penalty",
            "seed",
            "stop",
            "max_tokens",
            "max_completion_tokens",
            "n",
            "logit_bias",
        )
        for key in sampling_keys:
            value = model_settings.get(key)
            if value is None:
                continue
            if key == "stop":
                if isinstance(value, str):
                    value = [value] if value else []
                elif isinstance(value, list):
                    value = [str(item) for item in value if str(item)]
                else:
                    continue
                if not value:
                    continue
            request_defaults[key] = value
        max_output = model_row["max_output"]
        if (
            max_output
            and "max_tokens" not in request_defaults
            and "max_completion_tokens" not in request_defaults
        ):
            request_defaults["max_tokens"] = int(max_output)
        capabilities = json.loads(model_row["capabilities_json"]) or {}
        default_effort = model_row["default_reasoning_effort"]
        if (
            capabilities.get("reasoning")
            and default_effort
            and "reasoning_effort" not in request_defaults
        ):
            request_defaults["reasoning_effort"] = default_effort
        api_key = self.providers._decrypt_provider_key(provider_row)
        return OpenAIChatModel(
            model=str(model_row["model_id"]),
            api_key=api_key,
            base_url=str(provider_row["base_url"]),
            headers=headers,
            **request_defaults,
        )

    # -- prompt assembly ----------------------------------------------------

    @staticmethod
    def _load_agents_md(workspace: Path) -> str:
        parts: list[str] = []
        current = workspace.resolve()
        while True:
            candidate = current / "AGENTS.md"
            if candidate.is_file():
                try:
                    text = candidate.read_text(encoding="utf-8").strip()
                except OSError:
                    text = ""
                if text:
                    parts.append(f"<!-- {candidate} -->\n{text}")
            if current.parent == current:
                break
            current = current.parent
        parts.reverse()
        return "\n\n".join(parts)

    def build_agent(
        self,
        agent_config: dict[str, Any],
        workspace: Path,
        cancel_event: threading.Event | None = None,
        tracker: RunTracker | None = None,
    ) -> tuple[Any, Any, Any]:
        provider_row, model_row = self._resolve_model_rows(agent_config)
        model = self.model_factory(agent_config, provider_row, model_row)

        permission = agent_config.get("tool_permission", {})
        if not isinstance(permission, dict):
            permission = {}
        risk_levels = {
            str(key): str(value)
            for key, value in dict(permission.get("risk_levels", {})).items()
            if value in ("read", "write", "high")
        }
        mode = str(permission.get("mode", "strict"))
        if mode not in ("strict", "smart", "loose"):
            mode = "strict"
        default_risk = str(permission.get("default_risk", "high"))
        if default_risk not in ("read", "write", "high"):
            default_risk = "high"
        risk_levels.setdefault("ask_user_question", "read")
        for tool_name in ("browser_snapshot", "web_fetch", "web_search"):
            risk_levels.setdefault(tool_name, "read")
        for tool_name in (
            "browser_open",
            "browser_click",
            "browser_type",
            "browser_scroll",
            "browser_screenshot",
        ):
            risk_levels.setdefault(tool_name, "write")
        for tool_name in (
            "run_command",
            "run_background_command",
            "wait_background_command",
        ):
            risk_levels.setdefault(tool_name, "high")
        base_middleware: list[Any] = [
            TodoListMiddleware(),
            FilesystemFileSearchMiddleware(root_path=str(workspace)),
            FilesystemMiddleware(str(workspace)),
            WorkspaceShellToolMiddleware(workspace),
            ToolPermissionPolicyMiddleware(
                mode=mode,
                risk_levels=risk_levels,
                default_risk=default_risk,
                remember_choices=bool(permission.get("remember_choices", True)),
                decision_model=model if mode == "smart" else None,
            ),
            FreestudioAskUserQuestionMiddleware(),
        ]
        system_prompt = str(agent_config.get("system_prompt", ""))
        agents_md = self._load_agents_md(workspace)
        if agents_md:
            system_prompt = (
                f"{system_prompt}\n\n"
                "The following project instructions (AGENTS.md) apply in this workspace:\n\n"
                f"{agents_md}"
            )
        tools = make_browser_tools(workspace)
        middleware: list[Any] = []
        if tracker is not None:
            all_tools = [
                *tools,
                *(tool for mw in base_middleware for tool in (getattr(mw, "tools", None) or ())),
            ]
            budget = tracker.configure(
                model_row=model_row,
                agent_config=agent_config,
                system_prompt=system_prompt,
                tools=all_tools,
            )
            policy = ContextPolicy.from_agent_config(agent_config)
            context_middleware = build_context_middlewares(
                model,
                tracker=tracker,
                budget=budget,
                policy=policy,
            )
            middleware.extend(
                [
                    RunActivityMiddleware(tracker),
                    *context_middleware,
                ]
            )
            tracker.record_request_estimate([], include_overhead=True)
        middleware.extend(base_middleware)
        if cancel_event is not None:
            middleware.insert(0, CancellationMiddleware(cancel_event))
        graph = create_agent(
            model,
            tools,
            system_prompt=system_prompt or None,
            middleware=middleware,
            checkpointer=self.checkpointer,
            name=str(agent_config.get("name", "freestudio-agent")),
        )
        return graph, provider_row, model_row

    # -- persistence helpers ------------------------------------------------

    @staticmethod
    def _next_seq(conn: sqlite3.Connection, table: str, session_id: str) -> int:
        row = conn.execute(
            f"SELECT COALESCE(MAX(seq), 0) AS max_seq FROM {table} WHERE session_id=?",
            (session_id,),
        ).fetchone()
        return int(row["max_seq"]) + 1

    def _append_message(
        self,
        session_id: str,
        role: str,
        content: dict[str, Any],
        run_id: str | None,
        usage: dict[str, Any] | None = None,
    ) -> str:
        message_id = f"msg_{uuid.uuid4().hex[:16]}"
        now = _now()
        with self.db.connection() as conn:
            seq = self._next_seq(conn, "messages", session_id)
            conn.execute(
                "INSERT INTO messages("
                "id, session_id, run_id, role, content_json, status, created_at, seq, "
                "usage_json) VALUES(?, ?, ?, ?, ?, 'completed', ?, ?, ?)",
                (
                    message_id,
                    session_id,
                    run_id,
                    role,
                    json.dumps(content, ensure_ascii=False),
                    now,
                    seq,
                    json.dumps(usage, ensure_ascii=False) if usage is not None else None,
                ),
            )
            conn.commit()
        return message_id

    def _persist_run_usage(self, run_id: str, snapshot: dict[str, Any]) -> None:
        with self.db.connection() as conn:
            conn.execute(
                "UPDATE runs SET usage_json=? WHERE id=?",
                (json.dumps(snapshot, ensure_ascii=False), run_id),
            )
            conn.commit()

    def _persist_tracker(self, tracker: RunTracker | None) -> None:
        if tracker is not None:
            self._persist_run_usage(tracker.run_id, tracker.snapshot())

    def _handle_context_compacted(
        self,
        session_id: str,
        run_id: str,
        tracker: RunTracker,
        info: dict[str, Any],
    ) -> None:
        before = info.get("before_tokens")
        after = info.get("after_tokens")
        note = f"上下文已压缩：已保留关键对话摘要与最近消息，估算 {before} → {after} tokens。"
        self._append_message(
            session_id,
            "notice",
            {"type": "notice", "text": note, "compaction": info},
            run_id,
        )

    def _create_run_tracker(
        self,
        session_id: str,
        run_id: str,
        cancel_event: threading.Event,
    ) -> RunTracker:
        tracker = RunTracker(
            session_id=session_id,
            run_id=run_id,
            emit=lambda event_type, payload: self._append_event(
                session_id, event_type, payload, run_id
            ),
            persist=lambda snapshot: self._persist_run_usage(run_id, snapshot),
            cancel_event=cancel_event,
        )
        tracker.on_compacted = lambda info: self._handle_context_compacted(
            session_id, run_id, tracker, info
        )
        return tracker

    def _append_event(
        self, session_id: str, event_type: str, payload: dict[str, Any], run_id: str | None
    ) -> None:
        event_id = f"evt_{uuid.uuid4().hex[:16]}"
        now = _now()
        with self.db.connection() as conn:
            seq = self._next_seq(conn, "events", session_id)
            conn.execute(
                "INSERT INTO events(id, session_id, run_id, seq, type, payload_json, created_at) "
                "VALUES(?, ?, ?, ?, ?, ?, ?)",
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

    @staticmethod
    def _normalize_interaction_request(request: dict[str, Any]) -> dict[str, Any]:
        normalized = dict(request)
        if normalized.get("kind") == "question":
            questions = normalized.get("questions")
            if isinstance(questions, list):
                normalized["questions"] = [
                    normalize_question_payload(question) if isinstance(question, dict) else question
                    for question in questions
                ]
        return normalized

    @classmethod
    def _interaction_out(cls, row: Any) -> InteractionOut:
        response_raw = row["response_json"]
        return InteractionOut(
            id=row["id"],
            session_id=row["session_id"],
            run_id=row["run_id"],
            tool_call_id=row["tool_call_id"],
            kind=row["kind"],
            status=row["status"],
            request=cls._normalize_interaction_request(json.loads(row["request_json"])),
            response=json.loads(response_raw) if response_raw else None,
            created_at=row["created_at"],
            resolved_at=row["resolved_at"],
        )

    def list_interactions(self, session_id: str, status: str | None = None) -> list[InteractionOut]:
        self.agents.get_session_row(session_id)
        active_filter = (
            " AND (run_id IS NULL OR run_id NOT IN "
            "(SELECT id FROM runs WHERE reverted_at IS NOT NULL))"
        )
        with self.db.connection() as conn:
            if status:
                rows = conn.execute(
                    "SELECT * FROM interactions WHERE session_id=? AND status=?"
                    f"{active_filter} ORDER BY created_at, id",
                    (session_id, status),
                ).fetchall()
            else:
                rows = conn.execute(
                    "SELECT * FROM interactions WHERE session_id=?"
                    f"{active_filter} ORDER BY created_at, id",
                    (session_id,),
                ).fetchall()
        return [self._interaction_out(row) for row in rows]

    def _save_interaction(
        self, session_id: str, run_id: str, payload: dict[str, Any]
    ) -> InteractionOut:
        interaction_id = str(payload.get("id") or f"int_{uuid.uuid4().hex[:16]}")
        kind = str(payload.get("kind") or "tool_approval")
        metadata = payload.get("metadata") if isinstance(payload.get("metadata"), dict) else {}
        payload = self._normalize_interaction_request(payload)
        tool_call_id = metadata.get("tool_call_id")
        tool_call_id = str(tool_call_id) if isinstance(tool_call_id, str) else None
        now = _now()
        with self.db.connection() as conn:
            existing = conn.execute(
                "SELECT * FROM interactions WHERE id=?", (interaction_id,)
            ).fetchone()
            if existing is None:
                conn.execute(
                    "INSERT INTO interactions("
                    "id, session_id, run_id, tool_call_id, kind, request_json, "
                    "response_json, status, created_at, resolved_at) "
                    "VALUES(?, ?, ?, ?, ?, ?, NULL, 'pending', ?, NULL)",
                    (
                        interaction_id,
                        session_id,
                        run_id,
                        tool_call_id,
                        kind,
                        json.dumps(payload, ensure_ascii=False),
                        now,
                    ),
                )
            else:
                conn.execute(
                    "UPDATE interactions SET session_id=?, run_id=?, tool_call_id=?, kind=?, "
                    "request_json=?, response_json=NULL, status='pending', resolved_at=NULL "
                    "WHERE id=?",
                    (
                        session_id,
                        run_id,
                        tool_call_id,
                        kind,
                        json.dumps(payload, ensure_ascii=False),
                        interaction_id,
                    ),
                )
            row = conn.execute(
                "SELECT * FROM interactions WHERE id=?", (interaction_id,)
            ).fetchone()
            conn.commit()
        return self._interaction_out(row)

    @staticmethod
    def _tool_call_out(row: Any) -> ToolCallOut:
        args = json.loads(row["args_json"]) if row["args_json"] else {}
        if not isinstance(args, dict):
            args = {"value": args}
        result = json.loads(row["result_json"]) if row["result_json"] else None
        return ToolCallOut(
            id=row["id"],
            run_id=row["run_id"],
            tool_name=row["tool_name"],
            args=args,
            risk_level=row["risk_level"],
            approval_mode=row["approval_mode"],
            status=row["status"],
            result=result,
            started_at=row["started_at"],
            finished_at=row["finished_at"],
        )

    def list_tool_calls(self, session_id: str) -> list[ToolCallOut]:
        self.agents.get_session_row(session_id)
        with self.db.connection() as conn:
            rows = conn.execute(
                "SELECT tc.* FROM tool_calls tc JOIN runs r ON r.id=tc.run_id "
                "WHERE r.session_id=? AND r.reverted_at IS NULL ORDER BY tc.rowid",
                (session_id,),
            ).fetchall()
        return [self._tool_call_out(row) for row in rows]

    @staticmethod
    def _tool_risk_level(agent_config: dict[str, Any], tool_name: str) -> str:
        permission = agent_config.get("tool_permission", {})
        if not isinstance(permission, dict):
            return "high"
        risk_levels = permission.get("risk_levels", {})
        if isinstance(risk_levels, dict) and tool_name in risk_levels:
            return str(risk_levels[tool_name])
        return str(permission.get("default_risk", "high"))

    def _sync_tool_calls(
        self,
        session_id: str,
        run_id: str,
        graph: Any,
        agent_config: dict[str, Any],
        pending_payload: dict[str, Any] | None = None,
    ) -> None:
        state = graph.get_state({"configurable": {"thread_id": session_id}})
        values = getattr(state, "values", {}) or {}
        messages = values.get("messages", []) if isinstance(values, dict) else []
        pending_tool_call_id: str | None = None
        pending_risk: str | None = None
        if isinstance(pending_payload, dict):
            metadata = pending_payload.get("metadata")
            if isinstance(metadata, dict):
                raw_id = metadata.get("tool_call_id")
                if isinstance(raw_id, str) and raw_id:
                    pending_tool_call_id = raw_id
                raw_risk = metadata.get("risk")
                if isinstance(raw_risk, str) and raw_risk:
                    pending_risk = raw_risk

        tool_messages: dict[str, Any] = {}
        for message in messages:
            if getattr(message, "type", None) != "tool":
                continue
            tool_call_id = getattr(message, "tool_call_id", None)
            if isinstance(tool_call_id, str) and tool_call_id:
                tool_messages[tool_call_id] = message

        permission = agent_config.get("tool_permission", {})
        approval_mode = (
            str(permission.get("mode", "strict")) if isinstance(permission, dict) else "strict"
        )
        events: list[tuple[str, dict[str, Any]]] = []
        now = _now()
        with self.db.connection() as conn:
            for message in messages:
                if getattr(message, "type", None) != "ai":
                    continue
                for call in getattr(message, "tool_calls", None) or []:
                    if not isinstance(call, dict):
                        continue
                    call_id = call.get("id")
                    name = call.get("name")
                    if not isinstance(call_id, str) or not call_id or not isinstance(name, str):
                        continue
                    raw_args = call.get("args")
                    args = raw_args if isinstance(raw_args, dict) else {"value": raw_args}
                    tool_message = tool_messages.get(call_id)
                    result: dict[str, Any] | None = None
                    if tool_message is not None:
                        content = getattr(tool_message, "content", "")
                        if not isinstance(content, str):
                            content = json.dumps(content, ensure_ascii=False)
                        tool_status = str(getattr(tool_message, "status", "success"))
                        status = "completed" if tool_status != "error" else "failed"
                        result = {"content": content, "status": tool_status}
                    elif call_id == pending_tool_call_id:
                        status = "awaiting_approval"
                    else:
                        status = "pending"
                    risk_level = (
                        pending_risk
                        if call_id == pending_tool_call_id and pending_risk
                        else self._tool_risk_level(agent_config, name)
                    )
                    result_json = (
                        json.dumps(result, ensure_ascii=False) if result is not None else None
                    )
                    existing = conn.execute(
                        "SELECT * FROM tool_calls WHERE id=?", (call_id,)
                    ).fetchone()
                    if existing is None:
                        conn.execute(
                            "INSERT INTO tool_calls("
                            "id, run_id, message_id, tool_name, args_json, risk_level, "
                            "approval_mode, status, result_json, started_at, finished_at) "
                            "VALUES(?, ?, NULL, ?, ?, ?, ?, ?, ?, ?, ?)",
                            (
                                call_id,
                                run_id,
                                name,
                                json.dumps(args, ensure_ascii=False),
                                risk_level,
                                approval_mode,
                                status,
                                result_json,
                                now,
                                now if result is not None else None,
                            ),
                        )
                        payload_base = {
                            "tool_call_id": call_id,
                            "tool_name": name,
                            "status": status,
                            "risk_level": risk_level,
                        }
                        events.append(("tool.call.started", payload_base))
                        follow_up = {
                            "awaiting_approval": "tool.call.awaiting_approval",
                            "completed": "tool.call.completed",
                            "failed": "tool.call.failed",
                        }.get(status)
                        if follow_up:
                            events.append((follow_up, payload_base))
                    elif (
                        existing["status"] == "cancelled"
                        and existing["result_json"] is None
                        and result is not None
                    ):
                        conn.execute(
                            "UPDATE tool_calls SET result_json=?, finished_at=? WHERE id=?",
                            (result_json, now, call_id),
                        )
                    elif existing["status"] != status or existing["result_json"] != result_json:
                        finished_at = now if result is not None else existing["finished_at"]
                        conn.execute(
                            "UPDATE tool_calls SET status=?, result_json=?, finished_at=?, "
                            "risk_level=?, approval_mode=? WHERE id=?",
                            (
                                status,
                                result_json,
                                finished_at,
                                risk_level,
                                approval_mode,
                                call_id,
                            ),
                        )
                        event_type = {
                            "completed": "tool.call.completed",
                            "failed": "tool.call.failed",
                            "awaiting_approval": "tool.call.awaiting_approval",
                        }.get(status, "tool.call.updated")
                        events.append(
                            (
                                event_type,
                                {
                                    "tool_call_id": call_id,
                                    "tool_name": name,
                                    "status": status,
                                    "risk_level": risk_level,
                                },
                            )
                        )
            conn.commit()
        for event_type, payload in events:
            self._append_event(session_id, event_type, payload, run_id)

    def _repair_dangling_tool_calls(self, session_id: str, graph: Any) -> int:
        """Append synthetic error results for cancelled tool calls left in checkpoints."""
        state = graph.get_state({"configurable": {"thread_id": session_id}})
        values = getattr(state, "values", {}) or {}
        messages = values.get("messages", []) if isinstance(values, dict) else []
        result_ids = {
            str(getattr(message, "tool_call_id", ""))
            for message in messages
            if getattr(message, "type", None) == "tool"
        }
        missing: list[tuple[str, str]] = []
        for message in messages:
            if getattr(message, "type", None) != "ai":
                continue
            for call in getattr(message, "tool_calls", None) or []:
                if not isinstance(call, dict):
                    continue
                call_id = call.get("id")
                if isinstance(call_id, str) and call_id and call_id not in result_ids:
                    missing.append((call_id, str(call.get("name") or "tool")))
        if not missing:
            return 0
        with self.db.connection() as conn:
            pending_ids = {
                str(row["tool_call_id"])
                for row in conn.execute(
                    "SELECT tool_call_id FROM interactions WHERE session_id=? AND status='pending'",
                    (session_id,),
                ).fetchall()
                if row["tool_call_id"]
            }
        repair = [(call_id, name) for call_id, name in missing if call_id not in pending_ids]
        if not repair:
            return 0
        synthetic = [
            ToolMessage(
                content=(
                    f"[Tool call {name} was not executed because the previous run was cancelled.]"
                ),
                tool_call_id=call_id,
                status="error",
                id=f"cancelled-{call_id}",
            )
            for call_id, name in repair
        ]
        sanitized_messages = [*messages, *synthetic]
        with self.db.connection() as conn:
            conn.execute("DELETE FROM writes WHERE thread_id=?", (session_id,))
            conn.execute("DELETE FROM checkpoints WHERE thread_id=?", (session_id,))
            conn.commit()
        graph.update_state(
            {"configurable": {"thread_id": session_id}},
            {"messages": sanitized_messages},
        )
        logger.info(
            "repaired dangling tool calls session=%s count=%s ids=%s",
            session_id,
            len(synthetic),
            [call_id for call_id, _ in repair],
        )
        return len(synthetic)

    def _pending_interrupt_payload(self, graph: Any, session_id: str) -> dict[str, Any] | None:
        state = graph.get_state({"configurable": {"thread_id": session_id}})
        interrupts = getattr(state, "interrupts", ()) or ()
        if not interrupts:
            return None
        value = getattr(interrupts[0], "value", None)
        if isinstance(value, dict):
            return value
        return {"kind": "tool_approval", "id": f"int_{uuid.uuid4().hex[:16]}", "value": value}

    @staticmethod
    def _reply_text(result: Any) -> str:
        messages = result.get("messages", []) if isinstance(result, dict) else []
        final_message = messages[-1] if messages else None
        if final_message is None:
            raise RuntimeError("Agent returned no messages")
        reply_text = getattr(final_message, "text", None)
        if isinstance(reply_text, str):
            return reply_text
        raw_content = getattr(final_message, "content", "")
        return raw_content if isinstance(raw_content, str) else str(raw_content)

    def _latest_checkpoint_id(self, session_id: str) -> str | None:
        with self.db.connection() as conn:
            row = conn.execute(
                "SELECT checkpoint_id FROM checkpoints WHERE thread_id=? "
                "ORDER BY rowid DESC LIMIT 1",
                (session_id,),
            ).fetchone()
        return str(row["checkpoint_id"]) if row is not None else None

    def _handle_graph_outcome(
        self,
        session_id: str,
        run_id: str,
        graph: Any,
        result: Any,
        agent_config: dict[str, Any],
        tracker: RunTracker | None = None,
    ) -> PromptOut:
        payload = self._pending_interrupt_payload(graph, session_id)
        checkpoint_ref = self._latest_checkpoint_id(session_id)
        self._sync_tool_calls(session_id, run_id, graph, agent_config, payload)
        if tracker is not None:
            self._persist_run_usage(run_id, tracker.snapshot())
        if payload is not None:
            interaction = self._save_interaction(session_id, run_id, payload)
            now = _now()
            with self.db.connection() as conn:
                conn.execute(
                    "UPDATE runs SET status='interrupted', checkpoint_ref=? WHERE id=?",
                    (checkpoint_ref, run_id),
                )
                conn.execute(
                    "UPDATE sessions SET status='waiting_input', updated_at=? WHERE id=?",
                    (now, session_id),
                )
                conn.commit()
            logger.info(
                "run.interrupted session=%s run=%s interaction=%s checkpoint=%s",
                session_id,
                run_id,
                interaction.id,
                checkpoint_ref,
            )
            if tracker is not None:
                tracker.notify_activity("waiting_input", "等待输入", interaction_id=interaction.id)
            self._append_event(
                session_id,
                "interaction.requested",
                {
                    "interaction_id": interaction.id,
                    "kind": interaction.kind,
                    "request": interaction.request,
                },
                run_id,
            )
            return PromptOut(run_id=run_id, status="interrupted", interaction=interaction)

        reply_text = self._reply_text(result)
        reasoning = tracker.reasoning.strip() if tracker is not None else ""
        message_content: dict[str, Any] = {"type": "text", "text": reply_text}
        if reasoning:
            message_content["reasoning"] = reasoning
        assistant_message_id = self._append_message(
            session_id,
            "assistant",
            message_content,
            run_id,
            usage=tracker.snapshot() if tracker is not None else None,
        )
        finished = _now()
        with self.db.connection() as conn:
            conn.execute(
                "UPDATE runs SET status='completed', finished_at=?, checkpoint_ref=? WHERE id=?",
                (finished, checkpoint_ref, run_id),
            )
            conn.execute(
                "UPDATE sessions SET status='idle', updated_at=? WHERE id=?",
                (finished, session_id),
            )
            conn.commit()
        logger.info(
            "run.completed session=%s run=%s checkpoint=%s",
            session_id,
            run_id,
            checkpoint_ref,
        )
        self._append_event(
            session_id,
            "message.completed",
            {"message_id": assistant_message_id, "content": reply_text},
            run_id,
        )
        self._append_event(
            session_id, "run.completed", {"run_id": run_id, "status": "completed"}, run_id
        )
        return PromptOut(
            run_id=run_id,
            assistant_message_id=assistant_message_id,
            content=reply_text,
            status="completed",
        )

    # -- context usage / compaction ----------------------------------------

    @staticmethod
    def _build_context_usage(
        *,
        session_id: str,
        model_row: Any,
        budget: Any,
        policy: ContextPolicy,
        used_tokens: int,
        estimated: bool,
        source: str,
        compactions: int,
        updated_at: str | None,
        breakdown: dict[str, Any] | None = None,
    ) -> ContextUsageOut:
        context_length = max(1, int(budget.context_length))
        used = max(0, int(used_tokens))
        percent = round(min(100.0, used / context_length * 100.0), 1)
        remaining = max(0, context_length - used)
        if used >= budget.compact_tokens:
            level = "critical"
        elif used >= budget.warning_tokens:
            level = "warning"
        else:
            level = "ok"
        normalized_breakdown: dict[str, int] = {}
        if isinstance(breakdown, dict):
            for key, value in breakdown.items():
                if isinstance(value, (int, float)) and int(value) > 0:
                    normalized_breakdown[str(key)] = int(value)
        return ContextUsageOut(
            session_id=session_id,
            model_pk=str(model_row["id"]) if model_row["id"] is not None else None,
            model_id=str(model_row["model_id"]) if model_row["model_id"] is not None else None,
            context_length=context_length,
            usable_tokens=budget.usable_tokens,
            used_tokens=used,
            remaining_tokens=remaining,
            percent=percent,
            estimated=estimated,
            source="provider" if source == "provider" else "estimate",
            warning_ratio=policy.warning_ratio,
            compact_ratio=policy.compact_ratio,
            warning_tokens=budget.warning_tokens,
            compact_tokens=budget.compact_tokens,
            level=level,  # type: ignore[arg-type]
            compactions=compactions,
            breakdown=normalized_breakdown,
            updated_at=updated_at,
        )

    def _context_compaction_count(self, session_id: str) -> int:
        with self.db.connection() as conn:
            row = conn.execute(
                "SELECT COUNT(*) AS count FROM events "
                "WHERE session_id=? AND type='context.compacted'",
                (session_id,),
            ).fetchone()
        return int(row["count"]) if row is not None else 0

    @staticmethod
    def _estimate_db_rows_tokens(rows: list[Any]) -> int:
        total = 0
        for row in rows:
            if row["role"] == "notice":
                continue
            try:
                content = json.loads(row["content_json"])
            except (TypeError, json.JSONDecodeError):
                content = {}
            text = content.get("text") if isinstance(content, dict) else ""
            if not isinstance(text, str):
                text = ""
            images = content.get("images") if isinstance(content, dict) else None
            image_count = len(images) if isinstance(images, list) else 0
            total += 4 + max(1, len(text) // 4) + image_count * 64
        return total

    @staticmethod
    def _system_overhead_estimate(agent_config: dict[str, Any]) -> int:
        prompt = str(agent_config.get("system_prompt", ""))
        return (max(1, len(prompt) // 4) if prompt else 0) + 256

    @staticmethod
    def _fallback_breakdown(
        agent_config: dict[str, Any], rows: list[Any], used_tokens: int
    ) -> dict[str, int]:
        prompt = str(agent_config.get("system_prompt", ""))
        breakdown = {
            "system": max(1, len(prompt) // 4) if prompt else 0,
            "tools": 256,
            "user": 0,
            "assistant": 0,
            "tool_outputs": 0,
            "summary": 0,
        }
        for row in rows:
            role = str(row["role"])
            if role == "notice":
                continue
            try:
                content = json.loads(row["content_json"])
            except (TypeError, json.JSONDecodeError):
                content = {}
            text = str(content.get("text") or "") if isinstance(content, dict) else ""
            images = content.get("images") if isinstance(content, dict) else None
            image_count = len(images) if isinstance(images, list) else 0
            tokens = 4 + max(1, len(text) // 4) + image_count * 64
            if role == "user":
                breakdown["user"] += tokens
            elif role == "assistant":
                breakdown["assistant"] += tokens
            else:
                breakdown["tool_outputs"] += tokens
        return scale_breakdown(
            {key: value for key, value in breakdown.items() if value > 0},
            max(0, int(used_tokens)),
        )

    def get_context_usage(self, session_id: str) -> ContextUsageOut:
        session = self.agents.get_session_row(session_id)
        agent_id = str(session["agent_id"])
        agent_config = self.agents.read_agent_config(agent_id)
        _provider_row, model_row = self._resolve_model_rows(agent_config)
        policy = ContextPolicy.from_agent_config(agent_config)
        budget = compute_budget(model_row, policy)
        compactions = self._context_compaction_count(session_id)
        with self._cancel_lock:
            tracker = self._context_trackers.get(session_id)
        if tracker is not None and tracker.context_length > 0:
            snapshot = tracker.snapshot()
            return self._build_context_usage(
                session_id=session_id,
                model_row=model_row,
                budget=budget,
                policy=policy,
                used_tokens=int(snapshot["used_tokens"]),
                estimated=bool(snapshot["estimated"]),
                source=str(snapshot["source"]),
                compactions=max(compactions, int(snapshot.get("compactions", 0))),
                updated_at=snapshot.get("updated_at"),
                breakdown=snapshot.get("breakdown"),
            )
        with self.db.connection() as conn:
            run_row = conn.execute(
                "SELECT usage_json FROM runs WHERE session_id=? AND usage_json IS NOT NULL "
                "AND reverted_at IS NULL ORDER BY rowid DESC LIMIT 1",
                (session_id,),
            ).fetchone()
        if run_row is not None and run_row["usage_json"]:
            try:
                snapshot = json.loads(run_row["usage_json"])
            except json.JSONDecodeError:
                snapshot = {}
            if isinstance(snapshot, dict) and "used_tokens" in snapshot:
                used_snapshot = int(snapshot.get("used_tokens", 0))
                breakdown = snapshot.get("breakdown")
                if not isinstance(breakdown, dict) or not breakdown:
                    with self.db.connection() as conn:
                        rows = conn.execute(
                            "SELECT * FROM messages WHERE session_id=? AND reverted_at IS NULL "
                            "ORDER BY seq",
                            (session_id,),
                        ).fetchall()
                    breakdown = self._fallback_breakdown(agent_config, list(rows), used_snapshot)
                return self._build_context_usage(
                    session_id=session_id,
                    model_row=model_row,
                    budget=budget,
                    policy=policy,
                    used_tokens=used_snapshot,
                    estimated=bool(snapshot.get("estimated", True)),
                    source=str(snapshot.get("source", "estimate")),
                    compactions=max(compactions, int(snapshot.get("compactions", 0))),
                    updated_at=snapshot.get("updated_at"),
                    breakdown=breakdown,
                )
        with self.db.connection() as conn:
            rows = conn.execute(
                "SELECT * FROM messages WHERE session_id=? AND reverted_at IS NULL ORDER BY seq",
                (session_id,),
            ).fetchall()
        used = self._estimate_db_rows_tokens(rows) + self._system_overhead_estimate(agent_config)
        breakdown = self._fallback_breakdown(agent_config, list(rows), used)
        return self._build_context_usage(
            session_id=session_id,
            model_row=model_row,
            budget=budget,
            policy=policy,
            used_tokens=used,
            estimated=True,
            source="estimate",
            compactions=compactions,
            updated_at=None,
            breakdown=breakdown,
        )

    def _apply_checkpoint_replacement(
        self,
        session_id: str,
        graph: Any,
        messages: list[Any],
    ) -> None:
        config = {"configurable": {"thread_id": session_id}}
        with self.db.connection() as conn:
            conn.execute("DELETE FROM writes WHERE thread_id=?", (session_id,))
            conn.execute("DELETE FROM checkpoints WHERE thread_id=?", (session_id,))
            conn.commit()
        if messages:
            graph.update_state(config, {"messages": messages})

    def compact_session(self, session_id: str, *, confirm: bool = False) -> ContextCompactOut:
        if not confirm:
            raise ApiError(
                code="validation",
                message="手动压缩上下文需要显式确认，请使用 /compact 命令并确认",
                status_code=400,
            )
        session = self.agents.get_session_row(session_id)
        if str(session["status"]) in ("running", "waiting_input"):
            raise ApiError(
                code="conflict.agent_running",
                message="当前会话正在运行或等待输入，暂时无法压缩上下文",
                status_code=409,
            )
        agent_id = str(session["agent_id"])
        agent_config = self.agents.read_agent_config(agent_id)
        _workspace_id, workspace = self.agents.active_workspace(agent_id)
        workspace.mkdir(parents=True, exist_ok=True)
        provider_row, model_row = self._resolve_model_rows(agent_config)
        model = self.model_factory(agent_config, provider_row, model_row)
        policy = ContextPolicy.from_agent_config(agent_config)
        budget = compute_budget(model_row, policy)
        overhead = self._system_overhead_estimate(agent_config)
        graph, _provider, _model = self.build_agent(agent_config, workspace)
        state = graph.get_state({"configurable": {"thread_id": session_id}})
        values = getattr(state, "values", {}) or {}
        messages = list(values.get("messages", [])) if isinstance(values, dict) else []
        if not messages:
            return ContextCompactOut(
                compacted=False,
                message="当前会话还没有可压缩的上下文",
                context=self.get_context_usage(session_id),
            )
        summarizer = SummarizationMiddleware(
            model,
            trigger=("tokens", 1),
            keep=("messages", policy.keep_recent_messages),
            token_counter=count_tokens_approximately,
        )
        cutoff = summarizer._determine_cutoff_index(messages)
        if cutoff <= 0:
            return ContextCompactOut(
                compacted=False,
                message="当前历史较短，无需压缩上下文",
                context=self.get_context_usage(session_id),
            )
        before_tokens = count_tokens_approximately(messages) + overhead
        summary = summarizer._create_summary(messages[:cutoff])
        preserved = messages[cutoff:]
        new_messages = [*summarizer._build_new_messages(summary), *preserved]
        after_tokens = count_tokens_approximately(new_messages) + overhead
        if after_tokens >= before_tokens:
            return ContextCompactOut(
                compacted=False,
                message="当前上下文压缩后不会减少 token，已取消本次压缩",
                context=self.get_context_usage(session_id),
            )
        self._apply_checkpoint_replacement(session_id, graph, new_messages)
        now = _now()
        info = {
            "manual": True,
            "summary": summary,
            "before_tokens": before_tokens,
            "after_tokens": after_tokens,
            "compactions": self._context_compaction_count(session_id) + 1,
            "timestamp": now,
        }
        self._append_message(
            session_id,
            "notice",
            {
                "type": "notice",
                "text": f"上下文已手动压缩：估算 {before_tokens} → {after_tokens} tokens。",
                "compaction": info,
            },
            None,
        )
        with self.db.connection() as conn:
            run_row = conn.execute(
                "SELECT id FROM runs WHERE session_id=? AND reverted_at IS NULL "
                "ORDER BY rowid DESC LIMIT 1",
                (session_id,),
            ).fetchone()
        if run_row is not None:
            prompt = str(agent_config.get("system_prompt", ""))
            system_est = max(1, len(prompt) // 4) if prompt else 0
            tools_est = max(0, overhead - system_est)
            compacted_breakdown = scale_breakdown(
                estimate_breakdown(
                    new_messages,
                    tool_tokens=tools_est,
                    system_tokens_est=system_est,
                ),
                after_tokens,
            )
            snapshot = self._build_context_usage(
                session_id=session_id,
                model_row=model_row,
                budget=budget,
                policy=policy,
                used_tokens=after_tokens,
                estimated=True,
                source="estimate",
                compactions=int(info["compactions"]),
                updated_at=now,
                breakdown=compacted_breakdown,
            ).model_dump()
            self._persist_run_usage(str(run_row["id"]), snapshot)
            self._append_event(session_id, "context.usage", snapshot, None)
        self._append_event(session_id, "context.compacted", info, None)
        return ContextCompactOut(
            compacted=True,
            message=f"上下文已压缩：估算 {before_tokens} → {after_tokens} tokens",
            context=self.get_context_usage(session_id),
        )

    # -- revert / edit-resend ----------------------------------------------

    @staticmethod
    def _revert_out(row: Any | None, session_id: str) -> SessionRevertOut:
        if row is None:
            return SessionRevertOut(session_id=session_id, staged=False)
        return SessionRevertOut(
            session_id=session_id,
            staged=True,
            target_message_id=str(row["target_message_id"]),
            target_seq=int(row["target_seq"]),
            target_run_id=str(row["target_run_id"]) if row["target_run_id"] else None,
            prompt_text=str(row["prompt_text"]),
            created_at=str(row["created_at"]),
        )

    @staticmethod
    def _staged_revert_row(conn: Any, session_id: str) -> Any | None:
        return conn.execute(
            "SELECT * FROM session_reverts WHERE session_id=? AND status='staged' "
            "ORDER BY rowid DESC LIMIT 1",
            (session_id,),
        ).fetchone()

    def get_session_revert(self, session_id: str) -> SessionRevertOut:
        self.agents.get_session_row(session_id)
        with self.db.connection() as conn:
            row = self._staged_revert_row(conn, session_id)
        return self._revert_out(row, session_id)

    def stage_revert(self, session_id: str, message_id: str) -> SessionRevertOut:
        session = self.agents.get_session_row(session_id)
        if str(session["status"]) == "running":
            raise ApiError(
                code="conflict.agent_running",
                message="Agent 正在运行中，请先停止运行后再撤销",
                status_code=409,
            )
        with self.db.connection() as conn:
            pending = conn.execute(
                "SELECT id FROM interactions WHERE session_id=? AND status='pending' LIMIT 1",
                (session_id,),
            ).fetchone()
            if pending is not None:
                raise ApiError(
                    code="conflict.pending_interaction",
                    message="当前会话有待处理的交互，请先完成或取消后再撤销",
                    status_code=409,
                )
            message_row = conn.execute(
                "SELECT * FROM messages WHERE id=? AND session_id=?",
                (message_id, session_id),
            ).fetchone()
            if message_row is None:
                raise ApiError(code="not_found", message="消息不存在", status_code=404)
            if str(message_row["role"]) != "user":
                raise ApiError(
                    code="validation",
                    message="只能撤销用户提示词",
                    status_code=422,
                )
            if message_row["reverted_at"] is not None:
                raise ApiError(
                    code="conflict",
                    message="该提示词已被撤销",
                    status_code=409,
                )
            now = _now()
            previous = self._staged_revert_row(conn, session_id)
            if previous is not None:
                conn.execute(
                    "UPDATE messages SET reverted_at=NULL, revert_id=NULL WHERE revert_id=?",
                    (previous["id"],),
                )
                conn.execute(
                    "UPDATE runs SET reverted_at=NULL, revert_id=NULL WHERE revert_id=?",
                    (previous["id"],),
                )
                conn.execute(
                    "UPDATE session_reverts SET status='cleared', updated_at=? WHERE id=?",
                    (now, previous["id"]),
                )
            revert_id = f"rev_{uuid.uuid4().hex[:16]}"
            try:
                content = json.loads(message_row["content_json"])
            except (TypeError, json.JSONDecodeError):
                content = {}
            prompt_text = str(content.get("text") or "") if isinstance(content, dict) else ""
            target_seq = int(message_row["seq"])
            target_run_id = (
                str(message_row["run_id"]) if message_row["run_id"] is not None else None
            )
            conn.execute(
                "UPDATE messages SET reverted_at=?, revert_id=? "
                "WHERE session_id=? AND seq>=? AND reverted_at IS NULL",
                (now, revert_id, session_id, target_seq),
            )
            if target_run_id:
                run_row = conn.execute(
                    "SELECT rowid FROM runs WHERE id=? AND session_id=?",
                    (target_run_id, session_id),
                ).fetchone()
                if run_row is not None:
                    conn.execute(
                        "UPDATE runs SET reverted_at=?, revert_id=? "
                        "WHERE session_id=? AND rowid>=? AND reverted_at IS NULL",
                        (now, revert_id, session_id, int(run_row["rowid"])),
                    )
            conn.execute(
                "INSERT INTO session_reverts("
                "id, session_id, target_message_id, target_seq, target_run_id, prompt_text, "
                "status, created_at, updated_at) VALUES(?, ?, ?, ?, ?, ?, 'staged', ?, ?)",
                (
                    revert_id,
                    session_id,
                    message_id,
                    target_seq,
                    target_run_id,
                    prompt_text,
                    now,
                    now,
                ),
            )
            conn.commit()
            row = conn.execute("SELECT * FROM session_reverts WHERE id=?", (revert_id,)).fetchone()
        revert_out = self._revert_out(row, session_id)
        self._append_event(
            session_id,
            "revert.staged",
            revert_out.model_dump(),
            target_run_id,
        )
        return revert_out

    def clear_staged_revert(self, session_id: str) -> SessionRevertOut:
        self.agents.get_session_row(session_id)
        with self.db.connection() as conn:
            row = self._staged_revert_row(conn, session_id)
            if row is None:
                return SessionRevertOut(session_id=session_id, staged=False)
            now = _now()
            conn.execute(
                "UPDATE messages SET reverted_at=NULL, revert_id=NULL WHERE revert_id=?",
                (row["id"],),
            )
            conn.execute(
                "UPDATE runs SET reverted_at=NULL, revert_id=NULL WHERE revert_id=?",
                (row["id"],),
            )
            conn.execute(
                "UPDATE session_reverts SET status='cleared', updated_at=? WHERE id=?",
                (now, row["id"]),
            )
            conn.commit()
        self._append_event(
            session_id,
            "revert.cleared",
            {"revert_id": row["id"], "target_message_id": row["target_message_id"]},
            row["target_run_id"],
        )
        return SessionRevertOut(session_id=session_id, staged=False)

    @staticmethod
    def _find_revert_message_index(
        messages: list[Any],
        *,
        target_message_id: str,
        prompt_text: str,
    ) -> int | None:
        for index, message in enumerate(messages):
            if getattr(message, "id", None) == target_message_id:
                return index
        candidates: list[int] = []
        for index, message in enumerate(messages):
            if getattr(message, "type", None) != "human":
                continue
            kwargs = getattr(message, "additional_kwargs", {}) or {}
            if kwargs.get("freechain_source") == "summarization":
                continue
            text = str(getattr(message, "content", ""))
            if text == prompt_text or (prompt_text and prompt_text in text):
                candidates.append(index)
        if candidates:
            return candidates[-1]
        return None

    @staticmethod
    def _db_rows_to_graph_messages(rows: list[Any]) -> list[Any]:
        result: list[Any] = []
        image_pattern = re.compile(r"^data:(image/[A-Za-z0-9.+-]+);base64,(.+)$", re.IGNORECASE)
        for row in rows:
            role = str(row["role"])
            if role == "notice":
                continue
            try:
                content = json.loads(row["content_json"])
            except (TypeError, json.JSONDecodeError):
                content = {}
            text = str(content.get("text") or "") if isinstance(content, dict) else ""
            if role == "assistant":
                result.append(AIMessage(content=text))
                continue
            if role != "user":
                continue
            images = content.get("images") if isinstance(content, dict) else None
            if isinstance(images, list) and images:
                blocks: list[dict[str, Any]] = []
                if text:
                    blocks.append({"type": "text", "text": text})
                for image in images:
                    if not isinstance(image, dict):
                        continue
                    data_url = image.get("data_url")
                    if not isinstance(data_url, str):
                        continue
                    match = image_pattern.match(data_url)
                    if match is None:
                        continue
                    try:
                        base64.b64decode(match.group(2), validate=True)
                    except Exception:
                        continue
                    blocks.append(
                        {
                            "type": "image",
                            "base64": match.group(2),
                            "mime_type": match.group(1).lower(),
                        }
                    )
                result.append(HumanMessage(content=blocks))
            else:
                result.append(HumanMessage(content=text))
        return result

    def _prune_checkpoint_for_revert(
        self,
        session_id: str,
        revert_row: Any,
        agent_config: dict[str, Any],
        workspace: Path,
    ) -> None:
        graph, _provider, _model = self.build_agent(agent_config, workspace)
        config = {"configurable": {"thread_id": session_id}}
        state = graph.get_state(config)
        values = getattr(state, "values", {}) or {}
        messages = list(values.get("messages", [])) if isinstance(values, dict) else []
        target_message_id = str(revert_row["target_message_id"])
        prompt_text = str(revert_row["prompt_text"])
        target_seq = int(revert_row["target_seq"])
        index = self._find_revert_message_index(
            messages,
            target_message_id=target_message_id,
            prompt_text=prompt_text,
        )
        preserved: list[Any]
        if index is not None:
            preserved = messages[:index]
        else:
            with self.db.connection() as conn:
                rows = conn.execute(
                    "SELECT * FROM messages WHERE session_id=? AND reverted_at IS NULL "
                    "AND seq<? AND role IN ('user', 'assistant') ORDER BY seq",
                    (session_id, target_seq),
                ).fetchall()
            preserved = self._db_rows_to_graph_messages(list(rows))
        self._apply_checkpoint_replacement(session_id, graph, preserved)

    def _commit_staged_revert(
        self,
        session_id: str,
        revert_row: Any,
        agent_config: dict[str, Any],
        workspace: Path,
    ) -> None:
        self._prune_checkpoint_for_revert(session_id, revert_row, agent_config, workspace)
        now = _now()
        with self.db.connection() as conn:
            conn.execute(
                "UPDATE session_reverts SET status='committed', updated_at=? WHERE id=?",
                (now, revert_row["id"]),
            )
            conn.execute(
                "UPDATE sessions SET updated_at=? WHERE id=?",
                (now, session_id),
            )
            conn.commit()
        self._append_event(
            session_id,
            "revert.committed",
            {
                "revert_id": revert_row["id"],
                "target_message_id": revert_row["target_message_id"],
                "target_seq": int(revert_row["target_seq"]),
            },
            revert_row["target_run_id"],
        )

    def commit_staged_revert(self, session_id: str) -> SessionRevertOut:
        session = self.agents.get_session_row(session_id)
        if str(session["status"]) == "running":
            raise ApiError(
                code="conflict.agent_running",
                message="Agent 正在运行中，请先停止运行后再确认撤销",
                status_code=409,
            )
        with self.db.connection() as conn:
            row = self._staged_revert_row(conn, session_id)
        if row is None:
            return SessionRevertOut(session_id=session_id, staged=False)
        agent_id = str(session["agent_id"])
        agent_config = self.agents.read_agent_config(agent_id)
        _workspace_id, workspace = self.agents.active_workspace(agent_id)
        workspace.mkdir(parents=True, exist_ok=True)
        self._commit_staged_revert(session_id, row, agent_config, workspace)
        return SessionRevertOut(session_id=session_id, staged=False)

    def _commit_staged_revert_if_any(
        self,
        session_id: str,
        agent_config: dict[str, Any],
        workspace: Path,
    ) -> None:
        with self.db.connection() as conn:
            row = self._staged_revert_row(conn, session_id)
        if row is not None:
            self._commit_staged_revert(session_id, row, agent_config, workspace)

    @staticmethod
    def _clip_title(raw: str) -> str:
        title = " ".join(raw.strip().splitlines()[0].split())
        for prefix in ("标题：", "标题:", "Title:", "title:"):
            if title.startswith(prefix):
                title = title[len(prefix) :].strip()
        title = title.strip("\"'“”‘’`")
        return title[:40].rstrip()

    def _ensure_auto_title(
        self, session_id: str, agent_config: dict[str, Any], prompt: str
    ) -> None:
        session = self.agents.get_session_row(session_id)
        if str(session["title"]).strip():
            return
        title = ""
        try:
            provider_row, model_row = self._resolve_model_rows(agent_config)
            model = self.model_factory(agent_config, provider_row, model_row)
            response = model.invoke(
                [
                    HumanMessage(
                        content=(
                            "Summarize the user's request as a short conversation title of "
                            "no more than 20 tokens. Reply with only the title, without "
                            "quotes or explanation.\n\nUser request:\n"
                            f"{prompt[:2000]}"
                        )
                    )
                ]
            )
            text = getattr(response, "text", None)
            if not isinstance(text, str):
                raw_content = getattr(response, "content", "")
                text = raw_content if isinstance(raw_content, str) else str(raw_content)
            title = self._clip_title(text)
        except Exception as exc:
            logger.warning(
                "auto-title generation failed session=%s: %s: %s",
                session_id,
                type(exc).__name__,
                exc,
            )
            title = ""
        if not title:
            title = self._clip_title(prompt.replace("\n", " ")) or "新会话"
        agent_id = str(session["agent_id"])
        with self.db.connection() as conn:
            rows = conn.execute(
                "SELECT title FROM sessions WHERE agent_id=? AND id<>?",
                (agent_id, session_id),
            ).fetchall()
            existing = {
                " ".join(str(row["title"]).split()).casefold()
                for row in rows
                if str(row["title"]).strip()
            }
            candidate = title
            suffix = 2
            while candidate.casefold() in existing:
                candidate = f"{title} ({suffix})"
                suffix += 1
            conn.execute(
                "UPDATE sessions SET title=?, updated_at=? WHERE id=?",
                (candidate, _now(), session_id),
            )
            conn.commit()
        self._append_event(
            session_id,
            "session.updated",
            {"session_id": session_id, "title": candidate},
            None,
        )

    # -- execution ----------------------------------------------------------

    @staticmethod
    def _human_content(content: str, images: list[PromptImage]) -> str | list[dict[str, Any]]:
        if not images:
            return content
        blocks: list[dict[str, Any]] = []
        if content.strip():
            blocks.append({"type": "text", "text": content})
        for image in images:
            blocks.append(
                {
                    "type": "image",
                    "base64": image.base64_data,
                    "mime_type": image.mime_type,
                }
            )
        return blocks

    def run_prompt(
        self,
        session_id: str,
        content: str,
        images: list[PromptImage] | None = None,
    ) -> PromptOut:
        images = images or []
        session = self.agents.get_session_row(session_id)
        with self.db.connection() as conn:
            pending_interaction = conn.execute(
                "SELECT id FROM interactions WHERE session_id=? AND status='pending' LIMIT 1",
                (session_id,),
            ).fetchone()
        if pending_interaction is not None:
            raise ApiError(
                code="conflict.pending_interaction",
                message="当前会话有待处理的交互，请先完成审批或回答",
                status_code=409,
            )
        agent_id = str(session["agent_id"])
        agent_config = self.agents.read_agent_config(agent_id)
        if images:
            _provider_row, model_row = self._resolve_model_rows(agent_config)
            try:
                capabilities = json.loads(model_row["capabilities_json"] or "{}")
            except (TypeError, json.JSONDecodeError):
                capabilities = {}
            if not isinstance(capabilities, dict) or not capabilities.get("vision"):
                raise ApiError(
                    code="config.vision_unsupported",
                    message=(
                        "当前模型未启用视觉能力，无法识别图片。请在模型管理中开启该模型的"
                        "“视觉”能力，或切换支持视觉的模型。"
                    ),
                    status_code=400,
                )
        _workspace_id, workspace = self.agents.active_workspace(agent_id)
        workspace.mkdir(parents=True, exist_ok=True)
        self._commit_staged_revert_if_any(session_id, agent_config, workspace)

        run_id = f"run_{uuid.uuid4().hex[:16]}"
        now = _now()
        with self.db.connection() as conn:
            conn.execute(
                "INSERT INTO runs(id, session_id, agent_id, status, trigger, started_at) "
                "VALUES(?, ?, ?, 'running', 'user', ?)",
                (run_id, session_id, agent_id, now),
            )
            conn.execute(
                "UPDATE sessions SET status='running', updated_at=? WHERE id=?",
                (now, session_id),
            )
            conn.commit()
        logger.info("run.started session=%s run=%s agent=%s", session_id, run_id, agent_id)

        message_content: dict[str, Any] = {"type": "text", "text": content}
        if images:
            message_content["images"] = [
                {
                    "data_url": image.data_url,
                    "filename": image.filename,
                    "mime_type": image.mime_type,
                }
                for image in images
            ]
        user_message_id = self._append_message(session_id, "user", message_content, run_id)
        self._append_event(
            session_id,
            "message.user",
            {
                "message_id": user_message_id,
                "content": content,
                "image_count": len(images),
                "images": [
                    {"filename": image.filename, "mime_type": image.mime_type} for image in images
                ],
            },
            run_id,
        )
        self._append_event(session_id, "run.started", {"run_id": run_id}, run_id)
        self._ensure_auto_title(session_id, agent_config, content or "图片消息")

        cancel_event = threading.Event()
        with self._cancel_lock:
            self._cancel_events[session_id] = cancel_event
        graph: Any = None
        tracker: RunTracker | None = None
        try:
            if cancel_event.is_set():
                raise RunCancelled("Run cancelled by user")
            tracker = self._create_run_tracker(session_id, run_id, cancel_event)
            with self._cancel_lock:
                self._context_trackers[session_id] = tracker
            tracker.notify_activity("preparing", "准备中")
            graph, _provider_row, _model_row = self.build_agent(
                agent_config, workspace, cancel_event, tracker=tracker
            )
            self._repair_dangling_tool_calls(session_id, graph)
            result = graph.invoke(
                {
                    "messages": [
                        HumanMessage(
                            content=self._human_content(content, images),
                            id=user_message_id,
                        )
                    ]
                },
                config={"configurable": {"thread_id": session_id}},
            )
            if cancel_event.is_set():
                raise RunCancelled("Run cancelled by user")
        except RunCancelled:
            self._persist_tracker(tracker)
            self._cancel_run(session_id, run_id, graph, agent_config)
            return PromptOut(run_id=run_id, status="cancelled")
        except ApiError as exc:
            self._persist_tracker(tracker)
            self._fail_run(session_id, run_id, exc=exc, code=exc.code)
            raise
        except Exception as exc:
            self._persist_tracker(tracker)
            self._fail_run(session_id, run_id, exc=exc)
            if isinstance(exc, ValueError) and "checkpointer" in str(exc):
                raise ApiError(
                    code="agent.runtime_error",
                    message=str(exc),
                    status_code=500,
                ) from exc
            raise ApiError(
                code="agent.run_failed",
                message=f"Agent 执行失败: {type(exc).__name__}: {exc}",
                status_code=502,
            ) from exc
        finally:
            with self._cancel_lock:
                if self._cancel_events.get(session_id) is cancel_event:
                    del self._cancel_events[session_id]
                if tracker is not None and self._context_trackers.get(session_id) is tracker:
                    del self._context_trackers[session_id]

        return self._handle_graph_outcome(
            session_id, run_id, graph, result, agent_config, tracker=tracker
        )

    def resume_interaction(self, interaction_id: str, reply: InteractionReplyIn) -> PromptOut:
        with self.db.connection() as conn:
            row = conn.execute(
                "SELECT * FROM interactions WHERE id=?", (interaction_id,)
            ).fetchone()
        if row is None:
            raise ApiError(code="not_found", message="交互不存在", status_code=404)
        if row["status"] != "pending":
            raise ApiError(code="conflict", message="该交互已处理", status_code=409)
        request = self._normalize_interaction_request(json.loads(row["request_json"]))
        response = reply.model_dump()
        try:
            validate_interaction_response(request, response)
        except InteractionValidationError as exc:
            raise ApiError(
                code="validation",
                message=f"交互回答不合法: {exc}",
                status_code=422,
            ) from exc

        session_id = str(row["session_id"])
        run_id = str(row["run_id"]) if row["run_id"] else f"run_{uuid.uuid4().hex[:16]}"
        session = self.agents.get_session_row(session_id)
        agent_id = str(session["agent_id"])
        agent_config = self.agents.read_agent_config(agent_id)
        _workspace_id, workspace = self.agents.active_workspace(agent_id)
        workspace.mkdir(parents=True, exist_ok=True)

        now = _now()
        with self.db.connection() as conn:
            conn.execute(
                "UPDATE interactions SET response_json=?, status='resolved', resolved_at=? "
                "WHERE id=?",
                (json.dumps(response, ensure_ascii=False), now, interaction_id),
            )
            conn.execute("UPDATE runs SET status='running' WHERE id=?", (run_id,))
            conn.execute(
                "UPDATE sessions SET status='running', updated_at=? WHERE id=?",
                (now, session_id),
            )
            conn.commit()
        self._append_event(
            session_id,
            "interaction.resolved",
            {"interaction_id": interaction_id, "response": response},
            run_id,
        )

        cancel_event = threading.Event()
        with self._cancel_lock:
            self._cancel_events[session_id] = cancel_event
        graph: Any = None
        tracker: RunTracker | None = None
        try:
            if cancel_event.is_set():
                raise RunCancelled("Run cancelled by user")
            tracker = self._create_run_tracker(session_id, run_id, cancel_event)
            with self._cancel_lock:
                self._context_trackers[session_id] = tracker
            tracker.notify_activity("recovering", "恢复执行中")
            graph, _provider_row, _model_row = self.build_agent(
                agent_config, workspace, cancel_event, tracker=tracker
            )
            result = graph.invoke(
                resume_with_interaction(response),
                config={"configurable": {"thread_id": session_id}},
            )
            if cancel_event.is_set():
                raise RunCancelled("Run cancelled by user")
        except RunCancelled:
            self._persist_tracker(tracker)
            self._cancel_run(session_id, run_id, graph, agent_config)
            return PromptOut(run_id=run_id, status="cancelled")
        except ApiError as exc:
            self._persist_tracker(tracker)
            self._fail_run(session_id, run_id, exc=exc, code=exc.code)
            raise
        except Exception as exc:
            self._persist_tracker(tracker)
            self._fail_run(session_id, run_id, exc=exc)
            raise ApiError(
                code="agent.run_failed",
                message=f"Agent 恢复执行失败: {type(exc).__name__}: {exc}",
                status_code=502,
            ) from exc
        finally:
            with self._cancel_lock:
                if self._cancel_events.get(session_id) is cancel_event:
                    del self._cancel_events[session_id]
                if tracker is not None and self._context_trackers.get(session_id) is tracker:
                    del self._context_trackers[session_id]

        return self._handle_graph_outcome(
            session_id, run_id, graph, result, agent_config, tracker=tracker
        )

    def request_cancel(self, session_id: str) -> SessionInterruptOut:
        self.agents.get_session_row(session_id)
        with self._cancel_lock:
            cancel_event = self._cancel_events.get(session_id)
            if cancel_event is not None:
                cancel_event.set()
        if cancel_event is not None:
            with self.db.connection() as conn:
                row = conn.execute(
                    "SELECT id FROM runs WHERE session_id=? AND status='running' "
                    "ORDER BY rowid DESC LIMIT 1",
                    (session_id,),
                ).fetchone()
            return SessionInterruptOut(
                session_id=session_id,
                cancelled=True,
                run_id=str(row["id"]) if row is not None else None,
                message="已发送取消请求",
            )

        with self.db.connection() as conn:
            pending = conn.execute(
                "SELECT * FROM interactions WHERE session_id=? AND status='pending' "
                "ORDER BY rowid DESC",
                (session_id,),
            ).fetchall()
        if pending:
            now = _now()
            run_id = str(pending[0]["run_id"]) if pending[0]["run_id"] else None
            responses: list[tuple[str, dict[str, Any]]] = []
            with self.db.connection() as conn:
                for row in pending:
                    response = {
                        "version": 1,
                        "id": row["id"],
                        "cancelled": True,
                        "answers": {},
                    }
                    conn.execute(
                        "UPDATE interactions SET response_json=?, status='cancelled', "
                        "resolved_at=? WHERE id=?",
                        (json.dumps(response, ensure_ascii=False), now, row["id"]),
                    )
                    responses.append((str(row["id"]), response))
                if run_id:
                    conn.execute(
                        "UPDATE runs SET status='cancelled', finished_at=?, "
                        "error_code='run.cancelled', error_message='用户取消运行', "
                        "checkpoint_ref=? WHERE id=?",
                        (now, self._latest_checkpoint_id(session_id), run_id),
                    )
                    conn.execute(
                        "UPDATE tool_calls SET status='cancelled', finished_at=? "
                        "WHERE run_id=? AND status IN ('pending','awaiting_approval','running')",
                        (now, run_id),
                    )
                conn.execute(
                    "UPDATE sessions SET status='idle', updated_at=? WHERE id=?",
                    (now, session_id),
                )
                conn.commit()
            for interaction_id, response in responses:
                self._append_event(
                    session_id,
                    "interaction.cancelled",
                    {"interaction_id": interaction_id, "response": response},
                    run_id,
                )
            if run_id:
                self._append_event(
                    session_id,
                    "run.cancelled",
                    {"run_id": run_id, "status": "cancelled"},
                    run_id,
                )
            return SessionInterruptOut(
                session_id=session_id,
                cancelled=True,
                run_id=run_id,
                message="已取消等待中的审批",
            )
        return SessionInterruptOut(
            session_id=session_id,
            cancelled=False,
            message="当前会话没有运行中的任务",
        )

    def _cancel_run(
        self,
        session_id: str,
        run_id: str,
        graph: Any | None = None,
        agent_config: dict[str, Any] | None = None,
    ) -> None:
        if graph is not None and agent_config is not None:
            try:
                self._sync_tool_calls(session_id, run_id, graph, agent_config, None)
            except Exception as exc:
                logger.warning(
                    "tool call sync during cancellation failed session=%s run=%s: %s",
                    session_id,
                    run_id,
                    exc,
                )
        now = _now()
        checkpoint_ref = self._latest_checkpoint_id(session_id)
        with self.db.connection() as conn:
            conn.execute(
                "UPDATE runs SET status='cancelled', finished_at=?, "
                "error_code='run.cancelled', error_message='用户取消运行', "
                "checkpoint_ref=? WHERE id=?",
                (now, checkpoint_ref, run_id),
            )
            conn.execute(
                "UPDATE tool_calls SET status='cancelled', finished_at=? "
                "WHERE run_id=? AND status IN ('pending','awaiting_approval','running')",
                (now, run_id),
            )
            conn.execute(
                "UPDATE sessions SET status='idle', updated_at=? WHERE id=?",
                (now, session_id),
            )
            conn.commit()
        logger.info(
            "run.cancelled session=%s run=%s checkpoint=%s",
            session_id,
            run_id,
            checkpoint_ref,
        )
        self._append_event(
            session_id,
            "run.cancelled",
            {"run_id": run_id, "status": "cancelled"},
            run_id,
        )

    def _fail_run(
        self,
        session_id: str,
        run_id: str,
        *,
        exc: BaseException | None = None,
        code: str = "agent.run_failed",
    ) -> None:
        now = _now()
        error_message = f"{type(exc).__name__}: {exc}" if exc is not None else None
        checkpoint_ref = self._latest_checkpoint_id(session_id)
        with self.db.connection() as conn:
            conn.execute(
                "UPDATE runs SET status='failed', finished_at=?, error_code=?, "
                "error_message=?, checkpoint_ref=? WHERE id=?",
                (now, code, error_message, checkpoint_ref, run_id),
            )
            conn.execute(
                "UPDATE sessions SET status='error', updated_at=? WHERE id=?",
                (now, session_id),
            )
            conn.commit()
        logger.error(
            "run.failed session=%s run=%s code=%s error=%s checkpoint=%s",
            session_id,
            run_id,
            code,
            error_message,
            checkpoint_ref,
        )
        self._append_event(
            session_id,
            "run.failed",
            {
                "run_id": run_id,
                "status": "failed",
                "error_code": code,
                "error_message": error_message,
            },
            run_id,
        )
