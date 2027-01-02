import type { RuntimeHealth } from "@freestudio/shared";

export { API_PROTOCOL_VERSION, type RuntimeHealth } from "@freestudio/shared";

export interface RuntimeConnection {
  baseUrl: string;
  instanceId: string;
  token: string;
}

export interface StorageApiModel {
  storageDir: string;
  pointerFile: string;
  schemaVersion: number;
}

export interface StorageMigrateApiModel {
  storageDir: string;
  previousStorageDir: string;
  restartRequired: boolean;
  autoRestart?: boolean;
  warning: string | null;
}

export interface CleanupConfigApiModel {
  schemaVersion: number;
  enabled: boolean;
  cacheMaxAgeDays: number;
  tmpMaxAgeDays: number;
  logMaxAgeDays: number;
  logMaxBytes: number;
  logBackupCount: number;
  intervalHours: number;
}

export interface CleanupRunApiModel {
  cacheDeleted: number;
  tmpDeleted: number;
  logsDeleted: number;
  errors: number;
}

export interface CleanupAuditApiModel {
  filesScanned: number;
  findings: number;
  locations: Array<{ file: string; line: number }>;
}

export interface CredentialAuditApiModel {
  mode: string;
  warning: string | null;
  credentials: number;
  legacyEncrypted: number;
  plaintextHeaders: number;
  plaintextFiles: number;
  locations: Array<{ file: string; line: number }>;
}

export type SyncBackend = "s3" | "webdav";

export interface SyncModuleStatusApiModel {
  module: "storage";
  interval_hours: number;
  enabled: boolean;
  last_status: string | null;
  last_attempt_at: string | null;
  last_error: string | null;
}

export interface SyncConfigApiModel {
  schemaVersion: number;
  enabled: boolean;
  backend: SyncBackend;
  endpoint: string;
  bucket: string;
  root_prefix: string;
  region: string;
  use_tls: boolean;
  storage_interval_hours: number;
  max_retries: number;
  max_backups: number;
  modules: SyncModuleStatusApiModel[];
  has_s3_access_key: boolean;
  has_s3_secret_key: boolean;
  has_webdav_username: boolean;
  has_webdav_password: boolean;
}

export interface SyncConfigUpdateInput {
  enabled?: boolean;
  backend?: SyncBackend;
  endpoint?: string;
  bucket?: string;
  root_prefix?: string;
  region?: string;
  use_tls?: boolean;
  storage_interval_hours?: number;
  max_retries?: number;
  max_backups?: number;
  access_key_id?: string;
  secret_access_key?: string;
  webdav_username?: string;
  webdav_password?: string;
}

export interface SyncRunApiModel {
  ok: boolean;
  module: string;
  status: string;
  files: number;
  error: string | null;
}

export interface SyncTestApiModel {
  ok: boolean;
  status_code: number | null;
  message: string;
}

export interface SyncBackupVersionApiModel {
  name: string;
  createdAt: string | null;
  databaseSchemaVersion: number | null;
  rootSchemaVersion: number | null;
  deviceId: string;
  module: string;
  fileCount: number;
}

export interface SyncBackupDeleteApiModel {
  ok: boolean;
  name: string;
  deleted: number;
}

export interface SyncRestoreApiModel {
  ok: boolean;
  status: string;
  backup: string;
  imported: string[];
  skipped: string[];
  restartRequired: boolean;
  warning: string | null;
}

export interface ProviderApiModel {
  id: string;
  name: string;
  protocol: string;
  base_url: string;
  headers: Record<string, string>;
  extra_params: Record<string, unknown>;
  is_local: boolean;
  enabled: boolean;
  has_credential: boolean;
  last_test_status: string | null;
  last_test_at: string | null;
  created_at: string;
  updated_at: string;
}

export interface ModelApiModel {
  id: string;
  provider_id: string;
  model_id: string;
  display_name: string;
  context_length: number;
  max_output: number | null;
  capabilities: Record<string, unknown>;
  reasoning_efforts: string[];
  default_reasoning_effort: string | null;
  settings: Record<string, unknown>;
  enabled: boolean;
  created_at: string;
  updated_at: string;
}

export interface CreateModelInput {
  provider_id: string;
  model_id: string;
  display_name: string;
  context_length: number;
  max_output?: number | null;
  capabilities?: Record<string, unknown>;
  reasoning_efforts?: string[];
  default_reasoning_effort?: string | null;
  settings?: Record<string, unknown>;
  enabled?: boolean;
}

export interface ProviderTestResult {
  ok: boolean;
  status_code: number | null;
  latency_ms: number;
  message: string;
}

export type ModelTestResult = ProviderTestResult;

export interface CreateProviderInput {
  name: string;
  base_url: string;
  api_key?: string;
  headers?: Record<string, string>;
  extra_params?: Record<string, unknown>;
  is_local?: boolean;
  enabled?: boolean;
}

export interface TemplateApiModel {
  id: string;
  name: string;
  version: string;
  description: string;
  config: Record<string, unknown>;
  kind?: "builtin" | "custom";
  source_template_id?: string | null;
}

export interface AgentApiModel {
  id: string;
  name: string;
  type: string;
  template_id: string | null;
  template_version: string | null;
  config_path: string;
  enabled: boolean;
  created_at: string;
  updated_at: string;
}

export interface AgentExportApiModel {
  filename: string;
  package_base64: string;
  manifest: Record<string, unknown>;
}

export interface AgentImportApiModel {
  agent: AgentApiModel;
  id_mapping: Record<string, unknown>;
}

export interface AgentImportCheckApiModel {
  agentName: string;
  conflictAgentId: string | null;
  conflictAgentName: string | null;
}

export interface SystemPromptVersionApiModel {
  content: string;
  saved_at: string;
}

export interface AgentDetailApiModel extends AgentApiModel {
  model_pks: string[];
  default_model_pk: string | null;
  fallback_model_pks?: string[];
  local_only?: boolean;
  system_prompt: string;
  instructions?: string[];
  formatter_command?: string | null;
  template_system_prompt: string;
  template_latest_version?: string | null;
  template_update_available?: boolean;
  system_prompt_history?: SystemPromptVersionApiModel[];
  workspace_kind: "default" | "external";
  workspace_path: string;
  default_workspace_path: string;
  workspace_shared_with: string[];
}

