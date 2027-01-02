"""Subagent definitions, allowlist filtering and the background ``subagent`` tool.

The design follows OpenCode 2.6.x subagent semantics while reusing freestudio
sessions, events, permission approvals and checkpoints:

* subagents run in an isolated child session with fresh context;
* a subagent call always returns immediately with the child ``sessionID`` and a
  ``<background-result kind="subagent">`` report is delivered to the parent
  when the child goes idle (and after each later round of work);
* callers pass the returned ``sessionID`` to continue a running or finished
  child, and the parent's child relationship is verified server-side;
* only agents with mode ``subagent``/``all`` can run as subagents in OpenCode;
  here the available subagent definitions are ``general``, ``explore`` and any
  custom entries in ``agent.json``'s ``subagents`` object;
* delegation depth and per-parent concurrency are bounded.
"""

from __future__ import annotations

import json
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from freechain.agents.middleware.base import AgentMiddleware
from freechain.tools import Tool, ToolException, ToolRuntime
from pydantic import AliasChoices, BaseModel, ConfigDict, Field

DEFAULT_SUBAGENT_DEPTH = 2
DEFAULT_SUBAGENT_MAX_CONCURRENT = 4

GENERAL_SYSTEM_PROMPT = (
    "You are a general-purpose subagent spawned by another session. Work on the "
    "delegated task in isolation with a fresh context. Use the available tools as "
    "needed, verify your work, and return a concise, actionable final report to the "
    "parent agent. Do not spawn additional subagents unless explicitly allowed."
)

EXPLORE_SYSTEM_PROMPT = (
    "You are a read-only exploration subagent spawned by another session. Search and "
    "read the workspace or web sources to answer the delegated question. Do not edit "
    "files or run shell commands. Return concrete findings with file paths and line "
    "references where possible, plus a concise summary for the parent agent."
)

EXPLORE_TOOLS: tuple[str, ...] = (
    "ls",
    "read_file",
    "glob_search",
    "grep_search",
    "web_fetch",
    "web_search",
    "write_todos",
    "ask_user_question",
)


@dataclass(frozen=True)
class SubagentDefinition:
    id: str
    description: str
    system_prompt: str
    tools: tuple[str, ...] | None = None
    model_pk: str | None = None
    can_delegate: bool = True
    builtin: bool = False


BUILTIN_SUBAGENTS: dict[str, SubagentDefinition] = {
    "general": SubagentDefinition(
        id="general",
        description=(
            "通用子智能体：处理研究、检索、多步骤编码或分析任务，可使用完整工具集；"
            "不能继续派生 Sub Agent。"
        ),
        system_prompt=GENERAL_SYSTEM_PROMPT,
        tools=None,
        can_delegate=False,
        builtin=True,
    ),
    "explore": SubagentDefinition(
        id="explore",
        description=(
            "只读探索子智能体：搜索、阅读代码与网页并汇报发现；不能编辑文件、执行 Shell "
            "或继续派生 Sub Agent。"
        ),
        system_prompt=EXPLORE_SYSTEM_PROMPT,
        tools=EXPLORE_TOOLS,
        can_delegate=False,
        builtin=True,
    ),
}


def _parse_frontmatter(text: str) -> tuple[dict[str, str], str]:
    lines = text.splitlines()
    if not lines or lines[0].strip() != "---":
        return {}, text
    end = None
    for index in range(1, len(lines)):
        if lines[index].strip() == "---":
            end = index
            break
    if end is None:
        raise ValueError("frontmatter missing closing ---")
    metadata: dict[str, str] = {}
    for line in lines[1:end]:
        stripped = line.strip()
        if not stripped or stripped.startswith("#"):
            continue
        if ":" not in stripped:
            raise ValueError(f"invalid frontmatter line: {line!r}")
        key, value = stripped.split(":", 1)
        key = key.strip()
        value = value.strip().strip("'\"")
        metadata[key] = value
    return metadata, "\n".join(lines[end + 1 :]).strip()


