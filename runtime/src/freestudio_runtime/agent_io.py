"""Agent definition and complete-migration package export/import (clause 43)."""

from __future__ import annotations

import base64
import binascii
import hashlib
import io
import json
import os
import re
import shutil
import sqlite3
import tempfile
import uuid
import zipfile
from pathlib import Path, PurePosixPath
from typing import Any

from .agents import AgentService, name_key
from .config import StoragePaths
from .db import Database
from .errors import ApiError
from .extensions import agent_tools_dir, ensure_mcp_config, mcp_config_path
from .schemas import AgentExportOut, AgentImportCheckOut, AgentImportIn, AgentImportOut

FORMAT_VERSION = 1
MAX_PACKAGE_BYTES = 100 * 1024 * 1024
MAX_ENTRY_BYTES = 50 * 1024 * 1024
MAX_TOTAL_UNCOMPRESSED = 200 * 1024 * 1024
MAX_ENTRIES = 2000
EXPORT_TABLES = (
    "agents",
    "workspaces",
    "sessions",
    "runs",
    "messages",
    "events",
    "tool_calls",
    "interactions",
    "schedules",
    "session_reverts",
    "subagent_reports",
    "workspace_snapshots",
    "checkpoints",
    "writes",
)
ID_PREFIXES = {
    "workspaces": "wsp_",
    "sessions": "ses_",
    "runs": "run_",
    "messages": "msg_",
    "events": "evt_",
    "tool_calls": "call_",
    "interactions": "int_",
    "schedules": "sch_",
    "session_reverts": "rev_",
    "subagent_reports": "subr_",
    "workspace_snapshots": "snap_",
    "checkpoints": "chk_",
}
JSON_COLUMNS = {
    "content_json",
    "payload_json",
    "args_json",
    "result_json",
    "request_json",
    "response_json",
    "state_values",
    "state_metadata",
    "usage_json",
    "value",
}
SENSITIVE_SUFFIXES = {".env", ".pem", ".key", ".p12", ".pfx"}
SENSITIVE_NAMES = {
    ".env",
    ".netrc",
    ".npmrc",
    ".pypirc",
    "id_rsa",
    "id_dsa",
    "id_ecdsa",
    "id_ed25519",
    "credentials",
    "secrets",
}
TEXT_SUFFIXES = {
    ".json",
    ".py",
    ".md",
    ".txt",
    ".toml",
    ".yaml",
    ".yml",
    ".html",
    ".htm",
    ".csv",
}
SECRET_PATTERNS = tuple(
    re.compile(pattern, re.IGNORECASE)
    for pattern in (
        r"sk-[A-Za-z0-9_-]{8,}",
        r"(?:api[_-]?key|access[_-]?token|password|secret)\s*[:=]\s*[\"'][^\"']{4,}[\"']",
        r"Bearer\s+[A-Za-z0-9_.-]{8,}",
    )
)


def _now() -> str:
    from datetime import UTC, datetime

    return datetime.now(UTC).isoformat()


def _new_id(prefix: str) -> str:
    return f"{prefix}{uuid.uuid4().hex[:16]}"


def _placeholders(values: set[str] | list[str]) -> str:
    return ",".join("?" for _ in values)


def _table_exists(conn: sqlite3.Connection, table: str) -> bool:
    return (
        conn.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (table,)
        ).fetchone()
        is not None
    )


def _check_sensitive(path: str, data: bytes, operation: str) -> None:
    pure = PurePosixPath(path)
    name = pure.name.lower()
    suffix = pure.suffix.lower()
    if suffix in SENSITIVE_SUFFIXES or name in SENSITIVE_NAMES:
        raise ApiError(
            code=f"storage.{operation}_sensitive_data",
            message=f"导出内容包含敏感文件或凭据：{path}",
            hint="请先移除敏感文件或凭据，再重新导出。",
            status_code=422,
        )
    if suffix not in TEXT_SUFFIXES and name not in {"agent.json", "mcp.json"}:
        return
    text = data.decode("utf-8", errors="ignore")
    if any(pattern.search(text) for pattern in SECRET_PATTERNS):
        raise ApiError(
            code=f"storage.{operation}_sensitive_data",
            message=f"导出内容可能包含 API Key 或其他凭据：{path}",
            hint="请先移除凭据，再重新导出；导出包不会包含 Provider 凭据。",
            status_code=422,
        )


