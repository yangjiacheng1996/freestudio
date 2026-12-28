"""Agent-private Skills, MCP servers and declarative custom tools (clauses 40, 67-75)."""

from __future__ import annotations

import copy
import json
import os
import re
import subprocess
import sys
import tempfile
import threading
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import httpx
from freechain.agents.middleware import (
    HttpMcpTransport,
    MCPToolAdapter,
    SkillsMiddleware,
    StdioTransport,
)
from freechain.tools import Tool, ToolException
from pydantic import BaseModel, ConfigDict, Field, create_model

from .credentials import CredentialCipher, CredentialError

TOOLS_CONFIG_SCHEMA_VERSION = 1
_NAME_RE = re.compile(r"^[A-Za-z][A-Za-z0-9._-]{0,63}$")
_SERVER_NAME_RE = re.compile(r"^[A-Za-z][A-Za-z0-9_-]{0,31}$")
_TOOL_NAME_RE = re.compile(r"^[A-Za-z][A-Za-z0-9_-]{0,47}$")
_ENCRYPTED_PREFIX = "enc:"
_MASK = "***"
_MAX_TOOL_OUTPUT = 200_000

DEFAULT_MCP_EXAMPLE: dict[str, Any] = {
    "name": "example",
    "description": (
        "默认禁用的示例 MCP 配置：stdio 方式启动一个示例服务器。"
        "启用前请确认 command/args/env 安全。"
    ),
    "transport": "stdio",
    "command": "npx",
    "args": ["-y", "@modelcontextprotocol/server-everything"],
    "env": {},
    "cwd": None,
    "url": "",
    "headers": {},
    "timeout": 30.0,
    "enabled": False,
}


def default_tools_config() -> dict[str, Any]:
    return {
        "schemaVersion": TOOLS_CONFIG_SCHEMA_VERSION,
        "custom_tools": [],
        "mcp_servers": [copy.deepcopy(DEFAULT_MCP_EXAMPLE)],
    }


def tools_config_path(agent_dir: Path) -> Path:
    return agent_dir / "tools.json"


def read_tools_config(agent_dir: Path) -> dict[str, Any]:
    path = tools_config_path(agent_dir)
    base = default_tools_config()
    if not path.is_file():
        return base
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return base
    if not isinstance(raw, dict):
        return base
    custom = raw.get("custom_tools")
    servers = raw.get("mcp_servers")
    base["custom_tools"] = custom if isinstance(custom, list) else []
    base["mcp_servers"] = servers if isinstance(servers, list) else []
    version = raw.get("schemaVersion")
    base["schemaVersion"] = version if isinstance(version, int) else TOOLS_CONFIG_SCHEMA_VERSION
    return base


def write_tools_config(agent_dir: Path, config: dict[str, Any]) -> None:
    path = tools_config_path(agent_dir)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(config, ensure_ascii=False, indent=2), encoding="utf-8")


def ensure_tools_config(agent_dir: Path) -> dict[str, Any]:
    path = tools_config_path(agent_dir)
    if not path.is_file():
        config = default_tools_config()
        write_tools_config(agent_dir, config)
        return config
    return read_tools_config(agent_dir)


def _encrypt_secret_map(cipher: CredentialCipher, mapping: dict[str, str]) -> dict[str, str]:
    result: dict[str, str] = {}
    for key, value in mapping.items():
        if not isinstance(key, str) or not key.strip():
            continue
        if not isinstance(value, str) or value == "":
            result[key] = ""
        elif value.startswith(_ENCRYPTED_PREFIX):
            result[key] = value
        else:
            result[key] = _ENCRYPTED_PREFIX + cipher.encrypt(value).decode("ascii")
    return result


def _decrypt_secret_map(cipher: CredentialCipher, mapping: Any) -> dict[str, str]:
    result: dict[str, str] = {}
    if not isinstance(mapping, dict):
        return result
    for key, value in mapping.items():
        if not isinstance(key, str) or not isinstance(value, str):
            continue
        if value.startswith(_ENCRYPTED_PREFIX):
            try:
                result[key] = cipher.decrypt(value[len(_ENCRYPTED_PREFIX) :].encode("ascii"))
            except (CredentialError, ValueError):
                result[key] = ""
        else:
            result[key] = value
    return result


def mask_secret_map(mapping: dict[str, str]) -> dict[str, str]:
    return {
        key: (_MASK if isinstance(value, str) and value else "") for key, value in mapping.items()
    }