def parse_subagent_file(path: Path) -> tuple[str, dict[str, Any]]:
    """Parse an imported Markdown or JSON standalone subagent definition."""
    if not path.is_file():
        raise ValueError("subagent config file not found")
    suffix = path.suffix.lower()
    if suffix == ".json":
        data = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(data, dict):
            raise ValueError("subagent JSON must be an object")
        name = str(data.get("id") or data.get("name") or path.stem).strip()
        raw = dict(data)
        raw["name"] = name
        return name, raw
    if suffix in (".md", ".markdown"):
        metadata, body = _parse_frontmatter(path.read_text(encoding="utf-8"))
        name = str(metadata.get("name") or metadata.get("id") or path.stem).strip()
        raw: dict[str, Any] = {
            "name": name,
            "description": metadata.get("description", ""),
            "system_prompt": body,
        }
        if metadata.get("model") or metadata.get("model_pk"):
            raw["model_pk"] = metadata.get("model_pk") or metadata.get("model")
        tools_raw = metadata.get("tools")
        if tools_raw:
            text = tools_raw.strip()
            if text.startswith("["):
                try:
                    raw["tools"] = json.loads(text)
                except json.JSONDecodeError:
                    raw["tools"] = [
                        item.strip() for item in text.strip("[]").split(",") if item.strip()
                    ]
            else:
                raw["tools"] = [item.strip() for item in text.split(",") if item.strip()]
        if "can_delegate" in metadata:
            raw["can_delegate"] = metadata["can_delegate"].lower() in ("true", "1", "yes")
        return name, raw
    raise ValueError("subagent config file must be .md or .json")


def load_subagent_files(directory: Path) -> dict[str, dict[str, Any]]:
    if not directory.is_dir():
        return {}
    result: dict[str, dict[str, Any]] = {}
    for path in sorted(directory.iterdir(), key=lambda item: item.name):
        if path.name.startswith("."):
            continue
        if not path.is_file() or path.suffix.lower() not in (".md", ".markdown", ".json"):
            continue
        try:
            name, raw = parse_subagent_file(path)
        except (OSError, ValueError, json.JSONDecodeError):
            continue
        if name:
            raw["source_file"] = path.name
            result[name] = raw
    return result


def resolve_subagent_definitions(
    agent_config: Mapping[str, Any],
    subagent_dir: Path | None = None,
) -> dict[str, SubagentDefinition]:
    """Return built-in plus file/inline configured subagent definitions."""
    definitions: dict[str, SubagentDefinition] = dict(BUILTIN_SUBAGENTS)
    raw_custom: dict[str, Any] = {}
    if subagent_dir is not None:
        raw_custom.update(load_subagent_files(subagent_dir))
    inline = agent_config.get("subagents")
    if isinstance(inline, Mapping):
        raw_custom.update({str(key): value for key, value in inline.items()})
    if not raw_custom:
        return definitions
    for raw_name, raw in raw_custom.items():
        if not isinstance(raw_name, str) or not raw_name.strip() or not isinstance(raw, Mapping):
            continue
        name = raw_name.strip()
        base = definitions.get(name)
        description = raw.get("description")
        if not isinstance(description, str) or not description.strip():
            description = base.description if base is not None else f"自定义子智能体 {name}"
        raw_prompt = raw.get("system_prompt") or raw.get("system") or raw.get("prompt")
        if isinstance(raw_prompt, str) and raw_prompt.strip():
            system_prompt = raw_prompt.strip()
        elif base is not None:
            system_prompt = base.system_prompt
        else:
            system_prompt = GENERAL_SYSTEM_PROMPT
        raw_tools = raw.get("tools")
        if isinstance(raw_tools, list):
            tools: tuple[str, ...] | None = tuple(
                str(item) for item in raw_tools if isinstance(item, str) and item.strip()
            )
        elif base is not None:
            tools = base.tools
        else:
            tools = None
        raw_model = raw.get("model_pk") or raw.get("model")
        model_pk = (
            str(raw_model).strip() if isinstance(raw_model, str) and raw_model.strip() else None
        )
        if model_pk is None and base is not None:
            model_pk = base.model_pk
        if "can_delegate" in raw:
            can_delegate = bool(raw.get("can_delegate"))
        elif base is not None:
            can_delegate = base.can_delegate
        else:
            can_delegate = True
        definitions[name] = SubagentDefinition(
            id=name,
            description=description.strip(),
            system_prompt=system_prompt,
            tools=tools,
            model_pk=model_pk,
            can_delegate=can_delegate,
            builtin=base.builtin if base is not None else False,
        )
    return definitions


def subagent_depth_limit(agent_config: Mapping[str, Any]) -> int:
    raw = agent_config.get("subagent_depth")
    if raw is None:
        experimental = agent_config.get("experimental")
        if isinstance(experimental, Mapping):
            raw = experimental.get("subagent_depth")
    try:
        value = int(raw)
    except (TypeError, ValueError):
        return DEFAULT_SUBAGENT_DEPTH
    return max(1, value)


def subagent_max_concurrent(agent_config: Mapping[str, Any]) -> int:
    raw = agent_config.get("subagent_max_concurrent")
    if raw is None:
        experimental = agent_config.get("experimental")
        if isinstance(experimental, Mapping):
            raw = experimental.get("subagent_max_concurrent")
    try:
        value = int(raw)
    except (TypeError, ValueError):
        return DEFAULT_SUBAGENT_MAX_CONCURRENT
    return max(1, value)


