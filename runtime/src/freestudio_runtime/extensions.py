"""Agent-private Skills, MCP config and @tool Python custom tools (clauses 40, 67-75)."""

from __future__ import annotations

import copy
import hashlib
import json
import os
import re
import subprocess
import sys
import tempfile
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Literal

from freechain.agents.middleware import (
    HttpMcpTransport,
    MCPToolAdapter,
    StdioTransport,
)
from freechain.agents.middleware.base import AgentMiddleware
from freechain.tools import Tool, ToolException
from pydantic import BaseModel, ConfigDict, Field, create_model

from .credentials import CredentialCipher, CredentialError

MCP_CONFIG_SCHEMA_VERSION = 1
_NAME_RE = re.compile(r"^[A-Za-z][A-Za-z0-9._-]{0,63}$")
_SERVER_NAME_RE = re.compile(r"^[A-Za-z][A-Za-z0-9_-]{0,31}$")
_TOOL_NAME_RE = re.compile(r"^[A-Za-z][A-Za-z0-9_-]{0,47}$")
_TOOL_FILE_RE = re.compile(r"^[A-Za-z0-9_][A-Za-z0-9_.-]{0,63}\.py$")
_ENCRYPTED_PREFIX = "enc:"
_MASK = "***"
_MAX_TOOL_OUTPUT = 200_000
_TOOL_SCAN_TIMEOUT = 15.0
_TOOL_INVOKE_TIMEOUT = 30.0
_TOOL_DISCOVERY_CACHE: dict[str, dict[str, Any]] = {}
_TOOL_DISCOVERY_CACHE_LOCK = threading.Lock()

DEFAULT_MCP_EXAMPLE: dict[str, Any] = {
    "command": "npx",
    "args": ["-y", "@modelcontextprotocol/server-everything"],
    "env": {},
    "disabled": True,
    "timeout": 30,
    "description": (
        "默认禁用的示例 MCP 配置：stdio 方式启动示例服务器。启用前请确认 command/args/env 安全。"
    ),
}


def default_mcp_config() -> dict[str, Any]:
    return {"mcpServers": {"example": copy.deepcopy(DEFAULT_MCP_EXAMPLE)}}


def mcp_config_path(agent_dir: Path) -> Path:
    return agent_dir / "mcp.json"


