"""SQLite main database and schema migrations."""

from __future__ import annotations

import sqlite3
import threading
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

SCHEMA_VERSION = 9


class SchemaVersionError(RuntimeError):
    """Raised when the database schema is newer than this runtime supports."""


MIGRATION_V1 = """
CREATE TABLE IF NOT EXISTS schema_meta (
  key TEXT PRIMARY KEY,
  value TEXT NOT NULL,
  updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS agent_templates (
  id TEXT PRIMARY KEY,
  name TEXT NOT NULL,
  kind TEXT NOT NULL CHECK (kind IN ('builtin', 'custom')),
  version TEXT NOT NULL,
  source_template_id TEXT,
  config_json TEXT NOT NULL,
  created_at TEXT NOT NULL,
  updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS agents (
  id TEXT PRIMARY KEY,
  name TEXT NOT NULL,
  name_key TEXT NOT NULL UNIQUE,
  type TEXT NOT NULL CHECK (type IN ('main', 'sub')),
  template_id TEXT,
  template_version TEXT,
  config_path TEXT NOT NULL,
  enabled INTEGER NOT NULL DEFAULT 1,
  created_at TEXT NOT NULL,
  updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS provider_configs (
  id TEXT PRIMARY KEY,
  name TEXT NOT NULL,
  protocol TEXT NOT NULL DEFAULT 'openai_compatible',
  base_url TEXT NOT NULL,
  headers_json TEXT NOT NULL DEFAULT '{}',
  extra_params_json TEXT NOT NULL DEFAULT '{}',
  is_local INTEGER NOT NULL DEFAULT 0,
  credential_ref TEXT,
  enabled INTEGER NOT NULL DEFAULT 1,
  last_test_status TEXT,
  last_test_at TEXT,
  created_at TEXT NOT NULL,
  updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS models (
  id TEXT PRIMARY KEY,
  provider_id TEXT NOT NULL REFERENCES provider_configs(id) ON DELETE CASCADE,
  model_id TEXT NOT NULL,
  display_name TEXT NOT NULL,
  context_length INTEGER NOT NULL CHECK (context_length > 0),
  max_output INTEGER CHECK (max_output IS NULL OR max_output > 0),
  capabilities_json TEXT NOT NULL DEFAULT '{}',
  reasoning_efforts_json TEXT NOT NULL DEFAULT '[]',
  default_reasoning_effort TEXT,
  settings_json TEXT NOT NULL DEFAULT '{}',
  enabled INTEGER NOT NULL DEFAULT 1,
  created_at TEXT NOT NULL,
  updated_at TEXT NOT NULL,
  UNIQUE(provider_id, model_id)
);

CREATE TABLE IF NOT EXISTS credentials (
  id TEXT PRIMARY KEY,
  scope TEXT NOT NULL,
  ciphertext BLOB NOT NULL,
  alg TEXT NOT NULL,
  created_at TEXT NOT NULL,
  updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS workspaces (
  id TEXT PRIMARY KEY,
  agent_id TEXT NOT NULL REFERENCES agents(id) ON DELETE CASCADE,
  kind TEXT NOT NULL CHECK (kind IN ('default', 'external')),
  path TEXT NOT NULL,
  is_active INTEGER NOT NULL DEFAULT 0,
  created_at TEXT NOT NULL,
  updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS sessions (
  id TEXT PRIMARY KEY,
  agent_id TEXT NOT NULL REFERENCES agents(id) ON DELETE CASCADE,
  workspace_id TEXT REFERENCES workspaces(id) ON DELETE SET NULL,
  title TEXT NOT NULL,
  status TEXT NOT NULL DEFAULT 'idle',
  parent_session_id TEXT,
  last_seq INTEGER NOT NULL DEFAULT 0,
  created_at TEXT NOT NULL,
  updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS runs (
  id TEXT PRIMARY KEY,
  session_id TEXT NOT NULL REFERENCES sessions(id) ON DELETE CASCADE,
  agent_id TEXT NOT NULL REFERENCES agents(id) ON DELETE CASCADE,
  parent_run_id TEXT,
  status TEXT NOT NULL DEFAULT 'queued',
  trigger TEXT NOT NULL DEFAULT 'user',
  checkpoint_ref TEXT,
  error_code TEXT,
  error_message TEXT,
  started_at TEXT,
  finished_at TEXT
);

CREATE TABLE IF NOT EXISTS messages (
  id TEXT PRIMARY KEY,
  session_id TEXT NOT NULL REFERENCES sessions(id) ON DELETE CASCADE,
  run_id TEXT REFERENCES runs(id) ON DELETE SET NULL,
  role TEXT NOT NULL,
  content_json TEXT NOT NULL,
  status TEXT NOT NULL DEFAULT 'completed',
  created_at TEXT NOT NULL,
  seq INTEGER NOT NULL,
  UNIQUE(session_id, seq)
);

CREATE TABLE IF NOT EXISTS events (
  id TEXT PRIMARY KEY,
  session_id TEXT NOT NULL REFERENCES sessions(id) ON DELETE CASCADE,
  run_id TEXT,
  seq INTEGER NOT NULL,
  type TEXT NOT NULL,
  payload_json TEXT NOT NULL DEFAULT '{}',
  created_at TEXT NOT NULL,
  UNIQUE(session_id, seq)
);

CREATE TABLE IF NOT EXISTS tool_calls (
  id TEXT PRIMARY KEY,
  run_id TEXT NOT NULL REFERENCES runs(id) ON DELETE CASCADE,
  message_id TEXT,
  tool_name TEXT NOT NULL,
  args_json TEXT NOT NULL DEFAULT '{}',
  risk_level TEXT NOT NULL DEFAULT 'high',
  approval_mode TEXT NOT NULL DEFAULT 'strict',
  status TEXT NOT NULL DEFAULT 'pending',
  result_json TEXT,
  started_at TEXT,
  finished_at TEXT
);

CREATE TABLE IF NOT EXISTS interactions (
  id TEXT PRIMARY KEY,
  session_id TEXT NOT NULL REFERENCES sessions(id) ON DELETE CASCADE,
  run_id TEXT,
  tool_call_id TEXT,
  kind TEXT NOT NULL CHECK (kind IN ('tool_approval', 'question')),
  request_json TEXT NOT NULL,
  response_json TEXT,
  status TEXT NOT NULL DEFAULT 'pending',
  created_at TEXT NOT NULL,
  resolved_at TEXT
);

CREATE TABLE IF NOT EXISTS schedules (
  id TEXT PRIMARY KEY,
  agent_id TEXT NOT NULL REFERENCES agents(id) ON DELETE CASCADE,
  cron TEXT NOT NULL,
  timezone TEXT NOT NULL,
  prompt TEXT NOT NULL,
  enabled INTEGER NOT NULL DEFAULT 1,
  next_run_at TEXT,
  last_run_at TEXT,
  last_status TEXT,
  created_at TEXT NOT NULL,
  updated_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_models_provider ON models(provider_id);
CREATE INDEX IF NOT EXISTS idx_sessions_agent ON sessions(agent_id);
CREATE INDEX IF NOT EXISTS idx_events_session_seq ON events(session_id, seq);
CREATE INDEX IF NOT EXISTS idx_messages_session_seq ON messages(session_id, seq);
CREATE INDEX IF NOT EXISTS idx_tool_calls_run ON tool_calls(run_id);
CREATE INDEX IF NOT EXISTS idx_sessions_parent ON sessions(parent_session_id);
CREATE INDEX IF NOT EXISTS idx_interactions_session ON interactions(session_id);
"""