export interface UpdateAgentInput {
  name?: string;
  model_pks?: string[];
  default_model_pk?: string | null;
  fallback_model_pks?: string[];
  local_only?: boolean;
  system_prompt?: string;
  instructions?: string[];
  formatter_command?: string | null;
}


export interface SkillApiModel {
  name: string;
  description: string;
  path: string;
  enabled: boolean;
  valid: boolean;
  error: string | null;
  autoinvoke?: boolean;
  disable_model_invocation?: boolean;
  files?: string[];
}

export interface AgentSkillsApiModel {
  agent_id: string;
  skills_dir: string;
  enabled: string[];
  skills: SkillApiModel[];
}

export interface SkillUpsertInput {
  name: string;
  description: string;
  body: string;
  enabled?: boolean;
  autoinvoke?: boolean;
  disable_model_invocation?: boolean;
}

export interface McpConfigApiModel {
  agent_id: string;
  config_path: string;
  content: string;
}

export type McpServerStatusValue = "connected" | "disabled" | "error";

export interface McpServerStatusApiModel {
  name: string;
  description: string;
  transport: string;
  enabled: boolean;
  status: McpServerStatusValue;
  tools: string[];
  error: string | null;
  latency_ms: number;
}

export interface CustomToolFileApiModel {
  path: string;
  content: string;
  valid: boolean;
  error: string | null;
  tool_names: string[];
}

export interface CustomToolDefinitionApiModel {
  name: string;
  description: string;
  file: string;
  parameters: Record<string, unknown>;
  trusted: boolean;
}

export interface AgentToolsApiModel {
  agent_id: string;
  tools_dir: string;
  trusted_tools: string[];
  valid: boolean;
  errors: string[];
  files: CustomToolFileApiModel[];
  tools: CustomToolDefinitionApiModel[];
}

export interface McpTestApiModel {
  ok: boolean;
  server: string;
  tools: string[];
  message: string;
  latency_ms: number;
}

export interface WorkspaceApiModel {
  agent_id: string;
  workspace_id: string;
  kind: "default" | "external";
  path: string;
  default_path: string;
  shared_with: string[];
}

export interface DirectoryEntryApiModel {
  name: string;
  path: string;
}

export interface DirectoryListingApiModel {
  path: string;
  parent: string | null;
  home: string;
  entries: DirectoryEntryApiModel[];
  is_empty: boolean;
}

export type PermissionPreset = "standard" | "strict" | "free";
export type PermissionEffect = "allow" | "ask" | "deny";

export interface PermissionRuleApiModel {
  action: string;
  resource: string;
  effect: PermissionEffect;
}

export interface ToolPermissionsApiModel {
  agent_id: string;
  preset: PermissionPreset;
  rules: PermissionRuleApiModel[];
  guardrails: PermissionRuleApiModel[];
}

export interface UpdateToolPermissionsInput {
  preset: PermissionPreset;
  rules: PermissionRuleApiModel[];
}

export interface EventCursorApiModel {
  cursor: number;
}

export interface SessionModelOptionApiModel {
  id: string;
  model_id: string;
  display_name: string;
  provider_id: string;
  provider_name: string;
  is_local: boolean;
  context_length: number;
  capabilities: Record<string, unknown>;
}

export interface SessionModelInfoApiModel {
  session_id: string;
  model_pk: string | null;
  model_id: string | null;
  display_name: string | null;
  provider_id: string | null;
  provider_name: string | null;
  is_local: boolean;
  local_only: boolean;
  fallback_model_pks: string[];
  options: SessionModelOptionApiModel[];
}

export interface ScheduleApiModel {
  id: string;
  agent_id: string;
  session_id: string;
  cron: string;
  timezone: string;
  prompt: string;
  enabled: boolean;
  next_run_at: string | null;
  last_run_at: string | null;
  last_status: string | null;
  running: boolean;
  missed: boolean;
  overlap_mode: "skip" | "queue";
  retry_count: number;
  consecutive_failures: number;
  last_error: string | null;
  last_error_code: string | null;
  last_run_id: string | null;
  created_at: string;
  updated_at: string;
}

export interface ScheduleCreateInput {
  agent_id: string;
  session_id: string;
  cron: string;
  timezone?: string | null;
  prompt: string;
  enabled?: boolean;
  overlap_mode?: "skip" | "queue";
}

export type ScheduleMissedAction = "rerun_once" | "skip";

export interface ScheduleUpdateInput {
  agent_id?: string;
  session_id?: string;
  cron?: string;
  timezone?: string | null;
  prompt?: string;
  enabled?: boolean;
  overlap_mode?: "skip" | "queue";
}

export interface SchedulePreviewInput {
  cron: string;
  timezone?: string | null;
}

export interface SchedulePreviewApiModel {
  next_run_at: string | null;
}

export interface SessionApiModel {
  id: string;
  agent_id: string;
  workspace_id: string | null;
  title: string;
  status: string;
  parent_session_id: string | null;
  subagent_type?: string | null;
  parent_tool_call_id?: string | null;
  model_pk?: string | null;
  created_at: string;
  updated_at: string;
}

export interface SubagentSessionApiModel extends SessionApiModel {
  summary: string;
  last_run_status: string | null;
  last_run_error: string | null;
}

export interface MessageImageApiModel {
  data_url: string;
  filename?: string | null;
  mime_type?: string | null;
}

export interface MessageApiModel {
  id: string;
  session_id: string;
  run_id: string | null;
  role: string;
  content: {
    type?: string;
    text?: string;
    images?: MessageImageApiModel[];
    reasoning?: string;
    compaction?: Record<string, unknown>;
    notice_kind?: string;
    queued?: boolean;
    delivery?: "queue" | "steer";
  };
  status: string;
  created_at: string;
  seq: number;
}