def merge_masked_secret_map(
    incoming: dict[str, str], existing_plain: dict[str, str]
) -> dict[str, str]:
    merged: dict[str, str] = {}
    for key, value in incoming.items():
        if value == _MASK:
            if key in existing_plain:
                merged[key] = existing_plain[key]
        else:
            merged[key] = value
    return merged


def encrypt_custom_tools(
    cipher: CredentialCipher,
    tools: list[dict[str, Any]],
    existing_plain: list[dict[str, Any]] | None = None,
) -> list[dict[str, Any]]:
    existing_by_name = {
        str(item.get("name")): item for item in (existing_plain or []) if isinstance(item, dict)
    }
    result: list[dict[str, Any]] = []
    for item in tools:
        copy_item = copy.deepcopy(item)
        http_cfg = copy_item.get("http")
        if isinstance(http_cfg, dict):
            existing_http = existing_by_name.get(str(copy_item.get("name")), {}).get("http")
            existing_headers = (
                existing_http.get("headers", {}) if isinstance(existing_http, dict) else {}
            )
            headers = http_cfg.get("headers", {})
            if isinstance(headers, dict):
                plain = merge_masked_secret_map(
                    {str(k): str(v) for k, v in headers.items()},
                    {str(k): str(v) for k, v in existing_headers.items()}
                    if isinstance(existing_headers, dict)
                    else {},
                )
                http_cfg["headers"] = _encrypt_secret_map(cipher, plain)
        result.append(copy_item)
    return result


def decrypt_custom_tools(cipher: CredentialCipher, tools: Any) -> list[dict[str, Any]]:
    result: list[dict[str, Any]] = []
    if not isinstance(tools, list):
        return result
    for item in tools:
        if not isinstance(item, dict):
            continue
        copy_item = copy.deepcopy(item)
        http_cfg = copy_item.get("http")
        if isinstance(http_cfg, dict) and isinstance(http_cfg.get("headers"), dict):
            http_cfg["headers"] = _decrypt_secret_map(cipher, http_cfg["headers"])
        result.append(copy_item)
    return result


def mask_custom_tools(tools: list[dict[str, Any]]) -> list[dict[str, Any]]:
    result: list[dict[str, Any]] = []
    for item in tools:
        copy_item = copy.deepcopy(item)
        http_cfg = copy_item.get("http")
        if isinstance(http_cfg, dict) and isinstance(http_cfg.get("headers"), dict):
            http_cfg["headers"] = mask_secret_map(
                {str(k): str(v) for k, v in http_cfg["headers"].items()}
            )
        result.append(copy_item)
    return result


def encrypt_mcp_servers(
    cipher: CredentialCipher,
    servers: list[dict[str, Any]],
    existing_plain: list[dict[str, Any]] | None = None,
) -> list[dict[str, Any]]:
    existing_by_name = {
        str(item.get("name")): item for item in (existing_plain or []) if isinstance(item, dict)
    }
    result: list[dict[str, Any]] = []
    for item in servers:
        copy_item = copy.deepcopy(item)
        existing = existing_by_name.get(str(copy_item.get("name")), {})
        for field in ("env", "headers"):
            raw = copy_item.get(field, {})
            if not isinstance(raw, dict):
                continue
            existing_map = existing.get(field, {}) if isinstance(existing, dict) else {}
            plain = merge_masked_secret_map(
                {str(k): str(v) for k, v in raw.items()},
                {str(k): str(v) for k, v in existing_map.items()}
                if isinstance(existing_map, dict)
                else {},
            )
            copy_item[field] = _encrypt_secret_map(cipher, plain)
        result.append(copy_item)
    return result


def decrypt_mcp_servers(cipher: CredentialCipher, servers: Any) -> list[dict[str, Any]]:
    result: list[dict[str, Any]] = []
    if not isinstance(servers, list):
        return result
    for item in servers:
        if not isinstance(item, dict):
            continue
        copy_item = copy.deepcopy(item)
        for field in ("env", "headers"):
            if isinstance(copy_item.get(field), dict):
                copy_item[field] = _decrypt_secret_map(cipher, copy_item[field])
        result.append(copy_item)
    return result


def mask_mcp_servers(servers: list[dict[str, Any]]) -> list[dict[str, Any]]:
    result: list[dict[str, Any]] = []
    for item in servers:
        copy_item = copy.deepcopy(item)
        for field in ("env", "headers"):
            if isinstance(copy_item.get(field), dict):
                copy_item[field] = mask_secret_map(
                    {str(k): str(v) for k, v in copy_item[field].items()}
                )
        result.append(copy_item)
    return result