MIGRATION_V2 = """
ALTER TABLE runs ADD COLUMN usage_json TEXT;
ALTER TABLE runs ADD COLUMN reverted_at TEXT;
ALTER TABLE runs ADD COLUMN revert_id TEXT;
ALTER TABLE messages ADD COLUMN usage_json TEXT;
ALTER TABLE messages ADD COLUMN reverted_at TEXT;
ALTER TABLE messages ADD COLUMN revert_id TEXT;
CREATE TABLE IF NOT EXISTS session_reverts (
  id TEXT PRIMARY KEY,
  session_id TEXT NOT NULL REFERENCES sessions(id) ON DELETE CASCADE,
  target_message_id TEXT NOT NULL,
  target_seq INTEGER NOT NULL,
  target_run_id TEXT,
  prompt_text TEXT NOT NULL,
  status TEXT NOT NULL DEFAULT 'staged'
    CHECK (status IN ('staged', 'committed', 'cleared')),
  created_at TEXT NOT NULL,
  updated_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_session_reverts_session
  ON session_reverts(session_id, status);
"""


MIGRATION_V3 = """
ALTER TABLE sessions ADD COLUMN subagent_type TEXT;
ALTER TABLE sessions ADD COLUMN parent_tool_call_id TEXT;
ALTER TABLE sessions ADD COLUMN model_pk TEXT;
CREATE TABLE IF NOT EXISTS subagent_reports (
  id TEXT PRIMARY KEY,
  parent_session_id TEXT NOT NULL REFERENCES sessions(id) ON DELETE CASCADE,
  child_session_id TEXT NOT NULL,
  parent_run_id TEXT,
  tool_call_id TEXT,
  agent TEXT NOT NULL,
  description TEXT NOT NULL,
  body TEXT NOT NULL,
  state TEXT NOT NULL,
  status TEXT NOT NULL DEFAULT 'pending'
    CHECK (status IN ('pending', 'delivered', 'discarded')),
  message_id TEXT,
  created_at TEXT NOT NULL,
  delivered_at TEXT
);
CREATE INDEX IF NOT EXISTS idx_subagent_reports_parent
  ON subagent_reports(parent_session_id, status);
CREATE INDEX IF NOT EXISTS idx_sessions_parent ON sessions(parent_session_id);
"""