export interface ContextUsageApiModel {
  session_id: string;
  model_pk: string | null;
  model_id: string | null;
  context_length: number;
  usable_tokens: number;
  used_tokens: number;
  remaining_tokens: number;
  percent: number;
  estimated: boolean;
  source: "provider" | "estimate";
  warning_ratio: number;
  compact_ratio: number;
  warning_tokens: number;
  compact_tokens: number;
  level: "ok" | "warning" | "critical";
  compactions: number;
  breakdown?: Record<string, number>;
  updated_at: string | null;
}

export interface ContextCompactApiModel {
  compacted: boolean;
  message: string;
  context: ContextUsageApiModel;
}

export interface SessionRevertApiModel {
  session_id: string;
  staged: boolean;
  target_message_id: string | null;
  target_seq: number | null;
  target_run_id: string | null;
  prompt_text: string | null;
  created_at: string | null;
}

export interface BrowserPairingApiModel {
  sessionId: string;
  browserInstanceId: string;
  code: string;
  bridgeUrl: string;
}

export interface BrowserEnsureApiModel {
  sessionId: string;
  browserInstanceId: string;
  status: "electron" | "extension";
}

export interface PromptImageInput {
  data_url: string;
  filename?: string | null;
}

export interface ToolCallApiModel {
  id: string;
  run_id: string;
  tool_name: string;
  args: Record<string, unknown>;
  permission_action?: string | null;
  permission_resources?: string[];
  permission_effect?: string | null;
  permission_source?: string | null;
  permission_reason?: string | null;
  status: string;
  result: unknown;
  started_at: string | null;
  finished_at: string | null;
}

export interface QuestionOption {
  value: string;
  label: string;
  description?: string;
}

export interface InteractionQuestion {
  id: string;
  label: string;
  type: "single_select" | "multi_select" | "text" | "boolean";
  options?: QuestionOption[];
  allow_custom?: boolean;
  required?: boolean;
  default?: unknown;
}

export interface InteractionRequest {
  version: number;
  kind: "tool_approval" | "question";
  id: string;
  title: string;
  description?: string;
  questions: InteractionQuestion[];
  metadata?: Record<string, unknown>;
}

export interface InteractionApiModel {
  id: string;
  session_id: string;
  run_id: string | null;
  tool_call_id: string | null;
  kind: string;
  status: string;
  request: InteractionRequest;
  response: Record<string, unknown> | null;
  created_at: string;
  resolved_at: string | null;
  origin_session_id?: string | null;
  origin_subagent_type?: string | null;
  origin_subagent_title?: string | null;
}

export interface InteractionReply {
  version: number;
  id: string;
  cancelled: boolean;
  answers: Record<string, unknown>;
}

export interface PromptResult {
  run_id: string;
  assistant_message_id: string | null;
  content: string;
  status: "completed" | "interrupted" | "cancelled" | "queued";
  interaction: InteractionApiModel | null;
}

export interface SessionInterruptResult {
  session_id: string;
  cancelled: boolean;
  run_id: string | null;
  message: string;
}

export interface RuntimeEvent {
  id: string;
  seq: number;
  sessionId: string;
  runId: string | null;
  type: string;
  ts: string;
  payload: Record<string, unknown>;
  protocolVersion: number;
}

export interface WebSettingsApiModel {
  schemaVersion: number;
  web_search_enabled: boolean;
  search_provider: string;
  search_base_url: string;
  search_timeout_seconds: number;
  search_max_results: number;
  search_rate_limit_per_minute: number;
  fetch_timeout_seconds: number;
  fetch_max_bytes: number;
  fetch_max_chars: number;
  has_search_api_key: boolean;
}

export interface WebSettingsUpdateInput {
  web_search_enabled?: boolean;
  search_provider?: string;
  search_base_url?: string;
  search_timeout_seconds?: number;
  search_max_results?: number;
  search_rate_limit_per_minute?: number;
  fetch_timeout_seconds?: number;
  fetch_max_bytes?: number;
  fetch_max_chars?: number;
  api_key?: string;
}

export interface InstructionApiModel {
  path: string;
  content: string;
}

export interface WorkspaceFileApiModel {
  path: string;
  name: string;
}

export interface WorkspaceCommandApiModel {
  name: string;
  description: string;
  path: string;
}

export interface WorkspaceCommandExpansionApiModel {
  name: string;
  description: string;
  path: string;
  prompt: string;
}

export interface UserShellResultApiModel {
  session_id: string;
  command: string;
  output: string;
  exit_code: number;
}

export interface SideQuestionResultApiModel {
  session_id: string;
  answer: string;
  ephemeral: boolean;
}

export interface SnapshotStatusApiModel {
  session_id: string;
  active: number;
  redo: number;
}

export interface SnapshotActionApiModel {
  session_id: string;
  ok: boolean;
  action: string;
  message: string;
  restored_files: number;
  skipped_files: number;
  from_step?: number | null;
  to_step?: number | null;
  step?: number | null;
  snapshot_id?: string | null;
  timestamp?: string | null;
}

export interface WorktreeApiModel {
  id: string;
  agent_id: string;
  session_id: string | null;
  name: string;
  path: string;
  branch: string;
  base_path: string;
  workspace_id: string;
  created_at: string;
}

export interface SessionWorktreeApiModel {
  session_id: string;
  workspace_id: string;
  workspace_path: string;
  worktree_id: string | null;
}

export interface SubagentFileApiModel {
  name: string;
  description: string;
  system_prompt: string;
  tools: string[];
  model_pk: string | null;
  can_delegate: boolean;
  source_file: string | null;
}

export interface AgentSubagentsApiModel {
  agent_id: string;
  subagents_dir: string;
  subagents: SubagentFileApiModel[];
}

export class RuntimeApiError extends Error {
  readonly code: string;
  readonly status: number;
  readonly hint: string | null;
  readonly retryable: boolean;

  constructor(
    message: string,
    options: { code: string; status: number; hint?: string | null; retryable?: boolean },
  ) {
    super(message);
    this.name = "RuntimeApiError";
    this.code = options.code;
    this.status = options.status;
    this.hint = options.hint ?? null;
    this.retryable = options.retryable ?? false;
  }
}