def validate_mcp_server(config: dict[str, Any]) -> None:
    name = config.get("name")
    if not isinstance(name, str) or not _SERVER_NAME_RE.match(name):
        raise ValueError("MCP Server 名称必须以字母开头，仅包含字母、数字、下划线或连字符")
    transport = config.get("transport", "stdio")
    if transport == "stdio":
        command = config.get("command")
        if not isinstance(command, str) or not command.strip():
            raise ValueError("stdio MCP Server 必须填写 command")
    elif transport == "http":
        url = config.get("url")
        if not isinstance(url, str) or not url.startswith(("http://", "https://")):
            raise ValueError("HTTP MCP Server 必须填写 http:// 或 https:// URL")
    else:
        raise ValueError("MCP transport 必须是 stdio 或 http")
    timeout = config.get("timeout", 30)
    if not isinstance(timeout, (int, float)) or timeout <= 0 or timeout > 300:
        raise ValueError("MCP timeout 必须在 0 到 300 秒之间")


def validate_custom_tool(config: dict[str, Any], *, reserved_names: set[str] | None = None) -> None:
    name = config.get("name")
    if not isinstance(name, str) or not _TOOL_NAME_RE.match(name):
        raise ValueError("自定义工具名称必须以字母开头，仅包含字母、数字、下划线或连字符")
    if reserved_names and name in reserved_names:
        raise ValueError(f"自定义工具名称不能与内置工具冲突: {name}")
    description = config.get("description")
    if not isinstance(description, str) or not description.strip():
        raise ValueError("自定义工具必须填写描述")
    kind = config.get("kind")
    if kind == "http":
        http_cfg = config.get("http")
        if not isinstance(http_cfg, dict):
            raise ValueError("HTTP 自定义工具缺少 http 配置")
        url = http_cfg.get("url")
        if not isinstance(url, str) or not url.startswith(("http://", "https://")):
            raise ValueError("HTTP 自定义工具 URL 必须以 http:// 或 https:// 开头")
        method = http_cfg.get("method", "POST")
        if method not in ("GET", "POST", "PUT", "PATCH", "DELETE"):
            raise ValueError("HTTP 自定义工具 method 不合法")
        timeout = http_cfg.get("timeout", 20)
        if not isinstance(timeout, (int, float)) or timeout <= 0 or timeout > 120:
            raise ValueError("HTTP 自定义工具 timeout 必须在 0 到 120 秒之间")
    elif kind == "python":
        py_cfg = config.get("python")
        if not isinstance(py_cfg, dict):
            raise ValueError("Python 自定义工具缺少 python 配置")
        code = py_cfg.get("code")
        if not isinstance(code, str) or not code.strip():
            raise ValueError("Python 自定义工具必须填写代码")
        if len(code) > 100_000:
            raise ValueError("Python 自定义工具代码过长")
        function = py_cfg.get("function", "run")
        if not isinstance(function, str) or not function.isidentifier():
            raise ValueError("Python 自定义工具函数名不合法")
        timeout = py_cfg.get("timeout", 15)
        if not isinstance(timeout, (int, float)) or timeout <= 0 or timeout > 120:
            raise ValueError("Python 自定义工具 timeout 必须在 0 到 120 秒之间")
    else:
        raise ValueError("自定义工具 kind 必须是 http 或 python")
    schema = config.get("input_schema")
    if schema is not None and not isinstance(schema, dict):
        raise ValueError("自定义工具 input_schema 必须是 JSON Schema 对象")


# -- Skills -----------------------------------------------------------------


@dataclass
class SkillRecord:
    name: str
    description: str
    pack: str
    path: str
    directory: Path
    valid: bool = True
    error: str | None = None


def _parse_skill_frontmatter(text: str) -> tuple[dict[str, str], str]:
    lines = text.splitlines()
    if not lines or lines[0].strip() != "---":
        return {}, text
    end: int | None = None
    for index in range(1, len(lines)):
        if lines[index].strip() == "---":
            end = index
            break
    if end is None:
        raise ValueError("SKILL.md frontmatter 缺少结束的 ---")
    metadata: dict[str, str] = {}
    for line in lines[1:end]:
        stripped = line.strip()
        if not stripped or stripped.startswith("#"):
            continue
        if ":" not in stripped:
            raise ValueError(f"SKILL.md frontmatter 行格式错误: {line!r}")
        key, value = stripped.split(":", 1)
        key = key.strip()
        value = value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in ("'", '"'):
            value = value[1:-1]
        metadata[key] = value
    body = "\n".join(lines[end + 1 :]).strip()
    return metadata, body