MIGRATION_V4 = """
ALTER TABLE tool_calls ADD COLUMN permission_action TEXT;
ALTER TABLE tool_calls ADD COLUMN permission_resources_json TEXT;
ALTER TABLE tool_calls ADD COLUMN permission_effect TEXT;
ALTER TABLE tool_calls ADD COLUMN permission_source TEXT;
ALTER TABLE tool_calls ADD COLUMN permission_reason TEXT;
"""


MIGRATION_V5 = """
CREATE TABLE IF NOT EXISTS workspace_snapshots (
  id TEXT PRIMARY KEY,
  session_id TEXT NOT NULL REFERENCES sessions(id) ON DELETE CASCADE,
  message_id TEXT NOT NULL,
  git_commit TEXT NOT NULL,
  workspace_path TEXT NOT NULL,
  created_at TEXT NOT NULL,
  UNIQUE(session_id, message_id)
);
CREATE INDEX IF NOT EXISTS idx_workspace_snapshots_session
  ON workspace_snapshots(session_id);
"""


MIGRATION_V6 = """
CREATE TABLE IF NOT EXISTS agents (
  id TEXT PRIMARY KEY,
  name TEXT NOT NULL,
  name_key TEXT NOT NULL UNIQUE,
  type TEXT NOT NULL CHECK (type IN ('main', 'sub')),
  template_id TEXT,
  template_version TEXT,
  config_path TEXT NOT NULL,
  enabled INTEGER NOT NULL DEFAULT 1,
  created_at TEXT NOT NULL,
  updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS schedules (
  id TEXT PRIMARY KEY,
  agent_id TEXT NOT NULL REFERENCES agents(id) ON DELETE CASCADE,
  cron TEXT NOT NULL,
  timezone TEXT NOT NULL,
  prompt TEXT NOT NULL,
  enabled INTEGER NOT NULL DEFAULT 1,
  next_run_at TEXT,
  last_run_at TEXT,
  last_status TEXT,
  created_at TEXT NOT NULL,
  updated_at TEXT NOT NULL
);

CREATE TRIGGER IF NOT EXISTS schedules_main_agent_insert
BEFORE INSERT ON schedules
WHEN NOT EXISTS (SELECT 1 FROM agents WHERE id=NEW.agent_id AND type='main')
BEGIN
  SELECT RAISE(ABORT, 'schedules require a main agent');
END;

CREATE TRIGGER IF NOT EXISTS schedules_main_agent_update
BEFORE UPDATE OF agent_id ON schedules
WHEN NOT EXISTS (SELECT 1 FROM agents WHERE id=NEW.agent_id AND type='main')
BEGIN
  SELECT RAISE(ABORT, 'schedules require a main agent');
END;

CREATE TRIGGER IF NOT EXISTS agents_main_type_update
BEFORE UPDATE OF type ON agents
WHEN NEW.type='sub' AND EXISTS (SELECT 1 FROM schedules WHERE agent_id=OLD.id)
BEGIN
  SELECT RAISE(ABORT, 'cannot convert an agent with schedules to sub');
END;

CREATE INDEX IF NOT EXISTS idx_schedules_agent
  ON schedules(agent_id, enabled, next_run_at);
"""