def _decode_package(value: str) -> bytes:
    try:
        raw = base64.b64decode(value, validate=True)
    except (binascii.Error, ValueError) as exc:
        raise ApiError(
            code="validation", message="导入包不是合法的 base64 数据", status_code=422
        ) from exc
    if len(raw) > MAX_PACKAGE_BYTES:
        raise ApiError(code="validation", message="导入包过大", status_code=422)
    return raw


def _read_zip(raw: bytes, schema_version: int) -> tuple[dict[str, bytes], dict[str, Any]]:
    try:
        archive = zipfile.ZipFile(io.BytesIO(raw))
    except zipfile.BadZipFile as exc:
        raise ApiError(
            code="validation", message="导入包不是合法的 ZIP 文件", status_code=422
        ) from exc
    with archive:
        infos = archive.infolist()
        if len(infos) > MAX_ENTRIES:
            raise ApiError(code="validation", message="导入包文件数量过多", status_code=422)
        files: dict[str, bytes] = {}
        seen: set[str] = set()
        total = 0
        for info in infos:
            if info.is_dir():
                continue
            name = info.filename.replace("\\", "/")
            parts = name.split("/")
            if name.startswith("/") or any(part in ("", ".", "..") for part in parts):
                raise ApiError(
                    code="validation", message=f"导入包包含不安全路径：{name}", status_code=422
                )
            folded = name.casefold()
            if folded in seen:
                raise ApiError(
                    code="conflict", message=f"导入包存在大小写不敏感重名：{name}", status_code=409
                )
            seen.add(folded)
            if (info.external_attr >> 16) & 0o170000 == 0o120000:
                raise ApiError(
                    code="validation", message=f"导入包包含符号链接：{name}", status_code=422
                )
            if info.file_size > MAX_ENTRY_BYTES or total + info.file_size > MAX_TOTAL_UNCOMPRESSED:
                raise ApiError(code="validation", message="导入包解压体积过大", status_code=422)
            data = archive.read(info)
            if len(data) != info.file_size:
                raise ApiError(
                    code="validation", message=f"导入包文件不完整：{name}", status_code=422
                )
            total += len(data)
            _check_sensitive(name, data, "import")
            files[name] = data
    if "manifest.json" not in files or "agent/agent.json" not in files:
        raise ApiError(
            code="validation",
            message="导入包缺少 manifest.json 或 agent/agent.json",
            status_code=422,
        )
    for name in files:
        if name == "manifest.json" or name.startswith(("agent/", "default_workspace/", "data/")):
            continue
        raise ApiError(code="validation", message=f"导入包包含未知路径：{name}", status_code=422)
    for name in files:
        if name.startswith("data/") and name != "data/agent.sqlite3":
            raise ApiError(
                code="validation", message=f"导入包包含未知数据文件：{name}", status_code=422
            )
        if name.startswith("agent/") and not (
            name == "agent/agent.json"
            or name == "agent/mcp.json"
            or name.startswith("agent/skills/")
            or name.startswith("agent/tools/")
            or name.startswith("agent/subagents/")
        ):
            raise ApiError(
                code="validation", message=f"导入包包含未知 Agent 文件：{name}", status_code=422
            )
    try:
        manifest = json.loads(files["manifest.json"].decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ApiError(
            code="validation", message="manifest.json 不是合法 JSON", status_code=422
        ) from exc
    if not isinstance(manifest, dict):
        raise ApiError(code="validation", message="manifest.json 必须是对象", status_code=422)
    if manifest.get("formatVersion") != FORMAT_VERSION:
        raise ApiError(code="validation", message="不支持的导入包格式版本", status_code=422)
    package_schema = manifest.get("schemaVersion")
    if not isinstance(package_schema, int):
        raise ApiError(
            code="validation", message="manifest.json 缺少 schemaVersion", status_code=422
        )
    if package_schema > schema_version:
        raise ApiError(
            code="storage.schema_too_new",
            message=(
                f"导入包 schemaVersion={package_schema} "
                f"高于当前支持的 {schema_version}，请先升级应用"
            ),
            status_code=422,
        )
    if package_schema != schema_version:
        raise ApiError(
            code="validation",
            message=(
                f"导入包 schemaVersion={package_schema} 与当前 {schema_version} 不兼容，请重新导出"
            ),
            status_code=422,
        )
    expected_files = set(files) - {"manifest.json"}
    checksums = manifest.get("files")
    if not isinstance(checksums, dict) or set(checksums) != expected_files:
        raise ApiError(code="validation", message="manifest.json 文件清单不匹配", status_code=422)
    for name, expected in checksums.items():
        actual = hashlib.sha256(files[name]).hexdigest()
        if actual != expected:
            raise ApiError(code="validation", message=f"导入包校验和失败：{name}", status_code=422)
    if not isinstance(manifest.get("agentId"), str) or not manifest["agentId"]:
        raise ApiError(code="validation", message="manifest.json 缺少 agentId", status_code=422)
    includes_sqlite = manifest.get("includesSqlite", False)
    includes_workspace = manifest.get("includesWorkspace", False)
    if not isinstance(includes_sqlite, bool) or not isinstance(includes_workspace, bool):
        raise ApiError(
            code="validation", message="manifest.json 导出选项必须是布尔值", status_code=422
        )
    if includes_sqlite != ("data/agent.sqlite3" in files):
        raise ApiError(
            code="validation", message="manifest.json 与 SQLite 包内容不一致", status_code=422
        )
    has_workspace = any(name.startswith("default_workspace/") for name in files)
    if not includes_workspace and has_workspace:
        raise ApiError(
            code="validation", message="manifest.json 与工作区内容不一致", status_code=422
        )
    return files, manifest


def _sanitize_mcp_config(data: bytes) -> bytes:
    try:
        payload = json.loads(data.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ApiError(
            code="validation", message="mcp.json 不是合法 JSON", status_code=422
        ) from exc
    if not isinstance(payload, dict):
        raise ApiError(code="validation", message="mcp.json 必须是对象", status_code=422)
    servers = payload.get("mcpServers")
    if isinstance(servers, dict):
        for server in servers.values():
            if isinstance(server, dict):
                server.pop("env", None)
                server.pop("headers", None)
    return json.dumps(payload, ensure_ascii=False, indent=2).encode("utf-8")


def _iter_files(directory: Path) -> list[Path]:
    if not directory.is_dir():
        return []
    result: list[Path] = []
    for path in sorted(directory.rglob("*")):
        if path.is_symlink():
            raise ApiError(
                code="storage.unsafe_path", message=f"检测到符号链接：{path}", status_code=422
            )
        if path.is_file():
            result.append(path)
    return result


class AgentIOService:
    def __init__(self, db: Database, paths: StoragePaths, agents: AgentService) -> None:
        self.db = db
        self.paths = paths
        self.agents = agents

    # -- export ---------------------------------------------------------

    def _session_ids(self, conn: sqlite3.Connection, agent_id: str) -> set[str]:
        rows = conn.execute(
            "WITH RECURSIVE agent_sessions(id) AS ("
            "SELECT id FROM sessions WHERE agent_id=? "
            "UNION "
            "SELECT s.id FROM sessions s JOIN agent_sessions a ON s.parent_session_id=a.id"
            ") SELECT id FROM agent_sessions",
            (agent_id,),
        ).fetchall()
        return {str(row[0]) for row in rows}

    def _run_ids(self, conn: sqlite3.Connection, agent_id: str, session_ids: set[str]) -> set[str]:
        if session_ids:
            placeholders = _placeholders(session_ids)
            rows = conn.execute(
                f"SELECT id FROM runs WHERE agent_id=? OR session_id IN ({placeholders})",
                (agent_id, *sorted(session_ids)),
            ).fetchall()
        else:
            rows = conn.execute("SELECT id FROM runs WHERE agent_id=?", (agent_id,)).fetchall()
        return {str(row[0]) for row in rows}

    def _select_rows(
        self,
        conn: sqlite3.Connection,
        table: str,
        agent_id: str,
        session_ids: set[str],
        run_ids: set[str],
    ) -> list[sqlite3.Row]:
        if table == "agents":
            return conn.execute("SELECT * FROM agents WHERE id=?", (agent_id,)).fetchall()
        if table == "workspaces":
            return conn.execute(
                "SELECT * FROM workspaces WHERE agent_id=? AND kind='default'", (agent_id,)
            ).fetchall()
        if table == "schedules":
            return conn.execute("SELECT * FROM schedules WHERE agent_id=?", (agent_id,)).fetchall()
        if not session_ids and table not in {"agents", "workspaces", "schedules"}:
            return []
        if table in {
            "sessions",
            "messages",
            "events",
            "interactions",
            "session_reverts",
            "workspace_snapshots",
        }:
            placeholders = _placeholders(session_ids)
            column = "id" if table == "sessions" else "session_id"
            return conn.execute(
                f"SELECT * FROM {table} WHERE {column} IN ({placeholders})",
                tuple(sorted(session_ids)),
            ).fetchall()
        if table == "runs":
            if not run_ids:
                return []
            placeholders = _placeholders(run_ids)
            return conn.execute(
                f"SELECT * FROM runs WHERE id IN ({placeholders})", tuple(sorted(run_ids))
            ).fetchall()
        if table == "tool_calls":
            if not run_ids:
                return []
            placeholders = _placeholders(run_ids)
            return conn.execute(
                f"SELECT * FROM tool_calls WHERE run_id IN ({placeholders})", tuple(sorted(run_ids))
            ).fetchall()
        if table == "subagent_reports":
            placeholders = _placeholders(session_ids)
            values = tuple(sorted(session_ids)) * 2
            return conn.execute(
                f"SELECT * FROM subagent_reports WHERE parent_session_id IN ({placeholders}) "
                f"OR child_session_id IN ({placeholders})",
                values,
            ).fetchall()
        if table in {"checkpoints", "writes"}:
            placeholders = _placeholders(session_ids)
            return conn.execute(
                f"SELECT * FROM {table} WHERE thread_id IN ({placeholders})",
                tuple(sorted(session_ids)),
            ).fetchall()
        return []

    def _build_agent_sqlite(
        self, conn: sqlite3.Connection, agent_id: str, schema_version: int
    ) -> bytes:
        session_ids = self._session_ids(conn, agent_id)
        run_ids = self._run_ids(conn, agent_id, session_ids)
        fd, tmp_name = tempfile.mkstemp(
            dir=self.paths.tmp, prefix="agent-export-", suffix=".sqlite3"
        )
        os.close(fd)
        target = Path(tmp_name)
        out = sqlite3.connect(target)
        try:
            out.execute(
                "CREATE TABLE schema_meta ("
                "key TEXT PRIMARY KEY, value TEXT NOT NULL, updated_at TEXT NOT NULL)"
            )
            out.execute(
                "INSERT INTO schema_meta(key, value, updated_at) VALUES('schemaVersion', ?, ?)",
                (str(schema_version), _now()),
            )
            out.execute(
                "INSERT INTO schema_meta(key, value, updated_at) VALUES('agentId', ?, ?)",
                (agent_id, _now()),
            )
            for table in EXPORT_TABLES:
                if not _table_exists(conn, table):
                    continue
                create_sql = conn.execute(
                    "SELECT sql FROM sqlite_master WHERE type='table' AND name=?", (table,)
                ).fetchone()[0]
                out.execute(create_sql)
                rows = self._select_rows(conn, table, agent_id, session_ids, run_ids)
                if not rows:
                    continue
                columns = [row[1] for row in conn.execute(f"PRAGMA table_info({table})")]
                placeholders = ",".join("?" for _ in columns)
                out.executemany(
                    f"INSERT INTO {table} ({','.join(columns)}) VALUES ({placeholders})",
                    [tuple(row) for row in rows],
                )
            out.commit()
            return target.read_bytes()
        finally:
            out.close()
            target.unlink(missing_ok=True)

    def export_agent(self, agent_id: str) -> AgentExportOut:
        row = self.agents.get_agent_row(agent_id)
        with self.db.connection() as conn:
            busy_session = conn.execute(
                "SELECT 1 FROM sessions WHERE agent_id=? "
                "AND status IN ('running', 'waiting_input') LIMIT 1",
                (agent_id,),
            ).fetchone()
            busy_run = conn.execute(
                "SELECT 1 FROM runs WHERE agent_id=? AND status IN ('queued', 'running') LIMIT 1",
                (agent_id,),
            ).fetchone()
        if busy_session is not None or busy_run is not None:
            raise ApiError(
                code="storage.agent_busy",
                message="Agent 有运行中或等待审批的会话，请等待 Agent 空闲后再导出",
                status_code=409,
            )
        config = self.agents.read_agent_config(agent_id)
        agent_dir = self.agents.agent_dir(agent_id)
        files: dict[str, bytes] = {}
        files["agent/agent.json"] = json.dumps(config, ensure_ascii=False, indent=2).encode("utf-8")
        _check_sensitive("agent/agent.json", files["agent/agent.json"], "export")
        for subdir in ("skills", "tools", "subagents"):
            directory = agent_dir / subdir
            for path in _iter_files(directory):
                arc_name = f"agent/{subdir}/{path.relative_to(directory).as_posix()}"
                data = path.read_bytes()
                _check_sensitive(arc_name, data, "export")
                files[arc_name] = data
        mcp_path = mcp_config_path(agent_dir)
        if mcp_path.is_file():
            sanitized = _sanitize_mcp_config(mcp_path.read_bytes())
            _check_sensitive("agent/mcp.json", sanitized, "export")
            files["agent/mcp.json"] = sanitized
        workspace = agent_dir / "default_workspace"
        for path in _iter_files(workspace):
            arc_name = f"default_workspace/{path.relative_to(workspace).as_posix()}"
            data = path.read_bytes()
            _check_sensitive(arc_name, data, "export")
            files[arc_name] = data
        schema_version = self.db.schema_version()
        with self.db.connection() as conn:
            files["data/agent.sqlite3"] = self._build_agent_sqlite(conn, agent_id, schema_version)
        manifest: dict[str, Any] = {
            "formatVersion": FORMAT_VERSION,
            "schemaVersion": schema_version,
            "agentId": agent_id,
            "agentName": row["name"],
            "createdAt": _now(),
            "includesWorkspace": True,
            "includesSqlite": True,
            "files": {name: hashlib.sha256(data).hexdigest() for name, data in files.items()},
            "notes": [
                "Provider 凭据、credentials、provider_configs 与 models 不导出。",
                "外部工作区不导出；仅导出 default_workspace（如果选择）。",
                "mcp.json 中 env 与 headers 已剔除。",
            ],
        }
        files["manifest.json"] = json.dumps(manifest, ensure_ascii=False, indent=2).encode("utf-8")
        buffer = io.BytesIO()
        with zipfile.ZipFile(buffer, "w", compression=zipfile.ZIP_DEFLATED) as archive:
            for name, data in files.items():
                archive.writestr(name, data)
        return AgentExportOut(
            filename=f"{agent_id}.zip",
            package_base64=base64.b64encode(buffer.getvalue()).decode("ascii"),
            manifest=manifest,
        )

    # -- import ---------------------------------------------------------

    def _load_agent_sqlite(
        self, data: bytes
    ) -> tuple[str, dict[str, list[dict[str, Any]]], dict[str, str]]:
        fd, tmp_name = tempfile.mkstemp(
            dir=self.paths.tmp, prefix="agent-import-", suffix=".sqlite3"
        )
        os.close(fd)
        target = Path(tmp_name)
        target.write_bytes(data)
        conn = sqlite3.connect(target)
        conn.row_factory = sqlite3.Row
        try:
            version_row = conn.execute(
                "SELECT value FROM schema_meta WHERE key='schemaVersion'"
            ).fetchone()
            agent_row = conn.execute("SELECT value FROM schema_meta WHERE key='agentId'").fetchone()
            if version_row is None or int(version_row[0]) != self.db.schema_version():
                raise ApiError(
                    code="validation", message="agent.sqlite3 schemaVersion 不兼容", status_code=422
                )
            if agent_row is None:
                raise ApiError(
                    code="validation", message="agent.sqlite3 缺少 agentId", status_code=422
                )
            tables = {
                row[0] for row in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")
            }
            unknown = tables - set(EXPORT_TABLES) - {"schema_meta"}
            if unknown:
                raise ApiError(
                    code="validation",
                    message=f"agent.sqlite3 包含未知或敏感表：{', '.join(sorted(unknown))}",
                    status_code=422,
                )
            rows: dict[str, list[dict[str, Any]]] = {}
            table_sql: dict[str, str] = {}
            for table in EXPORT_TABLES:
                if table not in tables:
                    continue
                table_sql[table] = conn.execute(
                    "SELECT sql FROM sqlite_master WHERE type='table' AND name=?", (table,)
                ).fetchone()[0]
                rows[table] = [dict(row) for row in conn.execute(f"SELECT * FROM {table}")]
            return str(agent_row[0]), rows, table_sql
        finally:
            conn.close()
            target.unlink(missing_ok=True)

    @staticmethod
    def _remap_json(value: Any, mappings: dict[str, str]) -> Any:
        if not isinstance(value, str):
            return value
        try:
            payload = json.loads(value)
        except json.JSONDecodeError:
            return value

        def walk(item: Any) -> Any:
            if isinstance(item, dict):
                return {key: walk(child) for key, child in item.items()}
            if isinstance(item, list):
                return [walk(child) for child in item]
            if isinstance(item, str) and item in mappings:
                return mappings[item]
            return item

        return json.dumps(walk(payload), ensure_ascii=False)

    def _remap_row(
        self,
        table: str,
        row: dict[str, Any],
        mappings: dict[str, dict[str, str]],
        all_mappings: dict[str, str],
        new_agent_id: str,
        default_workspace_id: str,
    ) -> dict[str, Any]:
        result = dict(row)
        for column, value in row.items():
            if value is None:
                continue
            text = str(value)
            if column == "id":
                result[column] = new_agent_id if table == "agents" else mappings[table][text]
            elif column == "agent_id":
                result[column] = mappings["agent"].get(text, new_agent_id)
            elif column in {"session_id", "parent_session_id", "child_session_id", "thread_id"}:
                result[column] = mappings["sessions"].get(text)
            elif column in {"run_id", "parent_run_id", "target_run_id"}:
                result[column] = mappings["runs"].get(text)
            elif column == "workspace_id":
                result[column] = mappings["workspaces"].get(text, default_workspace_id)
            elif column in {"message_id", "target_message_id"}:
                result[column] = mappings["messages"].get(text)
            elif column in {"tool_call_id", "parent_tool_call_id"}:
                result[column] = mappings["tool_calls"].get(text)
            elif column in {"checkpoint_id", "parent_checkpoint_id"}:
                result[column] = mappings["checkpoints"].get(text)
            elif column == "task_id":
                result[column] = mappings["tool_calls"].get(text, text)
            elif column == "config_path" and table == "agents":
                result[column] = f"agents/{new_agent_id}"
            elif column == "path" and table == "workspaces":
                result[column] = "default_workspace"
            elif column in JSON_COLUMNS:
                result[column] = self._remap_json(value, all_mappings)
        if table == "agents":
            result["name_key"] = name_key(str(result["name"]))
        if table == "subagent_reports" and result.get("child_session_id") is None:
            raise ApiError(
                code="validation", message="子智能体报告缺少有效的子会话", status_code=422
            )
        return result

    def _materialize_files(
        self,
        files: dict[str, bytes],
        target_dir: Path,
        new_agent_id: str,
        display_name: str | None = None,
    ) -> None:
        target_dir.mkdir(parents=True, exist_ok=False)
        (target_dir / "default_workspace").mkdir(parents=True, exist_ok=True)
        (target_dir / "skills").mkdir(parents=True, exist_ok=True)
        agent_tools_dir(target_dir)
        for name, data in files.items():
            if name == "manifest.json" or name.startswith("data/"):
                continue
            if name == "agent/agent.json":
                target = target_dir / "agent.json"
            elif name.startswith("agent/"):
                target = target_dir / name[len("agent/") :]
            elif name.startswith("default_workspace/"):
                target = target_dir / "default_workspace" / name[len("default_workspace/") :]
            else:
                continue
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(data)
        config_path = target_dir / "agent.json"
        config = json.loads(config_path.read_text(encoding="utf-8"))
        config["id"] = new_agent_id
        if display_name is not None:
            config["name"] = display_name
        config["remote_consent_providers"] = []
        config_path.write_text(json.dumps(config, ensure_ascii=False, indent=2), encoding="utf-8")
        if "agent/mcp.json" not in files:
            ensure_mcp_config(target_dir, self.agents.cipher)

    def check_agent_package(self, payload: AgentImportIn) -> AgentImportCheckOut:
        raw = _decode_package(payload.package_base64)
        files, manifest = _read_zip(raw, self.db.schema_version())
        agent_config = json.loads(files["agent/agent.json"].decode("utf-8"))
        if not isinstance(agent_config, dict):
            raise ApiError(
                code="validation", message="agent/agent.json 必须是对象", status_code=422
            )
        name = str(agent_config.get("name") or manifest.get("agentName") or "").strip()
        if not name:
            raise ApiError(code="validation", message="Agent 名称不能为空", status_code=422)
        with self.db.connection() as conn:
            existing = conn.execute(
                "SELECT id, name FROM agents WHERE name_key=?", (name_key(name),)
            ).fetchone()
        return AgentImportCheckOut(
            agentName=name,
            conflictAgentId=str(existing["id"]) if existing is not None else None,
            conflictAgentName=str(existing["name"]) if existing is not None else None,
        )

    @staticmethod
    def _unique_restore_name(conn: sqlite3.Connection, base: str) -> str:
        candidate = f"{base} (恢复)"
        index = 2
        while (
            conn.execute("SELECT 1 FROM agents WHERE name_key=?", (name_key(candidate),)).fetchone()
            is not None
        ):
            candidate = f"{base} (恢复 {index})"
            index += 1
        return candidate

    def import_agent(
        self, payload: AgentImportIn, *, on_name_conflict: str = "reject"
    ) -> AgentImportOut:
        if on_name_conflict not in {"reject", "rename"}:
            raise ApiError(code="validation", message="非法的同名处理策略", status_code=422)
        raw = _decode_package(payload.package_base64)
        files, manifest = _read_zip(raw, self.db.schema_version())
        agent_config = json.loads(files["agent/agent.json"].decode("utf-8"))
        if not isinstance(agent_config, dict):
            raise ApiError(
                code="validation", message="agent/agent.json 必须是对象", status_code=422
            )
        name = str(agent_config.get("name") or manifest.get("agentName") or "").strip()
        if not name:
            raise ApiError(code="validation", message="Agent 名称不能为空", status_code=422)
        key = name_key(name)
        with self.db.connection() as conn:
            existing = conn.execute("SELECT id FROM agents WHERE name_key=?", (key,)).fetchone()
            if existing is not None:
                if on_name_conflict != "rename":
                    raise ApiError(
                        code="conflict",
                        message="已存在同名 Agent（大小写不敏感），导入已被拒绝",
                        hint="请先将本地同名 Agent 改名，再重新导入。",
                        status_code=409,
                    )
                name = self._unique_restore_name(conn, name)
                key = name_key(name)
        new_agent_id = _new_id("agt_")
        rows: dict[str, list[dict[str, Any]]] = {}
        table_sql: dict[str, str] = {}
        old_agent_id = str(manifest["agentId"])
        if manifest.get("includesSqlite"):
            old_agent_id, rows, table_sql = self._load_agent_sqlite(files["data/agent.sqlite3"])
            if old_agent_id != str(manifest["agentId"]):
                raise ApiError(
                    code="validation",
                    message="manifest 与 agent.sqlite3 的 Agent ID 不一致",
                    status_code=422,
                )
            if len(rows.get("agents", [])) != 1:
                raise ApiError(
                    code="validation",
                    message="agent.sqlite3 必须且只能包含一个 Agent",
                    status_code=422,
                )
            if len(rows.get("workspaces", [])) > 1:
                raise ApiError(
                    code="validation", message="agent.sqlite3 包含多个默认工作区", status_code=422
                )
        mappings: dict[str, dict[str, str]] = {"agent": {old_agent_id: new_agent_id}}
        for table, prefix in ID_PREFIXES.items():
            if table == "checkpoints":
                continue
            mappings[table] = {str(row["id"]): _new_id(prefix) for row in rows.get(table, [])}
        checkpoint_ids = {
            str(row["checkpoint_id"]): _new_id("chk_") for row in rows.get("checkpoints", [])
        }
        mappings["checkpoints"] = checkpoint_ids
        all_mappings: dict[str, str] = {}
        for table_map in mappings.values():
            all_mappings.update(table_map)
        default_workspace_id = _new_id("wsp_")
        if rows.get("workspaces"):
            default_workspace_id = mappings["workspaces"][str(rows["workspaces"][0]["id"])]
        target_dir = self.paths.agents / new_agent_id
        try:
            self._materialize_files(files, target_dir, new_agent_id, name)
            with self.db.connection() as conn:
                conn.execute("BEGIN")
                if rows.get("agents"):
                    agent_row = rows["agents"][0]
                else:
                    now = _now()
                    agent_row = {
                        "id": old_agent_id,
                        "name": name,
                        "type": "main",
                        "template_id": agent_config.get("template_id"),
                        "template_version": agent_config.get("template_version"),
                        "config_path": f"agents/{new_agent_id}",
                        "enabled": 1,
                        "created_at": now,
                        "updated_at": now,
                    }
                agent_row = dict(agent_row)
                agent_row["name"] = name
                agent_values = self._remap_row(
                    "agents", agent_row, mappings, all_mappings, new_agent_id, default_workspace_id
                )
                agent_values["config_path"] = f"agents/{new_agent_id}"
                columns = list(agent_values)
                sql = f"INSERT INTO agents ({','.join(columns)}) "
                sql += f"VALUES ({','.join('?' for _ in columns)})"
                conn.execute(sql, tuple(agent_values[column] for column in columns))
                workspace_rows = rows.get("workspaces", [])
                if not workspace_rows:
                    now = _now()
                    conn.execute(
                        "INSERT INTO workspaces("
                        "id, agent_id, kind, path, is_active, created_at, updated_at) "
                        "VALUES(?, ?, 'default', 'default_workspace', 1, ?, ?)",
                        (default_workspace_id, new_agent_id, now, now),
                    )
                else:
                    for row in workspace_rows:
                        values = self._remap_row(
                            "workspaces",
                            row,
                            mappings,
                            all_mappings,
                            new_agent_id,
                            default_workspace_id,
                        )
                        columns = list(values)
                        conn.execute(
                            f"INSERT INTO workspaces ({','.join(columns)}) "
                            f"VALUES ({','.join('?' for _ in columns)})",
                            tuple(values[column] for column in columns),
                        )
                for table in EXPORT_TABLES:
                    if table in {"agents", "workspaces"}:
                        continue
                    table_rows = rows.get(table, [])
                    if not table_rows:
                        continue
                    if not _table_exists(conn, table):
                        conn.execute(table_sql[table])
                    for row in table_rows:
                        values = self._remap_row(
                            table, row, mappings, all_mappings, new_agent_id, default_workspace_id
                        )
                        columns = list(values)
                        conn.execute(
                            f"INSERT INTO {table} ({','.join(columns)}) "
                            f"VALUES ({','.join('?' for _ in columns)})",
                            tuple(values[column] for column in columns),
                        )
                conn.commit()
        except Exception:
            with self.db.connection() as conn:
                conn.rollback()
            shutil.rmtree(target_dir, ignore_errors=True)
            raise
        return AgentImportOut(
            agent=self.agents.get_agent(new_agent_id),
            id_mapping=mappings,
        )
