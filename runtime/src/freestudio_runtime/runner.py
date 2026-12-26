"""Agent Runner: assemble freechain agents and execute session prompts."""

from __future__ import annotations

import json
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
    TodoListMiddleware,
    ToolPermissionPolicyMiddleware,
)
from freechain.chat_models import BaseChatModel, OpenAIChatModel
from freechain.messages import HumanMessage
from freechain.persistence import register_message_types
from freegraph.persistence import SqliteSaver

from .agents import AgentService
from .config import StoragePaths
from .db import Database
from .errors import ApiError
from .providers import ProviderService
from .schemas import PromptOut

ModelFactory = Callable[[dict[str, Any], Any, Any], BaseChatModel]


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
                message="未找到可用模型，请先在设置中配置 Provider 与模型",
                status_code=400,
            )
        provider_row = self.providers.get_provider_row(model_row["provider_id"])
        if not provider_row["enabled"]:
            raise ApiError(
                code="config.provider_disabled",
                message="模型所属 Provider 已被禁用",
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
        graph = create_agent(
            model,
            [],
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

        try:
            graph, _provider_row, _model_row = self.build_agent(agent_config, workspace)
            result = graph.invoke(
                {"messages": [HumanMessage(content=content)]},
                config={"configurable": {"thread_id": session_id}},
            )
            messages = result.get("messages", [])
            final_message = messages[-1] if messages else None
            if final_message is None:
                raise RuntimeError("Agent returned no messages")
            reply_text = getattr(final_message, "text", None)
            if not isinstance(reply_text, str):
                raw_content = getattr(final_message, "content", "")
                reply_text = raw_content if isinstance(raw_content, str) else str(raw_content)
        except ApiError:
            self._fail_run(session_id, run_id)
            raise
        except Exception as exc:
            self._fail_run(session_id, run_id)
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

        assistant_message_id = self._append_message(
            session_id, "assistant", {"type": "text", "text": reply_text}, run_id
        )
        finished = _now()
        with self.db.connection() as conn:
            conn.execute(
                "UPDATE runs SET status='completed', finished_at=? WHERE id=?",
                (finished, run_id),
            )
            conn.execute(
                "UPDATE sessions SET status='idle', updated_at=? WHERE id=?",
                (finished, session_id),
            )
            conn.commit()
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
            run_id=run_id, assistant_message_id=assistant_message_id, content=reply_text
        )

    def _fail_run(self, session_id: str, run_id: str) -> None:
        now = _now()
        with self.db.connection() as conn:
            conn.execute(
                "UPDATE runs SET status='failed', finished_at=?, error_code='agent.run_failed' "
                "WHERE id=?",
                (now, run_id),
            )
            conn.execute(
                "UPDATE sessions SET status='error', updated_at=? WHERE id=?",
                (now, session_id),
            )
            conn.commit()
        self._append_event(session_id, "run.failed", {"run_id": run_id, "status": "failed"}, run_id)