MIGRATION_V7 = """
CREATE TABLE IF NOT EXISTS workspaces (
  id TEXT PRIMARY KEY,
  agent_id TEXT NOT NULL REFERENCES agents(id) ON DELETE CASCADE,
  kind TEXT NOT NULL CHECK (kind IN ('default', 'external')),
  path TEXT NOT NULL,
  is_active INTEGER NOT NULL DEFAULT 0,
  created_at TEXT NOT NULL,
  updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS sessions (
  id TEXT PRIMARY KEY,
  agent_id TEXT NOT NULL REFERENCES agents(id) ON DELETE CASCADE,
  workspace_id TEXT REFERENCES workspaces(id) ON DELETE SET NULL,
  title TEXT NOT NULL,
  status TEXT NOT NULL DEFAULT 'idle',
  parent_session_id TEXT,
  last_seq INTEGER NOT NULL DEFAULT 0,
  created_at TEXT NOT NULL,
  updated_at TEXT NOT NULL
);

ALTER TABLE schedules ADD COLUMN session_id TEXT REFERENCES sessions(id) ON DELETE CASCADE;

CREATE TRIGGER IF NOT EXISTS schedules_main_session_insert
BEFORE INSERT ON schedules
WHEN NOT EXISTS (
  SELECT 1 FROM sessions s JOIN agents a ON a.id=s.agent_id
  WHERE s.id=NEW.session_id AND s.agent_id=NEW.agent_id
  AND a.type='main' AND s.subagent_type IS NULL
)
BEGIN
  SELECT RAISE(ABORT, 'schedules require a main agent session');
END;

CREATE TRIGGER IF NOT EXISTS schedules_main_session_update
BEFORE UPDATE OF agent_id, session_id ON schedules
WHEN NOT EXISTS (
  SELECT 1 FROM sessions s JOIN agents a ON a.id=s.agent_id
  WHERE s.id=NEW.session_id AND s.agent_id=NEW.agent_id
  AND a.type='main' AND s.subagent_type IS NULL
)
BEGIN
  SELECT RAISE(ABORT, 'schedules require a main agent session');
END;

CREATE TRIGGER IF NOT EXISTS sessions_schedule_owner_update
BEFORE UPDATE OF agent_id, subagent_type ON sessions
WHEN EXISTS (SELECT 1 FROM schedules WHERE session_id=OLD.id)
AND (NEW.agent_id<>OLD.agent_id OR NEW.subagent_type IS NOT NULL)
BEGIN
  SELECT RAISE(ABORT, 'cannot change scheduled session owner or type');
END;
"""

MIGRATION_V8 = """
ALTER TABLE schedules ADD COLUMN running INTEGER NOT NULL DEFAULT 0;
ALTER TABLE schedules ADD COLUMN missed INTEGER NOT NULL DEFAULT 0;
ALTER TABLE schedules ADD COLUMN overlap_mode TEXT NOT NULL DEFAULT 'skip';
ALTER TABLE schedules ADD COLUMN retry_count INTEGER NOT NULL DEFAULT 0;
ALTER TABLE schedules ADD COLUMN consecutive_failures INTEGER NOT NULL DEFAULT 0;
ALTER TABLE schedules ADD COLUMN last_error TEXT;
ALTER TABLE schedules ADD COLUMN last_error_code TEXT;
ALTER TABLE schedules ADD COLUMN last_run_id TEXT REFERENCES runs(id) ON DELETE SET NULL;
CREATE INDEX IF NOT EXISTS idx_schedules_due
  ON schedules(enabled, running, missed, next_run_at);
"""