export function normalizeBaseUrl(baseUrl: string): string {
  return baseUrl.replace(/\/+$/, "");
}

export class RuntimeClient {
  private readonly baseUrl: string;
  private readonly instanceId: string;
  private readonly token: string;
  private readonly fetchImpl: typeof fetch;

  constructor(connection: RuntimeConnection, fetchImpl?: typeof fetch) {
    this.baseUrl = normalizeBaseUrl(connection.baseUrl);
    this.instanceId = connection.instanceId;
    this.token = connection.token;
    // Browser fetch requires Window/globalThis as its receiver; storing the
    // bare function and calling it as a method throws "Illegal invocation".
    this.fetchImpl = fetchImpl ?? globalThis.fetch.bind(globalThis);
  }

  private headers(extra?: Record<string, string>): Record<string, string> {
    return {
      Authorization: `Bearer ${this.token}`,
      "X-Freestudio-Instance": this.instanceId,
      ...extra,
    };
  }

  private async request<T>(path: string, init?: RequestInit): Promise<T> {
    const response = await this.fetchImpl(`${this.baseUrl}/api/v1${path}`, {
      ...init,
      headers: this.headers({
        Accept: "application/json",
        ...(init?.body ? { "Content-Type": "application/json" } : {}),
        ...(init?.headers as Record<string, string> | undefined),
      }),
    });
    const responseInstance = response.headers.get("x-freestudio-instance");
    if (responseInstance && responseInstance !== this.instanceId) {
      throw new RuntimeApiError("连接的 runtime 实例 UUID 不匹配", {
        code: "auth.instance_mismatch",
        status: 403,
      });
    }
    if (!response.ok) {
      let code = "internal";
      let message = `Runtime 请求失败 (HTTP ${response.status})`;
      let hint: string | null = null;
      let retryable = false;
      try {
        const body = (await response.json()) as {
          error?: { code?: string; message?: string; hint?: string | null; retryable?: boolean };
        };
        if (body.error) {
          code = body.error.code ?? code;
          message = body.error.message ?? message;
          hint = body.error.hint ?? null;
          retryable = body.error.retryable ?? false;
        }
      } catch {
        // keep fallback message
      }
      throw new RuntimeApiError(message, { code, status: response.status, hint, retryable });
    }
    if (response.status === 204) {
      return undefined as T;
    }
    return (await response.json()) as T;
  }

  async ping(): Promise<boolean> {
    const response = await this.fetchImpl(`${this.baseUrl}/api/v1/ping`, { method: "GET" });
    return response.ok;
  }

  async health(): Promise<RuntimeHealth> {
    const health = await this.request<RuntimeHealth>("/health");
    if (health.instanceId !== this.instanceId) {
      throw new RuntimeApiError("连接的 runtime 实例 UUID 不匹配", {
        code: "auth.instance_mismatch",
        status: 403,
      });
    }
    return health;
  }

  async getStorage(): Promise<StorageApiModel> {
    return this.request<StorageApiModel>("/storage");
  }

  async getCleanupConfig(): Promise<CleanupConfigApiModel> {
    return this.request<CleanupConfigApiModel>("/storage/cleanup");
  }

  async updateCleanupConfig(
    input: Partial<Omit<CleanupConfigApiModel, "schemaVersion">>,
  ): Promise<CleanupConfigApiModel> {
    return this.request<CleanupConfigApiModel>("/storage/cleanup", {
      method: "PATCH",
      body: JSON.stringify(input),
    });
  }

  async runCleanup(confirmed = true): Promise<CleanupRunApiModel> {
    return this.request<CleanupRunApiModel>("/storage/cleanup/run", {
      method: "POST",
      body: JSON.stringify({ confirmed }),
    });
  }

  async auditCleanupLogs(): Promise<CleanupAuditApiModel> {
    return this.request<CleanupAuditApiModel>("/storage/cleanup/audit");
  }

  async getSyncConfig(): Promise<SyncConfigApiModel> {
    return this.request<SyncConfigApiModel>("/sync");
  }

  async updateSyncConfig(input: SyncConfigUpdateInput): Promise<SyncConfigApiModel> {
    return this.request<SyncConfigApiModel>("/sync", {
      method: "PUT",
      body: JSON.stringify(input),
    });
  }

  async testSyncConnection(): Promise<SyncTestApiModel> {
    return this.request<SyncTestApiModel>("/sync/test", { method: "POST" });
  }

  async clearSyncErrors(): Promise<SyncConfigApiModel> {
    return this.request<SyncConfigApiModel>("/sync/clear-errors", { method: "POST" });
  }

  async runSyncBackup(
    module: "storage" = "storage",
    confirmed = true,
  ): Promise<SyncRunApiModel> {
    return this.request<SyncRunApiModel>("/sync/run", {
      method: "POST",
      body: JSON.stringify({ module, confirmed }),
    });
  }

  async listSyncBackups(): Promise<SyncBackupVersionApiModel[]> {
    return this.request<SyncBackupVersionApiModel[]>("/sync/backups");
  }

  async deleteSyncBackup(name: string, confirmed = true): Promise<SyncBackupDeleteApiModel> {
    return this.request<SyncBackupDeleteApiModel>(`/sync/backups/${encodeURIComponent(name)}`, {
      method: "DELETE",
      body: JSON.stringify({ confirmed }),
    });
  }

  async restoreSyncBackup(
    name: string,
    confirmed = true,
  ): Promise<SyncRestoreApiModel> {
    return this.request<SyncRestoreApiModel>("/sync/restore", {
      method: "POST",
      body: JSON.stringify({ name, confirmed }),
    });
  }

  async getCredentialStatus(): Promise<CredentialAuditApiModel> {
    return this.request<CredentialAuditApiModel>("/credentials/status");
  }

  async migrateStorage(input: {
    path: string;
    nonempty?: "reject" | "unique_subdirectory";
  }): Promise<StorageMigrateApiModel> {
    return this.request<StorageMigrateApiModel>("/storage/migrate", {
      method: "POST",
      body: JSON.stringify(input),
    });
  }