def scan_agent_skills(skills_dir: Path, enabled: list[str] | None) -> list[SkillRecord]:
    records: list[SkillRecord] = []
    if not skills_dir.is_dir():
        return records
    del enabled
    seen: set[str] = set()
    skill_files: list[Path] = []
    for path in sorted(skills_dir.rglob("SKILL.md")):
        try:
            rel = path.relative_to(skills_dir)
        except ValueError:
            continue
        if len(rel.parts) > 5 or any(part.startswith(".") for part in rel.parts):
            continue
        skill_files.append(path)
    for path in skill_files:
        rel = path.relative_to(skills_dir)
        pack = rel.parts[0] if len(rel.parts) > 1 else "default"
        directory = path.parent
        try:
            text = path.read_text(encoding="utf-8")
            metadata, body = _parse_skill_frontmatter(text)
            name = metadata.get("name", "").strip() or path.parent.name
            description = metadata.get("description", "").strip()
            if not description:
                raise ValueError("SKILL.md frontmatter 缺少 description")
            if not body.strip():
                raise ValueError("SKILL.md 正文不能为空")
            if name in seen:
                raise ValueError(f"技能名称重复: {name}")
            seen.add(name)
            records.append(
                SkillRecord(
                    name=name,
                    description=description,
                    pack=pack,
                    path=rel.as_posix(),
                    directory=directory,
                    valid=True,
                )
            )
        except (OSError, ValueError) as exc:
            records.append(
                SkillRecord(
                    name=path.parent.name,
                    description="",
                    pack=pack,
                    path=rel.as_posix(),
                    directory=directory,
                    valid=False,
                    error=str(exc),
                )
            )
    return records


def enabled_skill_names(config: dict[str, Any], discovered: list[SkillRecord]) -> list[str]:
    raw = config.get("skills")
    if isinstance(raw, list):
        return [str(item) for item in raw if isinstance(item, str)]
    return [record.name for record in discovered if record.valid]


def write_skill_file(
    skills_dir: Path, *, pack: str, name: str, description: str, body: str
) -> SkillRecord:
    if not _NAME_RE.match(name):
        raise ValueError("技能名称必须以字母开头，仅包含字母、数字、点、下划线或连字符")
    if not _NAME_RE.match(pack):
        raise ValueError("技能包名称必须以字母开头，仅包含字母、数字、点、下划线或连字符")
    if not description.strip():
        raise ValueError("技能描述不能为空")
    if not body.strip():
        raise ValueError("技能正文不能为空")
    directory = (skills_dir / pack / name).resolve()
    try:
        directory.relative_to(skills_dir.resolve())
    except ValueError as exc:
        raise ValueError("技能路径越界") from exc
    directory.mkdir(parents=True, exist_ok=True)
    content = f"---\nname: {name}\ndescription: {description.strip()}\n---\n\n{body.strip()}\n"
    (directory / "SKILL.md").write_text(content, encoding="utf-8")
    return SkillRecord(
        name=name,
        description=description.strip(),
        pack=pack,
        path=(directory / "SKILL.md").relative_to(skills_dir).as_posix(),
        directory=directory,
    )


def delete_skill(skills_dir: Path, name: str) -> bool:
    for record in scan_agent_skills(skills_dir, None):
        if record.name != name:
            continue
        directory = record.directory.resolve()
        try:
            directory.relative_to(skills_dir.resolve())
        except ValueError:
            continue
        for child in sorted(directory.rglob("*"), reverse=True):
            if child.is_file():
                child.unlink()
            elif child.is_dir():
                try:
                    child.rmdir()
                except OSError:
                    pass
        try:
            directory.rmdir()
        except OSError:
            pass
        parent = directory.parent
        if parent != skills_dir.resolve() and parent.is_dir():
            try:
                parent.rmdir()
            except OSError:
                pass
        return True
    return False


def build_skills_middleware(
    skills_dir: Path, config: dict[str, Any]
) -> tuple[SkillsMiddleware | None, list[SkillRecord]]:
    records = scan_agent_skills(skills_dir, enabled_skill_names(config, []))
    enabled = set(enabled_skill_names(config, records))
    chosen = [record for record in records if record.valid and record.name in enabled]
    if not chosen:
        return None, records
    dirs = [record.directory for record in chosen]
    return SkillsMiddleware(dirs), records