def _load_json_file(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def _encrypt_secret_map(cipher: CredentialCipher, mapping: dict[str, str]) -> dict[str, str]:
    result: dict[str, str] = {}
    for key, value in mapping.items():
        if not isinstance(key, str) or not key.strip() or not isinstance(value, str):
            continue
        if value == "":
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


def _mask_secret_map(mapping: Any) -> dict[str, str]:
    if not isinstance(mapping, dict):
        return {}
    return {
        str(key): (_MASK if isinstance(value, str) and value else "")
        for key, value in mapping.items()
    }


def _merge_masked_secret_map(
    incoming: dict[str, Any], existing_plain: dict[str, str]
) -> dict[str, str]:
    merged: dict[str, str] = {}
    for key, value in incoming.items():
        if not isinstance(key, str) or not isinstance(value, str):
            continue
        if value == _MASK:
            if key in existing_plain:
                merged[key] = existing_plain[key]
        else:
            merged[key] = value
    return merged


def _transport_kind(raw: Any) -> Literal["stdio", "http"]:
    value = str(raw or "stdio").strip().lower()
    if value in ("http", "sse", "streamablehttp", "streamable_http", "streamable-http"):
        return "http"
    if value in ("stdio", ""):
        return "stdio"
    raise ValueError(f"不支持的 MCP transport/type: {raw!r}")


def _normalize_mcp_server(name: str, raw: Any) -> dict[str, Any]:
    if not isinstance(name, str) or not _SERVER_NAME_RE.match(name):
        raise ValueError("MCP Server 名称必须以字母开头，仅包含字母、数字、下划线或连字符")
    if not isinstance(raw, dict):
        raise ValueError("MCP Server 配置必须是 JSON 对象")
    transport = _transport_kind(raw.get("transport", raw.get("type", "stdio")))
    timeout = raw.get("timeout", 30)
    if not isinstance(timeout, (int, float)) or isinstance(timeout, bool) or timeout <= 0:
        raise ValueError("MCP timeout 必须是正数（秒）")
    if timeout > 300:
        raise ValueError("MCP timeout 不能超过 300 秒")
    description = raw.get("description", "")
    if not isinstance(description, str):
        description = str(description)
    disabled = bool(raw.get("disabled", False))
    if transport == "stdio":
        command = raw.get("command")
        if not isinstance(command, str) or not command.strip():
            raise ValueError("stdio MCP Server 必须填写 command")
        args_raw = raw.get("args", [])
        if not isinstance(args_raw, list) or any(not isinstance(item, str) for item in args_raw):
            raise ValueError("MCP args 必须是字符串数组")
        env_raw = raw.get("env", {})
        if not isinstance(env_raw, dict) or any(
            not isinstance(key, str) or not isinstance(value, str) for key, value in env_raw.items()
        ):
            raise ValueError("MCP env 必须是字符串键值对")
        cwd = raw.get("cwd")
        if cwd is not None and not isinstance(cwd, str):
            raise ValueError("MCP cwd 必须是字符串")
        return {
            "name": name,
            "description": description,
            "transport": "stdio",
            "command": command,
            "args": list(args_raw),
            "env": dict(env_raw),
            "cwd": cwd if isinstance(cwd, str) and cwd.strip() else None,
            "url": "",
            "headers": {},
            "timeout": float(timeout),
            "enabled": not disabled,
        }
    url = raw.get("url")
    if not isinstance(url, str) or not url.startswith(("http://", "https://")):
        raise ValueError("HTTP MCP Server 必须填写 http:// 或 https:// URL")
    headers_raw = raw.get("headers", {})
    if not isinstance(headers_raw, dict) or any(
        not isinstance(key, str) or not isinstance(value, str) for key, value in headers_raw.items()
    ):
        raise ValueError("MCP headers 必须是字符串键值对")
    return {
        "name": name,
        "description": description,
        "transport": "http",
        "command": "",
        "args": [],
        "env": {},
        "cwd": None,
        "url": url,
        "headers": dict(headers_raw),
        "timeout": float(timeout),
        "enabled": not disabled,
    }


def parse_mcp_document(
    document: Any, *, strict: bool = False
) -> tuple[list[dict[str, Any]], list[dict[str, str]]]:
    if not isinstance(document, dict):
        if strict:
            raise ValueError("mcp.json 顶层必须是 JSON 对象")
        return [], [{"server": "", "message": "mcp.json 顶层必须是 JSON 对象"}]
    servers_raw = document.get("mcpServers")
    if servers_raw is None:
        servers_raw = {}
    if not isinstance(servers_raw, dict):
        if strict:
            raise ValueError("mcpServers 必须是 JSON 对象")
        return [], [{"server": "", "message": "mcpServers 必须是 JSON 对象"}]
    servers: list[dict[str, Any]] = []
    errors: list[dict[str, str]] = []
    for name, raw in servers_raw.items():
        try:
            servers.append(_normalize_mcp_server(str(name), raw))
        except ValueError as exc:
            if strict:
                raise ValueError(f"MCP Server {name}: {exc}") from exc
            errors.append({"server": str(name), "message": str(exc)})
    return servers, errors


def _decrypt_mcp_document(cipher: CredentialCipher, document: dict[str, Any]) -> dict[str, Any]:
    result = copy.deepcopy(document)
    servers = result.get("mcpServers")
    if not isinstance(servers, dict):
        return result
    for raw in servers.values():
        if not isinstance(raw, dict):
            continue
        for field_name in ("env", "headers"):
            if isinstance(raw.get(field_name), dict):
                raw[field_name] = _decrypt_secret_map(cipher, raw[field_name])
    return result


def _mask_mcp_document(document: dict[str, Any]) -> dict[str, Any]:
    result = copy.deepcopy(document)
    servers = result.get("mcpServers")
    if not isinstance(servers, dict):
        return result
    for raw in servers.values():
        if not isinstance(raw, dict):
            continue
        for field_name in ("env", "headers"):
            if isinstance(raw.get(field_name), dict):
                raw[field_name] = _mask_secret_map(raw[field_name])
    return result


def _servers_to_mcp_document(servers: list[dict[str, Any]]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for server in servers:
        name = str(server.get("name", ""))
        if not name:
            continue
        entry: dict[str, Any] = {"disabled": not bool(server.get("enabled", False))}
        if isinstance(server.get("description"), str) and server["description"]:
            entry["description"] = server["description"]
        entry["timeout"] = server.get("timeout", 30)
        if server.get("transport") == "http":
            entry["type"] = "http"
            entry["url"] = server.get("url", "")
            if server.get("headers"):
                entry["headers"] = server.get("headers", {})
        else:
            entry["command"] = server.get("command", "")
            entry["args"] = list(server.get("args") or [])
            if server.get("env"):
                entry["env"] = server.get("env", {})
            if server.get("cwd"):
                entry["cwd"] = server.get("cwd")
        result[name] = entry
    return {"mcpServers": result}


def _legacy_tools_to_mcp_document(
    cipher: CredentialCipher, legacy_servers: list[dict[str, Any]]
) -> dict[str, Any]:
    servers: list[dict[str, Any]] = []
    for item in legacy_servers:
        if not isinstance(item, dict):
            continue
        name = str(item.get("name", ""))
        transport = item.get("transport", "stdio")
        if transport == "http":
            servers.append(
                {
                    "name": name,
                    "description": str(item.get("description", "")),
                    "transport": "http",
                    "url": str(item.get("url", "")),
                    "headers": _decrypt_secret_map(cipher, item.get("headers", {})),
                    "timeout": float(item.get("timeout", 30) or 30),
                    "enabled": bool(item.get("enabled", False)),
                }
            )
        else:
            servers.append(
                {
                    "name": name,
                    "description": str(item.get("description", "")),
                    "transport": "stdio",
                    "command": str(item.get("command", "")),
                    "args": [str(arg) for arg in (item.get("args") or [])],
                    "env": _decrypt_secret_map(cipher, item.get("env", {})),
                    "cwd": item.get("cwd"),
                    "timeout": float(item.get("timeout", 30) or 30),
                    "enabled": bool(item.get("enabled", False)),
                }
            )
    return _servers_to_mcp_document(servers)


def _migrate_legacy_tools_json(agent_dir: Path, cipher: CredentialCipher) -> dict[str, Any] | None:
    legacy_path = agent_dir / "tools.json"
    mcp_path = mcp_config_path(agent_dir)
    if mcp_path.is_file() or not legacy_path.is_file():
        return None
    try:
        legacy = _load_json_file(legacy_path)
    except (OSError, json.JSONDecodeError):
        return None
    if not isinstance(legacy, dict):
        return None
    servers = legacy.get("mcp_servers")
    document = (
        _legacy_tools_to_mcp_document(cipher, servers)
        if isinstance(servers, list)
        else default_mcp_config()
    )
    _write_mcp_document(agent_dir, cipher, document)
    custom_tools = legacy.get("custom_tools")
    if isinstance(custom_tools, list) and custom_tools:
        legacy.rename(agent_dir / "tools.legacy.json")
    else:
        legacy_path.unlink(missing_ok=True)
    return document


def _write_mcp_document(
    agent_dir: Path, cipher: CredentialCipher, document: dict[str, Any]
) -> None:
    encrypted = copy.deepcopy(document)
    servers = encrypted.get("mcpServers")
    if isinstance(servers, dict):
        for raw in servers.values():
            if not isinstance(raw, dict):
                continue
            for field_name in ("env", "headers"):
                if isinstance(raw.get(field_name), dict):
                    raw[field_name] = _encrypt_secret_map(cipher, raw[field_name])
    path = mcp_config_path(agent_dir)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(encrypted, ensure_ascii=False, indent=2), encoding="utf-8")


def ensure_mcp_config(agent_dir: Path, cipher: CredentialCipher) -> dict[str, Any]:
    path = mcp_config_path(agent_dir)
    if not path.is_file():
        migrated = _migrate_legacy_tools_json(agent_dir, cipher)
        if migrated is not None:
            return migrated
        document = default_mcp_config()
        _write_mcp_document(agent_dir, cipher, document)
        return document
    try:
        document = _load_json_file(path)
        if isinstance(document, dict):
            return document
    except (OSError, json.JSONDecodeError):
        pass
    return default_mcp_config()


def get_mcp_config_content(agent_dir: Path, cipher: CredentialCipher) -> str:
    path = mcp_config_path(agent_dir)
    if not path.is_file():
        ensure_mcp_config(agent_dir, cipher)
    try:
        raw_text = path.read_text(encoding="utf-8")
        document = json.loads(raw_text)
    except (OSError, json.JSONDecodeError):
        try:
            return path.read_text(encoding="utf-8")
        except OSError:
            return json.dumps(default_mcp_config(), ensure_ascii=False, indent=2)
    if not isinstance(document, dict):
        return raw_text
    decrypted = _decrypt_mcp_document(cipher, document)
    masked = _mask_mcp_document(decrypted)
    return json.dumps(masked, ensure_ascii=False, indent=2)


def save_mcp_config_content(agent_dir: Path, cipher: CredentialCipher, content: str) -> str:
    try:
        parsed = json.loads(content)
    except json.JSONDecodeError as exc:
        raise ValueError(f"mcp.json 不是合法 JSON: {exc}") from exc
    if not isinstance(parsed, dict):
        raise ValueError("mcp.json 顶层必须是 JSON 对象")
    servers_raw = parsed.get("mcpServers", {})
    if not isinstance(servers_raw, dict):
        raise ValueError("mcpServers 必须是 JSON 对象")
    # Validate every server entry strictly (accepts masked values as strings).
    parse_mcp_document(parsed, strict=True)
    existing_document: dict[str, Any] = {"mcpServers": {}}
    existing_path = mcp_config_path(agent_dir)
    if existing_path.is_file():
        try:
            loaded = _load_json_file(existing_path)
            if isinstance(loaded, dict):
                existing_document = _decrypt_mcp_document(cipher, loaded)
        except (OSError, json.JSONDecodeError):
            existing_document = {"mcpServers": {}}
    existing_servers = existing_document.get("mcpServers")
    existing_servers = existing_servers if isinstance(existing_servers, dict) else {}
    new_servers: dict[str, Any] = {}
    for name, raw in servers_raw.items():
        if not isinstance(raw, dict):
            raise ValueError(f"MCP Server {name} 配置必须是 JSON 对象")
        entry = copy.deepcopy(raw)
        existing_entry = existing_servers.get(name)
        existing_entry = existing_entry if isinstance(existing_entry, dict) else {}
        for field_name in ("env", "headers"):
            if isinstance(entry.get(field_name), dict):
                existing_plain = _decrypt_secret_map(cipher, existing_entry.get(field_name, {}))
                entry[field_name] = _merge_masked_secret_map(entry[field_name], existing_plain)
        new_servers[str(name)] = entry
    document = {"mcpServers": new_servers}
    _write_mcp_document(agent_dir, cipher, document)
    return get_mcp_config_content(agent_dir, cipher)


def set_mcp_server_enabled(
    agent_dir: Path, cipher: CredentialCipher, server_name: str, enabled: bool
) -> str:
    ensure_mcp_config(agent_dir, cipher)
    path = mcp_config_path(agent_dir)
    try:
        document = _load_json_file(path)
    except (OSError, json.JSONDecodeError) as exc:
        raise ValueError(f"mcp.json 读取失败: {exc}") from exc
    if not isinstance(document, dict):
        raise ValueError("mcp.json 顶层必须是 JSON 对象")
    servers = document.get("mcpServers")
    if not isinstance(servers, dict) or server_name not in servers:
        raise KeyError(server_name)
    entry = servers.get(server_name)
    if not isinstance(entry, dict):
        raise ValueError(f"MCP Server {server_name} 配置必须是 JSON 对象")
    entry["disabled"] = not enabled
    # Preserve encrypted secret fields; only disabled flag changes.
    path.write_text(json.dumps(document, ensure_ascii=False, indent=2), encoding="utf-8")
    return get_mcp_config_content(agent_dir, cipher)


def load_runtime_mcp_servers(
    agent_dir: Path, cipher: CredentialCipher
) -> tuple[list[dict[str, Any]], list[dict[str, str]]]:
    path = mcp_config_path(agent_dir)
    if not path.is_file():
        ensure_mcp_config(agent_dir, cipher)
    try:
        raw_text = path.read_text(encoding="utf-8")
        document = json.loads(raw_text)
    except (OSError, json.JSONDecodeError) as exc:
        return [], [{"server": "", "message": f"mcp.json 解析失败: {exc}"}]
    if not isinstance(document, dict):
        return [], [{"server": "", "message": "mcp.json 顶层必须是 JSON 对象"}]
    decrypted = _decrypt_mcp_document(cipher, document)
    servers, errors = parse_mcp_document(decrypted, strict=False)
    return servers, errors


def get_mcp_statuses(agent_dir: Path, cipher: CredentialCipher) -> list[dict[str, Any]]:
    servers, errors = load_runtime_mcp_servers(agent_dir, cipher)

    def probe_one(server: dict[str, Any]) -> dict[str, Any]:
        enabled = bool(server.get("enabled", False))
        base = {
            "name": str(server.get("name", "")),
            "description": str(server.get("description", "")),
            "transport": str(server.get("transport", "stdio")),
            "enabled": enabled,
        }
        if not enabled:
            return {
                **base,
                "status": "disabled",
                "tools": [],
                "error": None,
                "latency_ms": 0,
            }
        result = test_mcp_server(server)
        return {
            **base,
            "status": "connected" if result["ok"] else "error",
            "tools": result.get("tools", []),
            "error": None if result["ok"] else str(result.get("message", "")),
            "latency_ms": int(result.get("latency_ms", 0)),
        }

    statuses: list[dict[str, Any]] = []
    if servers:
        with ThreadPoolExecutor(max_workers=min(4, len(servers))) as executor:
            statuses.extend(executor.map(probe_one, servers))
    for error in errors:
        statuses.append(
            {
                "name": error.get("server", ""),
                "description": "",
                "transport": "",
                "enabled": True,
                "status": "error",
                "tools": [],
                "error": error.get("message", ""),
                "latency_ms": 0,
            }
        )
    return statuses


def _build_mcp_transport(config: dict[str, Any]) -> Any:
    transport = config.get("transport", "stdio")
    timeout = float(config.get("timeout", 30))
    if transport == "stdio":
        command = config.get("command")
        if not isinstance(command, str) or not command.strip():
            raise ValueError("stdio MCP Server 必须填写 command")
        env = os.environ.copy()
        raw_env = config.get("env")
        if isinstance(raw_env, dict):
            env.update({str(k): str(v) for k, v in raw_env.items() if isinstance(v, str)})
        cwd = config.get("cwd")
        return StdioTransport(
            command,
            [str(item) for item in (config.get("args") or []) if isinstance(item, str)],
            cwd=str(cwd) if isinstance(cwd, str) and cwd.strip() else None,
            env=env,
        )
    url = config.get("url")
    if not isinstance(url, str) or not url.startswith(("http://", "https://")):
        raise ValueError("HTTP MCP Server URL 必须以 http:// 或 https:// 开头")
    headers = config.get("headers")
    return HttpMcpTransport(
        url,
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
            client_info={"name": "freestudio", "version": "0.2.0-preview.2"},
        )
        timeout = float(config.get("timeout", 30))
        holder: dict[str, Any] = {}

        def run_list() -> None:
            try:
                assert adapter is not None
                holder["tools"] = adapter.tools()
            except BaseException as exc:  # noqa: BLE001
                holder["error"] = exc

        thread = threading.Thread(target=run_list, daemon=True)
        thread.start()
        thread.join(timeout=timeout + 2)
        if thread.is_alive():
            result["message"] = f"MCP 连接测试超时（{timeout:g}s）"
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
    servers: list[dict[str, Any]],
) -> tuple[list[Tool], dict[str, str], list[Any], list[dict[str, str]]]:
    tools: list[Tool] = []
    sources: dict[str, str] = {}
    closers: list[Any] = []
    errors: list[dict[str, str]] = []
    for server in servers:
        if not bool(server.get("enabled", False)):
            continue
        server_name = str(server.get("name", "mcp"))
        adapter: MCPToolAdapter | None = None
        try:
            transport = _build_mcp_transport(server)
            adapter = MCPToolAdapter(
                transport=transport,
                name_prefix=f"{server_name}_",
                client_info={"name": "freestudio", "version": "0.2.0-preview.2"},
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


# -- Skills -----------------------------------------------------------------


@dataclass
class SkillRecord:
    name: str
    description: str
    path: str
    directory: Path
    valid: bool = True
    error: str | None = None
    body: str = ""
    autoinvoke: bool = False
    disable_model_invocation: bool = False
    files: list[str] = field(default_factory=list)


def _parse_bool_value(value: str | None, default: bool = False) -> bool:
    if value is None:
        return default
    normalized = value.strip().strip("'\"").lower()
    if normalized in {"true", "1", "yes", "on"}:
        return True
    if normalized in {"false", "0", "no", "off"}:
        return False
    return default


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
    stack: list[tuple[int, str]] = []
    for line in lines[1:end]:
        if not line.strip() or line.strip().startswith("#"):
            continue
        if ":" not in line:
            raise ValueError(f"SKILL.md frontmatter 行格式错误: {line!r}")
        indent = len(line) - len(line.lstrip(" \t"))
        stripped = line.strip()
        key, value = stripped.split(":", 1)
        key = key.strip()
        value = value.strip()
        while stack and stack[-1][0] >= indent:
            stack.pop()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in ("'", '"'):
            value = value[1:-1]
        full_key = ".".join([*(item[1] for item in stack), key])
        if value == "":
            stack.append((indent, key))
            continue
        metadata[full_key] = value
    body = "\n".join(lines[end + 1 :]).strip()
    return metadata, body


def _skill_bool(metadata: dict[str, str], *keys: str) -> bool:
    for key in keys:
        if key in metadata:
            return _parse_bool_value(metadata.get(key))
    return False


def _skill_attached_files(directory: Path) -> list[str]:
    if not directory.is_dir():
        return []
    files: list[str] = []
    for child in sorted(directory.rglob("*")):
        try:
            relative = child.relative_to(directory)
        except ValueError:
            continue
        if any(part.startswith(".") for part in relative.parts):
            continue
        if relative.as_posix() == "SKILL.md":
            continue
        if child.is_file():
            files.append(relative.as_posix())
        if len(files) >= 100:
            break
    return files


def scan_agent_skills(skills_dir: Path, enabled: list[str] | None) -> list[SkillRecord]:
    del enabled
    records: list[SkillRecord] = []
    if not skills_dir.is_dir():
        return records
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
                    path=rel.as_posix(),
                    directory=directory,
                    valid=True,
                    body=body,
                    autoinvoke=_skill_bool(
                        metadata,
                        "autoinvoke",
                        "metadata.opencode.autoinvoke",
                        "metadata.opencode.auto_invoke",
                        "metadata.opencode.autoinvoke-model",
                    ),
                    disable_model_invocation=_skill_bool(
                        metadata,
                        "disable-model-invocation",
                        "disable_model_invocation",
                        "metadata.opencode.disable-model-invocation",
                        "metadata.opencode.disable_model_invocation",
                    ),
                    files=_skill_attached_files(directory),
                )
            )
        except (OSError, ValueError) as exc:
            records.append(
                SkillRecord(
                    name=path.parent.name,
                    description="",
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
    skills_dir: Path,
    *,
    name: str,
    description: str,
    body: str,
    autoinvoke: bool = False,
    disable_model_invocation: bool = False,
) -> SkillRecord:
    if not _NAME_RE.match(name):
        raise ValueError("技能名称必须以字母开头，仅包含字母、数字、点、下划线或连字符")
    if not description.strip():
        raise ValueError("技能描述不能为空")
    if not body.strip():
        raise ValueError("技能正文不能为空")
    existing = next(
        (record for record in scan_agent_skills(skills_dir, None) if record.name == name),
        None,
    )
    if existing is not None:
        directory = existing.directory.resolve()
    else:
        directory = (skills_dir / name).resolve()
    try:
        directory.relative_to(skills_dir.resolve())
    except ValueError as exc:
        raise ValueError("技能路径越界") from exc
    directory.mkdir(parents=True, exist_ok=True)
    metadata_lines = [
        "---",
        f"name: {name}",
        f"description: {description.strip()}",
    ]
    if autoinvoke:
        metadata_lines.extend(["metadata:", "  opencode:", "    autoinvoke: true"])
    if disable_model_invocation:
        metadata_lines.extend(
            ["metadata:", "  opencode:", "    disable-model-invocation: true"]
            if not autoinvoke
            else ["    disable-model-invocation: true"]
        )
    metadata_lines.append("---")
    content = "\n".join(metadata_lines) + f"\n\n{body.strip()}\n"
    (directory / "SKILL.md").write_text(content, encoding="utf-8")
    return SkillRecord(
        name=name,
        description=description.strip(),
        path=(directory / "SKILL.md").relative_to(skills_dir).as_posix(),
        directory=directory,
        autoinvoke=autoinvoke,
        disable_model_invocation=disable_model_invocation,
        files=_skill_attached_files(directory),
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


class FreestudioSkillsMiddleware(AgentMiddleware):
    """Agent-private progressive-disclosure skills with metadata and attached files."""

    def __init__(self, skills_dir: Path, enabled: list[str] | None = None) -> None:
        self.skills_dir = skills_dir
        self.enabled = set(enabled) if enabled is not None else None
        self.tool_name = "load_skill"

        def load_skill(name: str) -> str:
            """Load the full instructions for a skill by name."""
            records = self._scan()
            record = next((item for item in records if item.name == name), None)
            if record is None:
                available = ", ".join(sorted(item.name for item in records)) or "(none)"
                raise ToolException(f"skill {name!r} not found; available skills: {available}")
            if record.disable_model_invocation:
                raise ToolException(
                    f"skill {name!r} is marked disable-model-invocation and cannot be loaded"
                )
            text = record.body
            if record.files:
                examples = record.files[:10]
                lines = [
                    "",
                    "Attached files in this skill directory (load with read_file if needed):",
                    *[f"- {item}" for item in examples],
                ]
                if len(record.files) > len(examples):
                    lines.append(f"- ... ({len(record.files) - len(examples)} more files)")
                text = f"{text}\n" + "\n".join(lines)
            return text

        self._tool = Tool(
            load_skill,
            name=self.tool_name,
            description=(
                "Load the full instructions for a skill by name. Available skills are "
                "listed in the system prompt."
            ),
        )
        self.tools: tuple[Tool, ...] = (self._tool,)

    def _scan(self) -> list[SkillRecord]:
        records = scan_agent_skills(self.skills_dir, None)
        result: list[SkillRecord] = []
        for record in records:
            if not record.valid:
                continue
            if self.enabled is not None and record.name not in self.enabled:
                continue
            result.append(record)
        return result

    def dynamic_prompt(self, state: Any, runtime: Any) -> str | None:
        del state, runtime
        records = self._scan()
        if not records:
            return None
        lines = [
            "## Skills",
            "",
            f"Load specialized skill instructions on demand with the `{self.tool_name}` tool:",
        ]
        auto_blocks: list[str] = []
        for record in sorted(records, key=lambda item: item.name):
            if record.disable_model_invocation:
                continue
            description = record.description or "(no description)"
            lines.append(f"- {record.name}: {description}")
            if record.autoinvoke:
                auto_blocks.append(f"### {record.name}\n{record.body}")
        if auto_blocks:
            lines.extend(["", "## Auto-invoked Skills", "", *auto_blocks])
        return "\n".join(lines)


def build_skills_middleware(
    skills_dir: Path, config: dict[str, Any]
) -> tuple[FreestudioSkillsMiddleware | None, list[SkillRecord]]:
    records = scan_agent_skills(skills_dir, enabled_skill_names(config, []))
    enabled = set(enabled_skill_names(config, records))
    chosen = [record for record in records if record.valid and record.name in enabled]
    if not chosen:
        return None, records
    return FreestudioSkillsMiddleware(skills_dir, sorted(enabled)), records


# -- Custom @tool Python files ----------------------------------------------


BUILTIN_SKILL_DEFINITIONS: dict[str, dict[str, Any]] = {
    "code-workspace-guide": {
        "description": "编码任务工作流：检查工作区和 AGENTS.md，小步修改并验证。",
        "body": (
            "1. Start by inspecting the workspace layout and any AGENTS.md instructions.\n"
            "2. Read the relevant files before editing; prefer small, reviewable changes.\n"
            "3. Use search tools for symbols and run available tests or checks after edits.\n"
            "4. Report changed files, verification commands and remaining risks clearly."
        ),
        "files": {
            "reference/checklist.md": (
                "# Code workspace checklist\n\n"
                "- Read AGENTS.md before editing.\n"
                "- Verify changes with tests or focused commands.\n"
                "- Report changed files and remaining risks.\n"
            )
        },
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

BUILTIN_TOOL_FILES: dict[str, str] = {
    "format_json.py": '''from freechain.tools import tool


@tool
def format_json(text: str, sort_keys: bool = False) -> str:
    """校验并格式化 JSON 文本。"""
    import json

    data = json.loads(text)
    return json.dumps(data, ensure_ascii=False, indent=2, sort_keys=sort_keys)
''',
    "text_stats.py": '''from freechain.tools import tool


@tool
def text_stats(text: str) -> str:
    """统计文本字符数、词数与行数。"""
    import json

    return json.dumps(
        {
            "chars": len(text),
            "words": len(text.split()),
            "lines": 0 if text == "" else text.count("\\n") + 1,
        },
        ensure_ascii=False,
    )
''',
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
    "worktree_list",
    "worktree_create",
    "worktree_remove",
)

_CUSTOM_TOOL_RUNNER = r"""
import importlib.util
import json
import os
import sys
import traceback
from freechain.tools import Tool, tool


def install_sandbox(tools_dir, write_root):
    allowed_read = {os.path.realpath(write_root), os.path.realpath(tools_dir)}
    for entry in (sys.prefix, sys.base_prefix, sys.exec_prefix, *sys.path):
        if not entry:
            continue
        try:
            allowed_read.add(os.path.realpath(entry))
        except OSError:
            pass
    write_real = os.path.realpath(write_root)
    blocked_events = {
        "subprocess.Popen",
        "os.system",
        "os.exec",
        "os.spawn",
        "socket.connect",
        "socket.getaddrinfo",
        "os.remove",
        "os.rename",
        "os.rmdir",
        "os.mkdir",
        "os.chmod",
        "os.chown",
        "os.truncate",
        "os.link",
        "os.symlink",
        "shutil.rmtree",
    }

    def inside(path, base):
        return path == base or path.startswith(base + os.sep)

    def audit(event, args):
        if event in blocked_events:
            raise PermissionError("blocked by freestudio sandbox: " + event)
        if event == "open":
            path = args[0] if args else None
            if isinstance(path, (str, bytes, os.PathLike)):
                real = os.path.realpath(os.fsdecode(path))
                if not any(inside(real, base) for base in allowed_read):
                    raise PermissionError(
                        "blocked by freestudio sandbox: access outside allowed directories"
                    )
                mode = str(args[1]) if len(args) > 1 and args[1] is not None else "r"
                if any(flag in mode for flag in ("w", "a", "x", "+")) and not inside(
                    real, write_real
                ):
                    raise PermissionError(
                        "blocked by freestudio sandbox: write outside temporary directory"
                    )

    sys.addaudithook(audit)


def execute_tool_file(path, index, display_path):
    namespace = {
        "__name__": f"_freestudio_custom_tool_{index}",
        "__file__": path,
        "__package__": None,
        "tool": tool,
    }
    source = open(path, encoding="utf-8").read()
    code = compile(source, display_path, "exec")
    exec(code, namespace, namespace)
    return namespace


def extract_tools(namespace, path):
    found = []
    seen_objects = set()
    for value in namespace.values():
        if not isinstance(value, Tool):
            continue
        if id(value) in seen_objects:
            continue
        seen_objects.add(id(value))
        schema = value.tool_schema().get("function", {})
        found.append(
            {
                "name": value.name,
                "description": value.description or schema.get("description", ""),
                "parameters": schema.get("parameters", {"type": "object", "properties": {}}),
                "file": path,
            }
        )
    return found


def main():
    output_path = sys.argv[1]
    mode = sys.argv[2]
    payload = json.loads(sys.stdin.read() or "{}")
    result = {"ok": False, "error": "runner did not run"}
    try:
        tools_dir = payload.get("tools_dir")
        if tools_dir and tools_dir not in sys.path:
            sys.path.insert(0, tools_dir)
        if mode == "discover":
            write_root = payload.get("write_root") or os.getcwd()
            install_sandbox(tools_dir, write_root)
            files_out = []
            tools_out = []
            for index, raw_path in enumerate(payload.get("files", [])):
                path = os.path.join(tools_dir, raw_path)
                entry = {"path": raw_path, "valid": True, "error": None, "tool_names": []}
                try:
                    namespace = execute_tool_file(path, index, raw_path)
                    found = extract_tools(namespace, raw_path)
                    entry["tool_names"] = [item["name"] for item in found]
                    tools_out.extend(found)
                except BaseException as exc:  # noqa: BLE001
                    entry["valid"] = False
                    entry["error"] = f"{type(exc).__name__}: {exc}"
                files_out.append(entry)
            result = {"ok": True, "files": files_out, "tools": tools_out}
        elif mode == "invoke":
            sandbox = bool(payload.get("sandbox", True))
            if sandbox:
                write_root = payload.get("write_root") or os.getcwd()
                install_sandbox(tools_dir, write_root)
            path = os.path.join(tools_dir, payload.get("file", ""))
            namespace = execute_tool_file(path, 0, payload.get("file", ""))
            found = extract_tools(namespace, payload.get("file", ""))
            target_name = payload.get("tool_name")
            target = next((item for item in found if item["name"] == target_name), None)
            if target is None:
                raise RuntimeError(f"tool {target_name!r} not found in file")
            tool_objects = [
                value
                for value in namespace.values()
                if isinstance(value, Tool) and value.name == target_name
            ]
            if not tool_objects:
                raise RuntimeError(f"tool {target_name!r} not found in file")
            value = tool_objects[0].invoke(payload.get("args") or {})
            if not isinstance(value, str):
                value = json.dumps(value, ensure_ascii=False, default=str)
            result = {"ok": True, "result": value}
        else:
            raise ValueError(f"unknown runner mode: {mode}")
    except BaseException as exc:  # noqa: BLE001
        result = {
            "ok": False,
            "error": f"{type(exc).__name__}: {exc}",
            "traceback": traceback.format_exc(limit=4),
        }
    with open(output_path, "w", encoding="utf-8") as handle:
        handle.write(json.dumps(result, ensure_ascii=False))


if __name__ == "__main__":
    main()
"""


@dataclass
class ToolFileRecord:
    path: str
    content: str
    valid: bool = True
    error: str | None = None
    tool_names: list[str] = field(default_factory=list)


@dataclass
class DiscoveredCustomTool:
    name: str
    description: str
    file: str
    parameters: dict[str, Any]
    trusted: bool = False


@dataclass
class CustomToolScan:
    files: list[ToolFileRecord]
    tools: list[DiscoveredCustomTool]
    errors: list[str]
    valid: bool


def agent_tools_dir(agent_dir: Path) -> Path:
    directory = agent_dir / "tools"
    directory.mkdir(parents=True, exist_ok=True)
    return directory


def list_tool_files(tools_dir: Path) -> list[str]:
    if not tools_dir.is_dir():
        return []
    names: list[str] = []
    for path in sorted(tools_dir.iterdir(), key=lambda item: item.name):
        if not path.is_file():
            continue
        if path.name.startswith(".") or path.suffix != ".py":
            continue
        if _TOOL_FILE_RE.match(path.name):
            names.append(path.name)
    return names


def validate_tool_file_name(name: str) -> str:
    if not isinstance(name, str) or not _TOOL_FILE_RE.match(name):
        raise ValueError(
            "Python 工具文件名必须以字母或数字开头，仅包含字母、数字、点、下划线或连字符，"
            "并以 .py 结尾"
        )
    return name


def _minimal_subprocess_env() -> dict[str, str]:
    env = {
        "PATH": os.defpath,
        "PYTHONIOENCODING": "utf-8",
        "PYTHONNOUSERSITE": "1",
    }
    if os.name == "nt":
        for key in ("SYSTEMROOT", "WINDIR", "COMSPEC", "PATHEXT"):
            value = os.environ.get(key)
            if value:
                env[key] = value
    return env


def _run_tool_runner(
    *,
    mode: str,
    payload: dict[str, Any],
    timeout: float,
    cwd: Path,
    env: dict[str, str] | None = None,
) -> dict[str, Any]:
    with tempfile.TemporaryDirectory(prefix="freestudio-tool-run-") as tmp:
        output_path = Path(tmp) / "result.json"
        run_payload = dict(payload)
        sandboxed = mode == "discover" or bool(run_payload.get("sandbox"))
        run_cwd = Path(tmp) if sandboxed else cwd
        if mode == "discover":
            run_payload["write_root"] = str(tmp)
        elif run_payload.get("sandbox"):
            run_payload["write_root"] = str(tmp)
        try:
            completed = subprocess.run(
                [
                    sys.executable,
                    "-I",
                    "-B",
                    "-c",
                    _CUSTOM_TOOL_RUNNER,
                    str(output_path),
                    mode,
                ],
                input=json.dumps(run_payload, ensure_ascii=False),
                capture_output=True,
                text=True,
                encoding="utf-8",
                timeout=timeout,
                cwd=str(run_cwd),
                env=env or _minimal_subprocess_env(),
                check=False,
            )
        except subprocess.TimeoutExpired as exc:
            raise RuntimeError(f"自定义工具子进程超时（{timeout:g}s）") from exc
        except OSError as exc:
            raise RuntimeError(f"自定义工具子进程启动失败: {exc}") from exc
        if not output_path.is_file():
            detail = (completed.stderr or completed.stdout or "").strip()
            raise RuntimeError(
                detail[-1000:] or f"自定义工具子进程异常退出 ({completed.returncode})"
            )
        try:
            data = json.loads(output_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            raise RuntimeError(f"自定义工具子进程输出解析失败: {exc}") from exc
        if not isinstance(data, dict):
            raise RuntimeError("自定义工具子进程输出格式无效")
        return data


def scan_agent_custom_tools(
    tools_dir: Path, trusted_names: list[str] | None = None
) -> CustomToolScan:
    trusted_set = set(trusted_names or [])
    file_names = list_tool_files(tools_dir)
    file_records: list[ToolFileRecord] = []
    contents: dict[str, str] = {}
    for name in file_names:
        try:
            contents[name] = (tools_dir / name).read_text(encoding="utf-8")
        except OSError as exc:
            contents[name] = ""
            file_records.append(
                ToolFileRecord(path=name, content="", valid=False, error=f"读取失败: {exc}")
            )
    if not file_names:
        return CustomToolScan(files=[], tools=[], errors=[], valid=True)
    digest = hashlib.sha256()
    for name in file_names:
        digest.update(name.encode("utf-8"))
        digest.update(b"\0")
        digest.update(contents.get(name, "").encode("utf-8"))
        digest.update(b"\0")
    cache_key = digest.hexdigest()
    with _TOOL_DISCOVERY_CACHE_LOCK:
        cached = _TOOL_DISCOVERY_CACHE.get(cache_key)
    if isinstance(cached, dict):
        result = copy.deepcopy(cached)
    else:
        try:
            result = _run_tool_runner(
                mode="discover",
                payload={"tools_dir": str(tools_dir.resolve()), "files": file_names},
                timeout=_TOOL_SCAN_TIMEOUT,
                cwd=tools_dir,
            )
        except RuntimeError as exc:
            error = str(exc)
            files = [
                ToolFileRecord(path=name, content=contents.get(name, ""), valid=False, error=error)
                for name in file_names
            ]
            return CustomToolScan(files=files, tools=[], errors=[error], valid=False)
        if result.get("ok", False):
            with _TOOL_DISCOVERY_CACHE_LOCK:
                if len(_TOOL_DISCOVERY_CACHE) >= 256:
                    _TOOL_DISCOVERY_CACHE.clear()
                _TOOL_DISCOVERY_CACHE[cache_key] = copy.deepcopy(result)
    if not result.get("ok", False):
        error = str(result.get("error") or "自定义工具扫描失败")
        files = [
            ToolFileRecord(path=name, content=contents.get(name, ""), valid=False, error=error)
            for name in file_names
        ]
        return CustomToolScan(files=files, tools=[], errors=[error], valid=False)

    by_path = {
        str(item.get("path")): item for item in result.get("files", []) if isinstance(item, dict)
    }
    files: list[ToolFileRecord] = []
    errors: list[str] = []
    for name in file_names:
        info = by_path.get(name, {})
        valid = bool(info.get("valid", True))
        error = info.get("error") if isinstance(info.get("error"), str) else None
        tool_names = [str(item) for item in info.get("tool_names", []) if isinstance(item, str)]
        files.append(
            ToolFileRecord(
                path=name,
                content=contents.get(name, ""),
                valid=valid,
                error=error,
                tool_names=tool_names,
            )
        )
        if not valid:
            errors.append(f"{name}: {error or '未知错误'}")

    raw_tools = result.get("tools", [])
    tools: list[DiscoveredCustomTool] = []
    seen_names: dict[str, str] = {}
    for item in raw_tools if isinstance(raw_tools, list) else []:
        if not isinstance(item, dict):
            continue
        name = str(item.get("name") or "")
        file = str(item.get("file") or "")
        description = str(item.get("description") or "")
        parameters = item.get("parameters")
        if not isinstance(parameters, dict):
            parameters = {"type": "object", "properties": {}}
        if not _TOOL_NAME_RE.match(name):
            errors.append(
                f"{file}: 工具名 {name!r} 不合法（需以字母开头，仅含字母数字下划线连字符）"
            )
            continue
        if name in BUILTIN_TOOL_NAMES:
            errors.append(f"{file}: 工具名 {name} 与内置工具冲突")
            continue
        if name in seen_names:
            errors.append(f"工具名重复: {name}（{seen_names[name]} 与 {file}）")
            continue
        seen_names[name] = file
        tools.append(
            DiscoveredCustomTool(
                name=name,
                description=description,
                file=file,
                parameters=parameters,
                trusted=name in trusted_set,
            )
        )
    # Keep file tool_names consistent with discovery even if validation rejected names.
    return CustomToolScan(
        files=files,
        tools=tools,
        errors=errors,
        valid=not errors,
    )


def _json_schema_type(schema: dict[str, Any], name: str) -> Any:
    enum = schema.get("enum")
    if isinstance(enum, list) and enum:
        from typing import Literal as TypingLiteral

        try:
            return TypingLiteral[tuple(enum)]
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
    model_name = re.sub(r"[^0-9a-zA-Z_]", "_", name) or "CustomToolArgs"
    if not isinstance(properties, dict) or not properties:
        return create_model(model_name, __config__=ConfigDict(extra="forbid"))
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
    return create_model(model_name, __config__=ConfigDict(extra="forbid"), **fields)


def invoke_custom_tool_file(
    *,
    tools_dir: Path,
    file: str,
    tool_name: str,
    args: dict[str, Any],
    trusted: bool,
    workspace: Path,
) -> str:
    timeout = _TOOL_INVOKE_TIMEOUT
    env = os.environ.copy() if trusted else _minimal_subprocess_env()
    cwd = workspace if trusted else Path(tempfile.gettempdir())
    try:
        result = _run_tool_runner(
            mode="invoke",
            payload={
                "tools_dir": str(tools_dir.resolve()),
                "file": file,
                "tool_name": tool_name,
                "args": args,
                "sandbox": not trusted,
            },
            timeout=timeout,
            cwd=cwd,
            env=env,
        )
    except RuntimeError as exc:
        raise ToolException(str(exc)) from exc
    if not result.get("ok", False):
        raise ToolException(str(result.get("error") or "自定义工具执行失败"))
    return str(result.get("result", ""))[:_MAX_TOOL_OUTPUT]


def build_custom_tools(
    tools_dir: Path,
    trusted_names: list[str],
    workspace: Path,
) -> tuple[list[Tool], dict[str, str], list[str], CustomToolScan]:
    scan = scan_agent_custom_tools(tools_dir, trusted_names)
    if not scan.valid:
        return [], {}, scan.errors, scan
    tools: list[Tool] = []
    sources: dict[str, str] = {}
    trusted_set = set(trusted_names)
    for item in scan.tools:
        args_model = _model_from_object_schema(f"{item.name}Args", item.parameters)
        trusted = item.name in trusted_set

        def call_custom(
            _file: str = item.file,
            _tool_name: str = item.name,
            _trusted: bool = trusted,
            **kwargs: Any,
        ) -> str:
            return invoke_custom_tool_file(
                tools_dir=tools_dir,
                file=_file,
                tool_name=_tool_name,
                args=kwargs,
                trusted=_trusted,
                workspace=workspace,
            )

        tools.append(
            Tool(
                call_custom,
                name=item.name,
                description=item.description,
                args_schema=args_model,
            )
        )
        sources[item.name] = (
            f"自定义工具 · {item.file}（可信）" if trusted else f"自定义工具 · {item.file}（沙箱）"
        )
    return tools, sources, [], scan


def write_tool_file(tools_dir: Path, file_name: str, content: str) -> None:
    name = validate_tool_file_name(file_name)
    if len(content) > 200_000:
        raise ValueError("Python 工具文件过大（上限 200KB）")
    target = (tools_dir / name).resolve()
    try:
        target.relative_to(tools_dir.resolve())
    except ValueError as exc:
        raise ValueError("工具文件路径越界") from exc
    target.write_text(content, encoding="utf-8")


def delete_tool_file(tools_dir: Path, file_name: str) -> bool:
    name = validate_tool_file_name(file_name)
    target = (tools_dir / name).resolve()
    try:
        target.relative_to(tools_dir.resolve())
    except ValueError:
        return False
    if not target.is_file():
        return False
    target.unlink()
    return True


def materialize_template_tool_files(tools_dir: Path, template_config: dict[str, Any]) -> None:
    raw_files = template_config.get("tool_files")
    if not isinstance(raw_files, dict):
        raw_files = {}
    tool_names = template_config.get("custom_tools")
    if not isinstance(tool_names, list):
        tool_names = []
    candidate_names: list[str] = []
    for item in tool_names:
        if isinstance(item, str) and item:
            candidate_names.append(item)
    for name in raw_files:
        if isinstance(name, str) and name not in candidate_names:
            candidate_names.append(name)
    for name in candidate_names:
        file_name = name if name.endswith(".py") else f"{name}.py"
        source = (
            raw_files.get(file_name) or raw_files.get(name) or BUILTIN_TOOL_FILES.get(file_name)
        )
        if not isinstance(source, str) or not source.strip():
            continue
        try:
            write_tool_file(tools_dir, file_name, source)
        except ValueError:
            continue
