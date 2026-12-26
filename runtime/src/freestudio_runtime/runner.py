"""Agent Runner: assemble freechain agents and execute session prompts."""

from __future__ import annotations

import json
import logging
import sqlite3
import uuid
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from freechain.agents import create_agent
from freechain.agents.middleware import (
    AskUserQuestionMiddleware,
    FilesystemFileSearchMiddleware,
    FilesystemMiddleware,
    InteractionValidationError,
    TodoListMiddleware,
    ToolPermissionPolicyMiddleware,
    resume_with_interaction,
    validate_interaction_response,
)
from freechain.chat_models import BaseChatModel, OpenAIChatModel
from freechain.messages import HumanMessage
from freechain.persistence import register_message_types
from freegraph.persistence import SqliteSaver

from .agents import AgentService
from .browser import make_browser_tools
from .config import StoragePaths
from .db import Database
from .errors import ApiError
from .providers import ProviderService
from .schemas import InteractionOut, InteractionReplyIn, PromptOut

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
        self.checkpointer = register_message_types(SqliteSaver(self._checkpoint_conn))
        self.model_factory: ModelFactory = self._default_model_factory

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

    def build_agent(self, agent_config: dict[str, Any], workspace: Path) -> tuple[Any, Any, Any]:
        provider_row, model_row = self._resolve_model_rows(agent_config)
        model = self.model_factory(agent_config, provider_row, model_row)

        permission = agent_config.get("tool_permission", {})
        risk_levels = dict(permission.get("risk_levels", {}))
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
        middleware: list[Any] = [
            TodoListMiddleware(),
            FilesystemFileSearchMiddleware(root_path=str(workspace)),
            FilesystemMiddleware(str(workspace)),
            ToolPermissionPolicyMiddleware(
                mode=permission.get("mode", "strict"),
                risk_levels=risk_levels,
                default_risk=permission.get("default_risk", "high"),
                remember_choices=bool(permission.get("remember_choices", True)),
            ),
            AskUserQuestionMiddleware(),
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
        self, session_id: str, role: str, content: dict[str, Any], run_id: str | None
    ) -> str:
        message_id = f"msg_{uuid.uuid4().hex[:16]}"
        now = _now()
        with self.db.connection() as conn:
            seq = self._next_seq(conn, "messages", session_id)
            conn.execute(
                "INSERT INTO messages("
                "id, session_id, run_id, role, content_json, status, created_at, seq) "
                "VALUES(?, ?, ?, ?, ?, 'completed', ?, ?)",
                (
                    message_id,
                    session_id,
                    run_id,
                    role,
                    json.dumps(content, ensure_ascii=False),
                    now,
                    seq,
                ),
            )
            conn.commit()
        return message_id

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
    def _interaction_out(row: Any) -> InteractionOut:
        response_raw = row["response_json"]
        return InteractionOut(
            id=row["id"],
            session_id=row["session_id"],
            run_id=row["run_id"],
            tool_call_id=row["tool_call_id"],
            kind=row["kind"],
            status=row["status"],
            request=json.loads(row["request_json"]),
            response=json.loads(response_raw) if response_raw else None,
            created_at=row["created_at"],
            resolved_at=row["resolved_at"],
        )

    def list_interactions(self, session_id: str, status: str | None = None) -> list[InteractionOut]:
        self.agents.get_session_row(session_id)
        with self.db.connection() as conn:
            if status:
                rows = conn.execute(
                    "SELECT * FROM interactions WHERE session_id=? AND status=? "
                    "ORDER BY created_at, id",
                    (session_id, status),
                ).fetchall()
            else:
                rows = conn.execute(
                    "SELECT * FROM interactions WHERE session_id=? ORDER BY created_at, id",
                    (session_id,),
                ).fetchall()
        return [self._interaction_out(row) for row in rows]

    def _save_interaction(
        self, session_id: str, run_id: str, payload: dict[str, Any]
    ) -> InteractionOut:
        interaction_id = str(payload.get("id") or f"int_{uuid.uuid4().hex[:16]}")
        kind = str(payload.get("kind") or "tool_approval")
        metadata = payload.get("metadata") if isinstance(payload.get("metadata"), dict) else {}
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
        self, session_id: str, run_id: str, graph: Any, result: Any
    ) -> PromptOut:
        payload = self._pending_interrupt_payload(graph, session_id)
        checkpoint_ref = self._latest_checkpoint_id(session_id)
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
        assistant_message_id = self._append_message(
            session_id, "assistant", {"type": "text", "text": reply_text}, run_id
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

    def run_prompt(self, session_id: str, content: str) -> PromptOut:
        session = self.agents.get_session_row(session_id)
        agent_id = str(session["agent_id"])
        agent_config = self.agents.read_agent_config(agent_id)
        _workspace_id, workspace = self.agents.active_workspace(agent_id)
        workspace.mkdir(parents=True, exist_ok=True)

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

        user_message_id = self._append_message(
            session_id, "user", {"type": "text", "text": content}, run_id
        )
        self._append_event(
            session_id,
            "message.user",
            {"message_id": user_message_id, "content": content},
            run_id,
        )
        self._append_event(session_id, "run.started", {"run_id": run_id}, run_id)
        self._ensure_auto_title(session_id, agent_config, content)

        try:
            graph, _provider_row, _model_row = self.build_agent(agent_config, workspace)
            result = graph.invoke(
                {"messages": [HumanMessage(content=content)]},
                config={"configurable": {"thread_id": session_id}},
            )
        except ApiError as exc:
            self._fail_run(session_id, run_id, exc=exc, code=exc.code)
            raise
        except Exception as exc:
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

        return self._handle_graph_outcome(session_id, run_id, graph, result)

    def resume_interaction(self, interaction_id: str, reply: InteractionReplyIn) -> PromptOut:
        with self.db.connection() as conn:
            row = conn.execute(
                "SELECT * FROM interactions WHERE id=?", (interaction_id,)
            ).fetchone()
        if row is None:
            raise ApiError(code="not_found", message="交互不存在", status_code=404)
        if row["status"] != "pending":
            raise ApiError(code="conflict", message="该交互已处理", status_code=409)
        request = json.loads(row["request_json"])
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

        try:
            graph, _provider_row, _model_row = self.build_agent(agent_config, workspace)
            result = graph.invoke(
                resume_with_interaction(response),
                config={"configurable": {"thread_id": session_id}},
            )
        except ApiError as exc:
            self._fail_run(session_id, run_id, exc=exc, code=exc.code)
            raise
        except Exception as exc:
            self._fail_run(session_id, run_id, exc=exc)
            raise ApiError(
                code="agent.run_failed",
                message=f"Agent 恢复执行失败: {type(exc).__name__}: {exc}",
                status_code=502,
            ) from exc

        return self._handle_graph_outcome(session_id, run_id, graph, result)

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
