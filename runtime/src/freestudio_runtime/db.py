"""SQLite main database and schema migrations."""

from __future__ import annotations

import sqlite3
import threading
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

SCHEMA_VERSION = 7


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
CREATE TABLE IF NOT EXISTS knowledge_bases (
  id TEXT PRIMARY KEY,
  name TEXT NOT NULL,
  name_key TEXT NOT NULL UNIQUE,
  scope TEXT NOT NULL DEFAULT 'global' CHECK (scope IN ('global', 'agent')),
  owner_agent_id TEXT REFERENCES agents(id) ON DELETE CASCADE,
  description TEXT NOT NULL DEFAULT '',
  embedding_model_pk TEXT REFERENCES models(id) ON DELETE SET NULL,
  embedding_dimension INTEGER,
  allow_remote_embedding INTEGER NOT NULL DEFAULT 0,
  chunk_size INTEGER NOT NULL DEFAULT 800 CHECK (chunk_size >= 100),
  chunk_overlap INTEGER NOT NULL DEFAULT 120 CHECK (chunk_overlap >= 0),
  created_at TEXT NOT NULL,
  updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS rag_documents (
  id TEXT PRIMARY KEY,
  kb_id TEXT NOT NULL REFERENCES knowledge_bases(id) ON DELETE CASCADE,
  title TEXT NOT NULL,
  filename TEXT NOT NULL,
  mime_type TEXT NOT NULL DEFAULT '',
  source_type TEXT NOT NULL DEFAULT 'upload',
  source_note_id TEXT,
  stored_path TEXT NOT NULL DEFAULT '',
  size_bytes INTEGER NOT NULL DEFAULT 0,
  checksum TEXT NOT NULL DEFAULT '',
  status TEXT NOT NULL DEFAULT 'ready',
  error TEXT,
  chunk_count INTEGER NOT NULL DEFAULT 0,
  metadata_json TEXT NOT NULL DEFAULT '{}',
  created_at TEXT NOT NULL,
  updated_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_rag_documents_kb ON rag_documents(kb_id);

CREATE TABLE IF NOT EXISTS rag_chunks (
  id TEXT PRIMARY KEY,
  kb_id TEXT NOT NULL REFERENCES knowledge_bases(id) ON DELETE CASCADE,
  document_id TEXT NOT NULL REFERENCES rag_documents(id) ON DELETE CASCADE,
  chunk_index INTEGER NOT NULL,
  content TEXT NOT NULL,
  char_start INTEGER NOT NULL DEFAULT 0,
  char_end INTEGER NOT NULL DEFAULT 0,
  created_at TEXT NOT NULL,
  UNIQUE(document_id, chunk_index)
);

CREATE INDEX IF NOT EXISTS idx_rag_chunks_kb ON rag_chunks(kb_id);
CREATE INDEX IF NOT EXISTS idx_rag_chunks_document ON rag_chunks(document_id, chunk_index);

CREATE VIRTUAL TABLE IF NOT EXISTS rag_chunks_fts USING fts5(
  chunk_id UNINDEXED,
  content,
  tokenize='trigram'
);

CREATE TABLE IF NOT EXISTS rag_embeddings (
  chunk_id TEXT NOT NULL REFERENCES rag_chunks(id) ON DELETE CASCADE,
  kb_id TEXT NOT NULL REFERENCES knowledge_bases(id) ON DELETE CASCADE,
  model_pk TEXT NOT NULL,
  dimension INTEGER NOT NULL,
  vector BLOB NOT NULL,
  created_at TEXT NOT NULL,
  PRIMARY KEY (chunk_id, model_pk)
);

CREATE INDEX IF NOT EXISTS idx_rag_embeddings_kb_model
  ON rag_embeddings(kb_id, model_pk);

CREATE TABLE IF NOT EXISTS rag_agent_mounts (
  agent_id TEXT NOT NULL REFERENCES agents(id) ON DELETE CASCADE,
  kb_id TEXT NOT NULL REFERENCES knowledge_bases(id) ON DELETE CASCADE,
  created_at TEXT NOT NULL,
  PRIMARY KEY (agent_id, kb_id)
);

CREATE INDEX IF NOT EXISTS idx_rag_agent_mounts_agent ON rag_agent_mounts(agent_id);
"""


MIGRATION_V7 = """
ALTER TABLE knowledge_bases ADD COLUMN retrieval_strategy TEXT NOT NULL DEFAULT 'keyword'
  CHECK (retrieval_strategy IN ('keyword', 'semantic', 'hybrid'));
ALTER TABLE knowledge_bases ADD COLUMN parser_strategy TEXT NOT NULL DEFAULT 'auto'
  CHECK (parser_strategy IN ('auto', 'text', 'markdown', 'html', 'pdf', 'docx'));
ALTER TABLE knowledge_bases ADD COLUMN reranker_model_pk TEXT REFERENCES models(id)
  ON DELETE SET NULL;
ALTER TABLE knowledge_bases ADD COLUMN allow_remote_reranker INTEGER NOT NULL DEFAULT 0;
ALTER TABLE knowledge_bases ADD COLUMN candidate_k INTEGER NOT NULL DEFAULT 20
  CHECK (candidate_k >= 5 AND candidate_k <= 100);
"""


class Database:
    def __init__(self, path: Path) -> None:
        self.path = path
        path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        self.conn = sqlite3.connect(path, check_same_thread=False)
        self.conn.row_factory = sqlite3.Row
        self.vector_enabled = False
        try:
            import sqlite_vec

            self.conn.enable_load_extension(True)
            sqlite_vec.load(self.conn)
            self.conn.enable_load_extension(False)
            self.vector_enabled = True
        except Exception:
            try:
                self.conn.enable_load_extension(False)
            except Exception:
                pass
            self.vector_enabled = False
        with self._lock:
            self.conn.execute("PRAGMA journal_mode=WAL")
            self.conn.execute("PRAGMA foreign_keys=ON")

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
        with self.connection() as conn:
            conn.execute(
                "CREATE TABLE IF NOT EXISTS schema_meta ("
                "key TEXT PRIMARY KEY, value TEXT NOT NULL, updated_at TEXT NOT NULL)"
            )
            current = self.schema_version()
            if current > SCHEMA_VERSION:
                raise SchemaVersionError(
                    f"数据库 schemaVersion={current} 高于当前 runtime 支持的 "
                    f"{SCHEMA_VERSION}，请升级应用"
                )
            if current == SCHEMA_VERSION:
                return SCHEMA_VERSION
            backup_path = self.path.with_name(self.path.name + ".migration-backup")
            backup_path.unlink(missing_ok=True)
            backup_conn = sqlite3.connect(backup_path)
            try:
                conn.backup(backup_conn)
            finally:
                backup_conn.close()
            try:
                if current == 0:
                    conn.executescript(MIGRATION_V1)
                    current = 1
                if current == 1:
                    conn.executescript(MIGRATION_V2)
                    current = 2
                if current == 2:
                    conn.executescript(MIGRATION_V3)
                    current = 3
                if current == 3:
                    conn.executescript(MIGRATION_V4)
                    current = 4
                if current == 4:
                    conn.executescript(MIGRATION_V5)
                    current = 5
                if current == 5:
                    conn.executescript(MIGRATION_V6)
                    current = 6
                if current == 6:
                    conn.executescript(MIGRATION_V7)
                    current = 7
                if current != SCHEMA_VERSION:
                    raise SchemaVersionError(
                        f"无法从数据库 schemaVersion={current} 迁移到 {SCHEMA_VERSION}"
                    )
                row = conn.execute(
                    "SELECT value FROM schema_meta WHERE key='schemaVersion'"
                ).fetchone()
                if row is None or int(row["value"]) != SCHEMA_VERSION:
                    conn.execute(
                        "INSERT OR REPLACE INTO schema_meta(key, value, updated_at) "
                        "VALUES('schemaVersion', ?, strftime('%Y-%m-%dT%H:%M:%fZ','now'))",
                        (str(SCHEMA_VERSION),),
                    )
                    conn.commit()
            except Exception:
                try:
                    conn.rollback()
                except sqlite3.Error:
                    pass
                restore_conn = sqlite3.connect(backup_path)
                try:
                    restore_conn.backup(conn)
                finally:
                    restore_conn.close()
                    backup_path.unlink(missing_ok=True)
                raise
            backup_path.unlink(missing_ok=True)
            return SCHEMA_VERSION

    def close(self) -> None:
        with self._lock:
            self.conn.close()