  async listProviders(): Promise<ProviderApiModel[]> {
    return this.request<ProviderApiModel[]>("/providers");
  }

  async createProvider(input: CreateProviderInput): Promise<ProviderApiModel> {
    return this.request<ProviderApiModel>("/providers", {
      method: "POST",
      body: JSON.stringify(input),
    });
  }

  async updateProvider(
    providerId: string,
    input: Partial<CreateProviderInput>,
  ): Promise<ProviderApiModel> {
    return this.request<ProviderApiModel>(`/providers/${providerId}`, {
      method: "PATCH",
      body: JSON.stringify(input),
    });
  }

  async deleteProvider(providerId: string): Promise<void> {
    await this.request<void>(`/providers/${providerId}`, { method: "DELETE" });
  }

  async testProvider(providerId: string): Promise<ProviderTestResult> {
    return this.request<ProviderTestResult>(`/providers/${providerId}/test`, {
      method: "POST",
    });
  }

  async listModels(providerId?: string): Promise<ModelApiModel[]> {
    const query = providerId ? `?provider_id=${encodeURIComponent(providerId)}` : "";
    return this.request<ModelApiModel[]>(`/models${query}`);
  }

  async discoverModels(providerId: string): Promise<ModelApiModel[]> {
    return this.request<ModelApiModel[]>(`/providers/${providerId}/models/discover`, {
      method: "POST",
    });
  }

  async createModel(providerId: string, input: CreateModelInput): Promise<ModelApiModel> {
    return this.request<ModelApiModel>(`/providers/${providerId}/models`, {
      method: "POST",
      body: JSON.stringify({ ...input, provider_id: providerId }),
    });
  }

  async updateModel(
    modelPk: string,
    input: Partial<Omit<CreateModelInput, "provider_id" | "model_id">>,
  ): Promise<ModelApiModel> {
    return this.request<ModelApiModel>(`/models/${modelPk}`, {
      method: "PATCH",
      body: JSON.stringify(input),
    });
  }

  async deleteModel(modelPk: string): Promise<void> {
    await this.request<void>(`/models/${modelPk}`, { method: "DELETE" });
  }

  async testModel(modelPk: string): Promise<ModelTestResult> {
    return this.request<ModelTestResult>(`/models/${modelPk}/test`, {
      method: "POST",
    });
  }

  async listTemplates(): Promise<TemplateApiModel[]> {
    return this.request<TemplateApiModel[]>("/templates");
  }

  async forkTemplate(templateId: string, input: { name: string; description?: string }): Promise<TemplateApiModel> {
    return this.request<TemplateApiModel>(`/templates/${templateId}/fork`, {
      method: "POST",
      body: JSON.stringify(input),
    });
  }

  async updateTemplate(
    templateId: string,
    input: { name?: string; description?: string; config?: Record<string, unknown> },
  ): Promise<TemplateApiModel> {
    return this.request<TemplateApiModel>(`/templates/${templateId}`, {
      method: "PATCH",
      body: JSON.stringify(input),
    });
  }

  async deleteTemplate(templateId: string): Promise<void> {
    await this.request<void>(`/templates/${templateId}`, { method: "DELETE" });
  }

  async listAgents(): Promise<AgentApiModel[]> {
    return this.request<AgentApiModel[]>("/agents");
  }

  async createAgent(input: {
    name: string;
    template_id?: string;
    model_pk?: string;
    model_pks?: string[];
    default_model_pk?: string | null;
    fallback_model_pks?: string[];
    local_only?: boolean;
    system_prompt?: string;
    workspace_path?: string | null;
    instructions?: string[];
    formatter_command?: string | null;
  }): Promise<AgentApiModel> {
    return this.request<AgentApiModel>("/agents", {
      method: "POST",
      body: JSON.stringify(input),
    });
  }

  async getAgentDetail(agentId: string): Promise<AgentDetailApiModel> {
    return this.request<AgentDetailApiModel>(`/agents/${agentId}/config`);
  }

  async exportAgent(agentId: string): Promise<AgentExportApiModel> {
    return this.request<AgentExportApiModel>(`/agents/${agentId}/export`, {
      method: "POST",
    });
  }

  async checkAgentImport(packageBase64: string): Promise<AgentImportCheckApiModel> {
    return this.request<AgentImportCheckApiModel>("/agents/import/check", {
      method: "POST",
      body: JSON.stringify({ package_base64: packageBase64 }),
    });
  }

  async importAgent(packageBase64: string): Promise<AgentImportApiModel> {
    return this.request<AgentImportApiModel>("/agents/import", {
      method: "POST",
      body: JSON.stringify({ package_base64: packageBase64 }),
    });
  }

  async cloneAgent(agentId: string, name: string): Promise<AgentApiModel> {
    return this.request<AgentApiModel>(`/agents/${agentId}/clone`, {
      method: "POST",
      body: JSON.stringify({ name }),
    });
  }

  async resetAgentTemplate(agentId: string): Promise<AgentDetailApiModel> {
    return this.request<AgentDetailApiModel>(`/agents/${agentId}/reset-template`, {
      method: "POST",
    });
  }

  async getAgentSkills(agentId: string): Promise<AgentSkillsApiModel> {
    return this.request<AgentSkillsApiModel>(`/agents/${agentId}/skills`);
  }

  async updateAgentSkills(agentId: string, enabled: string[]): Promise<AgentSkillsApiModel> {
    return this.request<AgentSkillsApiModel>(`/agents/${agentId}/skills`, {
      method: "PUT",
      body: JSON.stringify({ enabled }),
    });
  }

  async upsertAgentSkill(agentId: string, input: SkillUpsertInput): Promise<AgentSkillsApiModel> {
    return this.request<AgentSkillsApiModel>(`/agents/${agentId}/skills`, {
      method: "POST",
      body: JSON.stringify(input),
    });
  }

  async deleteAgentSkill(agentId: string, skillName: string): Promise<AgentSkillsApiModel> {
    return this.request<AgentSkillsApiModel>(
      `/agents/${agentId}/skills/${encodeURIComponent(skillName)}`,
      { method: "DELETE" },
    );
  }

