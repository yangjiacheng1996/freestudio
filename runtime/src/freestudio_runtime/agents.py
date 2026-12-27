"""Builtin templates, Agent management and workspace layout."""

from __future__ import annotations

import json
import os
import shutil
import unicodedata
import uuid
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from .config import StoragePaths
from .db import Database
from .errors import ApiError
from .schemas import (
    AgentCreate,
    AgentDetailOut,
    AgentOut,
    AgentUpdate,
    DirectoryEntryOut,
    DirectoryListingOut,
    SessionCreate,
    SessionOut,
    SubagentSessionOut,
    TemplateOut,
    ToolPermissionItem,
    ToolPermissionsOut,
    ToolPermissionsUpdate,
    WorkspaceOut,
)


def _now() -> str:
    return datetime.now(UTC).isoformat()


def name_key(name: str) -> str:
    return unicodedata.normalize("NFKC", name).casefold()


BUILTIN_TEMPLATES: list[dict[str, Any]] = [
    {
        "id": "code",
        "name": "code",
        "version": "1.0.0",
        "config": {
            "description": "编程智能体（默认，核心编码闭环）",
            "system_prompt": (
                "You are the freestudio default code agent. Work carefully in the current "
                "workspace. Inspect files before editing, use tools to verify your changes, "
                "and follow project AGENTS.md instructions."
            ),
            "skills": [],
            "tools": [
                "ls",
                "read_file",
                "write_file",
                "edit_file",
                "delete_file",
                "move_file",
                "apply_patch",
                "glob_search",
                "grep_search",
                "write_todos",
                "ask_user_question",
            ],
            "tool_permission": {
                "mode": "strict",
                "default_risk": "high",
                "risk_levels": {
                    "ls": "read",
                    "read_file": "read",
                    "glob_search": "read",
                    "grep_search": "read",
                    "write_todos": "read",
                    "ask_user_question": "read",
                    "write_file": "write",
                    "edit_file": "write",
                    "delete_file": "high",
                    "move_file": "high",
                    "apply_patch": "high",
                },
                "remember_choices": True,
            },
        },
    },
    {
        "id": "general",
        "name": "general",
        "version": "1.0.0",
        "config": {
            "description": "非专一用途通用智能体",
            "system_prompt": (
                "You are the freestudio general agent. Help with a broad range of tasks, "
                "use tools when needed, and ask the user when requirements are ambiguous."
            ),
            "skills": [],
            "tools": ["ls", "read_file", "write_todos", "ask_user_question"],
            "tool_permission": {
                "mode": "strict",
                "default_risk": "high",
                "risk_levels": {
                    "ls": "read",
                    "read_file": "read",
                    "write_todos": "read",
                    "ask_user_question": "read",
                },
                "remember_choices": True,
            },
        },
    },
    {
        "id": "office",
        "name": "office",
        "version": "1.0.0",
        "config": {
            "description": "办公智能体（docx/xlsx/pptx 等办公任务）",
            "system_prompt": (
                "You are the freestudio office agent. Assist with document, spreadsheet and "
                "presentation tasks inside the workspace; verify outputs before finishing."
            ),
            "skills": [],
            "tools": ["ls", "read_file", "write_file", "write_todos", "ask_user_question"],
            "tool_permission": {
                "mode": "strict",
                "default_risk": "high",
                "risk_levels": {
                    "ls": "read",
                    "read_file": "read",
                    "write_todos": "read",
                    "ask_user_question": "read",
                    "write_file": "write",
                },
                "remember_choices": True,
            },
        },
    },
    {
        "id": "research",
        "name": "research",
        "version": "1.0.0",
        "config": {
            "description": "科研、计算与论文相关智能体",
            "system_prompt": (
                "You are the freestudio research agent. Support research, calculation and "
                "paper-related work; cite sources and state assumptions clearly."
            ),
            "skills": [],
            "tools": ["ls", "read_file", "write_file", "write_todos", "ask_user_question"],
            "tool_permission": {
                "mode": "strict",
                "default_risk": "high",
                "risk_levels": {
                    "ls": "read",
                    "read_file": "read",
                    "write_todos": "read",
                    "ask_user_question": "read",
                    "write_file": "write",
                },
                "remember_choices": True,
            },
        },
    },
]


_COMMON_TEMPLATE_TOOLS = (
    "run_command",
    "run_background_command",
    "wait_background_command",
    "browser_open",
    "browser_snapshot",
    "browser_click",
    "browser_type",
    "browser_scroll",
    "browser_screenshot",
    "web_fetch",
    "web_search",
    "subagent",
)

_COMMON_TEMPLATE_RISK_LEVELS = {
    "run_command": "high",
    "run_background_command": "high",
    "wait_background_command": "high",
    "browser_snapshot": "read",
    "web_fetch": "read",
    "web_search": "read",
    "browser_open": "write",
    "browser_click": "write",
    "browser_type": "write",
    "browser_scroll": "write",
    "browser_screenshot": "write",
    "subagent": "read",
}