# -- JSON schema / custom tools --------------------------------------------


def _json_schema_type(schema: dict[str, Any], name: str) -> Any:
    enum = schema.get("enum")
    if isinstance(enum, list) and enum:
        from typing import Literal

        try:
            return Literal[tuple(enum)]
        except TypeError:
            return Any
    for union_key in ("anyOf", "oneOf"):
        options = schema.get(union_key)
        if isinstance(options, list) and options:
            non_null = [
                item for item in options if isinstance(item, dict) and item.get("type") != "null"
            ]
            if non_null:
                return _json_schema_type(non_null[0], name)
            return Any
    schema_type = schema.get("type")
    if isinstance(schema_type, list):
        non_null_types = [item for item in schema_type if item != "null"]
        schema_type = non_null_types[0] if non_null_types else None
    if schema_type == "string":
        return str
    if schema_type == "integer":
        return int
    if schema_type == "number":
        return float
    if schema_type == "boolean":
        return bool
    if schema_type == "array":
        items = schema.get("items")
        item_type = _json_schema_type(items, f"{name}Item") if isinstance(items, dict) else Any
        return list[item_type]  # type: ignore[valid-type]
    if schema_type == "object":
        return _model_from_object_schema(f"{name}Value", schema)
    return Any


def _model_from_object_schema(name: str, schema: dict[str, Any]) -> type[BaseModel]:
    properties = schema.get("properties")
    if not isinstance(properties, dict) or not properties:
        return create_model(
            re.sub(r"[^0-9a-zA-Z_]", "_", name) or "CustomToolArgs",
            __config__=ConfigDict(extra="forbid"),
        )
    required_raw = schema.get("required")
    required = (
        {item for item in required_raw if isinstance(item, str)}
        if isinstance(required_raw, list)
        else set()
    )
    fields: dict[str, Any] = {}
    for prop_name, prop_schema in properties.items():
        if not isinstance(prop_name, str):
            continue
        sub_schema = prop_schema if isinstance(prop_schema, dict) else {}
        annotation = _json_schema_type(sub_schema, f"{name}_{prop_name}")
        kwargs: dict[str, Any] = {}
        description = sub_schema.get("description")
        if isinstance(description, str):
            kwargs["description"] = description
        if prop_name in required:
            fields[prop_name] = (annotation, Field(..., **kwargs))
        elif "default" in sub_schema:
            fields[prop_name] = (annotation, Field(sub_schema["default"], **kwargs))
        else:
            fields[prop_name] = (annotation | None, Field(None, **kwargs))
    model_name = re.sub(r"[^0-9a-zA-Z_]", "_", name) or "CustomToolArgs"
    return create_model(model_name, __config__=ConfigDict(extra="forbid"), **fields)