  async getAgentMcp(agentId: string): Promise<McpConfigApiModel> {
    return this.request<McpConfigApiModel>(`/agents/${agentId}/mcp`);
  }

  async updateAgentMcp(agentId: string, content: string): Promise<McpConfigApiModel> {
    return this.request<McpConfigApiModel>(`/agents/${agentId}/mcp`, {
      method: "PUT",
      body: JSON.stringify({ content }),
    });
  }

  async setAgentMcpServerEnabled(
    agentId: string,
    serverName: string,
    enabled: boolean,
  ): Promise<McpConfigApiModel> {
    return this.request<McpConfigApiModel>(
      `/agents/${agentId}/mcp/${encodeURIComponent(serverName)}`,
      {
        method: "PATCH",
        body: JSON.stringify({ enabled }),
      },
    );
  }

  async getAgentMcpStatuses(agentId: string): Promise<McpServerStatusApiModel[]> {
    return this.request<McpServerStatusApiModel[]>(`/agents/${agentId}/mcp/status`);
  }

  async testAgentMcp(agentId: string, serverName: string): Promise<McpTestApiModel> {
    return this.request<McpTestApiModel>(
      `/agents/${agentId}/mcp/${encodeURIComponent(serverName)}/test`,
      { method: "POST" },
    );
  }

  async getAgentTools(agentId: string): Promise<AgentToolsApiModel> {
    return this.request<AgentToolsApiModel>(`/agents/${agentId}/tools`);
  }

  async upsertAgentToolFile(
    agentId: string,
    input: { path: string; content: string },
  ): Promise<AgentToolsApiModel> {
    return this.request<AgentToolsApiModel>(`/agents/${agentId}/tools/files`, {
      method: "POST",
      body: JSON.stringify(input),
    });
  }

  async deleteAgentToolFile(agentId: string, fileName: string): Promise<AgentToolsApiModel> {
    return this.request<AgentToolsApiModel>(
      `/agents/${agentId}/tools/files/${encodeURIComponent(fileName)}`,
      { method: "DELETE" },
    );
  }

  async updateAgentToolTrust(
    agentId: string,
    trusted: string[],
  ): Promise<AgentToolsApiModel> {
    return this.request<AgentToolsApiModel>(`/agents/${agentId}/tools/trust`, {
      method: "PUT",
      body: JSON.stringify({ trusted }),
    });
  }

  async updateAgent(agentId: string, input: UpdateAgentInput): Promise<AgentDetailApiModel> {
    return this.request<AgentDetailApiModel>(`/agents/${agentId}`, {
      method: "PATCH",
      body: JSON.stringify(input),
    });
  }

  async getToolPermissions(agentId: string): Promise<ToolPermissionsApiModel> {
    return this.request<ToolPermissionsApiModel>(`/agents/${agentId}/tool-permissions`);
  }

  async updateToolPermissions(
    agentId: string,
    input: UpdateToolPermissionsInput,
  ): Promise<ToolPermissionsApiModel> {
    return this.request<ToolPermissionsApiModel>(`/agents/${agentId}/tool-permissions`, {
      method: "PUT",
      body: JSON.stringify(input),
    });
  }

  async deleteAgent(agentId: string): Promise<void> {
    await this.request<void>(`/agents/${agentId}`, { method: "DELETE" });
  }

  async getAgentWorkspace(agentId: string): Promise<WorkspaceApiModel> {
    return this.request<WorkspaceApiModel>(`/agents/${agentId}/workspace`);
  }

  async setAgentExternalWorkspace(
    agentId: string,
    path: string,
  ): Promise<WorkspaceApiModel> {
    return this.request<WorkspaceApiModel>(`/agents/${agentId}/workspace/external`, {
      method: "POST",
      body: JSON.stringify({ path }),
    });
  }

  async resetAgentWorkspace(agentId: string): Promise<WorkspaceApiModel> {
    return this.request<WorkspaceApiModel>(`/agents/${agentId}/workspace/reset`, {
      method: "POST",
    });
  }

  async listDirectories(path?: string): Promise<DirectoryListingApiModel> {
    const query = path ? `?path=${encodeURIComponent(path)}` : "";
    return this.request<DirectoryListingApiModel>(`/fs/directories${query}`);
  }

  async writeClipboard(text: string): Promise<boolean> {
    const result = await this.request<{ ok: boolean }>("/clipboard", {
      method: "POST",
      body: JSON.stringify({ text }),
    });
    return Boolean(result.ok);
  }

  async getWebSettings(): Promise<WebSettingsApiModel> {
    return this.request<WebSettingsApiModel>("/web");
  }

  async updateWebSettings(input: WebSettingsUpdateInput): Promise<WebSettingsApiModel> {
    return this.request<WebSettingsApiModel>("/web", {
      method: "PUT",
      body: JSON.stringify(input),
    });
  }

  async getGlobalInstructions(): Promise<InstructionApiModel> {
    return this.request<InstructionApiModel>("/instructions/global");
  }

  async updateGlobalInstructions(content: string): Promise<InstructionApiModel> {
    return this.request<InstructionApiModel>("/instructions/global", {
      method: "PUT",
      body: JSON.stringify({ content }),
    });
  }

  async listWorkspaceFiles(
    sessionId: string,
    query = "",
    limit = 20,
  ): Promise<WorkspaceFileApiModel[]> {
    const params = new URLSearchParams({ query, limit: String(limit) });
    return this.request<WorkspaceFileApiModel[]>(
      `/sessions/${sessionId}/files?${params.toString()}`,
    );
  }

  async listWorkspaceCommands(sessionId: string): Promise<WorkspaceCommandApiModel[]> {
    return this.request<WorkspaceCommandApiModel[]>(`/sessions/${sessionId}/commands`);
  }

  async expandWorkspaceCommand(
    sessionId: string,
    name: string,
    args = "",
  ): Promise<WorkspaceCommandExpansionApiModel> {
    return this.request<WorkspaceCommandExpansionApiModel>(
      `/sessions/${sessionId}/commands/expand`,
      {
        method: "POST",
        body: JSON.stringify({ name, arguments: args }),
      },
    );
  }