for _template in BUILTIN_TEMPLATES:
    _config = _template["config"]
    _tools = _config.setdefault("tools", [])
    for _tool_name in _COMMON_TEMPLATE_TOOLS:
        if _tool_name not in _tools:
            _tools.append(_tool_name)
    _permission = _config.setdefault("tool_permission", {})
    _risk_levels = _permission.setdefault("risk_levels", {})
    for _tool_name, _risk in _COMMON_TEMPLATE_RISK_LEVELS.items():
        _risk_levels[_tool_name] = _risk


class AgentService:
    def __init__(self, db: Database, paths: StoragePaths) -> None:
        self.db = db
        self.paths = paths

    # -- templates ----------------------------------------------------------

    def seed_builtin_templates(self) -> None:
        now = _now()
        with self.db.connection() as conn:
            for template in BUILTIN_TEMPLATES:
                conn.execute(
                    "INSERT INTO agent_templates("
                    "id, name, kind, version, source_template_id, config_json, "
                    "created_at, updated_at) "
                    "VALUES(?, ?, 'builtin', ?, NULL, ?, ?, ?) "
                    "ON CONFLICT(id) DO UPDATE SET "
                    "name=excluded.name, version=excluded.version, "
                    "config_json=excluded.config_json, updated_at=excluded.updated_at",
                    (
                        template["id"],
                        template["name"],
                        template["version"],
                        json.dumps(template["config"], ensure_ascii=False),
                        now,
                        now,
                    ),
                )
            conn.commit()

    def list_templates(self) -> list[TemplateOut]:
        with self.db.connection() as conn:
            rows = conn.execute(
                "SELECT * FROM agent_templates WHERE kind='builtin' ORDER BY rowid"
            ).fetchall()
        return [
            TemplateOut(
                id=row["id"],
                name=row["name"],
                version=row["version"],
                description=json.loads(row["config_json"]).get("description", ""),
                config=json.loads(row["config_json"]),
            )
            for row in rows
        ]

    def get_template_row(self, template_id: str) -> Any:
        with self.db.connection() as conn:
            row = conn.execute(
                "SELECT * FROM agent_templates WHERE id=?", (template_id,)
            ).fetchone()
        if row is None:
            raise ApiError(code="not_found", message="模板不存在", status_code=404)
        return row

    # -- agents -------------------------------------------------------------

    def get_agent_row(self, agent_id: str) -> Any:
        with self.db.connection() as conn:
            row = conn.execute("SELECT * FROM agents WHERE id=?", (agent_id,)).fetchone()
        if row is None:
            raise ApiError(code="not_found", message="Agent 不存在", status_code=404)
        return row

    def agent_dir(self, agent_id: str) -> Path:
        return self.paths.root / "agents" / agent_id

    def _enabled_model_ids(self, model_pks: list[str]) -> set[str]:
        if not model_pks:
            return set()
        placeholders = ",".join("?" for _ in model_pks)
        with self.db.connection() as conn:
            rows = conn.execute(
                "SELECT m.id FROM models m JOIN provider_configs p ON p.id=m.provider_id "
                f"WHERE m.enabled=1 AND p.enabled=1 AND m.id IN ({placeholders})",
                tuple(model_pks),
            ).fetchall()
        return {str(row["id"]) for row in rows}

    def read_agent_config(self, agent_id: str) -> dict[str, Any]:
        row = self.get_agent_row(agent_id)
        path = self.paths.root / str(row["config_path"]) / "agent.json"
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            raise ApiError(
                code="storage.agent_config_invalid",
                message=f"无法读取 Agent 配置: {exc}",
                status_code=500,
            ) from exc
        config = data if isinstance(data, dict) else {}
        model_pks = config.get("model_pks")
        default_pk = config.get("default_model_pk")
        if isinstance(model_pks, list) and model_pks and default_pk:
            string_pks = [str(pk) for pk in model_pks if isinstance(pk, str)]
            enabled_ids = self._enabled_model_ids(string_pks)
            if default_pk not in enabled_ids or default_pk not in string_pks:
                config["default_model_pk"] = None
                first_available = next(
                    (pk for pk in string_pks if pk in enabled_ids),
                    string_pks[0] if string_pks else None,
                )
                if first_available is not None:
                    config["model_pk"] = first_available
                path.write_text(json.dumps(config, ensure_ascii=False, indent=2), encoding="utf-8")
        return config

    @staticmethod
    def _agent_out(row: Any) -> AgentOut:
        return AgentOut(
            id=row["id"],
            name=row["name"],
            type=row["type"],
            template_id=row["template_id"],
            template_version=row["template_version"],
            config_path=row["config_path"],
            enabled=bool(row["enabled"]),
            created_at=row["created_at"],
            updated_at=row["updated_at"],
        )

    def list_agents(self) -> list[AgentOut]:
        with self.db.connection() as conn:
            rows = conn.execute("SELECT * FROM agents ORDER BY created_at, id").fetchall()
        return [self._agent_out(row) for row in rows]

    def get_agent(self, agent_id: str) -> AgentOut:
        return self._agent_out(self.get_agent_row(agent_id))

    def _validate_enabled_models(self, model_pks: list[str]) -> None:
        if not model_pks:
            return
        placeholders = ",".join("?" for _ in model_pks)
        with self.db.connection() as conn:
            rows = conn.execute(
                "SELECT m.id, m.enabled AS model_enabled, p.enabled AS provider_enabled "
                "FROM models m JOIN provider_configs p ON p.id=m.provider_id "
                f"WHERE m.id IN ({placeholders})",
                tuple(model_pks),
            ).fetchall()
        valid_ids = {
            str(row["id"]) for row in rows if row["model_enabled"] and row["provider_enabled"]
        }
        if any(pk not in valid_ids for pk in model_pks):
            raise ApiError(
                code="validation",
                message="所选模型不存在或未启用",
                status_code=422,
            )

    @staticmethod
    def _config_model_pks(config: dict[str, Any]) -> list[str]:
        raw = config.get("model_pks")
        if isinstance(raw, list):
            return [str(pk) for pk in raw if isinstance(pk, str) and pk]
        model_pk = config.get("model_pk")
        return [str(model_pk)] if isinstance(model_pk, str) and model_pk else []

    def get_agent_detail(self, agent_id: str) -> AgentDetailOut:
        row = self.get_agent_row(agent_id)
        config = self.read_agent_config(agent_id)
        template_prompt = ""
        template_id = row["template_id"]
        if template_id:
            with self.db.connection() as conn:
                template_row = conn.execute(
                    "SELECT config_json FROM agent_templates WHERE id=?", (template_id,)
                ).fetchone()
            if template_row is not None:
                template_config = json.loads(template_row["config_json"])
                template_prompt = str(template_config.get("system_prompt", ""))
        model_pks = self._config_model_pks(config)
        default_pk = config.get("default_model_pk")
        if not isinstance(default_pk, str) or default_pk not in model_pks:
            default_pk = None
        system_prompt = config.get("system_prompt")
        base = self._agent_out(row)
        workspace = self.get_workspace(agent_id)
        return AgentDetailOut(
            **base.model_dump(),
            model_pks=model_pks,
            default_model_pk=default_pk,
            system_prompt=str(system_prompt) if system_prompt is not None else "",
            template_system_prompt=template_prompt,
            workspace_kind=workspace.kind,
            workspace_path=workspace.path,
            default_workspace_path=workspace.default_path,
            workspace_shared_with=workspace.shared_with,
        )

    @staticmethod
    def _template_config(conn: Any, template_id: str | None) -> dict[str, Any]:
        if not template_id:
            return {}
        row = conn.execute(
            "SELECT config_json FROM agent_templates WHERE id=?", (template_id,)
        ).fetchone()
        if row is None:
            return {}
        data = json.loads(row["config_json"])
        return data if isinstance(data, dict) else {}

    def _knowledge_tool_permissions(
        self, row: Any, config: dict[str, Any]
    ) -> tuple[str, str, bool, dict[str, str], list[str]]:
        with self.db.connection() as conn:
            template_config = self._template_config(conn, row["template_id"])
        template_permission = template_config.get("tool_permission")
        if not isinstance(template_permission, dict):
            template_permission = {}
        permission = config.get("tool_permission")
        if not isinstance(permission, dict):
            permission = {}
        mode = str(permission.get("mode") or template_permission.get("mode") or "strict")
        if mode not in ("strict", "smart", "loose"):
            mode = "strict"
        default_risk = str(
            permission.get("default_risk") or template_permission.get("default_risk") or "high"
        )
        if default_risk not in ("read", "write", "high"):
            default_risk = "high"
        remember_choices = bool(
            permission.get(
                "remember_choices",
                template_permission.get("remember_choices", True),
            )
        )
        risk_levels: dict[str, str] = {}
        for source in (template_permission, permission):
            raw_levels = source.get("risk_levels")
            if isinstance(raw_levels, dict):
                for name, level in raw_levels.items():
                    if isinstance(name, str) and level in ("read", "write", "high"):
                        risk_levels[name] = str(level)
        names: list[str] = []
        for source in (
            template_config.get("tools"),
            config.get("tools"),
            list(risk_levels.keys()),
        ):
            if isinstance(source, list):
                for name in source:
                    if isinstance(name, str) and name not in names:
                        names.append(name)
        return mode, default_risk, remember_choices, risk_levels, names

    def get_tool_permissions(self, agent_id: str) -> ToolPermissionsOut:
        row = self.get_agent_row(agent_id)
        config = self.read_agent_config(agent_id)
        mode, default_risk, remember_choices, risk_levels, names = self._knowledge_tool_permissions(
            row, config
        )
        tools = [
            ToolPermissionItem(
                name=name,
                risk_level=risk_levels.get(name, default_risk),  # type: ignore[arg-type]
                configurable=True,
            )
            for name in names
        ]
        return ToolPermissionsOut(
            agent_id=agent_id,
            mode=mode,  # type: ignore[arg-type]
            default_risk=default_risk,  # type: ignore[arg-type]
            remember_choices=remember_choices,
            tools=tools,
        )

    def update_tool_permissions(
        self, agent_id: str, payload: ToolPermissionsUpdate
    ) -> ToolPermissionsOut:
        row = self.get_agent_row(agent_id)
        config = self.read_agent_config(agent_id)
        _mode, _default_risk, _remember, _risk_levels, names = self._knowledge_tool_permissions(
            row, config
        )
        unknown = [name for name in payload.risk_levels if name not in names]
        if unknown:
            raise ApiError(
                code="validation",
                message=f"未知工具: {', '.join(sorted(unknown))}",
                status_code=422,
            )
        permission = config.get("tool_permission")
        if not isinstance(permission, dict):
            permission = {}
        existing_levels = permission.get("risk_levels")
        levels = dict(existing_levels) if isinstance(existing_levels, dict) else {}
        levels.update(payload.risk_levels)
        permission.update(
            {
                "mode": payload.mode,
                "default_risk": payload.default_risk,
                "remember_choices": payload.remember_choices,
                "risk_levels": levels,
            }
        )
        config["tool_permission"] = permission
        path = self.paths.root / str(row["config_path"]) / "agent.json"
        path.write_text(json.dumps(config, ensure_ascii=False, indent=2), encoding="utf-8")
        return self.get_tool_permissions(agent_id)

    def update_agent(self, agent_id: str, payload: AgentUpdate) -> AgentDetailOut:
        row = self.get_agent_row(agent_id)
        config = self.read_agent_config(agent_id)
        fields = payload.model_fields_set

        new_name = str(row["name"])
        if "name" in fields and payload.name is not None:
            stripped = payload.name.strip()
            if not stripped:
                raise ApiError(
                    code="validation",
                    message="Agent 名称不能为空",
                    status_code=422,
                )
            key = name_key(stripped)
            with self.db.connection() as conn:
                duplicate = conn.execute(
                    "SELECT id FROM agents WHERE name_key=? AND id<>?",
                    (key, agent_id),
                ).fetchone()
            if duplicate is not None:
                raise ApiError(
                    code="conflict",
                    message="已存在同名 Agent（大小写不敏感）",
                    status_code=409,
                )
            new_name = stripped

        current_models = self._config_model_pks(config)
        if "model_pks" in fields and payload.model_pks is not None:
            new_models: list[str] = []
            for pk in payload.model_pks:
                if pk and pk not in new_models:
                    new_models.append(pk)
            self._validate_enabled_models(new_models)
        else:
            new_models = current_models

        existing_default = config.get("default_model_pk")
        default_pk = existing_default if isinstance(existing_default, str) else None
        explicit_default = "default_model_pk" in fields
        if explicit_default:
            requested = payload.default_model_pk
            default_pk = requested if requested else None
        if default_pk and default_pk not in new_models:
            if explicit_default and payload.default_model_pk:
                raise ApiError(
                    code="validation",
                    message="默认模型必须在已选模型中",
                    status_code=422,
                )
            default_pk = None
        if explicit_default and payload.default_model_pk:
            self._validate_enabled_models([payload.default_model_pk])

        system_prompt = config.get("system_prompt")
        system_prompt = str(system_prompt) if system_prompt is not None else ""
        if "system_prompt" in fields and payload.system_prompt is not None:
            system_prompt = payload.system_prompt

        effective_default = default_pk or (new_models[0] if new_models else None)
        config.update(
            {
                "name": new_name,
                "model_pks": new_models,
                "default_model_pk": default_pk,
                "model_pk": effective_default,
                "system_prompt": system_prompt,
            }
        )
        config_path = self.paths.root / str(row["config_path"]) / "agent.json"
        config_path.write_text(json.dumps(config, ensure_ascii=False, indent=2), encoding="utf-8")
        now = _now()
        with self.db.connection() as conn:
            conn.execute(
                "UPDATE agents SET name=?, name_key=?, updated_at=? WHERE id=?",
                (new_name, name_key(new_name), now, agent_id),
            )
            conn.commit()
        return self.get_agent_detail(agent_id)

    def create_agent(self, payload: AgentCreate) -> AgentOut:
        template = self.get_template_row(payload.template_id)
        selected_model_pks: list[str] = []
        for pk in payload.model_pks:
            if pk and pk not in selected_model_pks:
                selected_model_pks.append(pk)
        if not selected_model_pks and payload.model_pk:
            selected_model_pks.append(payload.model_pk)
        self._validate_enabled_models(selected_model_pks)
        if payload.default_model_pk and payload.default_model_pk not in selected_model_pks:
            raise ApiError(
                code="validation",
                message="默认模型必须在已选模型中",
                status_code=422,
            )
        effective_default = payload.default_model_pk or (
            selected_model_pks[0] if selected_model_pks else payload.model_pk
        )
        template_config = json.loads(template["config_json"])
        agent_id = f"agt_{uuid.uuid4().hex[:16]}"
        key = name_key(payload.name)
        with self.db.connection() as conn:
            existing = conn.execute("SELECT id FROM agents WHERE name_key=?", (key,)).fetchone()
        if existing is not None:
            raise ApiError(
                code="conflict",
                message="已存在同名 Agent（大小写不敏感）",
                status_code=409,
            )

        external_workspace: Path | None = None
        if payload.workspace_path and payload.workspace_path.strip():
            external_workspace = self._validate_external_workspace(payload.workspace_path)

        agent_dir = self.agent_dir(agent_id)
        workspace_dir = agent_dir / "default_workspace"
        skills_dir = agent_dir / "skills"
        workspace_dir.mkdir(parents=True, exist_ok=True)
        skills_dir.mkdir(parents=True, exist_ok=True)
        config = dict(template_config)
        config.update(
            {
                "id": agent_id,
                "name": payload.name,
                "type": "main",
                "template_id": template["id"],
                "template_version": template["version"],
                "system_prompt": payload.system_prompt or template_config.get("system_prompt", ""),
                "model_pk": effective_default,
                "model_pks": selected_model_pks,
                "default_model_pk": payload.default_model_pk or None,
            }
        )
        config_path = f"agents/{agent_id}"
        (agent_dir / "agent.json").write_text(
            json.dumps(config, ensure_ascii=False, indent=2), encoding="utf-8"
        )

        now = _now()
        workspace_id = f"wsp_{uuid.uuid4().hex[:16]}"
        try:
            with self.db.connection() as conn:
                conn.execute(
                    "INSERT INTO agents("
                    "id, name, name_key, type, template_id, template_version, config_path, "
                    "enabled, created_at, updated_at) VALUES(?, ?, ?, 'main', ?, ?, ?, 1, ?, ?)",
                    (
                        agent_id,
                        payload.name,
                        key,
                        template["id"],
                        template["version"],
                        config_path,
                        now,
                        now,
                    ),
                )
                conn.execute(
                    "INSERT INTO workspaces("
                    "id, agent_id, kind, path, is_active, created_at, updated_at) "
                    "VALUES(?, ?, 'default', ?, ?, ?, ?)",
                    (
                        workspace_id,
                        agent_id,
                        "default_workspace",
                        0 if external_workspace is not None else 1,
                        now,
                        now,
                    ),
                )
                if external_workspace is not None:
                    external_id = f"wsp_{uuid.uuid4().hex[:16]}"
                    conn.execute(
                        "INSERT INTO workspaces("
                        "id, agent_id, kind, path, is_active, created_at, updated_at) "
                        "VALUES(?, ?, 'external', ?, 1, ?, ?)",
                        (external_id, agent_id, str(external_workspace), now, now),
                    )
                conn.commit()
        except Exception:
            shutil.rmtree(agent_dir, ignore_errors=True)
            raise
        return self.get_agent(agent_id)

    def clear_default_model(self, model_pk: str) -> None:
        """Clear explicit default model when that model is disabled or deleted."""
        with self.db.connection() as conn:
            rows = conn.execute("SELECT config_path FROM agents").fetchall()
        for row in rows:
            path = self.paths.root / str(row["config_path"]) / "agent.json"
            try:
                config = json.loads(path.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError):
                continue
            if not isinstance(config, dict) or config.get("default_model_pk") != model_pk:
                continue
            config["default_model_pk"] = None
            model_pks = config.get("model_pks")
            if isinstance(model_pks, list) and model_pks:
                config["model_pk"] = next(
                    (pk for pk in model_pks if pk != model_pk),
                    model_pks[0],
                )
            path.write_text(json.dumps(config, ensure_ascii=False, indent=2), encoding="utf-8")

    def delete_agent(self, agent_id: str) -> None:
        row = self.get_agent_row(agent_id)
        with self.db.connection() as conn:
            conn.execute("DELETE FROM agents WHERE id=?", (agent_id,))
            conn.commit()
        agent_dir = self.paths.root / str(row["config_path"])
        shutil.rmtree(agent_dir, ignore_errors=True)

    # -- workspaces ---------------------------------------------------------

    def default_workspace_path(self, agent_id: str) -> Path:
        return self.agent_dir(agent_id) / "default_workspace"

    def _validate_external_workspace(self, raw_path: str) -> Path:
        value = raw_path.strip()
        if not value:
            raise ApiError(code="validation", message="工作区路径不能为空", status_code=422)
        candidate = Path(value).expanduser()
        if not candidate.is_absolute():
            raise ApiError(
                code="validation",
                message="工作区路径必须是绝对路径",
                status_code=422,
            )
        resolved = candidate.resolve()
        if not resolved.exists():
            raise ApiError(
                code="validation",
                message=f"工作区目录不存在: {resolved}",
                status_code=422,
            )
        if not resolved.is_dir():
            raise ApiError(
                code="validation",
                message=f"工作区路径不是目录: {resolved}",
                status_code=422,
            )
        if not os.access(resolved, os.R_OK | os.W_OK | os.X_OK):
            raise ApiError(
                code="validation",
                message=f"没有该目录的读写权限: {resolved}",
                status_code=422,
            )
        storage_root = self.paths.root.resolve()
        try:
            resolved.relative_to(storage_root)
        except ValueError:
            pass
        else:
            raise ApiError(
                code="validation",
                message="外部工作区不能位于 freestudio 存储目录内部",
                status_code=422,
            )
        return resolved

    def _ensure_agent_not_running(self, agent_id: str) -> None:
        with self.db.connection() as conn:
            row = conn.execute(
                "SELECT id FROM sessions WHERE agent_id=? AND status='running' LIMIT 1",
                (agent_id,),
            ).fetchone()
        if row is not None:
            raise ApiError(
                code="conflict.agent_running",
                message="Agent 正在运行中，请先停止运行后再切换工作区",
                status_code=409,
            )

    def _shared_with(self, agent_id: str, path: Path | None) -> list[str]:
        if path is None:
            return []
        with self.db.connection() as conn:
            rows = conn.execute(
                "SELECT a.name FROM workspaces w JOIN agents a ON a.id=w.agent_id "
                "WHERE w.kind='external' AND w.is_active=1 AND w.agent_id<>? AND w.path=? "
                "ORDER BY a.created_at, a.id",
                (agent_id, str(path)),
            ).fetchall()
        return [str(row["name"]) for row in rows]

    @staticmethod
    def _workspace_out(
        agent_id: str,
        row: Any,
        default_path: Path,
        shared_with: list[str],
    ) -> WorkspaceOut:
        kind = "external" if row["kind"] == "external" else "default"
        path = Path(str(row["path"])) if kind == "external" else default_path
        return WorkspaceOut(
            agent_id=agent_id,
            workspace_id=str(row["id"]),
            kind=kind,  # type: ignore[arg-type]
            path=str(path),
            default_path=str(default_path),
            shared_with=shared_with,
        )

    def _active_workspace_row(self, agent_id: str) -> Any:
        with self.db.connection() as conn:
            row = conn.execute(
                "SELECT * FROM workspaces WHERE agent_id=? AND is_active=1 "
                "ORDER BY created_at LIMIT 1",
                (agent_id,),
            ).fetchone()
        if row is None:
            raise ApiError(
                code="storage.workspace_missing",
                message="Agent 没有可用工作区",
                status_code=500,
            )
        return row

    def get_workspace(self, agent_id: str) -> WorkspaceOut:
        self.get_agent_row(agent_id)
        row = self._active_workspace_row(agent_id)
        default_path = self.default_workspace_path(agent_id)
        external = Path(str(row["path"])) if row["kind"] == "external" else None
        return self._workspace_out(
            agent_id,
            row,
            default_path,
            self._shared_with(agent_id, external),
        )

    def _ensure_default_workspace(self, conn: Any, agent_id: str, now: str) -> None:
        row = conn.execute(
            "SELECT id FROM workspaces WHERE agent_id=? AND kind='default' LIMIT 1",
            (agent_id,),
        ).fetchone()
        if row is None:
            self.default_workspace_path(agent_id).mkdir(parents=True, exist_ok=True)
            conn.execute(
                "INSERT INTO workspaces("
                "id, agent_id, kind, path, is_active, created_at, updated_at) "
                "VALUES(?, ?, 'default', 'default_workspace', 0, ?, ?)",
                (f"wsp_{uuid.uuid4().hex[:16]}", agent_id, now, now),
            )

    def _apply_active_workspace(self, agent_id: str, kind: str, now: str) -> None:
        with self.db.connection() as conn:
            self._ensure_default_workspace(conn, agent_id, now)
            conn.execute(
                "UPDATE workspaces SET is_active = CASE WHEN kind=? THEN 1 ELSE 0 END, "
                "updated_at=? WHERE agent_id=?",
                (kind, now, agent_id),
            )
            active = conn.execute(
                "SELECT id FROM workspaces WHERE agent_id=? AND is_active=1 LIMIT 1",
                (agent_id,),
            ).fetchone()
            if active is not None:
                conn.execute(
                    "UPDATE sessions SET workspace_id=?, updated_at=? WHERE agent_id=?",
                    (str(active["id"]), now, agent_id),
                )
            conn.commit()

    def set_external_workspace(self, agent_id: str, raw_path: str) -> WorkspaceOut:
        self.get_agent_row(agent_id)
        resolved = self._validate_external_workspace(raw_path)
        self._ensure_agent_not_running(agent_id)
        now = _now()
        with self.db.connection() as conn:
            self._ensure_default_workspace(conn, agent_id, now)
            existing = conn.execute(
                "SELECT id FROM workspaces WHERE agent_id=? AND kind='external' LIMIT 1",
                (agent_id,),
            ).fetchone()
            if existing is None:
                conn.execute(
                    "INSERT INTO workspaces("
                    "id, agent_id, kind, path, is_active, created_at, updated_at) "
                    "VALUES(?, ?, 'external', ?, 1, ?, ?)",
                    (f"wsp_{uuid.uuid4().hex[:16]}", agent_id, str(resolved), now, now),
                )
                conn.commit()
            else:
                conn.execute(
                    "UPDATE workspaces SET path=?, updated_at=? WHERE id=?",
                    (str(resolved), now, str(existing["id"])),
                )
                conn.commit()
        self._apply_active_workspace(agent_id, "external", now)
        return self.get_workspace(agent_id)

    def reset_workspace(self, agent_id: str) -> WorkspaceOut:
        self.get_agent_row(agent_id)
        self._ensure_agent_not_running(agent_id)
        now = _now()
        self._apply_active_workspace(agent_id, "default", now)
        return self.get_workspace(agent_id)

    def list_directories(self, raw_path: str | None) -> DirectoryListingOut:
        home = Path.home().resolve()
        if raw_path is None or not raw_path.strip():
            current = home
        else:
            candidate = Path(raw_path.strip()).expanduser()
            if not candidate.is_absolute():
                raise ApiError(
                    code="validation",
                    message="目录路径必须是绝对路径",
                    status_code=422,
                )
            current = candidate.resolve()
        if not current.exists():
            raise ApiError(
                code="validation",
                message=f"目录不存在: {current}",
                status_code=422,
            )
        if not current.is_dir():
            raise ApiError(
                code="validation",
                message=f"路径不是目录: {current}",
                status_code=422,
            )
        entries: list[DirectoryEntryOut] = []
        try:
            children = list(current.iterdir())
        except OSError as exc:
            raise ApiError(
                code="validation",
                message=f"无法读取目录: {exc}",
                status_code=422,
            ) from exc
        for child in sorted(children, key=lambda item: item.name.casefold()):
            try:
                if not child.is_dir():
                    continue
                resolved_child = child.resolve()
            except OSError:
                continue
            entries.append(DirectoryEntryOut(name=child.name, path=str(resolved_child)))
        parent = str(current.parent) if current.parent != current else None
        return DirectoryListingOut(
            path=str(current),
            parent=parent,
            home=str(home),
            entries=entries,
        )

    def active_workspace(self, agent_id: str) -> tuple[str, Path]:
        row = self._active_workspace_row(agent_id)
        if row["kind"] == "default":
            path = self.default_workspace_path(agent_id)
        else:
            path = Path(str(row["path"]))
            if not path.exists() or not path.is_dir():
                raise ApiError(
                    code="workspace.external_missing",
                    message=f"外部工作区不存在或不可访问: {path}",
                    status_code=400,
                )
        return str(row["id"]), path

    # -- sessions -----------------------------------------------------------

    @staticmethod
    def _session_out(row: Any) -> SessionOut:
        return SessionOut(
            id=row["id"],
            agent_id=row["agent_id"],
            workspace_id=row["workspace_id"],
            title=row["title"],
            status=row["status"],
            parent_session_id=row["parent_session_id"],
            subagent_type=row["subagent_type"],
            parent_tool_call_id=row["parent_tool_call_id"],
            model_pk=row["model_pk"],
            created_at=row["created_at"],
            updated_at=row["updated_at"],
        )

    def list_sessions(self, agent_id: str) -> list[SessionOut]:
        """List user-facing (top-level) sessions; subagent children are nested."""
        self.get_agent_row(agent_id)
        with self.db.connection() as conn:
            rows = conn.execute(
                "SELECT * FROM sessions WHERE agent_id=? AND parent_session_id IS NULL "
                "ORDER BY created_at DESC",
                (agent_id,),
            ).fetchall()
        return [self._session_out(row) for row in rows]

    def list_child_sessions(self, session_id: str) -> list[SubagentSessionOut]:
        self.get_session_row(session_id)
        with self.db.connection() as conn:
            rows = conn.execute(
                "SELECT * FROM sessions WHERE parent_session_id=? ORDER BY created_at, id",
                (session_id,),
            ).fetchall()
            result: list[SubagentSessionOut] = []
            for row in rows:
                run_row = conn.execute(
                    "SELECT status, error_message FROM runs WHERE session_id=? "
                    "ORDER BY rowid DESC LIMIT 1",
                    (row["id"],),
                ).fetchone()
                message_row = conn.execute(
                    "SELECT content_json FROM messages WHERE session_id=? AND role='assistant' "
                    "AND reverted_at IS NULL ORDER BY seq DESC LIMIT 1",
                    (row["id"],),
                ).fetchone()
                summary = ""
                if message_row is not None:
                    try:
                        content = json.loads(message_row["content_json"])
                    except (TypeError, json.JSONDecodeError):
                        content = {}
                    if isinstance(content, dict):
                        summary = str(content.get("text") or "").strip()
                if len(summary) > 600:
                    summary = summary[:599].rstrip() + "…"
                result.append(
                    SubagentSessionOut(
                        **self._session_out(row).model_dump(),
                        summary=summary,
                        last_run_status=str(run_row["status"]) if run_row is not None else None,
                        last_run_error=(
                            str(run_row["error_message"])
                            if run_row is not None and run_row["error_message"]
                            else None
                        ),
                    )
                )
        return result

    def create_subagent_session(
        self,
        *,
        agent_id: str,
        parent_session_id: str,
        parent_tool_call_id: str | None,
        title: str,
        subagent_type: str,
        model_pk: str | None,
    ) -> SessionOut:
        self.get_agent_row(agent_id)
        workspace_id, _workspace = self.active_workspace(agent_id)
        session_id = f"ses_{uuid.uuid4().hex[:16]}"
        now = _now()
        with self.db.connection() as conn:
            conn.execute(
                "INSERT INTO sessions("
                "id, agent_id, workspace_id, title, status, parent_session_id, "
                "subagent_type, parent_tool_call_id, model_pk, last_seq, "
                "created_at, updated_at) VALUES(?, ?, ?, ?, 'idle', ?, ?, ?, ?, 0, ?, ?)",
                (
                    session_id,
                    agent_id,
                    workspace_id,
                    title,
                    parent_session_id,
                    subagent_type,
                    parent_tool_call_id,
                    model_pk,
                    now,
                    now,
                ),
            )
            conn.commit()
        return self.get_session(session_id)

    def get_session_row(self, session_id: str) -> Any:
        with self.db.connection() as conn:
            row = conn.execute("SELECT * FROM sessions WHERE id=?", (session_id,)).fetchone()
        if row is None:
            raise ApiError(code="not_found", message="会话不存在", status_code=404)
        return row

    def get_session(self, session_id: str) -> SessionOut:
        return self._session_out(self.get_session_row(session_id))

    def _has_blank_session(self, conn: Any, agent_id: str) -> bool:
        row = conn.execute(
            "SELECT s.id FROM sessions s WHERE s.agent_id=? "
            "AND s.parent_session_id IS NULL AND NOT EXISTS ("
            "SELECT 1 FROM messages m WHERE m.session_id=s.id) LIMIT 1",
            (agent_id,),
        ).fetchone()
        return row is not None

    @staticmethod
    def _session_title_key(title: str) -> str:
        return unicodedata.normalize("NFKC", title.strip()).casefold()

    def _ensure_unique_title(
        self,
        conn: Any,
        agent_id: str,
        title: str,
        *,
        exclude_session_id: str | None = None,
    ) -> None:
        key = self._session_title_key(title)
        if exclude_session_id:
            rows = conn.execute(
                "SELECT title FROM sessions WHERE agent_id=? AND parent_session_id IS NULL "
                "AND id<>?",
                (agent_id, exclude_session_id),
            ).fetchall()
        else:
            rows = conn.execute(
                "SELECT title FROM sessions WHERE agent_id=? AND parent_session_id IS NULL",
                (agent_id,),
            ).fetchall()
        existing_titles = {self._session_title_key(str(item["title"])) for item in rows}
        if key in existing_titles:
            raise ApiError(
                code="conflict.session_title",
                message="同一 Agent 下已存在同名会话，请使用其他名称",
                status_code=409,
            )

    def create_session(self, agent_id: str, payload: SessionCreate) -> SessionOut:
        self.get_agent_row(agent_id)
        workspace_id, _ = self.active_workspace(agent_id)
        title = payload.title.strip() if payload.title else ""
        session_id = f"ses_{uuid.uuid4().hex[:16]}"
        now = _now()
        with self.db.connection() as conn:
            if self._has_blank_session(conn, agent_id):
                raise ApiError(
                    code="conflict.blank_session",
                    message="当前已经存在一个空白新建会话，尚未被使用，不允许再新建",
                    status_code=409,
                )
            if title:
                self._ensure_unique_title(conn, agent_id, title)
            conn.execute(
                "INSERT INTO sessions("
                "id, agent_id, workspace_id, title, status, parent_session_id, last_seq, "
                "created_at, updated_at) VALUES(?, ?, ?, ?, 'idle', NULL, 0, ?, ?)",
                (
                    session_id,
                    agent_id,
                    workspace_id,
                    title,
                    now,
                    now,
                ),
            )
            conn.commit()
        return self.get_session(session_id)

    def rename_session(self, session_id: str, title: str) -> SessionOut:
        row = self.get_session_row(session_id)
        new_title = title.strip()
        if not new_title:
            raise ApiError(
                code="validation",
                message="会话名称不能为空",
                status_code=422,
            )
        with self.db.connection() as conn:
            self._ensure_unique_title(
                conn,
                str(row["agent_id"]),
                new_title,
                exclude_session_id=session_id,
            )
            conn.execute(
                "UPDATE sessions SET title=?, updated_at=? WHERE id=?",
                (new_title, _now(), session_id),
            )
            conn.commit()
        return self.get_session(session_id)

    def delete_session(self, session_id: str) -> None:
        self.get_session_row(session_id)
        with self.db.connection() as conn:
            rows = conn.execute(
                "WITH RECURSIVE tree(id) AS ("
                "SELECT id FROM sessions WHERE id=? "
                "UNION ALL "
                "SELECT s.id FROM sessions s JOIN tree t ON s.parent_session_id=t.id"
                ") SELECT id FROM tree",
                (session_id,),
            ).fetchall()
            ids = [str(row["id"]) for row in rows]
            for item_id in reversed(ids):
                conn.execute("DELETE FROM sessions WHERE id=?", (item_id,))
            conn.commit()