def render_background_result(
    child_session_id: str,
    *,
    state: str,
    description: str,
    body: str,
) -> str:
    escaped_description = description.replace('"', "&quot;")
    return (
        f'<background-result kind="subagent" sessionID="{child_session_id}" '
        f'state="{state}" description="{escaped_description}">\n'
        f"{body}\n"
        "</background-result>"
    )


def background_launch_result(child_session_id: str) -> str:
    return (
        f"The subagent is working in the background (sessionID: {child_session_id}). "
        'You will receive a <background-result kind="subagent"> message when it goes '
        "idle, and again after each later round of work.\n"
        "DO NOT sleep, poll, proactively check on its progress, or duplicate this "
        "subagent's work.\n"
        "Work on non-overlapping tasks, or briefly tell the user what you launched and "
        "end your response.\n"
        "To send it follow-ups or change its instructions while it runs, call subagent "
        "again with this sessionID."
    )


def subagent_tool_description(definitions: Mapping[str, SubagentDefinition]) -> str:
    lines = [
        "Spawn a subagent in an isolated child session to work on the specified task.",
        (
            "Subagents always run in the background: the call returns immediately with a "
            'sessionID, and you receive a `<background-result kind="subagent">` message '
            "when the child goes idle, including after later work."
        ),
        (
            "New child sessions start with fresh context, so include all relevant context "
            "and instructions when you don't pass a sessionID."
        ),
        (
            "Pass the returned sessionID to continue that specific child conversation. A "
            "follow-up to a running child is queued and joins its work."
        ),
        (
            "Work on non-overlapping tasks, or briefly tell the user what you launched and "
            "end your response. Do not sleep, poll, or proactively check on the child's "
            "progress."
        ),
        "Available subagents:",
    ]
    for definition in definitions.values():
        lines.append(f"- {definition.id}: {definition.description}")
    return "\n".join(lines)


class SubagentToolInput(BaseModel):
    """Arguments for the ``subagent`` tool."""

    model_config = ConfigDict(populate_by_name=True)

    agent: str = Field(
        validation_alias=AliasChoices("agent", "subagent_type"),
        serialization_alias="agent",
        description=(
            "The type of specialized subagent to use for this task. Pick one of the "
            "available subagent ids from the tool description."
        ),
    )
    description: str = Field(
        description="A short 3-5 word label for the task, displayed to the user."
    )
    prompt: str = Field(
        description=(
            "The complete task for the subagent to perform. Child sessions start with "
            "fresh context, so include all needed context and instructions."
        )
    )
    model: str | None = Field(
        default=None,
        description=(
            "Optional freestudio model pk or provider/model reference. Omit unless the "
            "user explicitly asks for a particular model."
        ),
    )
    sessionID: str | None = Field(
        default=None,
        validation_alias=AliasChoices("sessionID", "session_id"),
        serialization_alias="sessionID",
        description=(
            "Send a follow-up to an existing child subagent session (running or "
            "finished). Omit to start a new child session."
        ),
    )


class SubagentToolMiddleware(AgentMiddleware):
    """Expose the ``subagent`` tool for spawning/continuing child sessions."""

    def __init__(
        self,
        *,
        definitions: Mapping[str, SubagentDefinition],
        spawn: Callable[..., dict[str, Any]],
        tool_name: str = "subagent",
    ) -> None:
        self.definitions = dict(definitions)
        self.spawn_callback = spawn
        self.tool_name = tool_name

        def subagent(
            agent: str,
            description: str,
            prompt: str,
            runtime: ToolRuntime,
            model: str | None = None,
            sessionID: str | None = None,
        ) -> str:
            try:
                result = self.spawn_callback(
                    agent=agent,
                    description=description,
                    prompt=prompt,
                    model=model,
                    session_id=sessionID,
                    tool_call_id=runtime.tool_call_id,
                )
            except ToolException:
                raise
            except Exception as exc:  # fail-visible tool error for the model
                raise ToolException(f"subagent failed: {type(exc).__name__}: {exc}") from exc
            return json.dumps(result, ensure_ascii=False)

        self._tool = Tool(
            subagent,
            name=tool_name,
            description=subagent_tool_description(self.definitions),
            args_schema=SubagentToolInput,
        )
        self.tools: tuple[Tool, ...] = (self._tool,)


class ToolAllowlistMiddleware(AgentMiddleware):
    """Keep only the tools explicitly allowed for a restricted subagent."""

    def __init__(self, allowed_tools: Sequence[str]) -> None:
        self.allowed_tools = {str(name) for name in allowed_tools if str(name).strip()}

    def filter_tools(self, tools: Sequence[Tool]) -> Sequence[Tool]:
        return [tool for tool in tools if getattr(tool, "name", None) in self.allowed_tools]