  async runUserShell(sessionId: string, command: string, timeout = 120): Promise<UserShellResultApiModel> {
    return this.request<UserShellResultApiModel>(`/sessions/${sessionId}/shell`, {
      method: "POST",
      body: JSON.stringify({ command, timeout }),
    });
  }

  async askSideQuestion(
    sessionId: string,
    content: string,
    confirmRemote = false,
  ): Promise<SideQuestionResultApiModel> {
    return this.request<SideQuestionResultApiModel>(`/sessions/${sessionId}/btw`, {
      method: "POST",
      body: JSON.stringify({ content, confirm_remote: confirmRemote }),
    });
  }

  async getSnapshotStatus(sessionId: string): Promise<SnapshotStatusApiModel> {
    return this.request<SnapshotStatusApiModel>(`/sessions/${sessionId}/snapshots`);
  }

  async undoSession(sessionId: string): Promise<SnapshotActionApiModel> {
    return this.request<SnapshotActionApiModel>(`/sessions/${sessionId}/undo`, { method: "POST" });
  }

  async redoSession(sessionId: string): Promise<SnapshotActionApiModel> {
    return this.request<SnapshotActionApiModel>(`/sessions/${sessionId}/redo`, { method: "POST" });
  }

  async listWorktrees(agentId: string): Promise<WorktreeApiModel[]> {
    return this.request<WorktreeApiModel[]>(`/agents/${agentId}/worktrees`);
  }

  async createWorktree(sessionId: string, name?: string | null): Promise<WorktreeApiModel> {
    return this.request<WorktreeApiModel>(`/sessions/${sessionId}/worktrees`, {
      method: "POST",
      body: JSON.stringify({ name: name ?? null }),
    });
  }

  async migrateSessionWorktree(
    sessionId: string,
    worktreeId: string | null,
  ): Promise<SessionWorktreeApiModel> {
    return this.request<SessionWorktreeApiModel>(`/sessions/${sessionId}/worktree`, {
      method: "POST",
      body: JSON.stringify({ worktree_id: worktreeId }),
    });
  }

  async deleteWorktree(worktreeId: string, confirmed = true): Promise<{ ok: boolean }> {
    return this.request<{ ok: boolean }>(`/worktrees/${worktreeId}`, {
      method: "DELETE",
      body: JSON.stringify({ confirmed }),
    });
  }

  async listAgentSubagents(agentId: string): Promise<AgentSubagentsApiModel> {
    return this.request<AgentSubagentsApiModel>(`/agents/${agentId}/subagents`);
  }

  async importAgentSubagent(
    agentId: string,
    input: { filename: string; content: string },
  ): Promise<AgentSubagentsApiModel> {
    return this.request<AgentSubagentsApiModel>(`/agents/${agentId}/subagents`, {
      method: "POST",
      body: JSON.stringify(input),
    });
  }

  async deleteAgentSubagent(agentId: string, name: string): Promise<AgentSubagentsApiModel> {
    return this.request<AgentSubagentsApiModel>(
      `/agents/${agentId}/subagents/${encodeURIComponent(name)}`,
      { method: "DELETE" },
    );
  }

  async listSchedules(agentId?: string): Promise<ScheduleApiModel[]> {
    const query = agentId ? `?agent_id=${encodeURIComponent(agentId)}` : "";
    return this.request<ScheduleApiModel[]>(`/schedules${query}`);
  }

  async createSchedule(input: ScheduleCreateInput): Promise<ScheduleApiModel> {
    return this.request<ScheduleApiModel>("/schedules", {
      method: "POST",
      body: JSON.stringify(input),
    });
  }

  async previewSchedule(input: SchedulePreviewInput): Promise<SchedulePreviewApiModel> {
    return this.request<SchedulePreviewApiModel>("/schedules/preview", {
      method: "POST",
      body: JSON.stringify(input),
    });
  }

  async getSchedule(scheduleId: string): Promise<ScheduleApiModel> {
    return this.request<ScheduleApiModel>(`/schedules/${scheduleId}`);
  }

  async updateSchedule(
    scheduleId: string,
    input: ScheduleUpdateInput,
  ): Promise<ScheduleApiModel> {
    return this.request<ScheduleApiModel>(`/schedules/${scheduleId}`, {
      method: "PATCH",
      body: JSON.stringify(input),
    });
  }

  async deleteSchedule(scheduleId: string, confirmed = true): Promise<void> {
    return this.request<void>(`/schedules/${scheduleId}`, {
      method: "DELETE",
      body: JSON.stringify({ confirmed }),
    });
  }

  async resolveScheduleMissed(
    scheduleId: string,
    action: ScheduleMissedAction,
  ): Promise<ScheduleApiModel> {
    return this.request<ScheduleApiModel>(`/schedules/${scheduleId}/missed`, {
      method: "POST",
      body: JSON.stringify({ action }),
    });
  }

  async listSessions(agentId: string): Promise<SessionApiModel[]> {
    return this.request<SessionApiModel[]>(`/agents/${agentId}/sessions`);
  }

  async getSession(sessionId: string): Promise<SessionApiModel> {
    return this.request<SessionApiModel>(`/sessions/${sessionId}`);
  }

  async getBrowserPairing(sessionId: string): Promise<BrowserPairingApiModel> {
    return this.request<BrowserPairingApiModel>(
      `/sessions/${sessionId}/browser/pairing`,
    );
  }

  async ensureBrowser(sessionId: string): Promise<BrowserEnsureApiModel> {
    return this.request<BrowserEnsureApiModel>(`/sessions/${sessionId}/browser/ensure`, {
      method: "POST",
    });
  }

  async listChildSessions(sessionId: string): Promise<SubagentSessionApiModel[]> {
    return this.request<SubagentSessionApiModel[]>(`/sessions/${sessionId}/children`);
  }

  async getSessionEventCursor(sessionId: string): Promise<EventCursorApiModel> {
    return this.request<EventCursorApiModel>(`/sessions/${sessionId}/event-cursor`);
  }

