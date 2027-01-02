"""Agent Runner: assemble freechain agents and execute session prompts."""

from __future__ import annotations

import base64
import json
import logging
import os
import re
import sqlite3
import threading
import time
import uuid
from collections.abc import Callable, Mapping
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from freechain.agents import DefaultGoalReviewer, create_agent
from freechain.agents.middleware import (
    AgentMiddleware,
    InteractionValidationError,
    SummarizationMiddleware,
    TodoListMiddleware,
    count_tokens_approximately,
    resume_with_interaction,
    validate_interaction_response,
)
from freechain.chat_models import BaseChatModel, ModelProfile, OpenAIChatModel
from freechain.chat_models.errors import (
    ModelConnectionError,
    ModelError,
    ModelRateLimitError,
    ModelServerError,
    ModelTimeoutError,
    ModelUnknownError,
)
from freechain.messages import AIMessage, HumanMessage, ToolMessage
from freechain.persistence import register_message_types
from freechain.tools import ToolException
from freegraph.contracts import GraphInterrupt, ParentCommand, RemoveMessage
from freegraph.persistence import SqliteSaver, TypeCodec

from .agents import AgentService
from .browser import (
    BROWSER_TOOL_GUIDANCE,
    BrowserBridgeConfig,
    BrowserExtensionService,
    make_browser_tools,
)
from .cancellation import CancellationMiddleware, RunCancelled
from .commands import (
    MAX_EXPANDED_PROMPT_CHARS,
    find_workspace_command,
    render_command_prompt,
    scan_workspace_commands,
)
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
from .electron_host import ElectronBrowserHost
from .errors import ApiError
from .extensions import build_custom_tools, build_mcp_tools, build_skills_middleware
from .file_tools import (
    FreestudioFileSearchMiddleware,
    FreestudioFilesystemMiddleware,
    filesystem_middleware_config,
)
from .instructions import (
    ProjectInstructionsMiddleware,
    global_instructions_path,
    parse_instructions_config,
)
from .permissions import (
    AuditingPermissionPolicyMiddleware,
    FreePermissionPolicyMiddleware,
    build_analyzers,
    permission_config_from_agent,
    permission_rules_for_freechain,
    persist_saved_rules_callback,
)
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
from .step_snapshots import StepSnapshotManager, StepSnapshotMiddleware
from .subagents import (
    GENERAL_SYSTEM_PROMPT,
    SubagentDefinition,
    SubagentToolMiddleware,
    ToolAllowlistMiddleware,
    background_launch_result,
    render_background_result,
    resolve_subagent_definitions,
    subagent_depth_limit,
    subagent_max_concurrent,
)
from .web_tools import WebSettingsService, make_web_tools
from .workspace_snapshots import capture_git_snapshot, restore_git_snapshot
from .worktrees import WorktreeService, make_worktree_tools

ModelFactory = Callable[[dict[str, Any], Any, Any], BaseChatModel]

logger = logging.getLogger("freestudio.runtime.runner")

_PROMPT_VARIABLE_RE = re.compile(r"{{\s*([A-Za-z_][A-Za-z0-9_]*)\s*}}")
_FALLBACK_ELIGIBLE_ERRORS = (
    ModelRateLimitError,
    ModelTimeoutError,
    ModelConnectionError,
    ModelServerError,
    ModelUnknownError,
)


def render_system_prompt(template: str, variables: dict[str, str]) -> str:
    """Render ``{{variable}}`` placeholders in a system prompt."""

    def replace(match: re.Match[str]) -> str:
        key = match.group(1)
        return variables.get(key, match.group(0))

    return _PROMPT_VARIABLE_RE.sub(replace, template)


def _should_fallback_model(exc: Exception) -> bool:
    return isinstance(exc, _FALLBACK_ELIGIBLE_ERRORS)


def _model_api_error(exc: ModelError) -> ApiError:
    status_code = exc.status_code if isinstance(exc.status_code, int) else 502
    retryable = status_code in {408, 429, 502, 503, 504} or isinstance(
        exc, (ModelRateLimitError, ModelTimeoutError, ModelConnectionError, ModelServerError)
    )
    return ApiError(
        code="agent.run_failed",
        message=f"Agent 执行失败: {type(exc).__name__}: {exc}",
        status_code=status_code,
        retryable=retryable,
    )


class FallbackModelMiddleware(AgentMiddleware):
    """Try configured fallback models in order and report attempts."""

    def __init__(
        self,
        models: list[BaseChatModel],
        *,
        on_fallback: Callable[[int, BaseChatModel, Exception], None] | None = None,
    ) -> None:
        if not models:
            raise ValueError("FallbackModelMiddleware requires at least one fallback model")
        self.models = models
        self.on_fallback = on_fallback

    def _notify(self, index: int, model: BaseChatModel, exc: Exception) -> None:
        if self.on_fallback is not None:
            try:
                self.on_fallback(index, model, exc)
            except Exception:
                pass

    def wrap_model_call(self, request: Any, handler: Any) -> Any:
        last_exc: Exception
        try:
            return handler(request)
        except (GraphInterrupt, ParentCommand):
            raise
        except Exception as exc:
            if not _should_fallback_model(exc):
                raise
            last_exc = exc
        for index, fallback_model in enumerate(self.models):
            self._notify(index, fallback_model, last_exc)
            try:
                return handler(request.override(model=fallback_model))
            except (GraphInterrupt, ParentCommand):
                raise
            except Exception as exc:
                if not _should_fallback_model(exc):
                    raise
                last_exc = exc
        raise last_exc

    async def awrap_model_call(self, request: Any, handler: Any) -> Any:
        last_exc: Exception
        try:
            return await handler(request)
        except (GraphInterrupt, ParentCommand):
            raise
        except Exception as exc:
            if not _should_fallback_model(exc):
                raise
            last_exc = exc
        for index, fallback_model in enumerate(self.models):
            self._notify(index, fallback_model, last_exc)
            try:
                return await handler(request.override(model=fallback_model))
            except (GraphInterrupt, ParentCommand):
                raise
            except Exception as exc:
                if not _should_fallback_model(exc):
                    raise
                last_exc = exc
        raise last_exc


class SessionInboxMiddleware(AgentMiddleware):
    """Inject steering user messages before the next model call."""

    def __init__(self, pop_messages: Callable[[], list[HumanMessage]]) -> None:
        self.pop_messages = pop_messages

    def before_model(self, state: Any, runtime: Any) -> dict[str, Any] | None:
        del state, runtime
        messages = self.pop_messages()
        if not messages:
            return None
        return {"messages": messages}


def _now() -> str:
    return datetime.now(UTC).isoformat()


class LiveToolCallMiddleware(AgentMiddleware):
    """Persist and emit live tool lifecycle events while the graph is running.

    The regular final ``_sync_tool_calls`` pass only runs after ``graph.invoke``
    returns, which makes tool cards appear all at once at the end of a long run.
    This inner middleware (placed after the permission middleware) records a
    running tool call immediately before execution and its result immediately
    after, so SSE clients receive incremental timeline updates.
    """

    def __init__(
        self,
        *,
        on_start: Callable[[dict[str, Any]], None],
        on_finish: Callable[[dict[str, Any], Any], None],
    ) -> None:
        self._on_start = on_start
        self._on_finish = on_finish

    @staticmethod
    def _tool_call(request: Any) -> dict[str, Any] | None:
        raw = getattr(request, "tool_call", None)
        if isinstance(raw, Mapping):
            return dict(raw)
        return None

    def wrap_tool_call(self, request: Any, handler: Callable[[Any], Any]) -> Any:
        tool_call = self._tool_call(request)
        if tool_call is not None:
            try:
                self._on_start(tool_call)
            except Exception as exc:  # live observability must not block tools
                logger.warning("live tool start failed: %s", type(exc).__name__)
        result = handler(request)
        if tool_call is not None:
            try:
                self._on_finish(tool_call, result)
            except Exception as exc:
                logger.warning("live tool finish failed: %s", type(exc).__name__)
        return result

    async def awrap_tool_call(self, request: Any, handler: Callable[[Any], Any]) -> Any:
        tool_call = self._tool_call(request)
        if tool_call is not None:
            try:
                self._on_start(tool_call)
            except Exception as exc:
                logger.warning("live tool start failed: %s", type(exc).__name__)
        result = await handler(request)
        if tool_call is not None:
            try:
                self._on_finish(tool_call, result)
            except Exception as exc:
                logger.warning("live tool finish failed: %s", type(exc).__name__)
        return result