def build_custom_tools(
    tools_config: dict[str, Any], workspace: Path
) -> tuple[list[Tool], dict[str, str]]:
    tools: list[Tool] = []
    sources: dict[str, str] = {}
    for raw in tools_config.get("custom_tools", []):
        if not isinstance(raw, dict) or not raw.get("enabled", True):
            continue
        try:
            validate_custom_tool(raw)
        except ValueError:
            continue
        name = str(raw["name"])
        description = str(raw["description"])
        schema = raw.get("input_schema")
        if not isinstance(schema, dict) or not schema:
            schema = {"type": "object", "properties": {}}
        args_model = _model_from_object_schema(f"{name}Args", schema)
        kind = raw.get("kind")
        if kind == "http":
            http_cfg = raw.get("http") if isinstance(raw.get("http"), dict) else {}
            method = str(http_cfg.get("method", "POST")).upper()
            url = str(http_cfg.get("url", ""))
            headers = http_cfg.get("headers") if isinstance(http_cfg.get("headers"), dict) else {}
            headers_items = tuple(
                (str(k), str(v)) for k, v in headers.items() if isinstance(v, str)
            )
            timeout = float(http_cfg.get("timeout", 20))

            def call_http(
                _url: str = url,
                _method: str = method,
                _headers_items: tuple[tuple[str, str], ...] = headers_items,
                _timeout: float = timeout,
                **kwargs: Any,
            ) -> str:
                headers_dict = dict(_headers_items)
                try:
                    if _method == "GET":
                        response = httpx.request(
                            _method,
                            _url,
                            headers=headers_dict,
                            params=kwargs,
                            timeout=_timeout,
                        )
                    else:
                        response = httpx.request(
                            _method,
                            _url,
                            headers=headers_dict,
                            json=kwargs,
                            timeout=_timeout,
                        )
                except httpx.HTTPError as exc:
                    raise ToolException(f"HTTP 自定义工具请求失败: {exc}") from exc
                body = response.text
                if response.status_code >= 400:
                    raise ToolException(f"HTTP 自定义工具返回 {response.status_code}: {body[:500]}")
                return body[:_MAX_TOOL_OUTPUT]

            tools.append(
                Tool(
                    call_http,
                    name=name,
                    description=description,
                    args_schema=args_model,
                )
            )
            sources[name] = "自定义工具 · HTTP"
        elif kind == "python":
            py_cfg = raw.get("python") if isinstance(raw.get("python"), dict) else {}
            code = str(py_cfg.get("code", ""))
            function = str(py_cfg.get("function", "run"))
            timeout = float(py_cfg.get("timeout", 15))
            trusted = bool(raw.get("trusted", False))

            def call_python(
                _code: str = code,
                _function: str = function,
                _timeout: float = timeout,
                _trusted: bool = trusted,
                _workspace: Path = workspace,
                **kwargs: Any,
            ) -> str:
                return run_python_tool(
                    code=_code,
                    function=_function,
                    args=kwargs,
                    timeout=_timeout,
                    trusted=_trusted,
                    workspace=_workspace,
                )

            tools.append(
                Tool(
                    call_python,
                    name=name,
                    description=description,
                    args_schema=args_model,
                )
            )
            sources[name] = (
                "自定义工具 · Python（可信）" if trusted else "自定义工具 · Python（沙箱）"
            )
    return tools, sources


_PYTHON_TOOL_RUNNER = r"""
import importlib.util
import json
import os
import sys

code_path = sys.argv[1]
func_name = sys.argv[2]
sandbox = sys.argv[3] == "1"
root = os.path.dirname(os.path.realpath(code_path))
if sandbox:
    allowed_roots = {root}
    for entry in (sys.prefix, sys.base_prefix, sys.exec_prefix, *sys.path):
        if not entry:
            continue
        try:
            allowed_roots.add(os.path.realpath(entry))
        except OSError:
            pass

    def _inside(path, base):
        return path == base or path.startswith(base + os.sep)

    def _audit(event, args):
        if event in (
            "subprocess.Popen",
            "os.system",
            "os.exec",
            "os.spawn",
            "socket.connect",
            "socket.getaddrinfo",
        ):
            raise PermissionError("blocked by freestudio sandbox: " + event)
        if event == "open":
            path = args[0] if args else None
            if isinstance(path, (str, bytes, os.PathLike)):
                real = os.path.realpath(os.fsdecode(path))
                if not any(_inside(real, base) for base in allowed_roots):
                    raise PermissionError(
                        "blocked by freestudio sandbox: open outside allowed directory"
                    )
                mode = str(args[1]) if len(args) > 1 and args[1] is not None else "r"
                if any(flag in mode for flag in ("w", "a", "x", "+")) and not _inside(
                    real, root
                ):
                    raise PermissionError(
                        "blocked by freestudio sandbox: write outside temporary directory"
                    )

    sys.addaudithook(_audit)

spec = importlib.util.spec_from_file_location("freestudio_custom_tool", code_path)
module = importlib.util.module_from_spec(spec)
assert spec.loader is not None
spec.loader.exec_module(module)
func = getattr(module, func_name)
args = json.loads(sys.stdin.read() or "{}")
result = func(args)
if not isinstance(result, str):
    result = json.dumps(result, ensure_ascii=False, default=str)
sys.stdout.write(result)
"""