  async listEvents(sessionId: string): Promise<RuntimeEvent[]> {
    return this.request<RuntimeEvent[]>(`/sessions/${sessionId}/events`);
  }

  async getSessionModel(sessionId: string): Promise<SessionModelInfoApiModel> {
    return this.request<SessionModelInfoApiModel>(`/sessions/${sessionId}/model`);
  }

  async setSessionModel(sessionId: string, modelPk: string | null): Promise<SessionApiModel> {
    return this.request<SessionApiModel>(`/sessions/${sessionId}/model`, {
      method: "PATCH",
      body: JSON.stringify({ model_pk: modelPk }),
    });
  }

  async createSession(
    agentId: string,
    input: { title?: string | null },
  ): Promise<SessionApiModel> {
    return this.request<SessionApiModel>(`/agents/${agentId}/sessions`, {
      method: "POST",
      body: JSON.stringify(input),
    });
  }

  async renameSession(sessionId: string, title: string): Promise<SessionApiModel> {
    return this.request<SessionApiModel>(`/sessions/${sessionId}`, {
      method: "PATCH",
      body: JSON.stringify({ title }),
    });
  }

  async deleteSession(sessionId: string): Promise<void> {
    await this.request<void>(`/sessions/${sessionId}`, { method: "DELETE" });
  }

  async listMessages(sessionId: string): Promise<MessageApiModel[]> {
    return this.request<MessageApiModel[]>(`/sessions/${sessionId}/messages`);
  }

  async listToolCalls(sessionId: string): Promise<ToolCallApiModel[]> {
    return this.request<ToolCallApiModel[]>(`/sessions/${sessionId}/tool-calls`);
  }

  async listInteractions(
    sessionId: string,
    status?: "pending" | "resolved" | "cancelled",
  ): Promise<InteractionApiModel[]> {
    const query = status ? `?status=${encodeURIComponent(status)}` : "";
    return this.request<InteractionApiModel[]>(
      `/sessions/${sessionId}/interactions${query}`,
    );
  }

  async getSessionContext(sessionId: string): Promise<ContextUsageApiModel> {
    return this.request<ContextUsageApiModel>(`/sessions/${sessionId}/context`);
  }

  async compactSession(sessionId: string): Promise<ContextCompactApiModel> {
    return this.request<ContextCompactApiModel>(`/sessions/${sessionId}/compact`, {
      method: "POST",
      body: JSON.stringify({ confirm: true }),
    });
  }

  async getSessionRevert(sessionId: string): Promise<SessionRevertApiModel> {
    return this.request<SessionRevertApiModel>(`/sessions/${sessionId}/revert`);
  }

  async stageSessionRevert(
    sessionId: string,
    messageId: string,
  ): Promise<SessionRevertApiModel> {
    return this.request<SessionRevertApiModel>(`/sessions/${sessionId}/revert/stage`, {
      method: "POST",
      body: JSON.stringify({ message_id: messageId }),
    });
  }

  async clearSessionRevert(sessionId: string): Promise<SessionRevertApiModel> {
    return this.request<SessionRevertApiModel>(`/sessions/${sessionId}/revert/clear`, {
      method: "POST",
    });
  }

  async commitSessionRevert(sessionId: string): Promise<SessionRevertApiModel> {
    return this.request<SessionRevertApiModel>(`/sessions/${sessionId}/revert/commit`, {
      method: "POST",
    });
  }

  async replyInteraction(interactionId: string, reply: InteractionReply): Promise<PromptResult> {
    return this.request<PromptResult>(`/interactions/${interactionId}/reply`, {
      method: "POST",
      body: JSON.stringify(reply),
    });
  }

  async sendPrompt(
    sessionId: string,
    input: {
      content: string;
      images?: PromptImageInput[] | undefined;
      delivery?: "queue" | "steer";
      confirm_remote?: boolean;
    },
  ): Promise<PromptResult> {
    return this.request<PromptResult>(`/sessions/${sessionId}/prompt`, {
      method: "POST",
      body: JSON.stringify(input),
    });
  }

  async interruptSession(sessionId: string): Promise<SessionInterruptResult> {
    return this.request<SessionInterruptResult>(`/sessions/${sessionId}/interrupt`, {
      method: "POST",
    });
  }

  async *streamEvents(
    sessionId: string,
    options?: { after?: number; signal?: AbortSignal },
  ): AsyncGenerator<RuntimeEvent> {
    const after = options?.after ?? 0;
    const response = await this.fetchImpl(
      `${this.baseUrl}/api/v1/events?session_id=${encodeURIComponent(sessionId)}&after=${after}`,
      {
        headers: this.headers({ Accept: "text/event-stream" }),
        ...(options?.signal ? { signal: options.signal } : {}),
      },
    );
    if (!response.ok) {
      throw new RuntimeApiError(`事件流连接失败 (HTTP ${response.status})`, {
        code: "stream.failed",
        status: response.status,
      });
    }
    if (!response.body) {
      throw new RuntimeApiError("事件流没有响应体", { code: "stream.failed", status: 500 });
    }
    const reader = response.body.getReader();
    const decoder = new TextDecoder();
    let buffer = "";
    try {
      while (true) {
        const { done, value } = await reader.read();
        if (done) {
          break;
        }
        buffer += decoder.decode(value, { stream: true }).replace(/\r\n/g, "\n");
        let boundary = buffer.indexOf("\n\n");
        while (boundary >= 0) {
          const block = buffer.slice(0, boundary);
          buffer = buffer.slice(boundary + 2);
          const dataLines = block
            .split("\n")
            .filter((line) => line.startsWith("data:"))
            .map((line) => line.slice(5).trim());
          if (dataLines.length > 0) {
            const payload = dataLines.join("\n");
            try {
              yield JSON.parse(payload) as RuntimeEvent;
            } catch {
              // Ignore malformed/unknown events instead of breaking the stream.
            }
          }
          boundary = buffer.indexOf("\n\n");
        }
      }
    } finally {
      reader.releaseLock();
    }
  }
}

export function runtimeProtocolVersion(): number {
  return 1;
}