class AgentRunner:
    def __init__(
        self,
        db: Database,
        paths: StoragePaths,
        agents: AgentService,
        providers: ProviderService,
        *,
        browser_extensions: BrowserExtensionService | None = None,
        electron_host: ElectronBrowserHost | None = None,
        browser_bridge_config: BrowserBridgeConfig | None = None,
        web_settings: WebSettingsService | None = None,
        worktrees: WorktreeService | None = None,
        snapshots: StepSnapshotManager | None = None,
    ) -> None:
        self.db = db
        self.paths = paths
        self.agents = agents
        self.providers = providers
        self.browser_extensions = browser_extensions
        self.electron_host = electron_host
        self.browser_bridge_config = browser_bridge_config
        self.web_settings = web_settings
        self.worktrees = worktrees
        self.snapshots = snapshots or StepSnapshotManager(db, paths)
        self._checkpoint_conn: sqlite3.Connection | None = None
        self._connect_checkpointer()
        self.model_factory: ModelFactory = self._default_model_factory
        self._cancel_lock = threading.Lock()
        self._cancel_events: dict[str, threading.Event] = {}
        self._context_trackers: dict[str, RunTracker] = {}
        self._session_locks_guard = threading.Lock()
        self._session_locks: dict[str, threading.RLock] = {}
        self._subagent_lock = threading.RLock()
        self._permission_decisions: dict[tuple[str, str], dict[str, dict[str, Any]]] = {}
        self._child_workers: set[str] = set()
        self._wake_workers: set[str] = set()
        self._suppress_reports: set[str] = set()
        self._main_workers: set[str] = set()
        self._main_worker_lock = threading.RLock()
        self._extension_closers: dict[tuple[str, str], list[Any]] = {}
        self._run_tool_sources: dict[tuple[str, str], dict[str, str]] = {}
        try:
            max_concurrent = int(os.environ.get("FREESTUDIO_MAX_CONCURRENT_RUNS", "4"))
        except ValueError:
            max_concurrent = 4
        self._run_slots = threading.BoundedSemaphore(max(1, max_concurrent))
        self._worker_threads: set[threading.Thread] = set()
        self._worker_thread_lock = threading.Lock()

    def _connect_checkpointer(self) -> None:
        self._checkpoint_conn = sqlite3.connect(str(self.db.path), check_same_thread=False)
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

    def close_checkpoint_connection(self) -> None:
        conn = self._checkpoint_conn
        self._checkpoint_conn = None
        if conn is not None:
            conn.close()

    def reopen_checkpoint_connection(self) -> None:
        if self._checkpoint_conn is None:
            self._connect_checkpointer()

    def _start_tracked_thread(self, thread: threading.Thread) -> None:
        with self._worker_thread_lock:
            self._worker_threads.add(thread)
        thread.start()

    def close(self) -> None:
        for closers in list(self._extension_closers.values()):
            for close in closers:
                try:
                    close()
                except Exception:
                    pass
        self._extension_closers.clear()
        deadline = time.monotonic() + 5.0
        while True:
            with self._worker_thread_lock:
                threads = list(self._worker_threads)
            alive = [thread for thread in threads if thread.is_alive()]
            if not alive:
                break
            if time.monotonic() >= deadline:
                break
            for thread in alive:
                thread.join(timeout=0.2)
        self.close_checkpoint_connection()

    def _session_lock(self, session_id: str) -> threading.RLock:
        with self._session_locks_guard:
            lock = self._session_locks.get(session_id)
            if lock is None:
                lock = threading.RLock()
                self._session_locks[session_id] = lock
            return lock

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
        headers = self.providers.request_headers(provider_row)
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
        try:
            capabilities = json.loads(model_row["capabilities_json"] or "{}")
        except (TypeError, json.JSONDecodeError):
            capabilities = {}
        if not isinstance(capabilities, dict):
            capabilities = {}
        supports_tools = capabilities.get("tool_calling", True) is not False
        supports_streaming = capabilities.get("streaming", True) is not False
        supports_vision = bool(capabilities.get("vision", False))
        supports_reasoning = bool(capabilities.get("reasoning", False))
        profile = ModelProfile(
            provider=str(provider_row["name"]),
            model_name=str(model_row["model_id"]),
            context_window=int(model_row["context_length"]),
            max_output_tokens=(int(model_row["max_output"]) if model_row["max_output"] else None),
            supports_tools=supports_tools,
            supports_streaming=supports_streaming,
            supports_vision=supports_vision,
            supports_reasoning=supports_reasoning,
            structured_output_methods=("tool_calling",) if supports_tools else (),
        )
        return OpenAIChatModel(
            model=str(model_row["model_id"]),
            api_key=api_key,
            base_url=str(provider_row["base_url"]),
            headers=headers,
            profile=profile,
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

    @staticmethod
    def _session_value(session_row: Any, key: str, default: Any = None) -> Any:
        try:
            keys = session_row.keys()
        except AttributeError:
            return session_row.get(key, default) if isinstance(session_row, dict) else default
        if key in keys:
            return session_row[key]
        return default

    def _model_pk_enabled(self, model_pk: str) -> bool:
        with self.db.connection() as conn:
            row = conn.execute(
                "SELECT m.id FROM models m JOIN provider_configs p ON p.id=m.provider_id "
                "WHERE m.id=? AND m.enabled=1 AND p.enabled=1",
                (model_pk,),
            ).fetchone()
        return row is not None

    def _resolve_model_reference(self, raw: str) -> str | None:
        value = raw.strip()
        if not value:
            return None
        if self._model_pk_enabled(value):
            return value
        reference = value.split("#", 1)[0].strip()
        with self.db.connection() as conn:
            rows = conn.execute(
                "SELECT m.id, m.model_id, p.name AS provider_name, p.id AS provider_id "
                "FROM models m JOIN provider_configs p ON p.id=m.provider_id "
                "WHERE m.enabled=1 AND p.enabled=1"
            ).fetchall()
        if "/" in reference:
            provider, model_id = reference.split("/", 1)
            provider_key = provider.strip().casefold()
            model_key = model_id.strip().casefold()
            matches = [
                str(row["id"])
                for row in rows
                if model_key == str(row["model_id"]).casefold()
                and provider_key
                in (
                    str(row["provider_name"]).casefold(),
                    str(row["provider_id"]).casefold(),
                )
            ]
            if len(matches) == 1:
                return matches[0]
        model_matches = [
            str(row["id"])
            for row in rows
            if reference.casefold() == str(row["model_id"]).casefold()
        ]
        if len(model_matches) == 1:
            return model_matches[0]
        return None

    def _effective_agent_config(self, session_row: Any) -> dict[str, Any]:
        """Return agent config with per-session subagent and model overrides."""
        agent_id = str(session_row["agent_id"])
        config = dict(self.agents.read_agent_config(agent_id))
        subagent_type = self._session_value(session_row, "subagent_type")
        session_model_pk = self._session_value(session_row, "model_pk")
        if isinstance(subagent_type, str) and subagent_type:
            definitions = resolve_subagent_definitions(
                config, self.agents.agent_dir(agent_id) / "subagents"
            )
            definition = definitions.get(subagent_type)
            if definition is None:
                definition = SubagentDefinition(
                    id=subagent_type,
                    description=subagent_type,
                    system_prompt=GENERAL_SYSTEM_PROMPT,
                    can_delegate=False,
                )
            config["active_subagent_type"] = definition.id
            config["subagent_type"] = definition.id
            config["system_prompt"] = (
                "You are a subagent spawned by another session. "
                f"Subagent type: {definition.id}.\n\n"
                f"{definition.system_prompt}"
            )
            config["_allowed_tools"] = (
                list(definition.tools) if definition.tools is not None else None
            )
            config["_can_delegate"] = bool(definition.can_delegate)
            # Subagents inherit the parent session's permission preset and rules;
            # they never have an independent permission mode (clause 103).
            model_pk = session_model_pk or definition.model_pk
        else:
            model_pk = session_model_pk
        if isinstance(model_pk, str) and model_pk and self._model_pk_enabled(model_pk):
            config["model_pk"] = model_pk
            config["default_model_pk"] = model_pk
            selected = config.get("model_pks")
            selected_list = [str(item) for item in selected] if isinstance(selected, list) else []
            if model_pk not in selected_list:
                config["model_pks"] = [model_pk, *selected_list]
        return config

    def _resolve_fallback_models(
        self, agent_config: dict[str, Any], primary_model_pk: str
    ) -> list[tuple[BaseChatModel, dict[str, Any]]]:
        raw = agent_config.get("fallback_model_pks")
        if not isinstance(raw, list):
            return []
        local_only = bool(agent_config.get("local_only", False))
        raw_consent = agent_config.get("remote_consent_providers")
        consent = {str(item) for item in raw_consent} if isinstance(raw_consent, list) else set()
        result: list[tuple[BaseChatModel, dict[str, Any]]] = []
        seen: set[str] = {primary_model_pk}
        for raw_pk in raw:
            if not isinstance(raw_pk, str) or not raw_pk or raw_pk in seen:
                continue
            seen.add(raw_pk)
            with self.db.connection() as conn:
                model_row = conn.execute(
                    "SELECT * FROM models WHERE id=? AND enabled=1", (raw_pk,)
                ).fetchone()
            if model_row is None:
                continue
            try:
                provider_row = self.providers.get_provider_row(model_row["provider_id"])
            except ApiError:
                continue
            if not provider_row["enabled"]:
                continue
            is_local = bool(provider_row["is_local"])
            if not is_local and local_only:
                continue
            if not is_local and str(provider_row["id"]) not in consent:
                continue
            try:
                fallback_model = self.model_factory(agent_config, provider_row, model_row)
            except Exception as exc:
                logger.warning(
                    "fallback model init failed model_pk=%s error=%s", raw_pk, type(exc).__name__
                )
                continue
            result.append(
                (
                    fallback_model,
                    {
                        "model_pk": str(model_row["id"]),
                        "model_id": str(model_row["model_id"]),
                        "display_name": str(model_row["display_name"]),
                        "provider_id": str(provider_row["id"]),
                        "provider_name": str(provider_row["name"]),
                        "is_local": is_local,
                    },
                )
            )
        return result

    def _record_capability_degraded(
        self, session_id: str | None, run_id: str | None, warnings: list[str]
    ) -> None:
        if not session_id or not run_id or not warnings:
            return
        text = "；".join(warnings)
        with self.db.connection() as conn:
            rows = conn.execute(
                "SELECT content_json FROM messages WHERE session_id=? AND run_id=? "
                "AND role='notice'",
                (session_id, run_id),
            ).fetchall()
        for row in rows:
            try:
                content = json.loads(row["content_json"])
            except (TypeError, json.JSONDecodeError):
                continue
            if (
                isinstance(content, dict)
                and content.get("notice_kind") == "capability_degraded"
                and str(content.get("text") or "") == text
            ):
                return
        self._append_message(
            session_id,
            "notice",
            {
                "type": "notice",
                "text": text,
                "notice_kind": "capability_degraded",
            },
            run_id,
        )
        self._append_event(
            session_id,
            "model.capability_degraded",
            {"warnings": warnings},
            run_id,
        )

    def _record_extension_error(
        self, session_id: str | None, run_id: str | None, messages: list[str]
    ) -> None:
        if not messages:
            return
        for message in messages:
            logger.warning(
                "tool.extension_error session=%s run=%s message=%s",
                session_id,
                run_id,
                message,
            )
        if not session_id or not run_id:
            return
        text = "；".join(messages)
        with self.db.connection() as conn:
            rows = conn.execute(
                "SELECT content_json FROM messages WHERE session_id=? AND run_id=? "
                "AND role='notice'",
                (session_id, run_id),
            ).fetchall()
        for row in rows:
            try:
                content = json.loads(row["content_json"])
            except (TypeError, json.JSONDecodeError):
                continue
            if (
                isinstance(content, dict)
                and content.get("notice_kind") == "tool_extension_error"
                and str(content.get("text") or "") == text
            ):
                return
        self._append_message(
            session_id,
            "notice",
            {
                "type": "notice",
                "text": text,
                "notice_kind": "tool_extension_error",
            },
            run_id,
        )
        self._append_event(
            session_id,
            "tool.extension_error",
            {"messages": messages},
            run_id,
        )

    def build_agent(
        self,
        agent_config: dict[str, Any],
        workspace: Path,
        cancel_event: threading.Event | None = None,
        tracker: RunTracker | None = None,
        session_id: str | None = None,
        run_id: str | None = None,
    ) -> tuple[Any, Any, Any]:
        provider_row, model_row = self._resolve_model_rows(agent_config)
        model = self.model_factory(agent_config, provider_row, model_row)
        try:
            capabilities = json.loads(model_row["capabilities_json"] or "{}")
        except (TypeError, json.JSONDecodeError):
            capabilities = {}
        if not isinstance(capabilities, dict):
            capabilities = {}
        tool_calling_enabled = capabilities.get("tool_calling", True) is not False
        streaming_enabled = capabilities.get("streaming", True) is not False
        vision_enabled = bool(capabilities.get("vision", False))
        capability_warnings: list[str] = []
        if not tool_calling_enabled:
            capability_warnings.append(
                "当前模型未声明工具调用能力，已降级为纯文本对话；本次运行不会绑定任何工具。"
            )
        if not streaming_enabled:
            capability_warnings.append("当前模型未声明流式输出能力，已降级为非流式模式。")
        self._record_capability_degraded(session_id, run_id, capability_warnings)

        rules, guardrails = permission_rules_for_freechain(agent_config)
        permission_preset = permission_config_from_agent(agent_config)["preset"]
        agent_id = str(agent_config.get("id") or "")
        if agent_id:
            self.agents.validate_agent_tools_ready(agent_id)
        decisions: dict[str, dict[str, Any]] = {}
        if session_id is not None and run_id is not None:
            self._permission_decisions[(session_id, run_id)] = decisions

        def on_permission_decision(payload: dict[str, Any]) -> None:
            call_id = payload.get("tool_call_id")
            if isinstance(call_id, str) and call_id:
                decisions[call_id] = payload
            if session_id is not None and run_id is not None:
                self._append_event(session_id, "tool_permission.decision", payload, run_id)

        base_middleware: list[Any] = []
        can_delegate = bool(agent_config.get("_can_delegate", True))
        format_command, format_timeout = filesystem_middleware_config(agent_config)
        if tool_calling_enabled:
            shell_middleware = WorkspaceShellToolMiddleware(
                workspace,
                output_dir=self.paths.tmp / "tool-output",
                background_state_dir=(
                    self.paths.tmp / "background-commands" / session_id if session_id else None
                ),
                session_id=session_id,
            )
            if session_id is not None:
                stale_commands = shell_middleware.reconcile_stale_background_commands()
                if stale_commands:
                    summary = "；".join(
                        str(item.get("command") or item.get("command_id") or "?")
                        for item in stale_commands[:5]
                    )
                    notice_text = (
                        f"检测到 {len(stale_commands)} 个上次运行遗留的后台命令"
                        f"已在 runtime 重启时中断：{summary}。"
                        "后台命令不会自动恢复，请确认后重新执行。"
                    )
                    self._append_message(
                        session_id,
                        "notice",
                        {
                            "type": "notice",
                            "notice_kind": "background_interrupted",
                            "text": notice_text,
                            "commands": stale_commands,
                        },
                        run_id,
                    )
                    self._append_event(
                        session_id,
                        "background.interrupted",
                        {"commands": stale_commands},
                        run_id,
                    )
            base_middleware.extend(
                [
                    TodoListMiddleware(),
                    ProjectInstructionsMiddleware(
                        workspace,
                        global_paths=[
                            global_instructions_path(self.paths),
                            Path.home() / ".config" / "freestudio" / "AGENTS.md",
                        ],
                        instructions=parse_instructions_config(agent_config.get("instructions")),
                    ),
                    FreestudioFileSearchMiddleware(root_path=str(workspace)),
                    FreestudioFilesystemMiddleware(
                        str(workspace),
                        vision_enabled=vision_enabled,
                        format_command=format_command,
                        format_timeout=format_timeout,
                    ),
                    shell_middleware,
                    (
                        FreePermissionPolicyMiddleware(
                            rules=rules,
                            guardrails=guardrails,
                            default_effect="ask",
                            analyzers=build_analyzers(workspace),
                            allow_always=False,
                            on_decision=on_permission_decision,
                        )
                        if permission_preset == "free"
                        else AuditingPermissionPolicyMiddleware(
                            rules=rules,
                            guardrails=guardrails,
                            default_effect="ask",
                            analyzers=build_analyzers(workspace),
                            allow_always=True,
                            on_save_rules=persist_saved_rules_callback(self.agents, agent_id),
                            on_decision=on_permission_decision,
                        )
                    ),
                    FreestudioAskUserQuestionMiddleware(),
                    LiveToolCallMiddleware(
                        on_start=lambda tool_call: self._record_live_tool_start(
                            session_id, run_id, tool_call
                        ),
                        on_finish=lambda tool_call, result: self._record_live_tool_finish(
                            session_id, run_id, tool_call, result
                        ),
                    ),
                ]
            )
            if session_id is not None:

                def _on_snapshot(snapshot: dict[str, Any]) -> None:
                    if run_id is not None:
                        self._append_event(session_id, "snapshot.created", snapshot, run_id)

                base_middleware.append(
                    StepSnapshotMiddleware(
                        self.snapshots,
                        session_id,
                        workspace,
                        run_id=run_id,
                        on_snapshot=_on_snapshot,
                    )
                )
            if agent_id:
                skills_middleware, _records = build_skills_middleware(
                    self.agents.skills_dir(agent_id), agent_config
                )
                if skills_middleware is not None:
                    base_middleware.append(skills_middleware)
            if session_id is not None and can_delegate:
                definitions = (
                    resolve_subagent_definitions(
                        agent_config, self.agents.agent_dir(agent_id) / "subagents"
                    )
                    if agent_id
                    else resolve_subagent_definitions(agent_config)
                )
                parent_model_pk = str(model_row["id"])

                def spawn_callback(**kwargs: Any) -> dict[str, Any]:
                    child_session_id = kwargs.pop("session_id", None)
                    return self.spawn_subagent(
                        parent_session_id=session_id,
                        parent_run_id=run_id,
                        parent_agent_config=agent_config,
                        parent_model_pk=parent_model_pk,
                        child_session_id=child_session_id,
                        **kwargs,
                    )

                base_middleware.append(
                    SubagentToolMiddleware(definitions=definitions, spawn=spawn_callback)
                )
        session_title = ""
        if session_id is not None:
            with self.db.connection() as conn:
                session_row = conn.execute(
                    "SELECT title FROM sessions WHERE id=?", (session_id,)
                ).fetchone()
            if session_row is not None:
                session_title = str(session_row["title"] or "")
        now = datetime.now(UTC)
        system_prompt = render_system_prompt(
            str(agent_config.get("system_prompt", "")),
            {
                "agent_name": str(agent_config.get("name", "")),
                "workspace_path": str(workspace),
                "workspace_name": workspace.name,
                "session_title": session_title,
                "model_id": str(model_row["model_id"]),
                "current_date": now.strftime("%Y-%m-%d"),
                "current_time": now.strftime("%H:%M:%S"),
            },
        )
        if capability_warnings:
            system_prompt = f"{system_prompt}\n\nCapability degradation notice:\n- " + "\n- ".join(
                capability_warnings
            )
        if tool_calling_enabled:
            system_prompt = f"{system_prompt}\n\n{BROWSER_TOOL_GUIDANCE}"
        if (
            tool_calling_enabled
            and session_id is not None
            and can_delegate
            and "subagent" not in system_prompt.lower()
        ):
            system_prompt = (
                f"{system_prompt}\n\n"
                "You can delegate focused tasks to subagents with the `subagent` tool. "
                "Subagents run in background child sessions and report back automatically "
                'with a <background-result kind="subagent"> message; do not poll them.'
            )
        tools = (
            [
                *make_browser_tools(
                    workspace,
                    session_id=session_id,
                    extension_service=self.browser_extensions,
                    electron_host=self.electron_host,
                    bridge_config=self.browser_bridge_config,
                ),
                *make_web_tools(self.web_settings),
                *make_worktree_tools(
                    self.worktrees,
                    agent_id=agent_id or None,
                    session_id=session_id,
                ),
            ]
            if tool_calling_enabled
            else []
        )
        extension_sources: dict[str, str] = {}
        mcp_closers: list[Any] = []
        extension_errors: list[str] = []
        if tool_calling_enabled and agent_id:
            try:
                mcp_servers, mcp_config_errors = self.agents.runtime_mcp_servers(agent_id)
            except Exception as exc:
                mcp_servers = []
                mcp_config_errors = [
                    {"server": "", "message": f"读取 mcp.json 失败: {type(exc).__name__}: {exc}"}
                ]
            mcp_tools, mcp_sources, mcp_closers, mcp_errors = build_mcp_tools(mcp_servers)
            tools_dir = self.agents.agent_dir(agent_id) / "tools"
            custom_tools, custom_sources, custom_errors, _scan = build_custom_tools(
                tools_dir,
                self.agents.runtime_trusted_tools(agent_id),
                workspace,
            )
            if custom_errors:
                raise ApiError(
                    code="tool.custom_tools_invalid",
                    message="自定义工具存在异常，已阻止 Agent 启动",
                    hint="\n".join(custom_errors),
                    status_code=422,
                )
            tools = [*tools, *custom_tools, *mcp_tools]
            extension_sources.update(custom_sources)
            extension_sources.update(mcp_sources)
            for error in mcp_config_errors:
                label = f"MCP Server {error.get('server', '')}" if error.get("server") else "MCP"
                extension_errors.append(f"{label} 配置错误: {error.get('message', '')}")
            for error in mcp_errors:
                extension_errors.append(
                    f"MCP Server {error.get('server', '')} 连接失败: {error.get('message', '')}"
                )
            if extension_errors:
                self._record_extension_error(session_id, run_id, extension_errors)
            run_key = (session_id or "", run_id or f"adhoc-{uuid.uuid4().hex[:8]}")
            if extension_sources:
                self._run_tool_sources[run_key] = extension_sources
            if mcp_closers:
                self._extension_closers[run_key] = mcp_closers
        allowed_raw = agent_config.get("_allowed_tools")
        allowed_tools = (
            {str(item) for item in allowed_raw} if isinstance(allowed_raw, (list, tuple)) else None
        )
        allowlist_middleware = (
            ToolAllowlistMiddleware(sorted(allowed_tools))
            if tool_calling_enabled and allowed_tools is not None
            else None
        )
        middleware: list[Any] = []
        if tracker is not None:
            all_tools = [
                *tools,
                *(tool for mw in base_middleware for tool in (getattr(mw, "tools", None) or ())),
            ]
            if allowed_tools is not None:
                all_tools = [
                    tool for tool in all_tools if getattr(tool, "name", None) in allowed_tools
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
        if allowlist_middleware is not None:
            middleware.append(allowlist_middleware)
        middleware.extend(base_middleware)
        if session_id is not None:
            middleware.append(
                SessionInboxMiddleware(
                    lambda sid=session_id, rid=run_id, ws=workspace: self._pop_steer_messages(
                        sid, rid, ws
                    )
                )
            )
        fallback_specs = self._resolve_fallback_models(agent_config, str(model_row["id"]))
        if fallback_specs:

            def on_fallback(index: int, _fallback_model: BaseChatModel, exc: Exception) -> None:
                spec = fallback_specs[index][1]
                payload = {
                    "from_model_pk": str(model_row["id"]),
                    "from_model_id": str(model_row["model_id"]),
                    "to_model_pk": spec["model_pk"],
                    "to_model_id": spec["model_id"],
                    "provider_name": spec["provider_name"],
                    "is_local": spec["is_local"],
                    "reason": type(exc).__name__,
                }
                if session_id is not None and run_id is not None:
                    self._append_event(session_id, "model.fallback", payload, run_id)
                if tracker is not None:
                    tracker.notify_activity(
                        "fallback",
                        f"主模型失败，切换备用模型：{spec['display_name']}",
                    )

            middleware.insert(
                0,
                FallbackModelMiddleware(
                    [fallback for fallback, _spec in fallback_specs],
                    on_fallback=on_fallback,
                ),
            )
        if cancel_event is not None:
            middleware.insert(0, CancellationMiddleware(cancel_event))
        graph = create_agent(
            model,
            tools,
            system_prompt=system_prompt or None,
            middleware=middleware,
            checkpointer=self.checkpointer,
            goal_reviewer=DefaultGoalReviewer(),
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
        *,
        status: str = "completed",
    ) -> str:
        message_id = f"msg_{uuid.uuid4().hex[:16]}"
        now = _now()
        with self.db.connection() as conn:
            seq = self._next_seq(conn, "messages", session_id)
            conn.execute(
                "INSERT INTO messages("
                "id, session_id, run_id, role, content_json, status, created_at, seq, "
                "usage_json) VALUES(?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    message_id,
                    session_id,
                    run_id,
                    role,
                    json.dumps(content, ensure_ascii=False),
                    status,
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
        request = cls._normalize_interaction_request(json.loads(row["request_json"]))
        metadata = request.get("metadata") if isinstance(request.get("metadata"), dict) else {}
        origin_session_id = metadata.get("origin_session_id")
        origin_subagent_type = metadata.get("origin_subagent_type")
        origin_subagent_title = metadata.get("origin_subagent_title")
        return InteractionOut(
            id=row["id"],
            session_id=row["session_id"],
            run_id=row["run_id"],
            tool_call_id=row["tool_call_id"],
            kind=row["kind"],
            status=row["status"],
            request=request,
            response=json.loads(response_raw) if response_raw else None,
            created_at=row["created_at"],
            resolved_at=row["resolved_at"],
            origin_session_id=origin_session_id if isinstance(origin_session_id, str) else None,
            origin_subagent_type=(
                origin_subagent_type if isinstance(origin_subagent_type, str) else None
            ),
            origin_subagent_title=(
                origin_subagent_title if isinstance(origin_subagent_title, str) else None
            ),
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
        resources_raw = (
            row["permission_resources_json"] if "permission_resources_json" in row.keys() else None
        )
        resources: list[str] = []
        if resources_raw:
            try:
                parsed_resources = json.loads(resources_raw)
                if isinstance(parsed_resources, list):
                    resources = [str(item) for item in parsed_resources]
            except (TypeError, json.JSONDecodeError):
                resources = []
        return ToolCallOut(
            id=row["id"],
            run_id=row["run_id"],
            tool_name=row["tool_name"],
            args=args,
            permission_action=row["permission_action"],
            permission_resources=resources,
            permission_effect=row["permission_effect"],
            permission_source=row["permission_source"],
            permission_reason=row["permission_reason"],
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
    def _permission_columns(
        decision: dict[str, Any] | None,
    ) -> tuple[str | None, str | None, str | None, str | None, str | None]:
        if not isinstance(decision, dict):
            return None, None, None, None, None
        action = decision.get("action")
        effect = decision.get("effect")
        source = decision.get("source")
        reason = decision.get("reason")
        raw_resources = decision.get("resources")
        resources: list[str] = []
        if isinstance(raw_resources, (list, tuple)):
            resources = [str(item) for item in raw_resources]
        elif isinstance(raw_resources, str):
            resources = [raw_resources]
        return (
            str(action) if isinstance(action, str) else None,
            json.dumps(resources, ensure_ascii=False) if resources else None,
            str(effect) if isinstance(effect, str) else None,
            str(source) if isinstance(source, str) else None,
            str(reason) if isinstance(reason, str) else None,
        )

    @staticmethod
    def _tool_result_render(
        tool_name: str,
        args: dict[str, Any],
        content: str,
        status: str,
        source: str | None = None,
    ) -> dict[str, Any]:
        if tool_name in ("run_command", "run_background_command", "wait_background_command"):
            render_type = "terminal"
            payload = {
                "command": args.get("command") or args.get("command_id") or "",
                "output": content,
            }
        elif tool_name in ("write_file", "delete_file", "move_file", "read_file", "ls"):
            render_type = "file"
            payload = {"path": args.get("path") or args.get("source") or "", "content": content}
        elif tool_name in ("edit_file", "apply_patch"):
            render_type = "diff"
            payload = {"path": args.get("path") or "", "content": content}
        elif tool_name in ("glob_search", "grep_search"):
            render_type = "search"
            payload = {"query": args.get("pattern") or "", "content": content}
        elif tool_name in (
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
            "web_fetch",
            "web_search",
        ):
            render_type = "browser"
            payload = {"url": args.get("url") or args.get("query") or "", "content": content}
        elif tool_name in ("subagent", "task"):
            render_type = "subagent"
            payload = {"agent": args.get("agent") or "", "content": content}
        elif tool_name == "ask_user_question":
            render_type = "interaction"
            payload = {"content": content}
        else:
            render_type = "generic"
            payload = {"content": content}
        if source:
            payload["source"] = source
        return {
            "type": render_type,
            "version": 1,
            "payload": payload,
            "raw": {
                "tool_name": tool_name,
                "status": status,
                **({"source": source} if source else {}),
            },
        }

    @staticmethod
    def _permission_event_payload(
        decision: dict[str, Any] | None,
    ) -> dict[str, Any]:
        if not isinstance(decision, dict):
            return {}
        payload: dict[str, Any] = {}
        for key in (
            "action",
            "resources",
            "known",
            "boundary",
            "irreversible",
            "effect",
            "source",
            "reason",
        ):
            if key in decision and decision[key] is not None:
                payload[f"permission_{key}" if key != "action" else "permission_action"] = decision[
                    key
                ]
        return payload

    def _build_tool_result(
        self,
        session_id: str,
        run_id: str,
        name: str,
        args: dict[str, Any],
        content: str,
        tool_status: str,
    ) -> dict[str, Any]:
        source_name = self._run_tool_sources.get((session_id, run_id), {}).get(name)
        return {
            "content": content,
            "status": tool_status,
            "render": self._tool_result_render(name, args, content, tool_status, source_name),
        }

    def _record_live_tool_start(
        self,
        session_id: str | None,
        run_id: str | None,
        tool_call: dict[str, Any],
    ) -> None:
        if not session_id or not run_id:
            return
        call_id = tool_call.get("id")
        name = tool_call.get("name")
        if not isinstance(call_id, str) or not call_id or not isinstance(name, str) or not name:
            return
        raw_args = tool_call.get("args")
        args = raw_args if isinstance(raw_args, dict) else {"value": raw_args}
        decision = self._permission_decisions.get((session_id, run_id), {}).get(call_id)
        permission_action, resources_json, permission_effect, source, reason = (
            self._permission_columns(decision)
        )
        permission_event = self._permission_event_payload(decision)
        args_json = json.dumps(args, ensure_ascii=False)
        now = _now()
        event_type: str | None = "tool.call.started"
        with self.db.connection() as conn:
            existing = conn.execute("SELECT * FROM tool_calls WHERE id=?", (call_id,)).fetchone()
            if existing is None:
                conn.execute(
                    "INSERT INTO tool_calls("
                    "id, run_id, message_id, tool_name, args_json, "
                    "permission_action, permission_resources_json, permission_effect, "
                    "permission_source, permission_reason, "
                    "status, result_json, started_at, finished_at) "
                    "VALUES(?, ?, NULL, ?, ?, ?, ?, ?, ?, ?, 'running', NULL, ?, NULL)",
                    (
                        call_id,
                        run_id,
                        name,
                        args_json,
                        permission_action,
                        resources_json,
                        permission_effect,
                        source,
                        reason,
                        now,
                    ),
                )
            elif existing["status"] in ("pending", "awaiting_approval", "running"):
                changed = (
                    existing["status"] != "running"
                    or existing["args_json"] != args_json
                    or existing["permission_effect"] is None
                )
                conn.execute(
                    "UPDATE tool_calls SET args_json=?, status='running', "
                    "started_at=COALESCE(started_at, ?), "
                    "permission_action=COALESCE(?, permission_action), "
                    "permission_resources_json=COALESCE(?, permission_resources_json), "
                    "permission_effect=COALESCE(?, permission_effect), "
                    "permission_source=COALESCE(?, permission_source), "
                    "permission_reason=COALESCE(?, permission_reason) WHERE id=?",
                    (
                        args_json,
                        now,
                        permission_action,
                        resources_json,
                        permission_effect,
                        source,
                        reason,
                        call_id,
                    ),
                )
                event_type = "tool.call.updated" if changed else None
            else:
                event_type = None
            conn.commit()
        if event_type is None:
            return
        self._append_event(
            session_id,
            event_type,
            {
                "tool_call_id": call_id,
                "tool_name": name,
                "status": "running",
                **permission_event,
            },
            run_id,
        )

    def _record_live_tool_finish(
        self,
        session_id: str | None,
        run_id: str | None,
        tool_call: dict[str, Any],
        result: Any,
    ) -> None:
        if not session_id or not run_id:
            return
        if getattr(result, "type", None) != "tool":
            return
        call_id = tool_call.get("id")
        name = tool_call.get("name")
        if not isinstance(call_id, str) or not call_id or not isinstance(name, str) or not name:
            return
        raw_args = tool_call.get("args")
        args = raw_args if isinstance(raw_args, dict) else {"value": raw_args}
        content = getattr(result, "content", "")
        if not isinstance(content, str):
            content = json.dumps(content, ensure_ascii=False)
        tool_status = str(getattr(result, "status", "success"))
        status = "completed" if tool_status != "error" else "failed"
        result_payload = self._build_tool_result(
            session_id, run_id, name, args, content, tool_status
        )
        result_json = json.dumps(result_payload, ensure_ascii=False)
        decision = self._permission_decisions.get((session_id, run_id), {}).get(call_id)
        permission_action, resources_json, permission_effect, source, reason = (
            self._permission_columns(decision)
        )
        permission_event = self._permission_event_payload(decision)
        now = _now()
        with self.db.connection() as conn:
            existing = conn.execute("SELECT * FROM tool_calls WHERE id=?", (call_id,)).fetchone()
            if existing is None:
                conn.execute(
                    "INSERT INTO tool_calls("
                    "id, run_id, message_id, tool_name, args_json, "
                    "permission_action, permission_resources_json, permission_effect, "
                    "permission_source, permission_reason, "
                    "status, result_json, started_at, finished_at) "
                    "VALUES(?, ?, NULL, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                    (
                        call_id,
                        run_id,
                        name,
                        json.dumps(args, ensure_ascii=False),
                        permission_action,
                        resources_json,
                        permission_effect,
                        source,
                        reason,
                        status,
                        result_json,
                        now,
                        now,
                    ),
                )
            else:
                if existing["status"] == status and existing["result_json"] == result_json:
                    conn.commit()
                    return
                conn.execute(
                    "UPDATE tool_calls SET status=?, result_json=?, finished_at=?, "
                    "permission_action=COALESCE(?, permission_action), "
                    "permission_resources_json=COALESCE(?, permission_resources_json), "
                    "permission_effect=COALESCE(?, permission_effect), "
                    "permission_source=COALESCE(?, permission_source), "
                    "permission_reason=COALESCE(?, permission_reason) WHERE id=?",
                    (
                        status,
                        result_json,
                        now,
                        permission_action,
                        resources_json,
                        permission_effect,
                        source,
                        reason,
                        call_id,
                    ),
                )
            conn.commit()
        event_type = "tool.call.completed" if status == "completed" else "tool.call.failed"
        self._append_event(
            session_id,
            event_type,
            {
                "tool_call_id": call_id,
                "tool_name": name,
                "status": status,
                **permission_event,
            },
            run_id,
        )

    def _sync_tool_calls(
        self,
        session_id: str,
        run_id: str,
        graph: Any,
        agent_config: dict[str, Any],
        pending_payload: dict[str, Any] | None = None,
    ) -> None:
        del agent_config
        state = graph.get_state({"configurable": {"thread_id": session_id}})
        values = getattr(state, "values", {}) or {}
        messages = values.get("messages", []) if isinstance(values, dict) else []
        pending_tool_call_id: str | None = None
        pending_decision: dict[str, Any] | None = None
        if isinstance(pending_payload, dict):
            metadata = pending_payload.get("metadata")
            if isinstance(metadata, dict):
                raw_id = metadata.get("tool_call_id")
                if isinstance(raw_id, str) and raw_id:
                    pending_tool_call_id = raw_id
                    pending_decision = {
                        "action": metadata.get("action"),
                        "resources": metadata.get("resources"),
                        "known": metadata.get("known"),
                        "boundary": metadata.get("boundary"),
                        "irreversible": metadata.get("irreversible"),
                        "effect": "ask",
                        "source": "permission",
                        "reason": metadata.get("reason"),
                    }

        decision_map = self._permission_decisions.get((session_id, run_id), {})

        tool_messages: dict[str, Any] = {}
        for message in messages:
            if getattr(message, "type", None) != "tool":
                continue
            tool_call_id = getattr(message, "tool_call_id", None)
            if isinstance(tool_call_id, str) and tool_call_id:
                tool_messages[tool_call_id] = message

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
                        result = self._build_tool_result(
                            session_id, run_id, name, args, content, tool_status
                        )
                    elif call_id == pending_tool_call_id:
                        status = "awaiting_approval"
                    else:
                        status = "pending"
                    decision = (
                        pending_decision
                        if call_id == pending_tool_call_id and pending_decision is not None
                        else decision_map.get(call_id)
                    )
                    permission_action, resources_json, permission_effect, source, reason = (
                        self._permission_columns(decision)
                    )
                    permission_event = self._permission_event_payload(decision)
                    result_json = (
                        json.dumps(result, ensure_ascii=False) if result is not None else None
                    )
                    existing = conn.execute(
                        "SELECT * FROM tool_calls WHERE id=?", (call_id,)
                    ).fetchone()
                    if existing is None:
                        conn.execute(
                            "INSERT INTO tool_calls("
                            "id, run_id, message_id, tool_name, args_json, "
                            "permission_action, permission_resources_json, permission_effect, "
                            "permission_source, permission_reason, "
                            "status, result_json, started_at, finished_at) "
                            "VALUES(?, ?, NULL, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                            (
                                call_id,
                                run_id,
                                name,
                                json.dumps(args, ensure_ascii=False),
                                permission_action,
                                resources_json,
                                permission_effect,
                                source,
                                reason,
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
                            **permission_event,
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
                            "permission_action=COALESCE(?, permission_action), "
                            "permission_resources_json=COALESCE(?, permission_resources_json), "
                            "permission_effect=COALESCE(?, permission_effect), "
                            "permission_source=COALESCE(?, permission_source), "
                            "permission_reason=COALESCE(?, permission_reason) WHERE id=?",
                            (
                                status,
                                result_json,
                                finished_at,
                                permission_action,
                                resources_json,
                                permission_effect,
                                source,
                                reason,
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
                                    **permission_event,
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
            interaction_session_id = session_id
            routed_payload = payload
            routed = False
            session_row = self.agents.get_session_row(session_id)
            if session_row["parent_session_id"]:
                # Child sessions never surface human interactions directly.
                # Route approvals/questions to the root main session (clause 103).
                interaction_session_id = self._root_main_session_id(session_id)
                routed_payload = self._with_origin_metadata(payload, session_row)
                routed = interaction_session_id != session_id
            interaction = self._save_interaction(interaction_session_id, run_id, routed_payload)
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
                if routed:
                    conn.execute(
                        "UPDATE sessions SET status=CASE WHEN status='idle' "
                        "THEN 'waiting_input' ELSE status END, updated_at=? WHERE id=?",
                        (now, interaction_session_id),
                    )
                conn.commit()
            logger.info(
                "run.interrupted session=%s run=%s interaction=%s target=%s checkpoint=%s",
                session_id,
                run_id,
                interaction.id,
                interaction_session_id,
                checkpoint_ref,
            )
            if tracker is not None:
                tracker.notify_activity("waiting_input", "等待输入", interaction_id=interaction.id)
            if routed:
                self._append_event(
                    session_id,
                    "interaction.routed",
                    {
                        "interaction_id": interaction.id,
                        "target_session_id": interaction_session_id,
                        "kind": interaction.kind,
                    },
                    run_id,
                )
            self._append_event(
                interaction_session_id,
                "interaction.requested",
                {
                    "interaction_id": interaction.id,
                    "kind": interaction.kind,
                    "request": interaction.request,
                    **(
                        {
                            "origin_session_id": session_id,
                            "origin_subagent_type": str(session_row["subagent_type"] or ""),
                            "origin_subagent_title": str(session_row["title"] or ""),
                        }
                        if routed
                        else {}
                    ),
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

    # -- subagent orchestration --------------------------------------------

    def _root_main_session_id(self, session_id: str) -> str:
        current = self.agents.get_session_row(session_id)
        seen: set[str] = set()
        while current["parent_session_id"] and str(current["id"]) not in seen:
            seen.add(str(current["id"]))
            parent_id = str(current["parent_session_id"])
            try:
                current = self.agents.get_session_row(parent_id)
            except ApiError:
                break
        return str(current["id"])

    @staticmethod
    def _with_origin_metadata(payload: dict[str, Any], session_row: Any) -> dict[str, Any]:
        routed = dict(payload)
        raw_metadata = routed.get("metadata")
        metadata = dict(raw_metadata) if isinstance(raw_metadata, dict) else {}
        metadata.setdefault("origin_session_id", str(session_row["id"]))
        metadata.setdefault("origin_subagent_type", str(session_row["subagent_type"] or "general"))
        metadata.setdefault(
            "origin_subagent_title",
            str(session_row["title"] or session_row["subagent_type"] or "subagent"),
        )
        routed["metadata"] = metadata
        return routed

    def _session_ancestor_count(self, session_id: str) -> int:
        count = 0
        seen: set[str] = set()
        current = self.agents.get_session_row(session_id)
        while True:
            parent_id = str(current["parent_session_id"] or "")
            if not parent_id or parent_id in seen:
                break
            seen.add(parent_id)
            count += 1
            try:
                current = self.agents.get_session_row(parent_id)
            except ApiError:
                break
        return count

    def _descendant_session_ids(self, session_id: str) -> list[str]:
        with self.db.connection() as conn:
            rows = conn.execute(
                "WITH RECURSIVE tree(id) AS ("
                "SELECT id FROM sessions WHERE parent_session_id=? "
                "UNION ALL "
                "SELECT s.id FROM sessions s JOIN tree t ON s.parent_session_id=t.id"
                ") SELECT id FROM tree",
                (session_id,),
            ).fetchall()
        return [str(row["id"]) for row in rows]

    def _emit_parent_subagent_event(
        self,
        parent_session_id: str,
        event_type: str,
        payload: dict[str, Any],
        run_id: str | None,
    ) -> None:
        try:
            self._append_event(parent_session_id, event_type, payload, run_id)
        except Exception as exc:
            logger.warning(
                "subagent event failed session=%s event=%s: %s",
                parent_session_id,
                event_type,
                exc,
            )

    def _ensure_live_subagent_tool_call(
        self,
        parent_session_id: str,
        parent_run_id: str | None,
        tool_call_id: str | None,
        agent_config: dict[str, Any],
        args: dict[str, Any],
    ) -> None:
        del agent_config
        if not tool_call_id or not parent_run_id:
            return
        resources = json.dumps([str(args.get("agent") or "*")], ensure_ascii=False)
        now = _now()
        created = False
        with self.db.connection() as conn:
            existing = conn.execute(
                "SELECT id FROM tool_calls WHERE id=?", (tool_call_id,)
            ).fetchone()
            if existing is None:
                conn.execute(
                    "INSERT INTO tool_calls("
                    "id, run_id, message_id, tool_name, args_json, "
                    "permission_action, permission_resources_json, permission_effect, "
                    "permission_source, permission_reason, "
                    "status, result_json, started_at, finished_at) "
                    "VALUES(?, ?, NULL, 'subagent', ?, 'subagent', ?, 'allow', "
                    "'preset', 'preset allows subagent delegation', "
                    "'running', NULL, ?, NULL)",
                    (
                        tool_call_id,
                        parent_run_id,
                        json.dumps(args, ensure_ascii=False),
                        resources,
                        now,
                    ),
                )
                created = True
            else:
                conn.execute(
                    "UPDATE tool_calls SET args_json=?, "
                    "permission_action=COALESCE(permission_action, 'subagent'), "
                    "permission_resources_json=COALESCE(permission_resources_json, ?), "
                    "permission_effect=COALESCE(permission_effect, 'allow'), "
                    "status='running', started_at=COALESCE(started_at, ?) WHERE id=?",
                    (
                        json.dumps(args, ensure_ascii=False),
                        resources,
                        now,
                        tool_call_id,
                    ),
                )
            conn.commit()
        event_type = "tool.call.started" if created else "tool.call.updated"
        self._append_event(
            parent_session_id,
            event_type,
            {
                "tool_call_id": tool_call_id,
                "tool_name": "subagent",
                "status": "running",
                "permission_action": "subagent",
                "permission_resources": [str(args.get("agent") or "*")],
                "permission_effect": "allow",
            },
            parent_run_id,
        )

    def spawn_subagent(
        self,
        *,
        parent_session_id: str,
        parent_run_id: str | None,
        parent_agent_config: dict[str, Any],
        parent_model_pk: str,
        agent: str,
        description: str,
        prompt: str,
        model: str | None = None,
        child_session_id: str | None = None,
        tool_call_id: str | None = None,
    ) -> dict[str, Any]:
        parent_row = self.agents.get_session_row(parent_session_id)
        agent_id = str(parent_row["agent_id"])
        base_config = self.agents.read_agent_config(agent_id)
        definitions = resolve_subagent_definitions(
            parent_agent_config, self.agents.agent_dir(agent_id) / "subagents"
        )
        agent_type = (agent or "").strip()
        if agent_type not in definitions:
            available = ", ".join(sorted(definitions))
            raise ToolException(
                f"unknown subagent {agent_type!r}; available subagents: {available}"
            )
        definition = definitions[agent_type]
        description_text = (description or "").strip() or agent_type
        prompt_text = (prompt or "").strip()
        if not prompt_text:
            raise ToolException("prompt is required")
        depth = self._session_ancestor_count(parent_session_id)
        limit = subagent_depth_limit(base_config)
        if depth >= limit:
            raise ToolException(
                f"Subagent depth limit reached ({limit}). Increase subagent_depth "
                "in agent.json to allow nested subagents."
            )
        explicit_model_pk: str | None = None
        if isinstance(model, str) and model.strip():
            explicit_model_pk = self._resolve_model_reference(model)
            if explicit_model_pk is None:
                raise ToolException(f"Unknown or disabled model: {model}")
        definition_model_pk = (
            definition.model_pk
            if definition.model_pk and self._model_pk_enabled(definition.model_pk)
            else None
        )
        child_model_pk = explicit_model_pk or definition_model_pk or parent_model_pk

        existing = None
        existing_status = ""
        if isinstance(child_session_id, str) and child_session_id.strip():
            existing = self.agents.get_session_row(child_session_id.strip())
            if str(existing["parent_session_id"] or "") != parent_session_id:
                raise ToolException(
                    f"Session {child_session_id} is not a child of the current session"
                )
            existing_status = str(existing["status"])
            if str(existing["subagent_type"] or "") != agent_type:
                if existing_status in ("running", "waiting_input"):
                    raise ToolException(
                        f"Subagent session {child_session_id} is still running; "
                        "cannot switch subagent type"
                    )
                with self.db.connection() as conn:
                    conn.execute(
                        "UPDATE sessions SET subagent_type=?, updated_at=? WHERE id=?",
                        (agent_type, _now(), child_session_id),
                    )
                    conn.commit()
            if explicit_model_pk and str(existing["model_pk"] or "") != explicit_model_pk:
                if existing_status in ("running", "waiting_input"):
                    raise ToolException(
                        f"Subagent session {child_session_id} is still running; cannot switch model"
                    )
                with self.db.connection() as conn:
                    conn.execute(
                        "UPDATE sessions SET model_pk=?, updated_at=? WHERE id=?",
                        (explicit_model_pk, _now(), child_session_id),
                    )
                    conn.commit()

        if existing is None:
            max_concurrent = subagent_max_concurrent(base_config)
            with self.db.connection() as conn:
                count_row = conn.execute(
                    "SELECT COUNT(*) AS count FROM sessions WHERE parent_session_id=? "
                    "AND status IN ('running', 'waiting_input')",
                    (parent_session_id,),
                ).fetchone()
            if int(count_row["count"]) >= max_concurrent:
                raise ToolException(
                    f"Subagent concurrency limit reached ({max_concurrent}) for this session"
                )
            child = self.agents.create_subagent_session(
                agent_id=agent_id,
                parent_session_id=parent_session_id,
                parent_tool_call_id=tool_call_id if isinstance(tool_call_id, str) else None,
                title=description_text[:160],
                subagent_type=agent_type,
                model_pk=child_model_pk,
            )
            child_id = child.id
        else:
            child_id = str(existing["id"])

        tool_args: dict[str, Any] = {
            "agent": agent_type,
            "description": description_text,
            "prompt": prompt_text,
        }
        if isinstance(model, str) and model.strip():
            tool_args["model"] = model
        if existing is not None:
            tool_args["sessionID"] = child_id
        self._ensure_live_subagent_tool_call(
            parent_session_id, parent_run_id, tool_call_id, parent_agent_config, tool_args
        )

        if existing is None:
            self._start_child_run(child_id, prompt_text, parent_run_id=parent_run_id)
            self._emit_parent_subagent_event(
                parent_session_id,
                "subagent.started",
                {
                    "child_session_id": child_id,
                    "tool_call_id": tool_call_id,
                    "agent": agent_type,
                    "description": description_text,
                    "status": "running",
                },
                parent_run_id,
            )
        else:
            self._enqueue_or_start_child_prompt(child_id, prompt_text, parent_run_id=parent_run_id)
            child_row = self.agents.get_session_row(child_id)
            self._emit_parent_subagent_event(
                parent_session_id,
                "subagent.updated",
                {
                    "child_session_id": child_id,
                    "tool_call_id": tool_call_id,
                    "agent": agent_type,
                    "description": description_text,
                    "status": str(child_row["status"]),
                },
                parent_run_id,
            )
        return {
            "sessionID": child_id,
            "status": "running",
            "output": background_launch_result(child_id),
        }

    def _start_child_run(
        self,
        child_id: str,
        prompt: str,
        *,
        parent_run_id: str | None,
    ) -> None:
        with self._session_lock(child_id):
            child_row = self.agents.get_session_row(child_id)
            now = _now()
            run_id = f"run_{uuid.uuid4().hex[:16]}"
            with self.db.connection() as conn:
                conn.execute(
                    "INSERT INTO runs(id, session_id, agent_id, parent_run_id, status, "
                    "trigger, started_at) VALUES(?, ?, ?, ?, 'running', 'subagent', ?)",
                    (run_id, child_id, str(child_row["agent_id"]), parent_run_id, now),
                )
                conn.execute(
                    "UPDATE sessions SET status='running', updated_at=? WHERE id=?",
                    (now, child_id),
                )
                conn.commit()
            message_id = self._append_message(
                child_id, "user", {"type": "text", "text": prompt}, run_id
            )
            self._append_event(
                child_id,
                "message.user",
                {
                    "message_id": message_id,
                    "content": prompt,
                    "image_count": 0,
                    "images": [],
                },
                run_id,
            )
            self._append_event(
                child_id,
                "run.started",
                {"run_id": run_id, "trigger": "subagent"},
                run_id,
            )
        self._ensure_child_worker(child_id, initial=(run_id, message_id, prompt))

    def _enqueue_or_start_child_prompt(
        self,
        child_id: str,
        prompt: str,
        *,
        parent_run_id: str | None,
    ) -> None:
        with self._session_lock(child_id):
            child_row = self.agents.get_session_row(child_id)
            status = str(child_row["status"])
            with self._subagent_lock:
                worker_active = child_id in self._child_workers
            if worker_active or status in ("running", "waiting_input"):
                message_id = self._append_message(
                    child_id,
                    "user",
                    {"type": "text", "text": prompt, "queued": True},
                    None,
                    status="queued",
                )
                self._append_event(
                    child_id,
                    "message.user",
                    {
                        "message_id": message_id,
                        "content": prompt,
                        "image_count": 0,
                        "images": [],
                        "queued": True,
                    },
                    None,
                )
                return
            self._start_child_run(child_id, prompt, parent_run_id=parent_run_id)

    def _ensure_child_worker(
        self,
        child_id: str,
        *,
        initial: tuple[str, str, str] | None = None,
    ) -> None:
        with self._subagent_lock:
            if child_id in self._child_workers:
                return
            self._child_workers.add(child_id)
        thread = threading.Thread(
            target=self._child_worker_loop,
            args=(child_id, initial),
            daemon=True,
            name=f"subagent-worker-{child_id}",
        )
        self._start_tracked_thread(thread)

    def _claim_queued_child_message(self, child_id: str) -> tuple[str, str, str] | None:
        with self._session_lock(child_id):
            with self.db.connection() as conn:
                row = conn.execute(
                    "SELECT * FROM messages WHERE session_id=? AND role='user' "
                    "AND status='queued' ORDER BY seq LIMIT 1",
                    (child_id,),
                ).fetchone()
            if row is None:
                return None
            child_row = self.agents.get_session_row(child_id)
            if str(child_row["status"]) == "waiting_input":
                return None
            try:
                content = json.loads(row["content_json"])
            except (TypeError, json.JSONDecodeError):
                content = {}
            prompt = str(content.get("text") or "") if isinstance(content, dict) else ""
            run_id = f"run_{uuid.uuid4().hex[:16]}"
            now = _now()
            with self.db.connection() as conn:
                conn.execute(
                    "INSERT INTO runs(id, session_id, agent_id, status, trigger, started_at) "
                    "VALUES(?, ?, ?, 'running', 'subagent', ?)",
                    (run_id, child_id, str(child_row["agent_id"]), now),
                )
                conn.execute(
                    "UPDATE messages SET run_id=?, status='completed' WHERE id=?",
                    (run_id, row["id"]),
                )
                conn.execute(
                    "UPDATE sessions SET status='running', updated_at=? WHERE id=?",
                    (now, child_id),
                )
                conn.commit()
            self._append_event(
                child_id,
                "run.started",
                {"run_id": run_id, "trigger": "subagent"},
                run_id,
            )
            return run_id, str(row["id"]), prompt

    def _discard_queued_child_messages(self, child_id: str) -> None:
        with self.db.connection() as conn:
            conn.execute(
                "DELETE FROM messages WHERE session_id=? AND role='user' AND status='queued'",
                (child_id,),
            )
            conn.commit()

    def _has_queued_child_messages(self, child_id: str) -> bool:
        with self.db.connection() as conn:
            row = conn.execute(
                "SELECT 1 FROM messages WHERE session_id=? AND role='user' "
                "AND status='queued' LIMIT 1",
                (child_id,),
            ).fetchone()
        return row is not None

    def _execute_child_message_run(
        self,
        child_id: str,
        run_id: str,
        message_id: str,
        prompt: str,
    ) -> PromptOut:
        with self._session_lock(child_id):
            session_row = self.agents.get_session_row(child_id)
            agent_config = self._effective_agent_config(session_row)
            _workspace_id, workspace = self.agents.session_workspace(session_row)
            workspace.mkdir(parents=True, exist_ok=True)
            input_payload = {"messages": [HumanMessage(content=prompt, id=message_id)]}
            return self._execute_run(child_id, run_id, agent_config, workspace, input_payload)

    def _child_worker_loop(
        self,
        child_id: str,
        initial: tuple[str, str, str] | None,
    ) -> None:
        try:
            current = initial
            while True:
                if current is not None:
                    run_id, message_id, prompt = current
                    current = None
                else:
                    claimed = self._claim_queued_child_message(child_id)
                    if claimed is None:
                        break
                    run_id, message_id, prompt = claimed
                outcome = self._execute_child_message_run(child_id, run_id, message_id, prompt)
                if outcome.status == "interrupted":
                    break
                if outcome.status in ("failed", "cancelled"):
                    self._discard_queued_child_messages(child_id)
                    break
        except Exception as exc:
            logger.warning("subagent worker failed child=%s: %s", child_id, exc)
        finally:
            with self._subagent_lock:
                self._child_workers.discard(child_id)
            try:
                row = self.agents.get_session_row(child_id)
                if str(row["status"]) != "waiting_input" and self._has_queued_child_messages(
                    child_id
                ):
                    self._ensure_child_worker(child_id)
            except Exception:
                pass

    def _child_report_body(self, child_id: str, run_id: str, state: str) -> str:
        if state == "cancelled":
            return "Subagent cancelled"
        if state == "failed":
            with self.db.connection() as conn:
                row = conn.execute(
                    "SELECT error_message FROM runs WHERE id=?", (run_id,)
                ).fetchone()
            if row is not None and row["error_message"]:
                return str(row["error_message"])
            return "Subagent failed"
        with self.db.connection() as conn:
            row = conn.execute(
                "SELECT content_json FROM messages WHERE session_id=? AND run_id=? "
                "AND role='assistant' AND reverted_at IS NULL ORDER BY seq DESC LIMIT 1",
                (child_id, run_id),
            ).fetchone()
            if row is None:
                row = conn.execute(
                    "SELECT content_json FROM messages WHERE session_id=? "
                    "AND role='assistant' AND reverted_at IS NULL ORDER BY seq DESC LIMIT 1",
                    (child_id,),
                ).fetchone()
        if row is not None:
            try:
                content = json.loads(row["content_json"])
            except (TypeError, json.JSONDecodeError):
                content = {}
            if isinstance(content, dict):
                text = str(content.get("text") or "").strip()
                if text:
                    return text
        return "Subagent completed without a text response."

    def _after_child_run_settled(
        self,
        session_row: Any,
        run_id: str,
        state: str,
    ) -> None:
        child_id = str(session_row["id"])
        parent_id = str(session_row["parent_session_id"] or "")
        if not parent_id:
            return
        agent_type = str(session_row["subagent_type"] or "general")
        description = str(session_row["title"] or agent_type)
        tool_call_id = (
            str(session_row["parent_tool_call_id"]) if session_row["parent_tool_call_id"] else None
        )
        if state == "interrupted":
            self._emit_parent_subagent_event(
                parent_id,
                "subagent.updated",
                {
                    "child_session_id": child_id,
                    "tool_call_id": tool_call_id,
                    "agent": agent_type,
                    "description": description,
                    "status": "waiting_input",
                },
                run_id,
            )
            return
        if state == "completed" and self._has_queued_child_messages(child_id):
            self._ensure_child_worker(child_id)
            return
        if state in ("failed", "cancelled"):
            self._discard_queued_child_messages(child_id)
        with self._subagent_lock:
            suppressed = child_id in self._suppress_reports
            self._suppress_reports.discard(child_id)
        if suppressed:
            self._emit_parent_subagent_event(
                parent_id,
                "subagent.cancelled",
                {
                    "child_session_id": child_id,
                    "tool_call_id": tool_call_id,
                    "agent": agent_type,
                    "description": description,
                    "state": "cancelled",
                },
                run_id,
            )
            return
        try:
            self.agents.get_session_row(parent_id)
        except ApiError:
            return
        body = self._child_report_body(child_id, run_id, state)
        with self.db.connection() as conn:
            child_run = conn.execute(
                "SELECT parent_run_id FROM runs WHERE id=?", (run_id,)
            ).fetchone()
        parent_run_id = (
            str(child_run["parent_run_id"])
            if child_run is not None and child_run["parent_run_id"]
            else None
        )
        report_id = f"subr_{uuid.uuid4().hex[:16]}"
        now = _now()
        try:
            with self.db.connection() as conn:
                conn.execute(
                    "INSERT INTO subagent_reports("
                    "id, parent_session_id, child_session_id, parent_run_id, tool_call_id, "
                    "agent, description, body, state, status, created_at) "
                    "VALUES(?, ?, ?, ?, ?, ?, ?, ?, ?, 'pending', ?)",
                    (
                        report_id,
                        parent_id,
                        child_id,
                        parent_run_id,
                        tool_call_id,
                        agent_type,
                        description,
                        body,
                        state,
                        now,
                    ),
                )
                conn.commit()
        except sqlite3.Error as exc:
            logger.warning("subagent report insert failed child=%s: %s", child_id, exc)
            return
        event_type = {
            "completed": "subagent.completed",
            "failed": "subagent.failed",
            "cancelled": "subagent.cancelled",
        }.get(state, "subagent.updated")
        self._emit_parent_subagent_event(
            parent_id,
            event_type,
            {
                "child_session_id": child_id,
                "tool_call_id": tool_call_id,
                "agent": agent_type,
                "description": description,
                "state": state,
                "summary": body[:1000],
                "report_id": report_id,
            },
            parent_run_id or run_id,
        )
        self._schedule_parent_wake(parent_id)

    def _on_run_settled(self, session_id: str, run_id: str, state: str) -> None:
        try:
            row = self.agents.get_session_row(session_id)
            if row["parent_session_id"]:
                self._after_child_run_settled(row, run_id, state)
            elif state == "completed":
                self._schedule_main_queue_worker(session_id)
            self._schedule_parent_wake(session_id)
        except Exception as exc:
            logger.warning(
                "subagent settle hook failed session=%s state=%s: %s",
                session_id,
                state,
                exc,
            )

    def _schedule_parent_wake(self, parent_id: str) -> None:
        with self._subagent_lock:
            if parent_id in self._wake_workers:
                return
            with self.db.connection() as conn:
                row = conn.execute(
                    "SELECT 1 FROM subagent_reports WHERE parent_session_id=? "
                    "AND status='pending' LIMIT 1",
                    (parent_id,),
                ).fetchone()
            if row is None:
                return
            self._wake_workers.add(parent_id)
        thread = threading.Thread(
            target=self._wake_parent_worker,
            args=(parent_id,),
            daemon=True,
            name=f"subagent-wake-{parent_id}",
        )
        self._start_tracked_thread(thread)

    def _wake_parent_worker(self, parent_id: str) -> None:
        try:
            while True:
                with self._session_lock(parent_id):
                    try:
                        session_row = self.agents.get_session_row(parent_id)
                    except ApiError:
                        break
                    if str(session_row["status"]) in ("running", "waiting_input"):
                        break
                    with self.db.connection() as conn:
                        pending_interaction = conn.execute(
                            "SELECT id FROM interactions WHERE session_id=? "
                            "AND status='pending' LIMIT 1",
                            (parent_id,),
                        ).fetchone()
                        staged_revert = conn.execute(
                            "SELECT id FROM session_reverts WHERE session_id=? "
                            "AND status='staged' LIMIT 1",
                            (parent_id,),
                        ).fetchone()
                        reports = conn.execute(
                            "SELECT * FROM subagent_reports WHERE parent_session_id=? "
                            "AND status='pending' ORDER BY created_at, rowid",
                            (parent_id,),
                        ).fetchall()
                    if pending_interaction is not None or staged_revert is not None:
                        break
                    if not reports:
                        break
                    agent_config = self._effective_agent_config(session_row)
                    _workspace_id, workspace = self.agents.session_workspace(session_row)
                    workspace.mkdir(parents=True, exist_ok=True)
                    now = _now()
                    wake_run_id = f"run_{uuid.uuid4().hex[:16]}"
                    with self.db.connection() as conn:
                        conn.execute(
                            "INSERT INTO runs(id, session_id, agent_id, status, trigger, "
                            "started_at) VALUES(?, ?, ?, 'running', 'subagent', ?)",
                            (
                                wake_run_id,
                                parent_id,
                                str(session_row["agent_id"]),
                                now,
                            ),
                        )
                        conn.execute(
                            "UPDATE sessions SET status='running', updated_at=? WHERE id=?",
                            (now, parent_id),
                        )
                        conn.commit()
                    input_messages: list[HumanMessage] = []
                    for report in reports:
                        child_id = str(report["child_session_id"])
                        state = str(report["state"])
                        body = str(report["body"])
                        description = str(report["description"])
                        agent_type = str(report["agent"])
                        model_text = render_background_result(
                            child_id,
                            state=state,
                            description=description,
                            body=body,
                        )
                        content = {
                            "type": "subagent_result",
                            "text": body,
                            "child_session_id": child_id,
                            "agent": agent_type,
                            "description": description,
                            "state": state,
                            "report_id": str(report["id"]),
                            "model_text": model_text,
                        }
                        message_id = self._append_message(
                            parent_id,
                            "subagent_result",
                            content,
                            wake_run_id,
                        )
                        with self.db.connection() as conn:
                            conn.execute(
                                "UPDATE subagent_reports SET status='delivered', "
                                "message_id=?, delivered_at=? WHERE id=?",
                                (message_id, now, report["id"]),
                            )
                            conn.commit()
                        self._append_event(
                            parent_id,
                            "subagent.report",
                            {
                                "report_id": str(report["id"]),
                                "message_id": message_id,
                                "child_session_id": child_id,
                                "agent": agent_type,
                                "description": description,
                                "state": state,
                            },
                            wake_run_id,
                        )
                        input_messages.append(HumanMessage(content=model_text, id=message_id))
                    self._append_event(
                        parent_id,
                        "run.started",
                        {"run_id": wake_run_id, "trigger": "subagent"},
                        wake_run_id,
                    )
                    outcome = self._execute_run(
                        parent_id,
                        wake_run_id,
                        agent_config,
                        workspace,
                        {"messages": input_messages},
                    )
                    if outcome.status != "completed":
                        break
        except Exception as exc:
            logger.warning("subagent wake worker failed parent=%s: %s", parent_id, exc)
        finally:
            with self._subagent_lock:
                self._wake_workers.discard(parent_id)
            try:
                self._schedule_parent_wake(parent_id)
            except Exception:
                pass

    def _execute_run(
        self,
        session_id: str,
        run_id: str,
        agent_config: dict[str, Any],
        workspace: Path,
        input_payload: dict[str, Any],
        cancel_event: threading.Event | None = None,
        repair_dangling: bool = True,
    ) -> PromptOut:
        self._run_slots.acquire()
        try:
            return self._execute_run_inner(
                session_id,
                run_id,
                agent_config,
                workspace,
                input_payload,
                cancel_event=cancel_event,
                repair_dangling=repair_dangling,
            )
        finally:
            self._run_tool_sources.pop((session_id, run_id), None)
            self._run_slots.release()

    def _execute_run_inner(
        self,
        session_id: str,
        run_id: str,
        agent_config: dict[str, Any],
        workspace: Path,
        input_payload: dict[str, Any],
        cancel_event: threading.Event | None = None,
        repair_dangling: bool = True,
    ) -> PromptOut:
        graph: Any = None
        tracker: RunTracker | None = None
        result: Any = None
        outcome: PromptOut | None = None
        error_to_raise: BaseException | None = None
        settled_state = "failed"
        event = cancel_event or threading.Event()
        with self._cancel_lock:
            self._cancel_events[session_id] = event
        try:
            if event.is_set():
                raise RunCancelled("Run cancelled by user")
            tracker = self._create_run_tracker(session_id, run_id, event)
            with self._cancel_lock:
                self._context_trackers[session_id] = tracker
            tracker.notify_activity("preparing", "准备中")
            graph, _provider_row, _model_row = self.build_agent(
                agent_config,
                workspace,
                event,
                tracker=tracker,
                session_id=session_id,
                run_id=run_id,
            )
            if repair_dangling:
                self._repair_dangling_tool_calls(session_id, graph)
            result = graph.invoke(
                input_payload,
                config={"configurable": {"thread_id": session_id}},
            )
            if event.is_set():
                raise RunCancelled("Run cancelled by user")
        except RunCancelled:
            self._persist_tracker(tracker)
            self._cancel_run(session_id, run_id, graph, agent_config)
            outcome = PromptOut(run_id=run_id, status="cancelled")
            settled_state = "cancelled"
        except ModelError as exc:
            self._persist_tracker(tracker)
            error_to_raise = _model_api_error(exc)
            self._fail_run(
                session_id,
                run_id,
                exc=error_to_raise,
                code=error_to_raise.code,
            )
            settled_state = "failed"
        except ApiError as exc:
            self._persist_tracker(tracker)
            self._fail_run(session_id, run_id, exc=exc, code=exc.code)
            settled_state = "failed"
            error_to_raise = exc
        except Exception as exc:
            self._persist_tracker(tracker)
            self._fail_run(session_id, run_id, exc=exc)
            settled_state = "failed"
            if isinstance(exc, ValueError) and "checkpointer" in str(exc):
                error_to_raise = ApiError(
                    code="agent.runtime_error",
                    message=str(exc),
                    status_code=500,
                )
            else:
                error_to_raise = ApiError(
                    code="agent.run_failed",
                    message=f"Agent 执行失败: {type(exc).__name__}: {exc}",
                    status_code=502,
                )
        finally:
            with self._cancel_lock:
                if self._cancel_events.get(session_id) is event:
                    del self._cancel_events[session_id]
                if tracker is not None and self._context_trackers.get(session_id) is tracker:
                    del self._context_trackers[session_id]
            for closer in self._extension_closers.pop((session_id, run_id), []):
                try:
                    closer()
                except Exception:
                    pass
        if error_to_raise is not None:
            self._permission_decisions.pop((session_id, run_id), None)
            self._on_run_settled(session_id, run_id, settled_state)
            raise error_to_raise
        if settled_state == "cancelled":
            assert outcome is not None
            self._permission_decisions.pop((session_id, run_id), None)
            self._on_run_settled(session_id, run_id, "cancelled")
            return outcome
        try:
            outcome = self._handle_graph_outcome(
                session_id, run_id, graph, result, agent_config, tracker=tracker
            )
        except Exception:
            self._permission_decisions.pop((session_id, run_id), None)
            self._on_run_settled(session_id, run_id, "failed")
            raise
        self._permission_decisions.pop((session_id, run_id), None)
        settled = "interrupted" if outcome.status == "interrupted" else "completed"
        self._on_run_settled(session_id, run_id, settled)
        return outcome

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
        agent_config = self._effective_agent_config(session)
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
        agent_config = self._effective_agent_config(session)
        _workspace_id, workspace = self.agents.session_workspace(session)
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
        self._schedule_parent_wake(session_id)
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
        restored = self._restore_workspace_snapshot(
            session_id, str(revert_row["target_message_id"]), workspace
        )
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
                "file_snapshot_restored": restored,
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
        agent_config = self._effective_agent_config(session)
        _workspace_id, workspace = self.agents.session_workspace(session)
        workspace.mkdir(parents=True, exist_ok=True)
        self._commit_staged_revert(session_id, row, agent_config, workspace)
        self._schedule_parent_wake(session_id)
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
            title = self._clip_title(prompt.replace("\n", " ")) or "新建会话"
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

    @staticmethod
    def _human_content_from_stored(content: str, stored_images: Any) -> str | list[dict[str, Any]]:
        if not isinstance(stored_images, list) or not stored_images:
            return content
        pattern = re.compile(r"^data:(image/[A-Za-z0-9.+-]+);base64,(.+)$", re.IGNORECASE)
        blocks: list[dict[str, Any]] = []
        if content.strip():
            blocks.append({"type": "text", "text": content})
        for image in stored_images:
            if not isinstance(image, dict):
                continue
            data_url = image.get("data_url")
            if not isinstance(data_url, str):
                continue
            match = pattern.match(data_url)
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
        return blocks if blocks else content

    def _pop_steer_messages(
        self, session_id: str, run_id: str | None, workspace: Path | None = None
    ) -> list[HumanMessage]:
        popped: list[tuple[str, dict[str, Any]]] = []
        with self.db.connection() as conn:
            rows = conn.execute(
                "SELECT * FROM messages WHERE session_id=? AND role='user' AND status='queued' "
                "ORDER BY seq",
                (session_id,),
            ).fetchall()
            for row in rows:
                try:
                    payload = json.loads(row["content_json"])
                except (TypeError, json.JSONDecodeError):
                    continue
                if not isinstance(payload, dict) or payload.get("delivery") != "steer":
                    continue
                payload.pop("queued", None)
                payload.pop("delivery", None)
                conn.execute(
                    "UPDATE messages SET status='completed', run_id=?, content_json=? WHERE id=?",
                    (
                        run_id,
                        json.dumps(payload, ensure_ascii=False),
                        row["id"],
                    ),
                )
                popped.append((str(row["id"]), payload))
            if popped:
                conn.commit()
            else:
                conn.commit()
        messages: list[HumanMessage] = []
        for message_id, payload in popped:
            text = str(payload.get("text") or "")
            if workspace is not None:
                text = self._expand_file_references(text, workspace)
            content = self._human_content_from_stored(text, payload.get("images"))
            messages.append(HumanMessage(content=content, id=message_id))
            self._append_event(
                session_id,
                "message.injected",
                {"message_id": message_id, "content": text, "delivery": "steer"},
                run_id,
            )
        return messages

    def _has_queued_main_messages(self, session_id: str) -> bool:
        with self.db.connection() as conn:
            row = conn.execute(
                "SELECT 1 FROM messages WHERE session_id=? AND role='user' AND status='queued' "
                "LIMIT 1",
                (session_id,),
            ).fetchone()
        return row is not None

    def _claim_queued_main_message(self, session_id: str) -> tuple[str, str, str, Any] | None:
        with self._session_lock(session_id):
            session = self.agents.get_session_row(session_id)
            if str(session["status"]) in ("running", "waiting_input"):
                return None
            with self.db.connection() as conn:
                row = conn.execute(
                    "SELECT * FROM messages WHERE session_id=? AND role='user' "
                    "AND status='queued' ORDER BY seq LIMIT 1",
                    (session_id,),
                ).fetchone()
            if row is None:
                return None
            try:
                payload = json.loads(row["content_json"])
            except (TypeError, json.JSONDecodeError):
                payload = {}
            if not isinstance(payload, dict):
                payload = {}
            text = str(payload.get("text") or "")
            images = payload.get("images")
            payload.pop("queued", None)
            payload.pop("delivery", None)
            run_id = f"run_{uuid.uuid4().hex[:16]}"
            now = _now()
            with self.db.connection() as conn:
                conn.execute(
                    "INSERT INTO runs(id, session_id, agent_id, status, trigger, started_at) "
                    "VALUES(?, ?, ?, 'running', 'user', ?)",
                    (run_id, session_id, str(session["agent_id"]), now),
                )
                conn.execute(
                    "UPDATE messages SET run_id=?, status='completed', content_json=? WHERE id=?",
                    (
                        run_id,
                        json.dumps(payload, ensure_ascii=False),
                        row["id"],
                    ),
                )
                conn.execute(
                    "UPDATE sessions SET status='running', updated_at=? WHERE id=?",
                    (now, session_id),
                )
                conn.commit()
            self._append_event(
                session_id,
                "run.started",
                {"run_id": run_id, "trigger": "queued"},
                run_id,
            )
            return run_id, str(row["id"]), text, images

    def _schedule_main_queue_worker(self, session_id: str) -> None:
        with self._main_worker_lock:
            if session_id in self._main_workers:
                return
            if not self._has_queued_main_messages(session_id):
                return
            self._main_workers.add(session_id)
        thread = threading.Thread(
            target=self._main_queue_worker,
            args=(session_id,),
            daemon=True,
            name=f"main-queue-{session_id}",
        )
        self._start_tracked_thread(thread)

    def _main_queue_worker(self, session_id: str) -> None:
        try:
            while True:
                claimed = self._claim_queued_main_message(session_id)
                if claimed is None:
                    break
                run_id, message_id, text, images = claimed
                session = self.agents.get_session_row(session_id)
                agent_config = self._effective_agent_config(session)
                _workspace_id, workspace = self.agents.session_workspace(session)
                workspace.mkdir(parents=True, exist_ok=True)
                if not self._session_value(session, "parent_session_id"):
                    self._create_workspace_snapshot(session_id, message_id, workspace)
                expanded_text = self._expand_file_references(text, workspace)
                input_payload = {
                    "messages": [
                        HumanMessage(
                            content=self._human_content_from_stored(expanded_text, images),
                            id=message_id,
                        )
                    ]
                }
                outcome = self._execute_run(
                    session_id, run_id, agent_config, workspace, input_payload
                )
                if outcome.status in ("failed", "cancelled", "interrupted"):
                    break
        except Exception as exc:
            logger.warning("main queue worker failed session=%s: %s", session_id, exc)
        finally:
            with self._main_worker_lock:
                self._main_workers.discard(session_id)
            try:
                if self._has_queued_main_messages(session_id):
                    self._schedule_main_queue_worker(session_id)
            except Exception:
                pass

    def _create_workspace_snapshot(self, session_id: str, message_id: str, workspace: Path) -> None:
        commit = capture_git_snapshot(workspace)
        if not commit:
            return
        now = _now()
        with self.db.connection() as conn:
            conn.execute(
                "INSERT OR REPLACE INTO workspace_snapshots("
                "id, session_id, message_id, git_commit, workspace_path, created_at) "
                "VALUES(?, ?, ?, ?, ?, ?)",
                (
                    f"snp_{uuid.uuid4().hex[:16]}",
                    session_id,
                    message_id,
                    commit,
                    str(workspace),
                    now,
                ),
            )
            conn.commit()

    def _restore_workspace_snapshot(
        self, session_id: str, message_id: str, workspace: Path
    ) -> bool:
        with self.db.connection() as conn:
            row = conn.execute(
                "SELECT git_commit FROM workspace_snapshots WHERE session_id=? AND message_id=?",
                (session_id, message_id),
            ).fetchone()
        if row is None:
            return False
        return restore_git_snapshot(workspace, str(row["git_commit"]))

    def _check_remote_privacy(
        self,
        agent_id: str,
        agent_config: dict[str, Any],
        provider_row: Any,
        confirm_remote: bool,
    ) -> None:
        if bool(provider_row["is_local"]):
            return
        provider_name = str(provider_row["name"])
        if bool(agent_config.get("local_only", False)):
            raise ApiError(
                code="privacy.local_only",
                message=(
                    "当前 Agent 已设置“仅允许本地模型”，但当前模型来自远程供应商"
                    f"「{provider_name}」"
                ),
                hint="请切换为本地模型，或关闭该 Agent 的“仅允许本地模型”设置",
                status_code=403,
            )
        raw = agent_config.get("remote_consent_providers")
        consented = {str(item) for item in raw} if isinstance(raw, list) else set()
        if str(provider_row["id"]) in consented:
            return
        if not confirm_remote:
            raise ApiError(
                code="privacy.remote_confirmation_required",
                message=(f"即将把对话与工具结果发送到远程供应商「{provider_name}」，请确认后继续"),
                hint="确认后将按 Agent/供应商记住该选择，可在 Agent 编辑中启用“仅允许本地模型”",
                status_code=409,
            )

    _FILE_REF_RE = re.compile(
        r"(?<![\w@])@([A-Za-z0-9_./\\-]+)(?:#L?(\d+)(?:-L?(\d+))?|:(\d+)(?:-(\d+))?)?"
    )

    @staticmethod
    def _is_sensitive_reference(raw_path: str) -> bool:
        lowered = raw_path.replace("\\", "/").lower()
        parts = lowered.split("/")
        name = parts[-1] if parts else lowered
        return (
            name == ".env"
            or name.startswith(".env.")
            or name.endswith((".pem", ".key", ".p12", ".pfx"))
            or name.startswith("id_rsa")
            or name.startswith("id_ed25519")
            or ".ssh" in parts
            or name in {".npmrc", ".pypirc", ".netrc", "credentials", "secrets"}
        )

    def _expand_file_references(self, content: str, workspace: Path) -> str:
        if "@" not in content:
            return content
        root = workspace.resolve()
        blocks: list[str] = []
        for match in self._FILE_REF_RE.finditer(content):
            raw_path = match.group(1).strip()
            if not raw_path or self._is_sensitive_reference(raw_path):
                continue
            try:
                # Leading "/" is the virtual workspace root used by tool paths.
                resolved = (root / raw_path.lstrip("/")).resolve()
                relative = resolved.relative_to(root).as_posix()
            except (OSError, ValueError):
                continue
            if not resolved.is_file():
                continue
            try:
                raw = resolved.read_bytes()
                if len(raw) > 512 * 1024:
                    raw = raw[: 512 * 1024]
                text = raw.decode("utf-8", errors="replace")
            except OSError:
                continue
            start_raw = match.group(2) or match.group(4)
            end_raw = match.group(3) or match.group(5)
            lines = text.splitlines()
            total = len(lines)
            start = max(1, int(start_raw)) if start_raw else 1
            end = min(total, int(end_raw)) if end_raw else min(total, start + 199)
            if end < start:
                start, end = end, start
            slice_lines = lines[start - 1 : min(end, start + 199)]
            if len(slice_lines) > 200:
                slice_lines = slice_lines[:200]
            rendered = "\n".join(slice_lines)
            if len(rendered) > 20_000:
                rendered = rendered[:20_000] + "\n[truncated]"
            range_note = f"L{start}-L{start + len(slice_lines) - 1}" if slice_lines else "empty"
            blocks.append(
                f'<file-reference path="/{relative}" lines="{range_note}">\n'
                f"```\n{rendered}\n```\n</file-reference>"
            )
            if len(blocks) >= 8:
                break
        if not blocks:
            return content
        return (
            content
            + "\n\nReferenced workspace files (expanded from @ references; read-only context):\n\n"
            + "\n\n".join(blocks)
        )

    def list_workspace_files(
        self, session_id: str, query: str = "", limit: int = 20
    ) -> list[dict[str, str]]:
        session = self.agents.get_session_row(session_id)
        _workspace_id, workspace = self.agents.session_workspace(session)
        root = workspace.resolve()
        needle = query.strip().casefold()
        matches: list[tuple[int, str]] = []
        skip_dirs = {
            ".git",
            "node_modules",
            ".venv",
            "venv",
            "dist",
            "build",
            ".turbo",
            "__pycache__",
            ".next",
            ".cache",
            "target",
        }
        count = 0
        for walk_root, dirs, files in os.walk(root, followlinks=False):
            dirs[:] = [item for item in dirs if item not in skip_dirs]
            for name in files:
                count += 1
                if count > 20_000:
                    break
                path = Path(walk_root) / name
                try:
                    relative = path.relative_to(root).as_posix()
                except ValueError:
                    continue
                lowered = relative.casefold()
                if needle and needle not in lowered:
                    continue
                score = (
                    0
                    if lowered.startswith(needle)
                    else (1 if name.casefold().startswith(needle) else 2)
                )
                matches.append((score, relative))
            if count > 20_000:
                break
        matches.sort(key=lambda item: (item[0], len(item[1]), item[1]))
        return [
            {"path": "/" + relative, "name": Path(relative).name}
            for _score, relative in matches[: max(1, min(limit, 100))]
        ]

    def list_workspace_commands(self, session_id: str) -> list[dict[str, str]]:
        session = self.agents.get_session_row(session_id)
        _workspace_id, workspace = self.agents.session_workspace(session)
        return [
            {
                "name": command.name,
                "description": command.description,
                "path": command.relative_path,
            }
            for command in scan_workspace_commands(workspace)
        ]

    def expand_workspace_command(
        self, session_id: str, name: str, arguments: str = ""
    ) -> dict[str, str]:
        session = self.agents.get_session_row(session_id)
        _workspace_id, workspace = self.agents.session_workspace(session)
        command = find_workspace_command(workspace, name)
        prompt = render_command_prompt(command, arguments)
        if len(prompt) > MAX_EXPANDED_PROMPT_CHARS:
            raise ApiError(
                code="command.too_large",
                message="展开后的命令提示词超过单条消息上限（200000 字符）",
                hint="减少命令参数或拆分任务后重试",
                status_code=422,
            )
        return {
            "name": command.name,
            "description": command.description,
            "path": command.relative_path,
            "prompt": prompt,
        }

    def run_user_shell(
        self, session_id: str, command: str, timeout: float = 120.0
    ) -> dict[str, Any]:
        session = self.agents.get_session_row(session_id)
        if not command.strip():
            raise ApiError(code="validation", message="命令不能为空", status_code=422)
        _workspace_id, workspace = self.agents.session_workspace(session)
        workspace.mkdir(parents=True, exist_ok=True)
        import subprocess

        try:
            proc = subprocess.run(
                command,
                shell=True,
                cwd=str(workspace),
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=max(1.0, min(float(timeout), 600.0)),
                check=False,
            )
            output = (proc.stdout or "") + (proc.stderr or "")
            if proc.returncode != 0:
                output = f"{output}\n[exit code {proc.returncode}]".strip()
            exit_code = proc.returncode
        except subprocess.TimeoutExpired as exc:
            partial = exc.stdout or ""
            stdout = (
                partial.decode("utf-8", errors="replace") if isinstance(partial, bytes) else partial
            )
            output = f"{stdout}\n[process timed out after {timeout}s]".strip()
            exit_code = -1
        if len(output) > 30_000:
            output = output[:28_800] + "\n[output truncated]\n" + output[-1200:]
        output = output or "(no output)"
        display = f"! {command}\n{output}"
        self._append_message(
            session_id,
            "notice",
            {
                "type": "notice",
                "notice_kind": "user_shell",
                "text": display,
                "command": command,
                "exit_code": exit_code,
            },
            None,
        )
        self._append_event(
            session_id,
            "user.shell",
            {"command": command, "exit_code": exit_code, "output": output[:2000]},
            None,
        )
        return {
            "session_id": session_id,
            "command": command,
            "output": output,
            "exit_code": exit_code,
        }

    def ask_side_question(
        self, session_id: str, content: str, *, confirm_remote: bool = False
    ) -> dict[str, Any]:
        if not content.strip():
            raise ApiError(code="validation", message="侧问内容不能为空", status_code=422)
        session = self.agents.get_session_row(session_id)
        if str(session["status"]) in ("running", "waiting_input"):
            raise ApiError(
                code="conflict.agent_running",
                message="当前会话运行中，暂时不能发起 /btw 侧问",
                status_code=409,
            )
        agent_id = str(session["agent_id"])
        agent_config = self._effective_agent_config(session)
        provider_row, model_row = self._resolve_model_rows(agent_config)
        self._check_remote_privacy(agent_id, agent_config, provider_row, confirm_remote)
        if not bool(provider_row["is_local"]):
            self.agents.record_remote_consent(agent_id, str(provider_row["id"]))
        model = self.model_factory(agent_config, provider_row, model_row)
        with self.db.connection() as conn:
            rows = conn.execute(
                "SELECT * FROM messages WHERE session_id=? AND reverted_at IS NULL "
                "AND role IN ('user', 'assistant') ORDER BY seq DESC LIMIT 20",
                (session_id,),
            ).fetchall()
        history = list(reversed(self._db_rows_to_graph_messages(list(rows))))
        question = (
            "The user asks a side question for quick clarification. Answer concisely and do "
            "not modify files or run tools. This answer is ephemeral and will not be added "
            "to the conversation history.\n\n"
            f"{content}"
        )
        try:
            response = model.invoke([*history, HumanMessage(content=question)])
        except ModelError as exc:
            raise _model_api_error(exc) from exc
        answer = getattr(response, "text", None)
        if not isinstance(answer, str):
            raw_content = getattr(response, "content", "")
            answer = raw_content if isinstance(raw_content, str) else str(raw_content)
        return {"session_id": session_id, "answer": answer, "ephemeral": True}

    def snapshot_status(self, session_id: str) -> dict[str, Any]:
        self.agents.get_session_row(session_id)
        return self.snapshots.status(session_id)

    def undo_session(self, session_id: str) -> dict[str, Any]:
        session = self.agents.get_session_row(session_id)
        if str(session["status"]) in ("running", "waiting_input"):
            raise ApiError(
                code="conflict.agent_running",
                message="会话正在运行或等待输入，暂时不能撤销",
                status_code=409,
            )
        _workspace_id, workspace = self.agents.session_workspace(session)
        workspace.mkdir(parents=True, exist_ok=True)
        try:
            result = self.snapshots.undo(session_id, workspace)
        except ValueError as exc:
            raise ApiError(code="validation", message=str(exc), status_code=400) from exc
        result["session_id"] = session_id
        result["action"] = "undo"
        result["message"] = (
            f"已撤销文件步骤 {result.get('from_step')}，恢复到步骤 {result.get('to_step')}"
        )
        restored_info = result.pop("restored", {})
        result["restored_files"] = int(restored_info.get("restored_files", 0))
        result["skipped_files"] = int(restored_info.get("skipped_files", 0))
        self._append_event(session_id, "snapshot.undone", result, None)
        return result

    def redo_session(self, session_id: str) -> dict[str, Any]:
        session = self.agents.get_session_row(session_id)
        if str(session["status"]) in ("running", "waiting_input"):
            raise ApiError(
                code="conflict.agent_running",
                message="会话正在运行或等待输入，暂时不能重做",
                status_code=409,
            )
        _workspace_id, workspace = self.agents.session_workspace(session)
        workspace.mkdir(parents=True, exist_ok=True)
        try:
            result = self.snapshots.redo(session_id, workspace)
        except ValueError as exc:
            raise ApiError(code="validation", message=str(exc), status_code=400) from exc
        result["session_id"] = session_id
        result["action"] = "redo"
        result["message"] = f"已重做到文件步骤 {result.get('step')}"
        restored_info = result.pop("restored", {})
        result["restored_files"] = int(restored_info.get("restored_files", 0))
        result["skipped_files"] = int(restored_info.get("skipped_files", 0))
        self._append_event(session_id, "snapshot.redone", result, None)
        return result

    def run_prompt(
        self,
        session_id: str,
        content: str,
        images: list[PromptImage] | None = None,
        *,
        delivery: str = "queue",
        confirm_remote: bool = False,
    ) -> PromptOut:
        images = images or []
        with self._session_lock(session_id):
            session = self.agents.get_session_row(session_id)
            with self.db.connection() as conn:
                pending_interaction = conn.execute(
                    "SELECT id FROM interactions WHERE session_id=? AND status='pending' LIMIT 1",
                    (session_id,),
                ).fetchone()
            if pending_interaction is not None or str(session["status"]) == "waiting_input":
                raise ApiError(
                    code="conflict.pending_interaction",
                    message="当前会话有待处理的交互，请先完成审批或回答",
                    status_code=409,
                )
            agent_id = str(session["agent_id"])
            agent_config = self._effective_agent_config(session)
            self.agents.validate_agent_tools_ready(agent_id)
            provider_row, model_row = self._resolve_model_rows(agent_config)
            self._check_remote_privacy(agent_id, agent_config, provider_row, confirm_remote)
            if not bool(provider_row["is_local"]):
                self.agents.record_remote_consent(agent_id, str(provider_row["id"]))
                agent_config = self._effective_agent_config(session)
            if images:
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
            _workspace_id, workspace = self.agents.session_workspace(session)
            workspace.mkdir(parents=True, exist_ok=True)
            self._commit_staged_revert_if_any(session_id, agent_config, workspace)
            model_content = self._expand_file_references(content, workspace)

            with self._cancel_lock:
                active_run = session_id in self._cancel_events
            if active_run or str(session["status"]) == "running":
                effective_delivery = "steer" if delivery == "steer" else "queue"
                message_content: dict[str, Any] = {
                    "type": "text",
                    "text": content,
                    "queued": True,
                    "delivery": effective_delivery,
                }
                if model_content != content:
                    message_content["model_text"] = model_content
                if images:
                    message_content["images"] = [
                        {
                            "data_url": image.data_url,
                            "filename": image.filename,
                            "mime_type": image.mime_type,
                        }
                        for image in images
                    ]
                with self.db.connection() as conn:
                    seq = self._next_seq(conn, "messages", session_id)
                    message_id = f"msg_{uuid.uuid4().hex[:16]}"
                    conn.execute(
                        "INSERT INTO messages("
                        "id, session_id, run_id, role, content_json, status, created_at, seq) "
                        "VALUES(?, ?, NULL, 'user', ?, 'queued', ?, ?)",
                        (
                            message_id,
                            session_id,
                            json.dumps(message_content, ensure_ascii=False),
                            _now(),
                            seq,
                        ),
                    )
                    conn.commit()
                self._append_event(
                    session_id,
                    "message.user",
                    {
                        "message_id": message_id,
                        "content": content,
                        "queued": True,
                        "delivery": effective_delivery,
                        "image_count": len(images),
                        "images": [
                            {"filename": image.filename, "mime_type": image.mime_type}
                            for image in images
                        ],
                    },
                    None,
                )
                return PromptOut(run_id="", status="queued")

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

            message_content = {"type": "text", "text": content}
            if model_content != content:
                message_content["model_text"] = model_content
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
                        {"filename": image.filename, "mime_type": image.mime_type}
                        for image in images
                    ],
                },
                run_id,
            )
            self._append_event(session_id, "run.started", {"run_id": run_id}, run_id)
            if not self._session_value(session, "subagent_type"):
                self._ensure_auto_title(session_id, agent_config, content or "图片消息")
            if not self._session_value(session, "parent_session_id"):
                self._create_workspace_snapshot(session_id, user_message_id, workspace)

            input_payload = {
                "messages": [
                    HumanMessage(
                        content=self._human_content(model_content, images),
                        id=user_message_id,
                    )
                ]
            }
        return self._execute_run(session_id, run_id, agent_config, workspace, input_payload)

    def resume_interaction(self, interaction_id: str, reply: InteractionReplyIn) -> PromptOut:
        with self.db.connection() as conn:
            row = conn.execute(
                "SELECT * FROM interactions WHERE id=?", (interaction_id,)
            ).fetchone()
        interaction_session_id = str(row["session_id"]) if row is not None else ""
        response = reply.model_dump()
        with self._session_lock(interaction_session_id or f"interaction-{interaction_id}"):
            with self.db.connection() as conn:
                row = conn.execute(
                    "SELECT * FROM interactions WHERE id=?", (interaction_id,)
                ).fetchone()
            if row is None:
                raise ApiError(code="not_found", message="交互不存在", status_code=404)
            if row["status"] != "pending":
                raise ApiError(code="conflict", message="该交互已处理", status_code=409)
            request = self._normalize_interaction_request(json.loads(row["request_json"]))
            try:
                validate_interaction_response(request, response)
            except InteractionValidationError as exc:
                raise ApiError(
                    code="validation",
                    message=f"交互回答不合法: {exc}",
                    status_code=422,
                ) from exc

            metadata = request.get("metadata") if isinstance(request.get("metadata"), dict) else {}
            origin_raw = metadata.get("origin_session_id")
            origin_session_id = origin_raw if isinstance(origin_raw, str) and origin_raw else None
            target_session_id = origin_session_id or str(row["session_id"])
            run_id = str(row["run_id"]) if row["run_id"] else f"run_{uuid.uuid4().hex[:16]}"
            session = self.agents.get_session_row(target_session_id)
            agent_id = str(session["agent_id"])
            agent_config = self._effective_agent_config(session)
            self.agents.validate_agent_tools_ready(agent_id)
            _workspace_id, workspace = self.agents.session_workspace(session)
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
                    (now, target_session_id),
                )
                if target_session_id != interaction_session_id:
                    remaining = conn.execute(
                        "SELECT 1 FROM interactions WHERE session_id=? "
                        "AND status='pending' LIMIT 1",
                        (interaction_session_id,),
                    ).fetchone()
                    if remaining is None:
                        conn.execute(
                            "UPDATE sessions SET status='idle', updated_at=? "
                            "WHERE id=? AND status='waiting_input'",
                            (now, interaction_session_id),
                        )
                conn.commit()
            resolved_payload: dict[str, Any] = {
                "interaction_id": interaction_id,
                "response": response,
            }
            if origin_session_id:
                resolved_payload["origin_session_id"] = origin_session_id
            self._append_event(
                interaction_session_id,
                "interaction.resolved",
                resolved_payload,
                run_id,
            )
            if target_session_id != interaction_session_id:
                self._append_event(
                    target_session_id,
                    "interaction.resolved",
                    resolved_payload,
                    run_id,
                )
            return self._execute_run(
                target_session_id,
                run_id,
                agent_config,
                workspace,
                resume_with_interaction(response),
                repair_dangling=False,
            )

    def request_cancel(self, session_id: str) -> SessionInterruptOut:
        self.agents.get_session_row(session_id)
        descendants = self._descendant_session_ids(session_id)
        targets = [session_id, *descendants]
        hit_session = False
        hit_descendant = False
        with self._cancel_lock:
            for target in targets:
                cancel_event = self._cancel_events.get(target)
                if cancel_event is not None:
                    cancel_event.set()
                    if target == session_id:
                        hit_session = True
                    else:
                        hit_descendant = True
        if hit_session or hit_descendant:
            if hit_descendant:
                with self._subagent_lock:
                    for target in descendants:
                        self._suppress_reports.add(target)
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
                message="已发送取消请求（含子智能体）" if hit_descendant else "已发送取消请求",
            )

        def interaction_origin(row: Any) -> str:
            try:
                request = json.loads(row["request_json"])
            except (TypeError, json.JSONDecodeError):
                return str(row["session_id"])
            metadata = request.get("metadata") if isinstance(request, dict) else None
            origin = metadata.get("origin_session_id") if isinstance(metadata, dict) else None
            return origin if isinstance(origin, str) and origin else str(row["session_id"])

        descendant_set = set(descendants)
        with self.db.connection() as conn:
            all_pending = conn.execute(
                "SELECT * FROM interactions WHERE status='pending' ORDER BY rowid DESC"
            ).fetchall()
        pending = [
            row
            for row in all_pending
            if str(row["session_id"]) == session_id
            or interaction_origin(row) == session_id
            or interaction_origin(row) in descendant_set
        ]
        if pending:
            now = _now()
            primary_run_id = str(pending[0]["run_id"]) if pending[0]["run_id"] else None
            responses: list[tuple[str, str, dict[str, Any]]] = []
            run_sessions: dict[str, str] = {}
            session_targets: set[str] = {session_id}
            with self.db.connection() as conn:
                for row in pending:
                    origin_id = interaction_origin(row)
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
                    responses.append((str(row["id"]), origin_id, response))
                    session_targets.add(str(row["session_id"]))
                    session_targets.add(origin_id)
                    if row["run_id"]:
                        run_row = conn.execute(
                            "SELECT session_id FROM runs WHERE id=?", (row["run_id"],)
                        ).fetchone()
                        if run_row is not None:
                            run_sessions[str(row["run_id"])] = str(run_row["session_id"])
                            session_targets.add(str(run_row["session_id"]))
                for run_id, run_session_id in run_sessions.items():
                    conn.execute(
                        "UPDATE runs SET status='cancelled', finished_at=?, "
                        "error_code='run.cancelled', error_message='用户取消运行', "
                        "checkpoint_ref=? WHERE id=?",
                        (
                            now,
                            self._latest_checkpoint_id(run_session_id),
                            run_id,
                        ),
                    )
                    conn.execute(
                        "UPDATE tool_calls SET status='cancelled', finished_at=? "
                        "WHERE run_id=? AND status IN ('pending','awaiting_approval','running')",
                        (now, run_id),
                    )
                for target in session_targets:
                    conn.execute(
                        "UPDATE sessions SET status='idle', updated_at=? WHERE id=?",
                        (now, target),
                    )
                conn.commit()
            for interaction_id, origin_id, response in responses:
                self._append_event(
                    session_id,
                    "interaction.cancelled",
                    {"interaction_id": interaction_id, "response": response},
                    primary_run_id,
                )
                if origin_id != session_id:
                    self._append_event(
                        origin_id,
                        "interaction.cancelled",
                        {"interaction_id": interaction_id, "response": response},
                        primary_run_id,
                    )
            for run_id, run_session_id in run_sessions.items():
                self._append_event(
                    run_session_id,
                    "run.cancelled",
                    {"run_id": run_id, "status": "cancelled"},
                    run_id,
                )
                if run_session_id != session_id:
                    self._append_event(
                        session_id,
                        "run.cancelled",
                        {"run_id": run_id, "status": "cancelled"},
                        run_id,
                    )
            return SessionInterruptOut(
                session_id=session_id,
                cancelled=True,
                run_id=primary_run_id,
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