def run_python_tool(
    *,
    code: str,
    function: str,
    args: dict[str, Any],
    timeout: float,
    trusted: bool,
    workspace: Path,
) -> str:
    with tempfile.TemporaryDirectory(prefix="freestudio-tool-") as temp_dir:
        code_file = Path(temp_dir) / "tool_impl.py"
        code_file.write_text(code, encoding="utf-8")
        env = {
            "PATH": os.defpath,
            "PYTHONIOENCODING": "utf-8",
            "PYTHONNOUSERSITE": "1",
        }
        cwd = workspace if trusted else Path(temp_dir)
        try:
            completed = subprocess.run(
                [
                    sys.executable,
                    "-I",
                    "-S",
                    "-c",
                    _PYTHON_TOOL_RUNNER,
                    str(code_file),
                    function,
                    "0" if trusted else "1",
                ],
                input=json.dumps(args, ensure_ascii=False),
                capture_output=True,
                text=True,
                encoding="utf-8",
                timeout=timeout,
                cwd=str(cwd),
                env=env,
                check=False,
            )
        except subprocess.TimeoutExpired as exc:
            raise ToolException(f"Python 自定义工具执行超时（{timeout:g}s）") from exc
        except OSError as exc:
            raise ToolException(f"Python 自定义工具启动失败: {exc}") from exc
        if completed.returncode != 0:
            detail = (completed.stderr or completed.stdout or "").strip()
            raise ToolException(f"Python 自定义工具执行失败: {detail[-1000:] or 'unknown error'}")
        return completed.stdout[:_MAX_TOOL_OUTPUT]


# -- MCP --------------------------------------------------------------------


def _build_mcp_transport(config: dict[str, Any]) -> Any:
    validate_mcp_server(config)
    transport = config.get("transport", "stdio")
    timeout = float(config.get("timeout", 30))
    if transport == "stdio":
        env = os.environ.copy()
        raw_env = config.get("env")
        if isinstance(raw_env, dict):
            env.update({str(k): str(v) for k, v in raw_env.items() if isinstance(v, str)})
        cwd = config.get("cwd")
        return StdioTransport(
            str(config.get("command", "")),
            [str(item) for item in (config.get("args") or []) if isinstance(item, str)],
            cwd=str(cwd) if isinstance(cwd, str) and cwd.strip() else None,
            env=env,
        )
    headers = config.get("headers")
    return HttpMcpTransport(
        str(config.get("url", "")),
        headers={str(k): str(v) for k, v in headers.items()} if isinstance(headers, dict) else {},
        timeout=timeout,
    )


def test_mcp_server(config: dict[str, Any]) -> dict[str, Any]:
    started = time.monotonic()
    result: dict[str, Any] = {
        "ok": False,
        "server": str(config.get("name", "")),
        "tools": [],
        "message": "",
        "latency_ms": 0,
    }
    adapter: MCPToolAdapter | None = None
    try:
        transport = _build_mcp_transport(config)
        adapter = MCPToolAdapter(
            transport=transport,
            name_prefix=f"{config.get('name', 'mcp')}_",
            client_info={"name": "freestudio", "version": "0.1.0"},
        )
        timeout = float(config.get("timeout", 30))
        holder: dict[str, Any] = {}

        def run_list() -> None:
            try:
                holder["tools"] = adapter.tools()
            except BaseException as exc:  # noqa: BLE001
                holder["error"] = exc

        thread = threading.Thread(target=run_list, daemon=True)
        thread.start()
        thread.join(timeout=timeout + 2)
        if thread.is_alive():
            result["message"] = f"MCP 测试超时（{timeout:g}s）"
            result["latency_ms"] = int((time.monotonic() - started) * 1000)
            return result
        if "error" in holder:
            result["message"] = f"{type(holder['error']).__name__}: {holder['error']}"
        else:
            tools = holder.get("tools") or []
            result["ok"] = True
            result["tools"] = [tool.name for tool in tools]
            result["message"] = f"连接成功，发现 {len(tools)} 个工具"
    except Exception as exc:  # noqa: BLE001
        result["message"] = f"{type(exc).__name__}: {exc}"
    finally:
        if adapter is not None:
            try:
                adapter.close()
            except Exception:
                pass
        result["latency_ms"] = int((time.monotonic() - started) * 1000)
    return result


def build_mcp_tools(
    tools_config: dict[str, Any],
) -> tuple[list[Tool], dict[str, str], list[Any], list[dict[str, str]]]:
    tools: list[Tool] = []
    sources: dict[str, str] = {}
    closers: list[Any] = []
    errors: list[dict[str, str]] = []
    for raw in tools_config.get("mcp_servers", []):
        if not isinstance(raw, dict) or not bool(raw.get("enabled", False)):
            continue
        server_name = str(raw.get("name", "mcp"))
        adapter: MCPToolAdapter | None = None
        try:
            transport = _build_mcp_transport(raw)
            adapter = MCPToolAdapter(
                transport=transport,
                name_prefix=f"{server_name}_",
                client_info={"name": "freestudio", "version": "0.1.0"},
            )
            server_tools = adapter.tools()
            for tool in server_tools:
                tools.append(tool)
                sources[tool.name] = f"MCP · {server_name}"
            closers.append(adapter.close)
        except Exception as exc:  # noqa: BLE001
            if adapter is not None:
                try:
                    adapter.close()
                except Exception:
                    pass
            errors.append(
                {
                    "server": server_name,
                    "message": f"{type(exc).__name__}: {exc}",
                }
            )
    return tools, sources, closers, errors