MIGRATION_V9 = """
CREATE TABLE IF NOT EXISTS file_snapshots (
  id TEXT PRIMARY KEY,
  session_id TEXT NOT NULL REFERENCES sessions(id) ON DELETE CASCADE,
  run_id TEXT,
  step_index INTEGER NOT NULL,
  label TEXT NOT NULL DEFAULT '',
  manifest_path TEXT NOT NULL,
  state TEXT NOT NULL DEFAULT 'active' CHECK (state IN ('active', 'redo')),
  created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_file_snapshots_session
  ON file_snapshots(session_id, state, step_index);
CREATE TABLE IF NOT EXISTS worktrees (
  id TEXT PRIMARY KEY,
  agent_id TEXT NOT NULL REFERENCES agents(id) ON DELETE CASCADE,
  session_id TEXT,
  name TEXT NOT NULL,
  path TEXT NOT NULL UNIQUE,
  branch TEXT NOT NULL,
  base_path TEXT NOT NULL,
  workspace_id TEXT NOT NULL REFERENCES workspaces(id) ON DELETE CASCADE,
  created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_worktrees_agent ON worktrees(agent_id, created_at);
"""


class Database:
    def __init__(self, path: Path) -> None:
        self.path = path
        path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        self._closed = False
        self.conn = self._connect()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.path, check_same_thread=False)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA journal_mode=WAL")
        conn.execute("PRAGMA foreign_keys=ON")
        return conn

    @contextmanager
    def connection(self) -> Iterator[sqlite3.Connection]:
        with self._lock:
            yield self.conn

    def schema_version(self) -> int:
        with self.connection() as conn:
            row = conn.execute(
                "SELECT name FROM sqlite_master WHERE type='table' AND name='schema_meta'"
            ).fetchone()
            if row is None:
                return 0
            value = conn.execute(
                "SELECT value FROM schema_meta WHERE key='schemaVersion'"
            ).fetchone()
            return int(value["value"]) if value is not None else 0

    def migrate(self) -> int:
        current = self.schema_version()
        if current > SCHEMA_VERSION:
            raise SchemaVersionError(
                f"数据库 schemaVersion={current} 高于当前 runtime 支持的 "
                f"{SCHEMA_VERSION}，请升级应用，禁止静默降级"
            )
        if current < 0:
            raise SchemaVersionError(f"数据库 schemaVersion={current} 非法")
        if current <= 6:
            with self.connection() as conn:
                table = conn.execute(
                    "SELECT name FROM sqlite_master WHERE type='table' AND name='schedules'"
                ).fetchone()
                if table is not None:
                    columns = {row[1] for row in conn.execute("PRAGMA table_info(schedules)")}
                    if "session_id" in columns:
                        invalid = conn.execute(
                            "SELECT 1 FROM schedules WHERE session_id IS NULL LIMIT 1"
                        ).fetchone()
                    else:
                        invalid = conn.execute("SELECT 1 FROM schedules LIMIT 1").fetchone()
                    if invalid is not None:
                        raise SchemaVersionError(
                            "现有定时任务缺少会话 ID，请先手动指定会话或删除，禁止静默创建新会话"
                        )
        migrations = (
            (1, MIGRATION_V1),
            (2, MIGRATION_V2),
            (3, MIGRATION_V3),
            (4, MIGRATION_V4),
            (5, MIGRATION_V5),
            (6, MIGRATION_V6),
            (7, MIGRATION_V7),
            (8, MIGRATION_V8),
            (9, MIGRATION_V9),
        )
        statements: list[str] = []
        for version, script in migrations:
            if current >= version:
                continue
            statements.append(script)
            statements.append(
                "INSERT OR REPLACE INTO schema_meta(key, value, updated_at) "
                f"VALUES('schemaVersion', '{version}', strftime('%Y-%m-%dT%H:%M:%fZ','now'));"
            )
        if not statements:
            return current
        with self.connection() as conn:
            migration_sql = (
                "BEGIN;\n"
                "CREATE TABLE IF NOT EXISTS schema_meta ("
                "key TEXT PRIMARY KEY, value TEXT NOT NULL, updated_at TEXT NOT NULL);\n"
                + "\n".join(statements)
                + "\nCOMMIT;"
            )
            try:
                conn.executescript(migration_sql)
            except Exception:
                conn.rollback()
                raise
        return SCHEMA_VERSION

    def close(self) -> None:
        with self._lock:
            if self._closed:
                return
            self.conn.close()
            self._closed = True

    def reopen(self) -> None:
        with self._lock:
            if not self._closed:
                return
            self.conn = self._connect()
            self._closed = False