BUILTIN_SKILL_DEFINITIONS: dict[str, dict[str, str]] = {
    "code-workspace-guide": {
        "description": "编码任务工作流：检查工作区和 AGENTS.md，小步修改并验证。",
        "body": (
            "1. Start by inspecting the workspace layout and any AGENTS.md instructions.\n"
            "2. Read the relevant files before editing; prefer small, reviewable changes.\n"
            "3. Use search tools for symbols and run available tests or checks after edits.\n"
            "4. Report changed files, verification commands and remaining risks clearly."
        ),
    },
    "general-structured-task": {
        "description": "通用任务拆解：先澄清目标，再分步执行并汇报结果。",
        "body": (
            "1. Restate the goal and identify missing information or assumptions.\n"
            "2. Break the work into short, verifiable steps using the todo tool when useful.\n"
            "3. Execute with the available workspace tools and verify important facts.\n"
            "4. Finish with a concise summary of results, evidence and follow-ups."
        ),
    },
    "office-document-workflow": {
        "description": "办公文档处理：确认格式要求，生成或修改后校验文件。",
        "body": (
            "1. Confirm the requested document format and audience before creating files.\n"
            "2. Inspect existing templates or source files in the workspace first.\n"
            "3. Generate or update files inside the workspace and verify they can be reopened.\n"
            "4. Summarize generated artifacts and key decisions for the user."
        ),
    },
    "research-source-check": {
        "description": "科研与论文任务：记录来源、假设与计算步骤，避免无依据结论。",
        "body": (
            "1. Separate established facts, assumptions and open questions.\n"
            "2. Record sources or input files for every important claim.\n"
            "3. Show calculation steps or verification scripts where applicable.\n"
            "4. Summarize findings with citations and clearly list limitations."
        ),
    },
}

TEMPLATE_CUSTOM_TOOLS: dict[str, dict[str, Any]] = {
    "format_json": {
        "name": "format_json",
        "description": "校验并格式化 JSON 文本（声明式 Python 沙箱工具）。",
        "kind": "python",
        "enabled": True,
        "trusted": False,
        "input_schema": {
            "type": "object",
            "properties": {
                "text": {"type": "string", "description": "待格式化的 JSON 文本"},
                "sort_keys": {
                    "type": "boolean",
                    "description": "是否按 key 排序",
                    "default": False,
                },
            },
            "required": ["text"],
        },
        "python": {
            "function": "run",
            "timeout": 15,
            "code": (
                "import json\n\n"
                "def run(args):\n"
                "    data = json.loads(args.get('text', ''))\n"
                "    return json.dumps(\n"
                "        data,\n"
                "        ensure_ascii=False,\n"
                "        indent=2,\n"
                "        sort_keys=bool(args.get('sort_keys', False)),\n"
                "    )\n"
            ),
        },
    },
    "text_stats": {
        "name": "text_stats",
        "description": "统计文本字符数、词数与行数（声明式 Python 沙箱工具）。",
        "kind": "python",
        "enabled": True,
        "trusted": False,
        "input_schema": {
            "type": "object",
            "properties": {
                "text": {"type": "string", "description": "待统计的文本"},
            },
            "required": ["text"],
        },
        "python": {
            "function": "run",
            "timeout": 15,
            "code": (
                "import json\n\n"
                "def run(args):\n"
                "    text = str(args.get('text', ''))\n"
                "    return json.dumps({\n"
                "        'chars': len(text),\n"
                "        'words': len(text.split()),\n"
                "        'lines': 0 if text == '' else text.count('\\n') + 1,\n"
                "    }, ensure_ascii=False)\n"
            ),
        },
    },
}


BUILTIN_TOOL_NAMES: tuple[str, ...] = (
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
    "run_command",
    "run_background_command",
    "wait_background_command",
    "subagent",
    "task",
    "load_skill",
    "browser_open",
    "browser_snapshot",
    "browser_click",
    "browser_type",
    "browser_scroll",
    "browser_screenshot",
    "web_fetch",
    "web_search",
)
